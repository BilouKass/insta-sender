"""Derouler un compte jour apres jour, sans telephone.

Une seule implementation du pas quotidien : `derouler_journee` prend l'etat du
compte, les regles et un jour, rend la journee vecue et met l'etat a jour. Le
demonstrateur, les tests de conformite et les mesures passent tous par elle, et
simulent donc exactement la meme chose. L'organisateur l'appellera une fois par
jour avec l'etat lu dans le depot ; `simuler_compte` n'est que la boucle qui
l'enchaine sur plusieurs jours, a partir d'un etat neuf.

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
from dataclasses import dataclass, replace
from datetime import date, timedelta

from insta_sender.action.executant import Executant
from insta_sender.comportement.aleatoire import Aleatoire, graine_session
from insta_sender.compte.etat import EtatCompte, nouvel_etat
from insta_sender.contenu.moulinette import MediaPret
from insta_sender.contenu.publicateur import Publicateur, ResultatPublication
from insta_sender.contenu.registre import ReleveStats
from insta_sender.contenu.source import SourceContenu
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
from insta_sender.simulation.moteur import (
    CompteurQuotas,
    ConsultationEmise,
    Evenement,
    Issue,
    MoteurSession,
)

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


def derouler_journee(
    regles: ReglesWarmup,
    etat: EtatCompte,
    numero: int,
    date_jour: date,
    contenu: ChaineContenu | None = None,
    executant: Executant | None = None,
) -> JourneeSimulee:
    """Deroule un jour du protocole pour un compte, et met son etat a jour.

    Dans l'ordre : l'humeur avance d'un jour, la rupture du jour est tiree si le
    compte est en maintien et que c'est son jour de repos, les ajustements du
    jour sont calcules, la journee est planifiee, ses publications placees, puis
    elle est deroulee session par session. L'etat retient le budget, l'humeur,
    les quotas consommes, la date et la repartition des publications.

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
    etat.dernier_jour = numero
    etat.derniere_date = date_jour

    if jour.repos or not jour.plan_journee:
        return JourneeSimulee(etat.identifiant, jour, date_jour, None, None, (), ajustements)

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
        jour.publications,
        jour.stories_a_la_une,
        alea_jour.derive("publications"),
        etat.signature_publications,
        etat.stats_a_consulter,
        date_jour,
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

    sessions: list[SessionSimulee] = []
    emises: list[PublicationPrevue] = []
    consultations: list[ConsultationEmise] = []
    for session in plan.sessions:
        moteur = MoteurSession(
            regles,
            jour,
            Aleatoire(graine_session(etat.graine, date_jour.isoformat(), session.index + 1)),
            quotas,
            ajustements,
            executant=executant,
        )
        # Publier passe avant la duree prevue : la session porte son allongement.
        jouee = replace(
            session,
            duree_minutes=session.duree_minutes
            + placement.allongements.get(session.index, 0.0),
        )
        journal = moteur.derouler(
            jouee,
            placement.de_la_session(session.index),
            sans_source,
            {p.rang for p in emises},
        )
        sessions.append(SessionSimulee(jouee, tuple(journal)))
        emises.extend(moteur.publications_emises)
        consultations.extend(moteur.consultations_emises)
        if contenu is not None:
            for element in moteur.elements_non_emis:
                if isinstance(element, PublicationPrevue) and element.rang in medias:
                    contenu.source.liberer(medias.pop(element.rang))

    publications: list[PublicationSimulee] = []
    if contenu is not None:
        for prevue in emises:
            media = medias[prevue.rang]
            resultat = contenu.publicateur.publier(media, prevue)
            contenu.source.marquer_publie(media, resultat)
            publications.append(PublicationSimulee(prevue, media, resultat))
        _noter_releves(contenu, etat.identifiant, date_jour, consultations, medias)
    etat.stats_a_consulter = _a_consulter_ensuite(
        regles, etat.stats_a_consulter, placement, emises, consultations, medias, date_jour
    )
    repetee = _noter_repartition_follows(regles, etat, sessions)

    return JourneeSimulee(
        etat.identifiant,
        jour,
        date_jour,
        plan,
        quotas,
        tuple(sessions),
        ajustements,
        placement,
        tuple(publications),
        tuple(consultations),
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
