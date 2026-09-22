"""La moulinette : la librairie ffmpeg de Baptiste, qui decline une source en variante.

Elle ne tire JAMAIS ses parametres. Ils viennent de notre aleatoire, derive de
la graine du compte et de l'identifiant de la source : deux comptes obtiennent
deux jeux differents, et le meme compte retrouve toujours le meme. Le projet n'a
qu'une source d'aleatoire, injectee et reproductible.

La librairie n'est pas encore branchee. Ses parametres ne sont pas connus, et
`tirer_parametres` ne tire pour l'instant qu'une graine de variante, a remplacer
par les vrais parametres le jour du branchement. `MoulinetteSimulee` rend les
fichiers de la source tels quels.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

from insta_sender.comportement.aleatoire import Aleatoire, derive_graine, graine_compte
from insta_sender.contenu.bibliotheque import Source


@dataclass(frozen=True)
class MediaPret:
    """La variante d'une source, preparee pour un compte et prete a publier."""

    source: Source
    compte: str
    parametres: Mapping[str, Any]
    fichiers: tuple[Path, ...]


class Moulinette(Protocol):
    """Ce que notre pipeline attend de la librairie de transformation."""

    def transformer(self, source: Source, parametres: Mapping[str, Any]) -> tuple[Path, ...]:
        """Applique les parametres imposes a la source et rend les fichiers de la variante."""
        ...


class MoulinetteSimulee:
    """Pour le simulateur : aucune transformation, les fichiers de la source."""

    def transformer(self, source: Source, parametres: Mapping[str, Any]) -> tuple[Path, ...]:
        """Rend les fichiers de la source, sans les toucher."""
        return source.fichiers


def tirer_parametres(compte: str, source: Source) -> dict[str, Any]:
    """Les parametres de la variante d'une source pour un compte. Toujours les memes."""
    alea = Aleatoire(derive_graine(graine_compte(compte), f"moulinette:{source.identifiant}"))
    return {"graine_variante": alea.entier(0, 2**31 - 1)}
