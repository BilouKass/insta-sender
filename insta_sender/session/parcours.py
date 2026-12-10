"""Derouler un compte jour apres jour, sans telephone.

Une seule implementation du pas quotidien : `derouler_journee` prend l'etat du
compte, les regles et un jour, rend la journee vecue et met l'etat a jour. Le
demonstrateur, les tests de conformite et les mesures passent tous par elle, et
simulent donc exactement la meme chose. `simuler_compte` n'est que la boucle qui
l'enchaine sur plusieurs jours, a partir d'un etat neuf.

L'organisateur, lui, ne peut pas derouler une journee d'une traite : chaque
session se joue a son heure, sur le telephone du compte. Il passe par les trois
temps dont `derouler_journee` n'est que l'enchainement : `preparer_journee`,
`jouer_session` pour chaque session, `clore_journee`.

Avant ce module, la boucle etait recopiee dans quatre fichiers. Deux des copies
ne passaient pas l'historique des quotas, si bien que les tests de visionnage et
ceux de conformite ne simulaient pas le meme compte.

L'aleatoire de chaque journee derive de la graine du compte et de la date, jamais
d'un generateur qui traverserait les jours : un compte repris depuis le depot
deroule la meme suite qu'un compte simule d'une traite.

Les publications du jour sont placees apres le decoupage en sessions, puis
emises par le moteur entre deux activites. Sans `ChaineContenu`, seul le
comportement est simule : le temps passe a publier, sans media. Avec elle, chaque
publication recoit une source de la bibliotheque, reservee au registre avant les
sessions, puis passe par le publicateur apres elles.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field, replace
from datetime import date, timedelta

from insta_sender.action.executant import Executant, NatureInterruption
from insta_sender.action.simule import ExecutantSimule
from insta_sender.comportement.aleatoire import Aleatoire, graine_session
from insta_sender.compte.etat import EtatCompte, nouvel_etat
from insta_sender.contenu.moulinette import MediaPret
from insta_sender.contenu.publicateur import Publicateur, ResultatPublication
from insta_sender.contenu.registre import ReleveStats
from insta_sender.contenu.source import SourceContenu
from insta_sender.scenario.actions_uniques import (
    ActionUniquePrevue,
    dues,
    faites_avant,
    placer_actions_uniques,
)
from insta_sender.scenario.niches import RechercheNiche
from insta_sender.scenario.personnalite import (
    AjustementsJour,
    ajustements_du_jour,
    avancer_humeur,
    intensite_rupture,
)
from insta_sender.scenario.placement_publications import (
    AUCUNE_PUBLICATION,
    PlacementJour,
    PublicationAConsulter,
    PublicationPrevue,
    PublicationsDuJour,
    placer_publications,
)
from insta_sender.scenario.plan_journee import (
    JourPlanifie,
    SessionPlanifiee,
    contrainte_profil,
    planifier_journee,
)
from insta_sender.scenario.programme import (
    JourEffectif,
    jour_effectif,
    resoudre_maintien,
    resoudre_programme,
)
from insta_sender.scenario.schema import ReglesWarmup
from insta_sender.session.fil import ConsultationEmise, Evenement, Issue
from insta_sender.session.moteur import MoteurSession
from insta_sender.session.perception_simulee import PerceptionSimulee
from insta_sender.session.quotas import CompteurQuotas

ACTION_SUIVRE = "suivre_compte"
"""L'action du fichier de regles qui consomme le quota `follows_jour`."""


@dataclass(frozen=True)
class ChaineContenu:
    """Ce qu'il faut pour publier un vrai media : modele du compte, source, publicateur."""

    modele: str
    source: SourceContenu
    publicateur: Publicateur


@dataclass(frozen=True)
class PublicationSimulee:
    """Une publication du jour, son media et ce qu'en dit le publicateur."""

    prevue: PublicationPrevue
    media: MediaPret
    resultat: ResultatPublication


@dataclass(frozen=True)
class SessionSimulee:
    """Une session planifiee et le journal de ce que le compte y a fait."""

    session: SessionPlanifiee
    journal: tuple[Evenement, ...]
    interruption: NatureInterruption | None = None
    """Pourquoi l'executant a arrete la session ; None si elle est allee au bout."""


