"""La journee d'un compte, notee au disque a chaque pas : ouvrir, jouer, manquer, clore.

Chantier du 2026-11-12 (sessions reelles par compte, etape B3). Les trois temps de
`simulation.parcours` (preparer, jouer une session, clore) jouent en memoire ; ici,
chaque pas est ecrit avant et apres, pour qu'un arret de l'organisateur, a n'importe
quel moment, se reprenne sans rejouer une session ni tirer une autre journee.

L'ordre des ecritures fait la surete :

- a l'ouverture, le journal (avec l'etat d'avant) puis le depot (l'etat prepare). Un
  arret entre les deux laisse au depot un etat qui n'a pas vu le jour : la reprise
  le prepare a ce moment-la, une seule fois ;
- autour d'une session, le journal `en_cours`, puis la session, puis le depot (les
  quotas consommes), puis le journal `faite`. Un arret pendant la session laisse
  `en_cours` : la reprise la marque `manquee` et ne la rejoue jamais. Un arret entre
  le depot et le journal fait de meme : une session faite comptee manquee, mais ses
  quotas comptes ;
- a la cloture, le depot, puis le journal `close`.

Chaque session faite note au journal les rangs des publications qu'elle a emises et
les consultations qu'elle a faites : une session suivante, apres un arret, lit les
stats de ce qui a ete publie avant lui. Ce qui ne survit pas : la repartition des
abonnements par creneau des sessions jouees avant l'arret, mesuree a la cloture
seulement (elle n'est pas encore refusee, voir `_noter_repartition_follows`), et les
medias reserves pour une publication, que l'executant reel ne fait pas encore.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from insta_sender.action.executant import Executant
from insta_sender.compte.etat import EtatCompte, nouvel_etat
from insta_sender.orchestration.incidents import fin_de_session
from insta_sender.persistance.affectations import Affectation
from insta_sender.persistance.depot import DepotComptes
from insta_sender.persistance.journees import (
    FinSession,
    JournalJournee,
    RegistreJournees,
    StatutSession,
)
from insta_sender.scenario.niches import LexiqueNiches, RechercheNiche
from insta_sender.scenario.placement_publications import PublicationAConsulter
from insta_sender.scenario.schema import ReglesWarmup
from insta_sender.session.fil import ConsultationEmise, Issue
from insta_sender.session.parcours import (
    ChaineContenu,
    JourneeEnCours,
    JourneeSimulee,
    SessionSimulee,
    clore_journee,
    jouer_session,
    preparer_journee,
)
from insta_sender.session.quotas import CompteurQuotas

COUPEE = "coupee par un arret de l'organisateur"
REGLES_CHANGEES = "les regles ont change depuis la preparation du jour"
PAS_JOUEE = "pas jouee avant la cloture du jour"


@dataclass
class JourneeOuverte:
    """Une journee prete a jouer : l'etat vivant du compte, la journee, son journal."""

    etat: EtatCompte
    """L'etat du compte tel que le depot le garde, mis a jour a chaque session."""
    en_cours: JourneeEnCours
    journal: JournalJournee


def ouvrir_journee(
    regles: ReglesWarmup,
    depot: DepotComptes,
    journees: RegistreJournees,
    affectation: Affectation,
    jour: date,
    lexique: LexiqueNiches | None = None,
    contenu: ChaineContenu | None = None,
) -> JourneeOuverte | None:
    """Prepare la journee du compte, ou la reprend si elle l'a deja ete.

    Rend None si le jour 0 du compte n'est pas encore venu, ou si la journee est
    deja close. Un compte que le depot ne connait pas part d'un etat neuf. Avec un
    `lexique` et une niche a l'affectation, les recherches tapent les termes de la
    niche (2026-11-14). Avec un `contenu`, une journee neuve reserve ses sources et
    les note au journal, avant tout depot (2026-12-01) ; une journee reprise ne
    reserve rien, ses medias se relisent dans le journal (`restaurer_medias`).
    """
    ouverte = _ouvrir(regles, depot, journees, affectation, jour, contenu)
    if ouverte is not None and lexique is not None and affectation.niche is not None:
        ouverte.en_cours.recherche = RechercheNiche(lexique, affectation.niche)
    return ouverte


