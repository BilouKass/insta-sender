"""Plusieurs comptes sur un iPhone : leurs sessions passent une par une.

Chantier du 2026-11-12 (sessions reelles par compte, etape A2). Chaque compte tire
sa journee seul, depuis sa graine : c'est ce qui decorrele les comptes. Le
telephone, lui, ne joue qu'une session a la fois. Les sessions du jour passent donc
dans l'ordre de leurs debuts ; une session qui tombe sur le telephone occupe, ou
trop pres de la fin de la precedente, attend cette fin plus un ecart.

L'ecart est tire par compte, par jour et par session (`ecart_entre_comptes_min`
dans les regles) : un decalage fixe ferait suivre deux comptes au meme rythme, ce
qu'on veut eviter. A heure egale, l'ordre est tire lui aussi, jamais alphabetique.
Une session repoussee au-dela de la fin de son creneau, plus un debordement
(`debordement_creneau_max_min`), est abandonnee plutot que jouee en pleine nuit.

Le module ne connait ni telephone ni reseau : il ordonne des plans.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from insta_sender.comportement.aleatoire import Aleatoire, graine_session
from insta_sender.scenario.plan_journee import JourPlanifie, SessionPlanifiee
from insta_sender.scenario.schema import ReglesWarmup

LOI_ECART = "ecart_entre_comptes_min"
"""La loi de l'ecart entre deux sessions de comptes differents, en minutes."""
LOI_DEBORDEMENT = "debordement_creneau_max_min"
"""Ce qu'une session repoussee peut deborder de son creneau, en minutes."""


@dataclass(frozen=True)
class SessionSurTelephone:
    """Une session d'un compte, a l'heure ou le telephone la jouera."""

    compte: str
    session: SessionPlanifiee
    """La session telle que le compte l'a tiree."""
    debut_minutes: float
    """L'heure ou elle commence sur le telephone, en minutes depuis minuit."""
    abandonnee: bool = False
    """Repoussee trop loin de son creneau : elle n'est pas jouee."""

    @property
    def decalage_minutes(self) -> float:
        """Ce que le partage du telephone a ajoute a l'heure tiree."""
        return self.debut_minutes - self.session.debut_minutes

    @property
    def fin_minutes(self) -> float:
        """L'heure ou elle libere le telephone."""
        return self.debut_minutes + self.session.duree_minutes


@dataclass(frozen=True)
class _Candidate:
    compte: str
    session: SessionPlanifiee
    ordre: float
    ecart: float
    debordement: float


def alea_telephone(graine: int, jour_iso: str, index: int) -> Aleatoire:
    """Le sous-flux du partage du telephone pour la session de rang `index` : meme rang que
    la session du moteur, sous-flux a part, si bien qu'il ne change aucun autre tirage."""
    return Aleatoire(graine_session(graine, jour_iso, index + 1)).derive("telephone")


def debordement_tire(regles: ReglesWarmup, graine: int, jour_iso: str, index: int) -> float:
    """Le debordement de creneau tire pour cette session : celui d'`ordonner_sur_telephone`."""
    alea = alea_telephone(graine, jour_iso, index).derive("debordement")
    return regles.distributions[LOI_DEBORDEMENT].tirer(alea)


def ordonner_sur_telephone(
    regles: ReglesWarmup,
    plans: Mapping[str, tuple[int, JourPlanifie]],
    jour_iso: str,
) -> tuple[SessionSurTelephone, ...]:
    """Les sessions du jour de tous les comptes d'un telephone, sans chevauchement.

    `plans` associe a chaque compte sa graine permanente et son plan du jour. Le
    resultat est trie par heure de debut ; les sessions abandonnees y gardent leur
    heure tiree.
    """
    loi_ecart = regles.distributions[LOI_ECART]
    loi_debordement = regles.distributions[LOI_DEBORDEMENT]
    fins_creneaux = {c.nom: _en_minutes(c.fin) for c in regles.creneaux_horaires}
    candidates: list[_Candidate] = []
    for compte, (graine, plan) in plans.items():
        for session in plan.sessions:
            alea = alea_telephone(graine, jour_iso, session.index)
            candidates.append(
                _Candidate(
                    compte,
                    session,
                    alea.derive("ordre").uniforme(0.0, 1.0),
                    loi_ecart.tirer(alea.derive("ecart")),
                    loi_debordement.tirer(alea.derive("debordement")),
                )
            )
    candidates.sort(key=lambda c: (c.session.debut_minutes, c.ordre))

    libre_a: float | None = None
    ordonnees: list[SessionSurTelephone] = []
    for candidate in candidates:
        debut = candidate.session.debut_minutes
        if libre_a is not None and debut < libre_a + candidate.ecart:
            debut = libre_a + candidate.ecart
        limite = fins_creneaux.get(candidate.session.creneau)
        if limite is not None and debut > limite + candidate.debordement:
            ordonnees.append(
                SessionSurTelephone(
                    candidate.compte,
                    candidate.session,
                    candidate.session.debut_minutes,
                    abandonnee=True,
                )
            )
            continue
        jouee = SessionSurTelephone(candidate.compte, candidate.session, debut)
        ordonnees.append(jouee)
        libre_a = jouee.fin_minutes
    return tuple(sorted(ordonnees, key=lambda s: s.debut_minutes))


def _en_minutes(horloge: str) -> float:
    heures, minutes = horloge.split(":")
    return int(heures) * 60 + int(minutes)