@dataclass(frozen=True)
class JourneeSimulee:
    """Une journee du protocole telle que le compte l'a vecue.

    `plan` et `quotas` valent None un jour de repos du protocole : rien n'est
    planifie et aucune action n'est possible. `ajustements` dit ce que la
    personnalite a change ce jour-la, et si c'etait un jour de repos du compte.
    """

    compte: str
    jour: JourEffectif
    date: date
    plan: JourPlanifie | None
    quotas: CompteurQuotas | None
    sessions: tuple[SessionSimulee, ...]
    ajustements: AjustementsJour
    placement: PlacementJour = AUCUNE_PUBLICATION
    publications: tuple[PublicationSimulee, ...] = ()
    """Vide sans `ChaineContenu` : aucun media n'a ete choisi."""
    consultations: tuple[ConsultationEmise, ...] = ()
    """Les visites du profil faites pour lire les stats, et ce qu'elles ont lu."""
    repartition_follows_repetee: bool = False
    """La repartition des abonnements par creneau a reproduit celle d'un jour recent,
    contrainte `repartition_follows_par_creneau`. Mesuree, pas encore refusee : la
    repartition emerge de l'arbre de comportement et n'a pas de point de tirage."""

    def evenements(self) -> Iterator[Evenement]:
        """Tous les evenements de la journee, dans l'ordre."""
        for session in self.sessions:
            yield from session.journal


@dataclass
class JourneeEnCours:
    """Une journee preparee, dont les sessions se jouent une par une, a leur heure.

    L'organisateur la prepare le matin (`preparer_journee`), joue chaque session
    quand son heure vient et que le telephone du compte est libre (`jouer_session`),
    puis la clot (`clore_journee`). Une session jamais jouee, abandonnee parce que le
    telephone etait pris trop longtemps par exemple, n'empeche pas la cloture.
    `derouler_journee` fait les trois d'une traite.

    `plan` et `quotas` valent None un jour de repos du protocole.
    """

    compte: str
    numero: int
    date: date
    jour: JourEffectif
    ajustements: AjustementsJour
    plan: JourPlanifie | None = None
    quotas: CompteurQuotas | None = None
    placement: PlacementJour = AUCUNE_PUBLICATION
    medias: dict[int, MediaPret] = field(default_factory=dict)
    """Les medias reserves, par rang de publication, tant qu'ils ne sont ni publies
    ni liberes."""
    sans_source: frozenset[int] = frozenset()
    sessions: list[SessionSimulee] = field(default_factory=list)
    """Les sessions jouees, dans l'ordre ou elles l'ont ete."""
    emises: list[PublicationPrevue] = field(default_factory=list)
    consultations: list[ConsultationEmise] = field(default_factory=list)
    ecartees: set[int] = field(default_factory=set)
    """Les rangs des sessions qui ne se joueront pas ici : jouees avant un redemarrage
    de l'organisateur, ou manquees."""
    recherche: RechercheNiche | None = None
    """Le vocabulaire de la niche du compte, pose par l'organisateur ; None en
    simulation, ou pour un compte sans niche : les recherches ne tapent rien."""
    actions_uniques: tuple[ActionUniquePrevue, ...] = ()
    """Les actions uniques dues ce jour (pseudo, bio...), chacune placee dans sa session."""

    def a_jouer(self) -> tuple[SessionPlanifiee, ...]:
        """Les sessions du plan ni jouees ni ecartees, dans l'ordre du plan."""
        if self.plan is None:
            return ()
        jouees = {simulee.session.index for simulee in self.sessions} | self.ecartees
        return tuple(s for s in self.plan.sessions if s.index not in jouees)


def derouler_journee(
    regles: ReglesWarmup,
    etat: EtatCompte,
    numero: int,
    date_jour: date,
    contenu: ChaineContenu | None = None,
    executant: Executant | None = None,
) -> JourneeSimulee:
    """Deroule un jour du protocole pour un compte, d'une traite, et met son etat a jour.

    Les trois temps de l'organisateur enchaines : preparer la journee, jouer
    chacune de ses sessions dans l'ordre, la clore.

    Raises:
        ErreurRegles: si le jour demande depasse le programme et qu'il n'existe
            pas de section maintien.
    """
    en_cours = preparer_journee(regles, etat, numero, date_jour, contenu)
    for session in en_cours.a_jouer():
        jouer_session(regles, etat, en_cours, session, contenu, executant)
    return clore_journee(regles, etat, en_cours, contenu)