def _ouvrir(
    regles: ReglesWarmup,
    depot: DepotComptes,
    journees: RegistreJournees,
    affectation: Affectation,
    jour: date,
    contenu: ChaineContenu | None = None,
) -> JourneeOuverte | None:
    numero = affectation.numero_du_jour(jour)
    if numero < 0:
        return None
    compte = affectation.compte
    journal = journees.charger(compte, jour)
    if journal is not None and journal.close:
        return None
    vivant = depot.charger(compte) or nouvel_etat(regles, compte)

    if journal is None:
        avant = vivant.vers_dict()
        en_cours = preparer_journee(regles, vivant, numero, jour, contenu)
        sessions = en_cours.plan.sessions if en_cours.plan is not None else ()
        journal = JournalJournee.depuis_plan(
            compte, affectation.telephone, jour, numero, avant, sessions
        )
        # Les sources reservees, notees avant tout depot : un arret les retrouve.
        journal.medias = {
            str(rang): {
                "source": media.source.identifiant,
                "fichiers": [str(f) for f in media.fichiers],
                "references": [],
                "retire": False,
                "echec": None,
            }
            for rang, media in sorted(en_cours.medias.items())
        }
        journees.enregistrer(journal)
        depot.enregistrer(vivant)
        return JourneeOuverte(vivant, en_cours, journal)

    en_cours = _reprendre(regles, depot, vivant, journal)
    for session in journal.a_statut(StatutSession.EN_COURS):
        journal.marquer(session.index, StatutSession.MANQUEE, COUPEE, FinSession.COUPEE)
    en_cours.ecartees |= {
        s.index for s in journal.a_statut(StatutSession.FAITE, StatutSession.MANQUEE)
    }
    journees.enregistrer(journal)
    return JourneeOuverte(vivant, en_cours, journal)


def _reprendre(
    regles: ReglesWarmup, depot: DepotComptes, vivant: EtatCompte, journal: JournalJournee
) -> JourneeEnCours:
    """La journee en cours, refaite sans rien tirer de neuf."""
    if vivant.derniere_date != journal.date:
        # La preparation n'a pas atteint le depot : l'etat vivant est encore celui
        # d'avant, on la fait maintenant, une seule fois.
        en_cours = preparer_journee(regles, vivant, journal.numero, journal.date)
        depot.enregistrer(vivant)
    else:
        # Refaite sur l'etat d'avant, elle rend le meme plan ; les quotas, eux, sont
        # ceux du depot, qui portent les sessions deja jouees.
        avant = EtatCompte.depuis_dict(journal.etat_avant)
        en_cours = preparer_journee(regles, avant, journal.numero, journal.date)
        if en_cours.quotas is not None:
            en_cours.quotas = CompteurQuotas(
                regles, en_cours.quotas.alea, jour=journal.numero, historique=vivant.quotas
            )
    planifiees = list(en_cours.plan.sessions) if en_cours.plan is not None else []
    if planifiees != [s.planifiee for s in journal.sessions]:
        for session in journal.a_statut(StatutSession.PREVUE):
            journal.marquer(session.index, StatutSession.MANQUEE, REGLES_CHANGEES)
        en_cours.ecartees |= {s.index for s in planifiees}
        return en_cours
    _restaurer_faites(en_cours, journal)
    return en_cours


