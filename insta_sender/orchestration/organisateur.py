"""L'organisateur d'un telephone : jouer la journee de ses comptes, chaque session a son heure.

Chantier du 2026-11-12 (sessions reelles par compte, etape B4). Un processus par
telephone. Pour la journee courante, il :

0. repare ce qu'un arret brutal a pu laisser : Instagram ouvert, medias d'un jour
   passe dans la galerie (`menage`, 2026-12-10) ;
1. ouvre (ou reprend) la journee de chaque compte du telephone ;
2. les fait passer une par une sur le telephone (`ordonner_sur_telephone`) : une
   session qui tombe sur le telephone occupe attend, plus un ecart tire par compte ;
   repoussee au-dela de son creneau, elle est manquee ;
3. attend l'heure de la prochaine session, verifie le plafond de credits du jour,
   que le telephone est libre, prepare le compte, puis la joue ;
4. clot la journee de chaque compte quand il n'a plus rien a jouer.

Il ne nomme aucune plateforme : il parle a un `Poste`, le telephone vu de loin, et a
une `Horloge`. `poste.PosteAppareil` et `horloges` leur donnent corps (le vrai
telephone et l'heure reelle), ou `PosteSimule` et `HorlogeSimulee`, qui jouent la
journee en quelques secondes ; l'interface choisit lesquels.

`Poste.preparer_compte` est la brique du changement de compte (phase C, voir
`documentation/conception/changement_de_compte.md`) : tant qu'un telephone porte un
seul compte, elle n'a rien a faire.
"""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from contextlib import AbstractContextManager, contextmanager
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Protocol

from insta_sender.action.executant import Executant
from insta_sender.configuration.journalisation import journal
from insta_sender.orchestration.contenu import (
    ContenuDuJour,
    deposer_medias,
    restaurer_medias,
    retirer_medias,
)
from insta_sender.orchestration.horloges import HorlogeSimulee
from insta_sender.orchestration.incidents import SEUIL_PAR_DEFAUT, SuiviIncidents
from insta_sender.orchestration.journee import (
    JourneeOuverte,
    clore_journee_notee,
    duree_a_jouer,
    jouer_session_notee,
    manquer_session,
    ouvrir_journee,
)
from insta_sender.orchestration.menage import faire_le_menage
from insta_sender.persistance.affectations import Affectation
from insta_sender.persistance.depot import DepotComptes
from insta_sender.persistance.journees import (
    FinSession,
    RegistreJournees,
    SessionDuJour,
    StatutSession,
)
from insta_sender.scenario.niches import LexiqueNiches
from insta_sender.scenario.partage_telephone import debordement_tire, ordonner_sur_telephone
from insta_sender.scenario.schema import ReglesWarmup
from insta_sender.session.parcours import ChaineContenu
from insta_sender.transport.consommation import ConsommationAgence

_journal = journal("orchestration.organisateur")

TELEPHONE_OCCUPE = "telephone occupe par les autres comptes au-dela du creneau"
HEURE_PASSEE = "heure passee : creneau et debordement depasses"
PLAFOND_ATTEINT = "plafond de credits du jour atteint"
PLAFOND_AGENCE_ATTEINT = "plafond de credits de l'agence atteint"
TROP_D_ECHECS = "trop d'echecs de suite sur le telephone"


class CompteIndisponible(Exception):
    """Le compte ne peut pas etre mis au premier plan du telephone : session manquee."""


class Horloge(Protocol):
    """Le temps de l'organisateur : l'heure reelle, ou une heure simulee."""

    def maintenant(self) -> datetime:
        """L'instant present, avec son fuseau."""
        ...

    def attendre(self, secondes: float) -> None:
        """Laisse passer ce temps."""
        ...


class Poste(Protocol):
    """Le telephone tel que l'organisateur le voit, sans plateforme nommee."""

    def occupe(self) -> str | None:
        """Pourquoi on ne peut pas prendre la main maintenant, ou None s'il est libre."""
        ...

    def preparer_compte(self, affectation: Affectation) -> None:
        """Met le compte au premier plan ; leve `CompteIndisponible` si c'est impossible."""
        ...

    def seance(
        self, ouverte: JourneeOuverte, session: SessionDuJour
    ) -> AbstractContextManager[Executant | None]:
        """Ouvre le telephone pour une session et rend l'executant ; None : simulee."""
        ...

    def credits_du_jour(self) -> float | None:
        """Les credits deja depenses aujourd'hui, ou None si la plateforme ne le dit pas."""
        ...

    def credits_agence(self) -> ConsommationAgence | None:
        """Les credits de toute l'agence aujourd'hui et son forfait ; None : inconnus."""
        ...

    def deposer_media(self, chemin: Path) -> str:
        """Depose un fichier dans la galerie et attend sa livraison ; rend sa reference."""
        ...

    def retirer_media(self, reference: str) -> None:
        """Retire de la galerie un fichier que nous y avons depose."""
        ...

    def remettre_en_ordre(self) -> str | None:
        """Ferme Instagram apres un arret brutal ; None si c'est fait, sinon pourquoi."""
        ...


