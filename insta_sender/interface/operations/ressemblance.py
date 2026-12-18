"""Ce que deux comptes d'une meme niche ont de trop semblable (roadmap V1, D6m, 2026-12-18).

Decision du 2026-12-02 (`documentation/decisions.md`, decorrelation de flotte) : rien
n'est impose entre les comptes, on mesure d'abord, par niche. Une regle ne s'ajoutera que
si la mesure montre une forte ressemblance ; d'ici la, ce n'est jamais une alerte.

Mesure ici : les **debuts de session** a moins de 25 minutes l'un de l'autre, sur l'heure
reelle ou la session a commence. A venir avec B12 : la part d'abonnements communs, quand
chaque abonnement sera journalise avec le pseudo lu.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime
from itertools import combinations
from typing import TypedDict

from insta_sender.persistance.affectations import Affectation
from insta_sender.persistance.journees import JournalJournee

ECART_MIN = 25.0
"""Minutes : l'ecart declare et non applique des regles (`decorrelation_flotte`)."""


class SessionsProches(TypedDict):
    """Deux sessions de deux comptes d'une niche, commencees presque en meme temps."""

    niche: str
    comptes: list[str]
    sessions: list[int]
    """Le rang de chacune, dans l'ordre de `comptes`."""
    ecart_min: float


def sessions_proches(
    journees: Iterable[tuple[Affectation, JournalJournee]], ecart_min: float = ECART_MIN
) -> list[SessionsProches]:
    """Les paires de sessions commencees a moins de `ecart_min` minutes, la plus proche d'abord.

    Seules comptent les sessions vraiment commencees, et les comptes qui ont une niche :
    une niche exclut normalement les autres.
    """
    debuts = [
        (affectation.niche, affectation.compte, session.index, session.commencee_le)
        for affectation, journal in journees
        if affectation.niche
        for session in journal.sessions
        if session.commencee_le
    ]
    proches: list[SessionsProches] = []
    for (niche, compte, rang, debut), (
        autre_niche,
        autre,
        autre_rang,
        autre_debut,
    ) in combinations(sorted(debuts), 2):
        if niche != autre_niche or compte == autre:
            continue
        ecart = (
            datetime.fromisoformat(autre_debut) - datetime.fromisoformat(debut)
        ).total_seconds()
        if abs(ecart) < ecart_min * 60:
            proches.append(
                {
                    "niche": niche,
                    "comptes": [compte, autre],
                    "sessions": [rang, autre_rang],
                    "ecart_min": round(abs(ecart) / 60, 1),
                }
            )
    return sorted(proches, key=lambda p: (p["ecart_min"], p["comptes"]))