def jouer_session_notee(
    regles: ReglesWarmup,
    depot: DepotComptes,
    journees: RegistreJournees,
    ouverte: JourneeOuverte,
    index: int,
    executant: Executant | None = None,
) -> SessionSimulee:
    """Joue la session de ce rang et note chaque pas ; simulee sans executant.

    Une exception de l'executant marque la session `manquee`, enregistre les quotas
    deja consommes, puis remonte.

    Raises:
        ValueError: si la session n'est pas `prevue`.
    """
    journal = ouverte.journal
    session = journal.session(index)
    journal.marquer(index, StatutSession.EN_COURS)
    journees.enregistrer(journal)
    deja_emises = len(ouverte.en_cours.emises)
    deja_consultees = len(ouverte.en_cours.consultations)
    try:
        simulee = jouer_session(
            regles, ouverte.etat, ouverte.en_cours, session.planifiee, executant=executant
        )
    except Exception as erreur:
        ouverte.en_cours.ecartees.add(index)
        depot.enregistrer(ouverte.etat)
        journal.marquer(
            index,
            StatutSession.MANQUEE,
            f"{type(erreur).__name__} : {erreur}"[:300],
            FinSession.PANNE,
        )
        journees.enregistrer(journal)
        raise
    depot.enregistrer(ouverte.etat)
    session.emises = [p.rang for p in ouverte.en_cours.emises[deja_emises:]]
    session.consultations = [
        {
            "rangs_du_jour": list(c.rangs_du_jour),
            "reportees": [r.vers_dict() for r in c.reportees],
        }
        for c in ouverte.en_cours.consultations[deja_consultees:]
    ]
    session.duree_jouee_minutes = simulee.session.duree_minutes
    journal.marquer(
        index, StatutSession.FAITE, _resume(simulee), fin_de_session(simulee.interruption)
    )
    journees.enregistrer(journal)
    return simulee


def _restaurer_faites(en_cours: JourneeEnCours, journal: JournalJournee) -> None:
    """Remet en memoire ce que les sessions faites avant l'arret ont emis et consulte.

    Le placement est refait a l'identique : une publication se retrouve par son rang,
    une consultation par sa session.
    """
    publications = {p.rang: p for p in en_cours.placement.publications}
    consultations = {c.session: c for c in en_cours.placement.consultations}
    for session in journal.a_statut(StatutSession.FAITE):
        en_cours.emises.extend(publications[r] for r in session.emises if r in publications)
        prevue = consultations.get(session.index)
        if prevue is None:
            continue
        for faite in session.consultations:
            en_cours.consultations.append(
                ConsultationEmise(
                    prevue,
                    tuple(int(r) for r in faite["rangs_du_jour"]),
                    tuple(PublicationAConsulter.depuis_dict(r) for r in faite["reportees"]),
                )
            )


def duree_a_jouer(ouverte: JourneeOuverte, index: int) -> float:
    """La duree que la session jouera : celle du plan, plus ou moins ce que le placement
    des publications lui donne ou lui retire."""
    session = ouverte.journal.session(index)
    allongement = ouverte.en_cours.placement.allongements.get(index, 0.0)
    return max(0.0, session.duree_minutes + allongement)


def _resume(simulee: SessionSimulee) -> str:
    """Ce qu'il faut savoir d'une session jouee, en une ligne."""
    faites = sum(1 for e in simulee.journal if e.issue is Issue.FAITE)
    interruption = next(
        (e.detail for e in simulee.journal if e.issue is Issue.INTERROMPUE), None
    )
    resume = f"{faites} actions faites"
    return f"{resume}, interrompue : {interruption}" if interruption else resume


def manquer_session(
    journees: RegistreJournees,
    ouverte: JourneeOuverte,
    index: int,
    raison: str,
    fin: FinSession = FinSession.NON_JOUEE,
) -> None:
    """Renonce a une session prevue : telephone pris trop longtemps, heure passee..."""
    ouverte.journal.marquer(index, StatutSession.MANQUEE, raison, fin)
    ouverte.en_cours.ecartees.add(index)
    journees.enregistrer(ouverte.journal)


def clore_journee_notee(
    regles: ReglesWarmup,
    depot: DepotComptes,
    journees: RegistreJournees,
    ouverte: JourneeOuverte,
    contenu: ChaineContenu | None = None,
) -> JourneeSimulee:
    """Clot la journee : les sessions encore prevues sont manquees, l'etat enregistre.

    Avec un `contenu`, les publications emises sont conclues au registre et les
    sources des autres liberees (`simulation.parcours.clore_journee`).
    """
    for session in ouverte.journal.a_statut(StatutSession.PREVUE):
        manquer_session(journees, ouverte, session.index, PAS_JOUEE)
    journee = clore_journee(regles, ouverte.etat, ouverte.en_cours, contenu)
    depot.enregistrer(ouverte.etat)
    ouverte.journal.close = True
    journees.enregistrer(ouverte.journal)
    return journee