@dataclass(frozen=True)
class ReglagesOrganisateur:
    """Ce que l'organisateur s'autorise sur un telephone, un jour."""

    plafond_credits: float | None = None
    """Credits que le telephone peut depenser dans la journee ; None : pas de plafond."""
    plafond_agence: float | None = None
    """Credits que toute l'agence peut avoir depenses, la session comprise (2026-12-01) ;
    None : le forfait inclus du jour, que l'organisateur ne fait jamais depasser."""
    credits_par_minute: float = 123.0
    """Cout estime d'une minute de session, mesure le 2026-11-11 : une session n'est
    lancee que si son estimation tient sous le plafond."""
    echecs_de_suite_max: int = 3
    pas_attente_s: float = 60.0
    """L'attente se fait par pas, pour qu'un arret soit entendu vite."""
    lexique: LexiqueNiches | None = None
    """Le vocabulaire des niches : les recherches d'un compte avec niche tapent ses
    termes ; None, elles ne tapent rien (2026-11-14)."""
    contenu: ContenuDuJour | None = None
    """La bibliotheque, son registre et le publicateur (2026-12-01) ; None, rien n'est
    publie. Un compte sans modele a son affectation ne publie rien non plus."""
    dossier_incidents: Path | None = None
    """Le registre des incidents et des quarantaines (D7, 2026-12-10) : un compte en
    quarantaine ne joue rien, et chaque fin de session y est notee. None : ni l'un ni
    l'autre (essais, tests)."""
    incidents_avant_quarantaine: int = SEUIL_PAR_DEFAUT
    """Les incidents de suite qui mettent un compte en quarantaine."""


@dataclass
class BilanTelephone:
    """Ce que la journee a donne sur un telephone."""

    telephone: str
    jour: date
    faites: list[str] = field(default_factory=list)
    """`compte:rang` des sessions jouees."""
    manquees: dict[str, str] = field(default_factory=dict)
    """`compte:rang` -> raison."""
    credits_estimes: float = 0.0
    arret: str | None = None
    menage: list[str] = field(default_factory=list)
    """Ce que le lancement a repare apres un arret brutal (`menage.faire_le_menage`)."""
    quarantaines: dict[str, str] = field(default_factory=dict)
    """Les comptes mis en quarantaine ce jour-la -> raison (D7)."""


def verifier_telephone(affectations: Sequence[Affectation]) -> str:
    """Le telephone commun aux affectations, toutes dans le meme fuseau.

    Raises:
        ValueError: si elles sont vides, sur plusieurs telephones, ou en plusieurs
            fuseaux : des comptes qui partagent un telephone, donc une adresse,
            vivent a la meme heure.
    """
    if not affectations:
        raise ValueError("aucun compte sur ce telephone")
    telephones = {a.telephone for a in affectations}
    if len(telephones) > 1:
        raise ValueError(f"comptes de plusieurs telephones : {sorted(telephones)}")
    fuseaux = {a.fuseau for a in affectations}
    if len(fuseaux) > 1:
        raise ValueError(
            f"comptes d'un meme telephone en plusieurs fuseaux : {sorted(fuseaux)}"
        )
    return telephones.pop()


def minute_locale(instant: datetime) -> float:
    """La minute depuis minuit, dans le fuseau de l'instant."""
    return instant.hour * 60.0 + instant.minute + instant.second / 60.0


