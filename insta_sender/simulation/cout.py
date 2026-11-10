"""Estimer ce qu'une journee simulee coute sur un iPhone iRemotech, loue au mois.

Revise le 2026-10-15. GeeLark facturait la minute, allumage compris ; iRemotech
loue l'iPhone au mois, allume en permanence, et le temps d'activite ne coute rien
de plus. Le cout d'une journee se lit donc en trois grandeurs :

- la **part de loyer** du compte pour la journee, due qu'il ait tourne ou non,
  jour de repos compris ;
- l'**occupation** de l'iPhone en minutes, gardee par origine : le budget prevu
  par le plan de journee, les minutes ajoutees pour que les publications
  tiennent (publier passe avant la duree, tranche le 2026-09-22), et le
  depassement d'une action de visionnage jamais coupee en son milieu. Elle ne
  coute rien, mais elle decide combien de comptes un meme iPhone peut porter ;
- la **consommation du forfait du jour** : les actions envoyees et les trames
  du flux recues, comparees a ce que l'iPhone inclut par jour. Le depassement se
  facture a un tarif non publie : il est compte, pas chiffre.

Deux estimations a recaler par sonde : un evenement fait du journal vaut un
geste envoye, et le flux pousse `trames_par_seconde` pendant toute l'occupation.

Les minutes deplacees d'une session a une autre, a budget constant, ne changent
rien et n'apparaissent pas ici.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from insta_sender.scenario.schema import Facturation
from insta_sender.simulation.moteur import ISSUES_ENVOYEES
from insta_sender.simulation.parcours import JourneeSimulee


@dataclass(frozen=True)
class CoutJournee:
    """L'occupation d'une journee par origine, sa part de forfait et sa part de loyer."""

    jours: int = 0
    """Nombre de journees cumulees : une ici, plusieurs apres `cumuler`."""
    sessions: int = 0
    minutes_prevues: float = 0.0
    """Le budget du plan de journee."""
    minutes_ajoutees_publication: float = 0.0
    """Ajoutees aux sessions pour que les publications tiennent."""
    minutes_depassement: float = 0.0
    """Au-dela de la fin prevue, une action en cours n'etant jamais coupee."""
    actions: int = 0
    """Gestes envoyes a l'iPhone, un par evenement fait du journal."""
    trames: int = 0
    """Trames du flux recues, occupation fois cadence."""
    actions_hors_forfait: int = 0
    """Au-dela du forfait du jour, compte jour par jour puisqu'il se remet a zero."""
    trames_hors_forfait: int = 0
    prix_jour_usd: float = 0.0
    """La part de loyer d'un compte pour une journee."""
    prix_mille_actions_usd: float = 0.0
    """Le prix d'un millier d'actions au-dela du forfait du jour."""

    @property
    def minutes_occupation(self) -> float:
        """Tout le temps pendant lequel l'iPhone est tenu par la journee."""
        return (
            self.minutes_prevues + self.minutes_ajoutees_publication + self.minutes_depassement
        )

    @property
    def cout_loyer_usd(self) -> float:
        """Le loyer des journees cumulees, du quel que soit l'usage."""
        return self.jours * self.prix_jour_usd

    @property
    def cout_depassement_usd(self) -> float:
        """Les actions au-dela du forfait, facturees a l'usage. Les trames n'ont pas de prix."""
        return self.actions_hors_forfait / 1000.0 * self.prix_mille_actions_usd

    @property
    def cout_usd(self) -> float:
        """Le prix de revient : loyer plus depassement."""
        return self.cout_loyer_usd + self.cout_depassement_usd

    @property
    def forfait_depasse(self) -> bool:
        """Vrai si au moins une journee a consomme plus que son forfait."""
        return self.actions_hors_forfait > 0 or self.trames_hors_forfait > 0


def estimer_cout(journee: JourneeSimulee, facturation: Facturation) -> CoutJournee:
    """Le cout d'une journee simulee. Un jour de repos paie son loyer sans rien occuper."""
    prix_jour = facturation.prix_jour_par_compte_usd
    prix_actions = facturation.prix_mille_actions_usd
    if journee.plan is None:
        return CoutJournee(
            jours=1, prix_jour_usd=prix_jour, prix_mille_actions_usd=prix_actions
        )
    depassement = 0.0
    actions = 0
    for simulee in journee.sessions:
        # Une action echouee ou incertaine est partie : elle s'est payee.
        faits = [e for e in simulee.journal if e.issue in ISSUES_ENVOYEES]
        actions += len(faits)
        fin_reelle = max(
            (e.minute + e.duree_s / 60.0 for e in faits if e.temps_consomme),
            default=simulee.session.fin_minutes,
        )
        depassement += max(0.0, fin_reelle - simulee.session.fin_minutes)
    prevues = journee.plan.minutes_totales
    ajoutees = journee.placement.minutes_ajoutees
    occupation = prevues + ajoutees + depassement
    trames = round(occupation * 60.0 * facturation.trames_par_seconde)
    return CoutJournee(
        jours=1,
        sessions=len(journee.sessions),
        minutes_prevues=prevues,
        minutes_ajoutees_publication=ajoutees,
        minutes_depassement=depassement,
        actions=actions,
        trames=trames,
        actions_hors_forfait=max(0, actions - facturation.actions_incluses_par_jour),
        trames_hors_forfait=max(0, trames - facturation.trames_incluses_par_jour),
        prix_jour_usd=prix_jour,
        prix_mille_actions_usd=prix_actions,
    )


def cumuler(couts: Iterable[CoutJournee]) -> CoutJournee:
    """La somme de plusieurs journees, au loyer de la derniere."""
    total = CoutJournee()
    for cout in couts:
        total = CoutJournee(
            jours=total.jours + cout.jours,
            sessions=total.sessions + cout.sessions,
            minutes_prevues=total.minutes_prevues + cout.minutes_prevues,
            minutes_ajoutees_publication=total.minutes_ajoutees_publication
            + cout.minutes_ajoutees_publication,
            minutes_depassement=total.minutes_depassement + cout.minutes_depassement,
            actions=total.actions + cout.actions,
            trames=total.trames + cout.trames,
            actions_hors_forfait=total.actions_hors_forfait + cout.actions_hors_forfait,
            trames_hors_forfait=total.trames_hors_forfait + cout.trames_hors_forfait,
            prix_jour_usd=cout.prix_jour_usd,
            prix_mille_actions_usd=cout.prix_mille_actions_usd,
        )
    return total