def preparer_journee(
    regles: ReglesWarmup,
    etat: EtatCompte,
    numero: int,
    date_jour: date,
    contenu: ChaineContenu | None = None,
) -> JourneeEnCours:
    """Prepare un jour du protocole pour un compte, sans jouer aucune session.

    Dans l'ordre : l'humeur avance d'un jour, la rupture du jour est tiree si le
    compte est en maintien et que c'est son jour de repos, les ajustements du
    jour sont calcules, la journee est planifiee, ses publications placees et
    leurs medias reserves. L'etat retient deja l'humeur, la date, le budget et la
    repartition des publications ; les quotas, eux, ne bougent qu'en jouant.

    Tout ce qui est tire ici derive de la graine du compte et de la date : la meme
    preparation, refaite sur le meme etat, rend le meme plan.

    Raises:
        ErreurRegles: si le jour demande depasse le programme et qu'il n'existe
            pas de section maintien.
    """
    resolus = resoudre_programme(regles)
    maintien = resoudre_maintien(resolus, regles.maintien) if regles.maintien else None
    jour = jour_effectif(resolus, maintien, numero)
    en_maintien = numero not in resolus

    etat.humeur = avancer_humeur(regles, etat.humeur, etat.graine, date_jour)
    intensite = intensite_rupture(regles, etat.profil, etat.graine, date_jour, en_maintien)
    ajustements = ajustements_du_jour(regles, etat.profil, etat.humeur, intensite)
    if etat.actions_uniques_faites is None or etat.dernier_jour is None:
        # Un etat d'avant le 2026-11-30, ou un compte qui commence dans l'outil au jour
        # `numero` : ce qui etait du les jours d'avant est repute fait, ailleurs ou a la
        # main. Un compte deja loin dans le programme ne refait rien.
        etat.actions_uniques_faites = [
            *(etat.actions_uniques_faites or []),
            *(
                a
                for a in faites_avant(regles, resolus, numero)
                if a not in (etat.actions_uniques_faites or [])
            ),
        ]
    etat.dernier_jour = numero
    etat.derniere_date = date_jour

    if jour.repos or not jour.plan_journee:
        return JourneeEnCours(etat.identifiant, numero, date_jour, jour, ajustements)

    alea_jour = Aleatoire(graine_session(etat.graine, date_jour.isoformat(), 0))
    plan = planifier_journee(
        regles,
        regles.plans_journee[jour.plan_journee],
        ajustements,
        alea_jour.derive("plan"),
        etat.historique_minutes,
        etat.historique_sessions,
    )
    etat.noter_budget(plan.minutes_totales, len(plan.sessions))
    quotas = CompteurQuotas(
        regles, alea_jour.derive("quotas"), jour=numero, historique=etat.quotas
    )

    placement = placer_publications(
        regles,
        plan,
        PublicationsDuJour(
            types=jour.publications,
            a_la_une=jour.stories_a_la_une,
            a_consulter=etat.stats_a_consulter,
            signature_veille=etat.signature_publications,
            date_jour=date_jour,
        ),
        alea_jour.derive("publications"),
        regles.plans_journee[jour.plan_journee].duree_minimale_session_min,
    )
    if placement.signature is not None:
        etat.signature_publications = placement.signature

    # Les sources ne sont reservees que pour ce qui est place : une publication
    # non placee n'a pas lieu, elle ne doit rien bloquer au registre.
    medias: dict[int, MediaPret] = {}
    if contenu is not None:
        for prevue in placement.publications:
            media = contenu.source.proposer(
                etat.identifiant, contenu.modele, prevue.type, date_jour
            )
            if media is not None:
                medias[prevue.rang] = media
    sans_source = (
        frozenset(p.rang for p in placement.publications) - set(medias)
        if contenu is not None
        else frozenset()
    )
    actions_uniques = placer_actions_uniques(
        regles,
        plan,
        dues(regles, resolus, numero, etat.actions_uniques_faites),
        alea_jour.derive("actions_uniques"),
    )
    return JourneeEnCours(
        etat.identifiant,
        numero,
        date_jour,
        jour,
        ajustements,
        plan,
        quotas,
        placement,
        medias,
        sans_source,
        actions_uniques=actions_uniques,
    )