@dataclass
class _Telephone:
    """Ce que l'organisateur tient en memoire pour un jour d'un telephone."""

    regles: ReglesWarmup
    depot: DepotComptes
    journees: RegistreJournees
    poste: Poste
    horloge: Horloge
    reglages: ReglagesOrganisateur
    bilan: BilanTelephone
    affectations: dict[str, Affectation]
    ouvertes: dict[str, JourneeOuverte] = field(default_factory=dict)
    contenus: dict[str, ChaineContenu] = field(default_factory=dict)
    fins_creneaux: dict[str, float] = field(default_factory=dict)
    echecs_de_suite: int = 0
    incidents: SuiviIncidents | None = None

    def manquer(
        self,
        compte: str,
        session: SessionDuJour,
        raison: str,
        fin: FinSession = FinSession.NON_JOUEE,
    ) -> None:
        """Renonce a la session, au journal et au bilan."""
        manquer_session(self.journees, self.ouvertes[compte], session.index, raison, fin)
        self.bilan.manquees[f"{compte}:{session.index}"] = raison
        _journal.info(
            "organisateur.manquee", compte=compte, session=session.index, raison=raison
        )


def organiser_jour(
    regles: ReglesWarmup,
    depot: DepotComptes,
    journees: RegistreJournees,
    affectations: Sequence[Affectation],
    poste: Poste,
    horloge: Horloge,
    reglages: ReglagesOrganisateur | None = None,
) -> BilanTelephone:
    """Joue la journee courante des comptes d'un telephone, jusqu'a sa derniere session.

    Rend la main quand chaque compte a clos sa journee. Une interruption (Ctrl+C)
    laisse les journaux tels quels : le prochain lancement reprend la journee.

    Raises:
        ValueError: voir `verifier_telephone`.
    """
    telephone = verifier_telephone(affectations)
    reglages = reglages or ReglagesOrganisateur()
    zone = affectations[0].zone
    jour = horloge.maintenant().astimezone(zone).date()
    t = _Telephone(
        regles,
        depot,
        journees,
        poste,
        horloge,
        reglages,
        BilanTelephone(telephone, jour),
        {a.compte: a for a in affectations},
        fins_creneaux={c.nom: _en_minutes(c.fin) for c in regles.creneaux_horaires},
        incidents=(
            None
            if reglages.dossier_incidents is None
            else SuiviIncidents.dans(
                reglages.dossier_incidents, reglages.incidents_avant_quarantaine
            )
        ),
    )
    # Avant d'ouvrir la journee : elle marquerait coupees les sessions du jour restees
    # `en_cours`, et le menage ne saurait plus qu'Instagram a pu rester ouvert.
    t.bilan.menage = faire_le_menage(journees, [a.compte for a in affectations], poste, jour)
    for affectation in affectations:
        contenu = _contenu(reglages, affectation)
        ouverte = ouvrir_journee(
            regles, depot, journees, affectation, jour, reglages.lexique, contenu
        )
        if ouverte is None:
            continue
        t.ouvertes[affectation.compte] = ouverte
        if contenu is not None:
            t.contenus[affectation.compte] = contenu
            if not ouverte.en_cours.medias and ouverte.journal.medias:
                restaurer_medias(ouverte, contenu)
            deposer_medias(journees, ouverte, poste, contenu)
    _placer_sur_telephone(t, jour)

    while True:
        for compte in [
            c for c, o in t.ouvertes.items() if not o.journal.a_statut(StatutSession.PREVUE)
        ]:
            _clore(t, compte)
        prochaine = _prochaine(t)
        if prochaine is None:
            break
        compte, session = prochaine
        if not _attendre_l_heure(t, compte, session):
            continue
        _jouer(t, compte, session)
        if t.echecs_de_suite >= reglages.echecs_de_suite_max:
            t.bilan.arret = f"{TROP_D_ECHECS} ({t.echecs_de_suite})"
            for c, ouverte in t.ouvertes.items():
                for restante in ouverte.journal.a_statut(StatutSession.PREVUE):
                    t.manquer(c, restante, TROP_D_ECHECS)
    return t.bilan


def _contenu(reglages: ReglagesOrganisateur, affectation: Affectation) -> ChaineContenu | None:
    """La chaine de contenu du compte : bibliotheque et modele ; None s'il ne publie pas."""
    if reglages.contenu is None or affectation.modele is None:
        return None
    return ChaineContenu(
        affectation.modele, reglages.contenu.source, reglages.contenu.publicateur
    )


