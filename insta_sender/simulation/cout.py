"""Estimer ce qu'une journee simulee coute en minutes de telephone GeeLark.

GeeLark facture a la minute, allumage compris. Le cout d'une journee se lit donc
dans ses sessions, et se decompose en quatre parts, pour qu'on sache d'ou vient
chaque minute :

- le budget prevu par le plan de journee, entre 15 et 25 minutes ;
- les minutes ajoutees pour publier : publier passe avant la duree de la session,
  tranche le 2026-09-22, et une session peut etre allongee pour qu'une
  publication tienne avec sa consommation avant et apres ;
- le depassement : une action de visionnage n'est jamais coupee en son milieu, et
  la session finit un peu apres l'heure prevue ;
- l'allumage et l'extinction du telephone, une fois par session.

Les minutes deplacees d'une session a une autre, a budget constant, ne coutent
rien et n'apparaissent pas ici.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from insta_sender.scenario.schema import Facturation
from insta_sender.simulation.moteur import Issue
from insta_sender.simulation.parcours import JourneeSimulee


@dataclass(frozen=True)
class CoutJournee:
    """Les minutes facturees d'une journee, par origine, et leur prix."""

    sessions: int = 0
    minutes_prevues: float = 0.0
    """Le budget du plan de journee."""
    minutes_ajoutees_publication: float = 0.0
    """Ajoutees aux sessions pour que les publications tiennent."""
    minutes_depassement: float = 0.0
    """Au-dela de la fin prevue, une action en cours n'etant jamais coupee."""
    minutes_allumage: float = 0.0
    prix_minute_usd: float = 0.0

    @property
    def minutes_facturees(self) -> float:
        """Tout ce que GeeLark facture pour la journee."""
        return (
            self.minutes_prevues
            + self.minutes_ajoutees_publication
            + self.minutes_depassement
            + self.minutes_allumage
        )

    @property
    def cout_usd(self) -> float:
        """Le prix de la journee."""
        return self.minutes_facturees * self.prix_minute_usd

    @property
    def cout_publication_usd(self) -> float:
        """La part du prix due aux minutes ajoutees pour publier."""
        return self.minutes_ajoutees_publication * self.prix_minute_usd


def estimer_cout(journee: JourneeSimulee, facturation: Facturation) -> CoutJournee:
    """Le cout d'une journee simulee. Zero un jour de repos du protocole."""
    if journee.plan is None:
        return CoutJournee(prix_minute_usd=facturation.prix_minute_usd)
    depassement = 0.0
    for simulee in journee.sessions:
        fin_reelle = max(
            (
                e.minute + e.duree_s / 60.0
                for e in simulee.journal
                if e.issue is Issue.FAITE and e.temps_consomme
            ),
            default=simulee.session.fin_minutes,
        )
        depassement += max(0.0, fin_reelle - simulee.session.fin_minutes)
    return CoutJournee(
        sessions=len(journee.sessions),
        minutes_prevues=journee.plan.minutes_totales,
        minutes_ajoutees_publication=journee.placement.minutes_ajoutees,
        minutes_depassement=depassement,
        minutes_allumage=len(journee.sessions) * facturation.minutes_allumage_par_session,
        prix_minute_usd=facturation.prix_minute_usd,
    )


def cumuler(couts: Iterable[CoutJournee]) -> CoutJournee:
    """La somme de plusieurs journees, au prix de la derniere."""
    total = CoutJournee()
    for cout in couts:
        total = CoutJournee(
            sessions=total.sessions + cout.sessions,
            minutes_prevues=total.minutes_prevues + cout.minutes_prevues,
            minutes_ajoutees_publication=total.minutes_ajoutees_publication
            + cout.minutes_ajoutees_publication,
            minutes_depassement=total.minutes_depassement + cout.minutes_depassement,
            minutes_allumage=total.minutes_allumage + cout.minutes_allumage,
            prix_minute_usd=cout.prix_minute_usd,
        )
    return total
