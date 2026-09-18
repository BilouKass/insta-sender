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
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from datetime import date, timedelta

from insta_sender.comportement.aleatoire import Aleatoire, graine_session
from insta_sender.compte.etat import EtatCompte, nouvel_etat
from insta_sender.scenario.personnalite import (
    AjustementsJour,
    ajustements_du_jour,
    avancer_humeur,
    intensite_rupture,
)
from insta_sender.scenario.plan_journee import JourPlanifie, SessionPlanifiee, planifier_journee
from insta_sender.scenario.programme import (
    JourEffectif,
    jour_effectif,
    resoudre_maintien,
    resoudre_programme,
)
from insta_sender.scenario.schema import ReglesWarmup
from insta_sender.simulation.moteur import CompteurQuotas, Evenement, MoteurSession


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

    def evenements(self) -> Iterator[Evenement]:
        """Tous les evenements de la journee, dans l'ordre."""
        for session in self.sessions:
            yield from session.journal


def derouler_journee(
    regles: ReglesWarmup, etat: EtatCompte, numero: int, date_jour: date
) -> JourneeSimulee:
    """Deroule un jour du protocole pour un compte, et met son etat a jour.

    Dans l'ordre : l'humeur avance d'un jour, la rupture du jour est tiree si le
    compte est en maintien et que c'est son jour de repos, les ajustements du
    jour sont calcules, la journee est planifiee puis deroulee session par
    session. L'etat retient le budget, l'humeur, les quotas consommes et la date.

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
    )
    etat.noter_budget(plan.minutes_totales)
    quotas = CompteurQuotas(
        regles, alea_jour.derive("quotas"), jour=numero, historique=etat.quotas
    )

    sessions: list[SessionSimulee] = []
    for session in plan.sessions:
        moteur = MoteurSession(
            regles,
            jour,
            Aleatoire(graine_session(etat.graine, date_jour.isoformat(), session.index + 1)),
            quotas,
            ajustements,
        )
        journal = moteur.derouler(session)
        sessions.append(SessionSimulee(session, tuple(journal)))

    return JourneeSimulee(
        etat.identifiant, jour, date_jour, plan, quotas, tuple(sessions), ajustements
    )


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