def _placer_sur_telephone(t: _Telephone, jour: date) -> None:
    """Fait passer les sessions une par une ; note les decalages et les abandons."""
    plans = {
        compte: (ouverte.etat.graine, ouverte.en_cours.plan)
        for compte, ouverte in t.ouvertes.items()
        if ouverte.en_cours.plan is not None
    }
    for placee in ordonner_sur_telephone(t.regles, plans, jour.isoformat()):
        ouverte = t.ouvertes[placee.compte]
        session = ouverte.journal.session(placee.session.index)
        if session.statut != StatutSession.PREVUE:
            continue
        if placee.abandonnee:
            t.manquer(placee.compte, session, TELEPHONE_OCCUPE)
        elif placee.decalage_minutes and session.debut_sur_telephone is None:
            session.debut_sur_telephone = placee.debut_minutes
            t.journees.enregistrer(ouverte.journal)


def _prochaine(t: _Telephone) -> tuple[str, SessionDuJour] | None:
    """La session prevue la plus tot, tous comptes confondus."""
    candidates = [
        (session.debut_effectif, compte, session)
        for compte, ouverte in t.ouvertes.items()
        for session in ouverte.journal.a_statut(StatutSession.PREVUE)
    ]
    if not candidates:
        return None
    _, compte, session = min(candidates, key=lambda c: (c[0], c[1]))
    return compte, session


def _limite(t: _Telephone, compte: str, session: SessionDuJour) -> float:
    """La derniere minute ou la session peut encore commencer.

    La fin de son creneau, plus le debordement tire pour elle, du meme tirage que
    `ordonner_sur_telephone` : meme graine, meme sous-flux.
    """
    fin = t.fins_creneaux.get(session.creneau, 24 * 60.0)
    ouverte = t.ouvertes[compte]
    jour_iso = ouverte.journal.date.isoformat()
    return fin + debordement_tire(t.regles, ouverte.etat.graine, jour_iso, session.index)


def _attendre_l_heure(t: _Telephone, compte: str, session: SessionDuJour) -> bool:
    """Attend le debut de la session ; faux si elle est manquee entre-temps."""
    zone = t.affectations[compte].zone
    limite = _limite(t, compte, session)
    while True:
        maintenant = t.horloge.maintenant().astimezone(zone)
        minute = minute_locale(maintenant)
        if maintenant.date() != t.bilan.jour or minute > limite:
            t.manquer(compte, session, HEURE_PASSEE)
            return False
        reste_s = (session.debut_effectif - minute) * 60.0
        if reste_s <= 0:
            return True
        t.horloge.attendre(min(reste_s, t.reglages.pas_attente_s))


def _jouer(t: _Telephone, compte: str, session: SessionDuJour) -> None:
    """Verifie la quarantaine, le plafond, le telephone et le compte, puis joue la session."""
    gel = _gel(t, compte)
    if gel is not None:
        t.manquer(compte, session, gel, FinSession.QUARANTAINE)
        return
    estimation = (
        duree_a_jouer(t.ouvertes[compte], session.index) * t.reglages.credits_par_minute
    )
    plafond = t.reglages.plafond_credits
    if plafond is not None:
        depenses = t.poste.credits_du_jour()
        if depenses is None:
            depenses = t.bilan.credits_estimes
        if depenses + estimation > plafond:
            t.manquer(compte, session, f"{PLAFOND_ATTEINT} ({depenses:.0f} + {estimation:.0f})")
            return
    agence = t.poste.credits_agence()
    if agence is not None:
        plafond_agence = t.reglages.plafond_agence
        if plafond_agence is None:
            plafond_agence = agence.inclus
        if agence.utilises + estimation > plafond_agence:
            t.manquer(
                compte,
                session,
                f"{PLAFOND_AGENCE_ATTEINT} ({agence.utilises:.0f} + {estimation:.0f}"
                f" > {plafond_agence:.0f})",
            )
            return
    occupe = t.poste.occupe()
    if occupe is not None:
        t.manquer(compte, session, f"telephone indisponible : {occupe}")
        return
    ouverte = t.ouvertes[compte]
    try:
        t.poste.preparer_compte(t.affectations[compte])
        with t.poste.seance(ouverte, session) as executant:
            jouer_session_notee(
                t.regles, t.depot, t.journees, ouverte, session.index, executant
            )
    except CompteIndisponible as erreur:
        t.manquer(compte, session, f"compte indisponible : {erreur}")
        return
    except Exception as erreur:
        t.echecs_de_suite += 1
        # Frontiere de la session : une panne la manque, la journee continue ; la trace
        # complete va au journal.
        _journal.warning(
            "organisateur.echec",
            compte=compte,
            session=session.index,
            erreur=str(erreur),
            exc_info=True,
        )
        if session.statut == StatutSession.PREVUE:
            t.manquer(compte, session, f"{type(erreur).__name__} : {erreur}"[:300])
        else:
            t.bilan.manquees[f"{compte}:{session.index}"] = session.detail
        return
    t.echecs_de_suite = 0
    _noter_la_fin(t, compte, session)
    t.bilan.credits_estimes += estimation
    if session.statut == StatutSession.FAITE:
        t.bilan.faites.append(f"{compte}:{session.index}")
    elif session.statut == StatutSession.MANQUEE:
        t.bilan.manquees[f"{compte}:{session.index}"] = session.detail


