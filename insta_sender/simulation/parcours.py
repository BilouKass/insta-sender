"""Derouler un compte sur plusieurs jours du protocole, sans telephone.

Une seule implementation de l'enchainement jour, plan de journee, sessions. Le
demonstrateur, les tests de conformite et les mesures passent tous par elle, et
simulent donc exactement la meme chose.

Avant ce module, la boucle etait recopiee dans quatre fichiers. Deux des copies
ne passaient pas l'historique des quotas, si bien que les tests de visionnage et
ceux de conformite ne simulaient pas le meme compte.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from datetime import date, timedelta

from insta_sender.comportement.aleatoire import Aleatoire, graine_compte, graine_session
from insta_sender.scenario.plan_journee import JourPlanifie, SessionPlanifiee, planifier_journee
from insta_sender.scenario.programme import (
    JourEffectif,
    jour_effectif,
    resoudre_maintien,
    resoudre_programme,
)
from insta_sender.scenario.schema import ReglesWarmup
from insta_sender.simulation.moteur import (
    CompteurQuotas,
    Evenement,
    HistoriqueQuotas,
    MoteurSession,
)


@dataclass(frozen=True)
class SessionSimulee:
    """Une session planifiee et le journal de ce que le compte y a fait."""

    session: SessionPlanifiee
    journal: tuple[Evenement, ...]


@dataclass(frozen=True)
class JourneeSimulee:
    """Une journee du protocole telle que le compte l'a vecue.

    `plan` et `quotas` valent None un jour de repos : rien n'est planifie et
    aucune action n'est possible.
    """

    compte: str
    jour: JourEffectif
    date: date
    plan: JourPlanifie | None
    quotas: CompteurQuotas | None
    sessions: tuple[SessionSimulee, ...]

    def evenements(self) -> Iterator[Evenement]:
        """Tous les evenements de la journee, dans l'ordre."""
        for session in self.sessions:
            yield from session.journal


def simuler_compte(
    regles: ReglesWarmup,
    identifiant: str,
    jours: Iterable[int],
    debut: date,
    chronotype: str = "standard",
) -> Iterator[JourneeSimulee]:
    """Deroule les jours demandes pour un compte, dans l'ordre, et les rend un par un.

    Tout l'aleatoire derive de l'identifiant du compte : deux appels identiques
    produisent les memes journees. Les jours absents de la liste ne sont pas
    simules, et ne comptent donc ni dans la non-repetition du budget ni dans les
    quotas sur plusieurs jours.

    Raises:
        ErreurRegles: si un jour demande depasse le programme et qu'il n'existe
            pas de section maintien.
    """
    resolus = resoudre_programme(regles)
    maintien = resoudre_maintien(resolus, regles.maintien) if regles.maintien else None
    graine = graine_compte(identifiant)
    historique_minutes: list[float] = []
    historique_quotas = HistoriqueQuotas(Aleatoire(graine).derive("quotas"))

    for numero in sorted(set(jours)):
        jour = jour_effectif(resolus, maintien, numero)
        date_jour = debut + timedelta(days=numero)
        if jour.repos or not jour.plan_journee:
            yield JourneeSimulee(identifiant, jour, date_jour, None, None, ())
            continue

        alea_jour = Aleatoire(graine_session(graine, date_jour.isoformat(), 0))
        plan = planifier_journee(
            regles,
            regles.plans_journee[jour.plan_journee],
            chronotype,
            alea_jour.derive("plan"),
            historique_minutes,
        )
        historique_minutes.append(plan.minutes_totales)
        quotas = CompteurQuotas(
            regles, alea_jour.derive("quotas"), jour=numero, historique=historique_quotas
        )

        sessions: list[SessionSimulee] = []
        for session in plan.sessions:
            moteur = MoteurSession(
                regles,
                jour,
                Aleatoire(graine_session(graine, date_jour.isoformat(), session.index + 1)),
                quotas,
            )
            journal = moteur.derouler(session)
            sessions.append(SessionSimulee(session, tuple(journal)))

        yield JourneeSimulee(identifiant, jour, date_jour, plan, quotas, tuple(sessions))
