"""La moulinette : decliner une source en une variante propre a un compte.

Elle ne tire JAMAIS ses parametres. Ils viennent de notre aleatoire, derive de
la graine du compte et de l'identifiant de la source : deux comptes obtiennent
deux jeux differents, et le meme compte retrouve toujours le meme. Le projet n'a
qu'une source d'aleatoire, injectee et reproductible.

Ce module porte la recette, le tirage et le contrat. Le traitement des photos et
des videos est dans `contenu.variantes`. `MoulinetteSimulee` rend les fichiers de
la source tels quels, pour le simulateur.

La recette, validee par Baptiste le 2026-12-19 : rognage de 1 a 3 %, luminosite,
contraste et couleurs a 3 % pres, qualite d'encodage variable, metadonnees
retirees ; ni miroir, ni changement de vitesse. Les fichiers sont differents d'un
compte a l'autre, ce qu'ALI exige (un fichier identique a un fichier retire ne se
relivre plus, 2026-11-30). Rien ne garantit qu'Instagram ne les rapproche pas :
c'est l'espacement tenu par le registre qui protege, voir
`documentation/conception/source_contenu.md`, section 6.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

from insta_sender.comportement.aleatoire import Aleatoire, derive_graine, graine_compte
from insta_sender.contenu.bibliotheque import Source


class ErreurMoulinette(Exception):
    """Une source qui ne se transforme pas : illisible, format refuse, ffmpeg absent."""

    code = "contenu.moulinette"


@dataclass(frozen=True)
class MediaPret:
    """La variante d'une source, preparee pour un compte et prete a publier."""

    source: Source
    compte: str
    parametres: Mapping[str, Any]
    fichiers: tuple[Path, ...]


class Moulinette(Protocol):
    """Ce que notre pipeline attend de la transformation."""

    def transformer(self, source: Source, parametres: Mapping[str, Any]) -> tuple[Path, ...]:
        """Applique les parametres imposes a la source et rend les fichiers de la variante.

        Raises:
            ErreurMoulinette: la source ne se transforme pas ; aucun fichier n'est laisse
                a moitie ecrit.
        """
        ...


class MoulinetteSimulee:
    """Pour le simulateur : aucune transformation, les fichiers de la source."""

    def transformer(self, source: Source, parametres: Mapping[str, Any]) -> tuple[Path, ...]:
        """Rend les fichiers de la source, sans les toucher."""
        return source.fichiers


@dataclass(frozen=True)
class Recette:
    """Les bornes du tirage. Changer une borne demande de changer `version`.

    La version part au registre avec les parametres : sans elle, on comparerait plus
    tard des chiffres de publications traitees par deux recettes differentes.
    """

    version: int = 1
    rognage: tuple[float, float] = (0.01, 0.03)
    """Part de la largeur et de la hauteur retiree ; le cadre garde ses proportions."""
    ecart_image: float = 0.03
    """Ecart maximal de la luminosite, du contraste et de la saturation."""
    qualite_jpeg: tuple[int, int] = (88, 96)
    crf: tuple[int, int] = (18, 22)
    """Qualite x264 : plus bas, plus fidele et plus lourd."""


RECETTE = Recette()


@dataclass(frozen=True)
class ParametresVariante:
    """Ce qui est applique a une source pour un compte ; tous ses fichiers le partagent."""

    recette: int
    rognage: float
    cadre_x: float
    """Place du cadre garde, de 0 (colle a gauche) a 1 (colle a droite)."""
    cadre_y: float
    luminosite: float
    """Decalage, en part de l'echelle entiere ; 0 ne change rien."""
    contraste: float
    """Facteur autour du gris moyen ; 1 ne change rien."""
    saturation: float
    """Facteur ; 1 ne change rien."""
    qualite_jpeg: int
    crf: int


def tirer_parametres(
    compte: str, source: Source, recette: Recette = RECETTE
) -> dict[str, float | int]:
    """Les parametres de la variante d'une source pour un compte. Toujours les memes.

    Arrondis au tirage : le registre note exactement ce qui est applique.
    """
    alea = Aleatoire(derive_graine(graine_compte(compte), f"moulinette:{source.identifiant}"))
    ecart = recette.ecart_image
    return {
        "recette": recette.version,
        "rognage": round(alea.uniforme(*recette.rognage), 4),
        "cadre_x": round(alea.uniforme(), 4),
        "cadre_y": round(alea.uniforme(), 4),
        "luminosite": round(alea.uniforme(-ecart, ecart), 4),
        "contraste": round(alea.uniforme(1 - ecart, 1 + ecart), 4),
        "saturation": round(alea.uniforme(1 - ecart, 1 + ecart), 4),
        "qualite_jpeg": alea.entier(*recette.qualite_jpeg),
        "crf": alea.entier(*recette.crf),
    }