def jouer_session(
    regles: ReglesWarmup,
    etat: EtatCompte,
    en_cours: JourneeEnCours,
    session: SessionPlanifiee,
    contenu: ChaineContenu | None = None,
    executant: Executant | None = None,
) -> SessionSimulee:
    """Joue une session de la journee preparee, par l'executant donne, et la retient.

    Sans executant, la session est simulee. L'aleatoire de la session ne depend
    que de la graine du compte, de la date et du rang de la session : la jouer
    seule, apres une autre sautee, rend la meme chose que dans la journee entiere.
    Les quotas consommes passent dans l'etat du compte au fil de la session.

    Raises:
        ValueError: si la session n'est pas du plan, ou si elle a deja ete jouee.
    """
    if en_cours.plan is None or en_cours.quotas is None:
        raise ValueError(f"{en_cours.date} : jour de repos, aucune session a jouer")
    if session not in en_cours.plan.sessions:
        raise ValueError(f"session {session.index} : absente du plan du {en_cours.date}")
    if session not in en_cours.a_jouer():
        raise ValueError(f"session {session.index} du {en_cours.date} : deja jouee ou ecartee")

    placement = en_cours.placement
    recherche = en_cours.recherche
    if recherche is not None:
        recherche = replace(
            recherche,
            exclus=etat.termes_recents(en_cours.date, recherche.lexique.delai_reprise_jours),
        )
    alea = Aleatoire(graine_session(etat.graine, en_cours.date.isoformat(), session.index + 1))
    moteur = MoteurSession(
        regles,
        en_cours.jour,
        alea,
        en_cours.quotas,
        # Sans executant, la session est simulee ; la perception l'est toujours,
        # tant que la lecture de l'image ne la remplit pas (C2).
        executant=executant if executant is not None else ExecutantSimule(),
        perception=PerceptionSimulee(alea.derive("perception")),
        ajustements=en_cours.ajustements,
        recherche=recherche,
    )
    # Publier passe avant la duree prevue : la session porte son allongement.
    jouee = replace(
        session,
        duree_minutes=session.duree_minutes + placement.allongements.get(session.index, 0.0),
    )
    resultat = moteur.derouler(
        jouee,
        placement.de_la_session(session.index)
        + tuple(a for a in en_cours.actions_uniques if a.session == session.index),
        en_cours.sans_source,
        {p.rang for p in en_cours.emises},
    )
    simulee = SessionSimulee(jouee, resultat.journal, resultat.interruption)
    if resultat.termes_cherches:
        etat.noter_recherches(resultat.termes_cherches, en_cours.date)
    if resultat.actions_uniques_faites:
        # Une action ratee n'y est pas : elle reste due, et sera retentee le lendemain.
        etat.actions_uniques_faites = [
            *(etat.actions_uniques_faites or []),
            *resultat.actions_uniques_faites,
        ]
    en_cours.sessions.append(simulee)
    en_cours.emises.extend(resultat.publications_emises)
    en_cours.consultations.extend(resultat.consultations_emises)
    if contenu is not None:
        for element in resultat.elements_non_emis:
            if isinstance(element, PublicationPrevue) and element.rang in en_cours.medias:
                contenu.source.liberer(en_cours.medias.pop(element.rang))
    return simulee


def clore_journee(
    regles: ReglesWarmup,
    etat: EtatCompte,
    en_cours: JourneeEnCours,
    contenu: ChaineContenu | None = None,
) -> JourneeSimulee:
    """Clot la journee : publie ce qui a ete emis, note ce qui reste a consulter.

    Les sessions qui n'ont pas ete jouees sont perdues pour la journee : les medias
    reserves pour leurs publications sont liberes, et ce qui devait y etre consulte
    reste en attente pour le lendemain.
    """
    if en_cours.plan is None:
        return JourneeSimulee(
            en_cours.compte, en_cours.jour, en_cours.date, None, None, (), en_cours.ajustements
        )

    emises = en_cours.emises
    medias = en_cours.medias
    publications: list[PublicationSimulee] = []
    if contenu is not None:
        rangs_emis = {prevue.rang for prevue in emises}
        for rang in [r for r in medias if r not in rangs_emis]:
            contenu.source.liberer(medias.pop(rang))
        for prevue in emises:
            media = medias[prevue.rang]
            resultat = contenu.publicateur.publier(media, prevue)
            contenu.source.marquer_publie(media, resultat)
            publications.append(PublicationSimulee(prevue, media, resultat))
        _noter_releves(contenu, etat.identifiant, en_cours.date, en_cours.consultations, medias)
    etat.stats_a_consulter = _a_consulter_ensuite(
        regles,
        etat.stats_a_consulter,
        en_cours.placement,
        emises,
        en_cours.consultations,
        medias,
        en_cours.date,
    )
    repetee = _noter_repartition_follows(regles, etat, en_cours.sessions)

    return JourneeSimulee(
        en_cours.compte,
        en_cours.jour,
        en_cours.date,
        en_cours.plan,
        en_cours.quotas,
        tuple(en_cours.sessions),
        en_cours.ajustements,
        en_cours.placement,
        tuple(publications),
        tuple(en_cours.consultations),
        repetee,
    )


