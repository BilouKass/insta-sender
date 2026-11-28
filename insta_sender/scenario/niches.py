"""Le vocabulaire des niches et le tirage des termes de recherche.

Ajoute le 2026-11-14 (recherche thematique, etape R1). Un compte a une niche, portee
par son affectation ; une niche est un vocabulaire (`regles/niches.yaml`) : des
hashtags, des mots-cles et des comptes de reference, chacun avec un poids. Chaque
`saisir_terme_recherche` du moteur tire un terme : d'abord un type, selon
`parts_types` et les types permis ce jour-la, puis un terme de ce type selon son poids,
hors des termes cherches depuis moins de `delai_reprise_jours` jours. Si tout a ete
cherche recemment, les exclusions sont levees plutot que de ne rien taper.

Le vocabulaire vit dans un fichier, pas dans le code : c'est le client qui connait sa
niche (conception/boucle_perception.md, 7.3).
"""

from __future__ import annotations

import re
from collections.abc import Collection
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator
from ruamel.yaml import YAML

from insta_sender.comportement.aleatoire import Aleatoire
from insta_sender.scenario.schema import ErreurRegles

TypeTerme = Literal["hashtag", "mot_cle", "compte"]
TYPES_TERME: tuple[TypeTerme, ...] = ("hashtag", "mot_cle", "compte")

_HASHTAG = re.compile(r"^[^\s#@]{1,100}$")
_COMPTE = re.compile(r"^[a-z0-9._]{1,30}$")


class _Base(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Terme(_Base):
    """Un terme et son poids dans le tirage."""

    terme: str = Field(min_length=1, max_length=100)
    poids: float = Field(default=1.0, gt=0)


def _termes(valeurs: list[str | dict[str, object]]) -> list[Terme]:
    return [Terme(terme=v) if isinstance(v, str) else Terme.model_validate(v) for v in valeurs]


class Niche(_Base):
    """Le vocabulaire d'une niche."""

    description: str = ""
    hashtags: list[Terme] = Field(default_factory=list)
    mots_cles: list[Terme] = Field(default_factory=list)
    comptes: list[Terme] = Field(default_factory=list)
    exclus: list[str] = Field(default_factory=list)
    """Des hashtags qui polluent la niche (le deguisement d'infirmiere) : jamais tapes,
    et plus tard, des signaux contre la niche quand on lira les legendes."""

    @field_validator("hashtags", "mots_cles", "comptes", mode="before")
    @classmethod
    def _accepter_les_termes_nus(cls, valeur: object) -> object:
        return _termes(valeur) if isinstance(valeur, list) else valeur

    @field_validator("hashtags")
    @classmethod
    def _hashtags_sans_diese(cls, termes: list[Terme]) -> list[Terme]:
        for terme in termes:
            if not _HASHTAG.match(terme.terme):
                raise ValueError(f"hashtag {terme.terme!r} : sans #, sans @, sans espace")
        return termes

    @field_validator("comptes")
    @classmethod
    def _comptes_valides(cls, termes: list[Terme]) -> list[Terme]:
        for terme in termes:
            if not _COMPTE.match(terme.terme):
                raise ValueError(f"compte {terme.terme!r} : un pseudo Instagram, sans @")
        return termes

    def du_type(self, type_terme: TypeTerme) -> list[Terme]:
        """Les termes d'un type, hors des hashtags exclus."""
        termes = {"hashtag": self.hashtags, "mot_cle": self.mots_cles, "compte": self.comptes}
        exclus = set(self.exclus)
        return [t for t in termes[type_terme] if t.terme not in exclus]


class LexiqueNiches(_Base):
    """Le fichier `regles/niches.yaml`."""

    version: Literal[1]
    parts_types: dict[TypeTerme, float]
    delai_reprise_jours: int = Field(ge=0)
    niches: dict[str, Niche]

    @field_validator("parts_types")
    @classmethod
    def _parts_positives(cls, parts: dict[TypeTerme, float]) -> dict[TypeTerme, float]:
        if any(p < 0 for p in parts.values()) or sum(parts.values()) <= 0:
            raise ValueError("parts_types : des poids positifs, de somme non nulle")
        return parts


@dataclass(frozen=True)
class TermeTire:
    """Un terme tire pour une recherche : son type, et ce qui se tape."""

    type: TypeTerme
    terme: str
    """Le terme du lexique, sans # : la cle de l'historique du compte."""

    @property
    def saisi(self) -> str:
        """Ce que la main tape : le hashtag prend son #."""
        return f"#{self.terme}" if self.type == "hashtag" else self.terme


@dataclass(frozen=True)
class RechercheNiche:
    """Ce qu'il faut au moteur pour tirer les termes de recherche d'un compte."""

    lexique: LexiqueNiches
    niche: str
    exclus: frozenset[str] = frozenset()
    """Les termes cherches depuis moins de `delai_reprise_jours` jours."""


def charger_niches(chemin: str | Path) -> LexiqueNiches:
    """Lit et valide le lexique.

    Raises:
        ErreurRegles: si le fichier est illisible ou invalide.
    """
    try:
        donnees = YAML(typ="safe").load(Path(chemin).read_text(encoding="utf-8"))
        return LexiqueNiches.model_validate(donnees)
    except (OSError, ValidationError, ValueError) as erreur:
        raise ErreurRegles(f"{Path(chemin).name} : {erreur}") from erreur


def tirer_terme(
    lexique: LexiqueNiches,
    niche: str,
    alea: Aleatoire,
    exclus: Collection[str] = (),
    types_permis: Collection[TypeTerme] = TYPES_TERME,
) -> TermeTire | None:
    """Un terme de la niche, hors de `exclus` si possible ; None si la niche n'a aucun
    terme d'un type permis.

    Raises:
        KeyError: si la niche n'est pas au lexique.
    """
    vocabulaire = lexique.niches[niche]
    for ecarter in (set(exclus), set()):
        candidats = {
            t: [terme for terme in vocabulaire.du_type(t) if terme.terme not in ecarter]
            for t in TYPES_TERME
            if t in types_permis and lexique.parts_types.get(t, 0) > 0
        }
        types = [t for t, termes in candidats.items() if termes]
        if not types:
            continue
        type_terme = alea.choisir(types, [lexique.parts_types[t] for t in types])
        termes = candidats[type_terme]
        choisi = alea.choisir(termes, [t.poids for t in termes])
        return TermeTire(type_terme, choisi.terme)
    return None
