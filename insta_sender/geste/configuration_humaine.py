"""La configuration des gestes humains : `regles/gestes_humains.yaml`, lue et validee.

Les valeurs sont dans le fichier, avec leurs sources ; ce module n'en porte aucune.
Validation a la lecture, comme pour les regles : cle inconnue refusee, intervalle
renverse refuse, probabilites des doigts qui ne somment pas a un refusees.
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Final, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator
from ruamel.yaml import YAML

from insta_sender.configuration.parametres import RACINE

FICHIER_GESTES_HUMAINS: Final = RACINE / "regles" / "gestes_humains.yaml"

Doigt = Literal["pouce_droit", "pouce_gauche", "index"]
DoigtTap = Literal["pouce", "index"]
CategorieVitesse = Literal["tres_lent", "lent", "moyen", "rapide", "frenetique"]


class _Base(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Intervalle(_Base):
    """Un intervalle ferme, `min` au plus egal a `max`."""

    min: float
    max: float

    @model_validator(mode="after")
    def _ordonne(self) -> Intervalle:
        if self.min > self.max:
            raise ValueError(f"intervalle renverse : min {self.min} > max {self.max}")
        return self


class Dispersion(_Base):
    """sigma^2 = alpha * d^2 + sigma_a^2 par axe, en mm (Bi et Zhai, UIST 2013)."""

    alpha_x: float = Field(ge=0)
    sigma_a2_x: float = Field(gt=0)
    alpha_y: float = Field(ge=0)
    sigma_a2_y: float = Field(gt=0)

    def ecarts_types_mm(self, diametre_mm: float) -> tuple[float, float]:
        """Les ecarts-types en x et en y pour une cible de ce diametre."""
        carre = diametre_mm**2
        return (
            math.sqrt(self.alpha_x * carre + self.sigma_a2_x),
            math.sqrt(self.alpha_y * carre + self.sigma_a2_y),
        )


class ConfigTap(_Base):
    """Ou tombe un tap : dispersion par doigt, et ce qui est propre au compte."""

    dispersion: dict[DoigtTap, Dispersion]
    biais_personnel_mm: float = Field(ge=0)
    precision_personnelle_log: float = Field(ge=0)
    derive_session_mm: float = Field(ge=0)
    tirages_max: int = Field(ge=1)


class VariationBalayage(_Base):
    """Les ecarts-types d'un balayage a l'autre, autour du style du compte."""

    depart_x_mm: float = Field(ge=0)
    depart_y_mm: float = Field(ge=0)
    longueur_relative: float = Field(ge=0)
    angle_degres: float = Field(ge=0)


class ConfigBalayage(_Base):
    """Comment part un balayage vers le contenu suivant."""

    depart_x: dict[Doigt, Intervalle]
    depart_y: Intervalle
    longueur_mm: Intervalle
    borne_longueur_mm: Intervalle
    angle_degres: dict[Doigt, Intervalle]
    variation: VariationBalayage
    autocorrelation: float = Field(ge=0, lt=1)
    vitesse_longueur: dict[CategorieVitesse, float]

    @model_validator(mode="after")
    def _coherent(self) -> ConfigBalayage:
        for nom, intervalle in (("depart_y", self.depart_y), *self.depart_x.items()):
            if not 0.0 <= intervalle.min <= intervalle.max <= 1.0:
                raise ValueError(f"{nom} : une position est une fraction de l'ecran")
        bornes = self.borne_longueur_mm
        if not bornes.min <= self.longueur_mm.min <= self.longueur_mm.max <= bornes.max:
            raise ValueError("longueur_mm doit tenir dans borne_longueur_mm (min et max)")
        return self


class PauseStabilisation(_Base):
    """La pause entre un geste et sa verification, log-normale et bornee."""

    mediane_s: float = Field(gt=0)
    ecart_type_log: float = Field(ge=0)
    min_s: float = Field(gt=0)
    max_s: float = Field(gt=0)

    @model_validator(mode="after")
    def _encadre(self) -> PauseStabilisation:
        if not self.min_s <= self.mediane_s <= self.max_s:
            raise ValueError("pause : min_s <= mediane_s <= max_s")
        return self


class AntiRejeu(_Base):
    """Le nombre de gestes recents qu'une nouvelle primitive ne doit pas repeter."""

    fenetre: int = Field(ge=0)


class ConfigGestesHumains(_Base):
    """Le fichier `regles/gestes_humains.yaml`."""

    version: int
    doigts: dict[Doigt, float]
    tap: ConfigTap
    balayage: ConfigBalayage
    pause_stabilisation: PauseStabilisation
    anti_rejeu: AntiRejeu

    @model_validator(mode="after")
    def _doigts(self) -> ConfigGestesHumains:
        if any(p < 0 for p in self.doigts.values()):
            raise ValueError("doigts : une probabilite est positive")
        somme = sum(self.doigts.values())
        if not math.isclose(somme, 1.0, abs_tol=1e-6):
            raise ValueError(f"doigts : les probabilites somment a {somme}, pas a 1")
        manquants = set(self.doigts) - set(self.balayage.depart_x)
        manquants |= set(self.doigts) - set(self.balayage.angle_degres)
        if manquants:
            raise ValueError(f"balayage : aucun couloir ni angle pour {sorted(manquants)}")
        if {self.doigt_du_tap(d) for d in self.doigts} - set(self.tap.dispersion):
            raise ValueError("tap : une dispersion par doigt (pouce, index)")
        return self

    @staticmethod
    def doigt_du_tap(doigt: str) -> DoigtTap:
        """Le doigt de la dispersion du tap : les deux pouces partagent la leur."""
        return "index" if doigt == "index" else "pouce"


def charger_config_gestes(chemin: Path = FICHIER_GESTES_HUMAINS) -> ConfigGestesHumains:
    """Lit et valide le fichier ; leve `pydantic.ValidationError` s'il est fautif."""
    donnees = YAML(typ="safe").load(chemin.read_text(encoding="utf-8"))
    return ConfigGestesHumains.model_validate(donnees)