def _noter_repartition_follows(
    regles: ReglesWarmup, etat: EtatCompte, sessions: list[SessionSimulee]
) -> bool:
    """Retient la part des abonnements par creneau, et dit si elle repete un jour recent.

    Client : « jamais 3 abonnements juste sur la session du matin », lu comme une
    contrainte `profil_different` sur la repartition. Elle n'est que mesuree ici :
    la refuser demanderait un budget d'abonnements par session, qui n'existe pas
    dans le modele de comportement. Un jour sans abonnement ne compte pas.
    """
    contrainte = contrainte_profil(regles, "repartition_follows_par_creneau")
    if contrainte is None:
        return False
    noms = [creneau.nom for creneau in regles.creneaux_horaires]
    comptes = dict.fromkeys(noms, 0)
    for simulee in sessions:
        for evenement in simulee.journal:
            if evenement.issue is Issue.FAITE and evenement.libelle == ACTION_SUIVRE:
                comptes[simulee.session.creneau] = comptes.get(simulee.session.creneau, 0) + 1
    total = sum(comptes.values())
    if total == 0:
        return False
    parts = [comptes[nom] / total for nom in noms]
    repetee = not contrainte.respectee(parts, etat.historique_repartition_follows)
    etat.noter_repartition_follows(parts)
    return repetee


def _noter_releves(
    contenu: ChaineContenu,
    compte: str,
    date_jour: date,
    consultations: list[ConsultationEmise],
    medias: dict[int, MediaPret],
) -> None:
    """Un releve par publication consultee : la remontee d'information.

    Les chiffres restent vides en simulation. Une source que le registre ne
    connait plus, un registre remplace entre deux lancements par exemple, est
    sautee plutot que de faire echouer la journee.
    """
    for consultation in consultations:
        sources = [
            medias[r].source.identifiant for r in consultation.rangs_du_jour if r in medias
        ]
        sources += [r.source for r in consultation.reportees if r.source is not None]
        for source in sources:
            try:
                contenu.source.noter_releve(source, compte, ReleveStats(date_jour))
            except KeyError:
                continue


def _a_consulter_ensuite(
    regles: ReglesWarmup,
    deja_en_attente: list[PublicationAConsulter],
    placement: PlacementJour,
    emises: list[PublicationPrevue],
    consultations: list[ConsultationEmise],
    medias: dict[int, MediaPret],
    date_jour: date,
) -> list[PublicationAConsulter]:
    """Ce qui reste a consulter apres la journee, pour la premiere session du lendemain.

    Les publications emises que personne n'a consultees aujourd'hui, celles de la
    derniere session d'abord, plus celles des jours precedents qu'aucune visite
    n'a lues. Les stories dont les vues ne se lisent plus en sortent.
    """
    publication = regles.publication
    if publication is None or publication.consultation_stats is None:
        return []
    consultables = set(publication.consultation_stats.types)
    lues_du_jour = {r for c in consultations for r in c.rangs_du_jour}
    lues_ou_expirees = [r for c in consultations for r in c.reportees]
    lues_ou_expirees += list(placement.expirees)
    restantes = [r for r in deja_en_attente if r not in lues_ou_expirees]
    for prevue in emises:
        if prevue.type in consultables and prevue.rang not in lues_du_jour:
            media = medias.get(prevue.rang)
            restantes.append(
                PublicationAConsulter(
                    type=prevue.type,
                    date=date_jour,
                    minute=prevue.minute_visee,
                    source=media.source.identifiant if media is not None else None,
                )
            )
    return restantes


def simuler_compte(
    regles: ReglesWarmup,
    identifiant: str,
    jours: Iterable[int],
    debut: date,
) -> Iterator[JourneeSimulee]:
    """Deroule les jours demandes pour un compte neuf, dans l'ordre, et les rend un par un.

    Tout l'aleatoire derive de l'identifiant du compte : deux appels identiques
    produisent les memes journees. Les jours absents de la liste ne sont pas
    simules, et ne comptent donc ni dans la non-repetition du budget, ni dans
    les quotas sur plusieurs jours, ni dans l'humeur.

    `debut` est la date du jour 0 du protocole.

    Raises:
        ErreurRegles: si un jour demande depasse le programme et qu'il n'existe
            pas de section maintien.
    """
    etat = nouvel_etat(regles, identifiant)
    for numero in sorted(set(jours)):
        yield derouler_journee(regles, etat, numero, debut + timedelta(days=numero))
