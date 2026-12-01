"""La moulinette : la librairie ffmpeg de Baptiste, qui decline une source en variante.

Elle ne tire JAMAIS ses parametres. Ils viennent de notre aleatoire, derive de
la graine du compte et de l'identifiant de la source : deux comptes obtiennent
deux jeux differents, et le meme compte retrouve toujours le meme. Le projet n'a
qu'une source d'aleatoire, injectee et reproductible.

La librairie n'est pas encore branchee. Ses parametres ne sont pas connus, et
`tirer_parametres` ne tire pour l'instant qu'une graine de variante, a remplacer
par les vrais parametres le jour du branchement. `MoulinetteSimulee` rend les
fichiers de la source tels quels.

`MoulinetteMinimale` (2026-12-01) tient la place de la librairie pour les vraies
journees : elle reencode chaque image, rognee d'un a quatre pixels par bord et a une
qualite JPEG tiree, metadonnees retirees. Les octets sont ainsi propres a chaque
compte et a chaque source, ce qu'ALI exige (un fichier identique a un fichier retire
ne se relivre plus, 2026-11-30). Elle ne rend pas les images indiscernables pour
Instagram : c'est le travail de la librairie. Une video passe telle quelle.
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


EXTENSIONS_IMAGE = frozenset({".jpg", ".jpeg", ".png", ".webp"})


class MoulinetteMinimale:
    """Reencode les images d'une source pour un compte ; voir la docstring du module."""

    def __init__(self, dossier: Path) -> None:
        self.dossier = dossier
        """Ou ecrire les variantes, une sous-dossier par variante."""

    def transformer(self, source: Source, parametres: Mapping[str, Any]) -> tuple[Path, ...]:
        """Ecrit la variante de chaque image ; la meme graine rend les memes octets."""
        from PIL import Image

        graine = int(parametres["graine_variante"])
        sortie = self.dossier / f"{graine:010d}"
        sortie.mkdir(parents=True, exist_ok=True)
        alea = Aleatoire(graine)
        fichiers: list[Path] = []
        for rang, fichier in enumerate(source.fichiers):
            if fichier.suffix.lower() not in EXTENSIONS_IMAGE:
                fichiers.append(fichier)
                continue
            gauche, haut, droite, bas = (alea.entier(1, 4) for _ in range(4))
            qualite = alea.entier(86, 96)
            cible = sortie / f"{rang:02d}.jpg"
            with Image.open(fichier) as image:
                rgb = image.convert("RGB")
                largeur, hauteur = rgb.size
                rogne = rgb.crop((gauche, haut, largeur - droite, hauteur - bas))
                rogne.save(cible, format="JPEG", quality=qualite, optimize=True)
            fichiers.append(cible)
        return tuple(fichiers)


def tirer_parametres(compte: str, source: Source) -> dict[str, Any]:
    """Les parametres de la variante d'une source pour un compte. Toujours les memes."""
    alea = Aleatoire(derive_graine(graine_compte(compte), f"moulinette:{source.identifiant}"))
    return {"graine_variante": alea.entier(0, 2**31 - 1)}