def _gel(t: _Telephone, compte: str) -> str | None:
    """Pourquoi le compte ne doit pas jouer (quarantaine, registre illisible) ; None : il joue.

    Relu avant chaque session : une quarantaine levee en cours de journee vaut des la
    session suivante.
    """
    return None if t.incidents is None else t.incidents.gel(compte)


def _noter_la_fin(t: _Telephone, compte: str, session: SessionDuJour) -> None:
    """Porte la fin de la session au registre des incidents ; note une quarantaine qui
    commence au bilan du jour."""
    quarantaine = (
        None if t.incidents is None else t.incidents.noter(compte, t.bilan.jour, session)
    )
    if quarantaine is not None:
        t.bilan.quarantaines[compte] = quarantaine.raison


def _clore(t: _Telephone, compte: str) -> None:
    ouverte = t.ouvertes.pop(compte)
    clore_journee_notee(t.regles, t.depot, t.journees, ouverte, t.contenus.get(compte))
    if ouverte.journal.medias:
        retirer_medias(t.journees, ouverte, t.poste)
    _journal.info("organisateur.journee_close", compte=compte, jour=str(t.bilan.jour))


def _en_minutes(horloge: str) -> float:
    heures, minutes = horloge.split(":")
    return int(heures) * 60 + int(minutes)


def prochain_minuit(instant: datetime, decalage_min: float = 5.0) -> datetime:
    """Le prochain minuit local, plus quelques minutes, pour ouvrir la journee suivante."""
    lendemain = (instant + timedelta(days=1)).date()
    minuit = datetime(lendemain.year, lendemain.month, lendemain.day, tzinfo=instant.tzinfo)
    return minuit + timedelta(minutes=decalage_min)


class PosteSimule:
    """Un telephone sans telephone : chaque session est simulee par le moteur.

    Le temps de la session avance l'horloge simulee de sa duree, et ses credits sont
    l'estimation par minute : de quoi voir une journee entiere sans rien depenser.
    """

    def __init__(self, horloge: HorlogeSimulee, credits_par_minute: float = 123.0) -> None:
        self._horloge = horloge
        self._credits_par_minute = credits_par_minute
        self.credits = 0.0
        self.comptes_prepares: list[str] = []
        self.deposes: list[Path] = []
        self.retires: list[str] = []
        self.agence: ConsommationAgence | None = None
        """Pour les tests : les credits de l'agence que le simule doit annoncer."""
        self.remises_en_ordre = 0

    def occupe(self) -> str | None:
        """Toujours libre."""
        return None

    def preparer_compte(self, affectation: Affectation) -> None:
        """Note le compte mis au premier plan."""
        self.comptes_prepares.append(affectation.compte)

    @contextmanager
    def seance(self, ouverte: JourneeOuverte, session: SessionDuJour) -> Iterator[None]:
        """Une session simulee : le temps et les credits passent apres elle."""
        yield None
        duree = duree_a_jouer(ouverte, session.index)
        self._horloge.attendre(duree * 60.0)
        self.credits += duree * self._credits_par_minute

    def credits_du_jour(self) -> float | None:
        """Les credits estimes des sessions simulees."""
        return self.credits

    def credits_agence(self) -> ConsommationAgence | None:
        """Le simule ne connait pas l'agence."""
        return self.agence

    def deposer_media(self, chemin: Path) -> str:
        """Un depot simule : note le fichier, rend une reference."""
        self.deposes.append(chemin)
        return f"simule-{len(self.deposes)}"

    def retirer_media(self, reference: str) -> None:
        """Un retrait simule : note la reference."""
        self.retires.append(reference)

    def remettre_en_ordre(self) -> str | None:
        """Rien a fermer : compte seulement les appels."""
        self.remises_en_ordre += 1
        return None
