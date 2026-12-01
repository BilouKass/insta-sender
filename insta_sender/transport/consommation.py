"""Ce que coute une operation, dans une structure commune aux plateformes.

Les plateformes ne comptent pas dans la meme unite. iRemotech tient des
compteurs separes (actions, trames, captures, megaoctets envoyes), chacun avec
son forfait du jour. ALI tient une seule monnaie, le credit, dont chaque
operation consomme un nombre fixe (action 2, capture 10, minute de flux 20).

Les deux entrent dans le meme modele : chaque **poste** (ce que l'on fait) est
debite sur un **compteur** (ce que la plateforme decompte), avec un poids. Un
compteur a un forfait par appareil, un forfait par agence (les 2 500 credits
partages chez ALI) et un prix de depassement, inconnu quand la plateforme ne le
publie pas. `BudgetJour` et `simulation/cout.py` liront cette structure.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from enum import StrEnum


class Poste(StrEnum):
    """Ce que l'on fait et qui peut couter."""

    REQUETE = "requete"
    ACTION = "action"
    CAPTURE = "capture"
    TRAME = "trame"
    MINUTE_FLUX = "minute_flux"
    ENVOI = "envoi"
    MEGAOCTET_ENVOYE = "megaoctet_envoye"


@dataclass(frozen=True)
class Debit:
    """Un poste debite sur un compteur, `poids` unites par operation."""

    compteur: str
    poids: float


@dataclass(frozen=True)
class ModeleCout:
    """La facon dont une plateforme compte, et ce qu'elle inclut par jour."""

    debits: dict[Poste, Debit]
    inclus_par_appareil: dict[str, float]
    inclus_par_agence: dict[str, float] = field(default_factory=dict)
    prix_depassement: dict[str, float | None] = field(default_factory=dict)
    """Dollars par unite de compteur au-dela du forfait ; None si non publie."""

    def charge(self, poste: Poste, quantite: float = 1.0) -> dict[str, float]:
        """Les unites de compteur que coutent `quantite` operations du poste."""
        debit = self.debits.get(poste)
        if debit is None:
            return {}
        return {debit.compteur: debit.poids * quantite}

    def inclus(self, compteur: str, appareils: int) -> float:
        """Le forfait du jour d'un compteur pour une agence de `appareils` appareils."""
        return self.inclus_par_appareil.get(
            compteur, 0.0
        ) * appareils + self.inclus_par_agence.get(compteur, 0.0)


@dataclass(frozen=True)
class ConsommationAgence:
    """Les credits de toute l'agence aujourd'hui, et le forfait inclus (2026-12-01).

    Chez ALI : `agency_credits_used` (toutes les cles, les assistantes comprises) et
    `included_credits` (6 000 par telephone et 2 500 pour l'agence) de `GET /usage`.
    """

    utilises: float
    inclus: float
    remise_a_zero: str | None = None


@dataclass
class Consommation:
    """Les compteurs consommes depuis la derniere remise a zero."""

    compteurs: dict[str, float] = field(default_factory=dict)
    remise_a_zero: str | None = None
    """Instant de la prochaine remise a zero, en ISO 8601 UTC, tel que lu."""

    def ajouter(self, charge: dict[str, float]) -> None:
        """Ajoute une charge rendue par `ModeleCout.charge`."""
        for compteur, unites in charge.items():
            self.compteurs[compteur] = self.compteurs.get(compteur, 0.0) + unites

    def restant(self, modele: ModeleCout, compteur: str, appareils: int = 1) -> float:
        """Ce qui reste du forfait du jour ; negatif si on est en depassement."""
        return modele.inclus(compteur, appareils) - self.compteurs.get(compteur, 0.0)

    def depassement_dollars(self, modele: ModeleCout, appareils: int = 1) -> float:
        """Le prix du depassement ; NaN si un compteur depasse a un prix non publie."""
        total = 0.0
        for compteur, utilise in self.compteurs.items():
            au_dela = utilise - modele.inclus(compteur, appareils)
            if au_dela <= 0:
                continue
            prix = modele.prix_depassement.get(compteur)
            if prix is None:
                return math.nan
            total += au_dela * prix
        return total
