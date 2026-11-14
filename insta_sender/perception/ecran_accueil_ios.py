"""Lire l'ecran d'accueil d'iOS : ou est l'icone d'Instagram, pour l'ouvrir comme une personne.

Ajoute le 2026-11-14 : Instagram se ferme a la fin de chaque session, et se rouvre au debut
de la suivante par un tap sur son icone, jamais par `app_launch` ni `open_url`, qui
passent par l'application d'aide d'ALI qu'Instagram voit comme application source.

Releve du 2026-11-14 sur le 1953 (`captures/releve_1953_recherche/00_depart.jpg` et
`12_ferme.jpg`, hors depot ; meme page le 2026-11-12). Les icones d'un iPhone SE sont sur
une grille fixe : quatre colonnes (x 116, 288, 461, 633), six rangees (y 120 a 980) et le
dock (y 1240). L'icone d'Instagram est la seule a meler un orange vif et un magenta vif :
0,28 et 0,32 de son carre, contre 0 de magenta pour Brave, Livres ou Maison (orange
seul) et 0 d'orange pour iTunes (magenta et violet seuls). Des reels roses et orange
passaient ce seul test (douze captures sur 628) : le glyphe blanc de l'appareil photo,
au centre de l'icone, les ecarte tous (0,29 contre 0,06 au plus).

Une fonction pure : une capture et un catalogue en entree, aucun acces a l'appareil.
"""

from __future__ import annotations

import io
from dataclasses import dataclass

import numpy as np

from insta_sender.perception.ecran_reels import Zone
from insta_sender.transport.modeles import Capture


@dataclass(frozen=True)
class CatalogueAccueilIos:
    """La grille des icones de l'ecran d'accueil, pour une taille de capture."""

    largeur: int
    hauteur: int
    colonnes: tuple[int, ...] = (116, 288, 461, 633)
    rangees: tuple[int, ...] = (120, 292, 464, 636, 808, 980, 1240)
    """Le centre des six rangees d'icones, puis celui du dock."""
    demi_cote: int = 50
    """La moitie du carre lu au centre de chaque icone."""
    demi_cible: int = 44
    """La moitie du carre ou la main tire son tap : dans l'icone, loin de ses coins."""
    part_orange: float = 0.12
    part_magenta: float = 0.15
    demi_centre: int = 22
    """La moitie du carre central, ou est le glyphe blanc de l'appareil photo."""
    part_glyphe: float = 0.15
    """Part de pixels blancs du carre central : 0,29 a 0,30 sur l'icone, 0,06 au plus
    sur les reels roses et orange qui passaient le seul test des couleurs."""


CATALOGUE_ACCUEIL_IOS_750X1334 = CatalogueAccueilIos(largeur=750, hauteur=1334)
"""L'iPhone SE du telephone 1953, iOS 26.1, releve le 2026-11-14."""


@dataclass(frozen=True)
class AccueilIos:
    """Ce que la capture dit de l'ecran d'accueil."""

    icone_instagram: Zone | None
    """Ou taper pour ouvrir Instagram ; None si l'icone n'est pas sur cet ecran."""


def _parts_orange_magenta(carre: np.ndarray) -> tuple[float, float]:
    """La part de pixels vifs orange (0 a 50 degres) et magenta (300 a 345 degres)."""
    pixels = carre.reshape(-1, 3).astype(float) / 255
    maxi, mini = pixels.max(axis=1), pixels.min(axis=1)
    ecart = np.maximum(maxi - mini, 1e-6)
    rouge, vert, bleu = pixels[:, 0], pixels[:, 1], pixels[:, 2]
    teinte = (
        np.where(
            maxi == rouge,
            ((vert - bleu) / ecart) % 6,
            np.where(maxi == vert, (bleu - rouge) / ecart + 2, (rouge - vert) / ecart + 4),
        )
        * 60
    )
    saturation = np.where(maxi > 0, (maxi - mini) / np.maximum(maxi, 1e-6), 0)
    vif = (saturation > 0.45) & (maxi > 0.5)
    orange = vif & (teinte <= 50)
    magenta = vif & (teinte >= 300) & (teinte < 345)
    return float(orange.mean()), float(magenta.mean())


def lire_accueil_ios(
    capture: Capture, catalogue: CatalogueAccueilIos = CATALOGUE_ACCUEIL_IOS_750X1334
) -> AccueilIos:
    """Lit la capture ; leve `ValueError` si sa taille n'est pas celle du catalogue."""
    from PIL import Image

    image = Image.open(io.BytesIO(capture.donnees)).convert("RGB")
    if image.size != (catalogue.largeur, catalogue.hauteur):
        raise ValueError(
            f"capture de {image.size[0]} x {image.size[1]}, le catalogue attend "
            f"{catalogue.largeur} x {catalogue.hauteur}"
        )
    pixels = np.asarray(image)
    demi = catalogue.demi_cote
    for y in catalogue.rangees:
        for x in catalogue.colonnes:
            carre = pixels[y - demi : y + demi, x - demi : x + demi]
            orange, magenta = _parts_orange_magenta(carre)
            if orange < catalogue.part_orange or magenta < catalogue.part_magenta:
                continue
            c = catalogue.demi_centre
            centre = pixels[y - c : y + c, x - c : x + c]
            # Le gris moyen : le JPEG teinte de rose les traits blancs du glyphe.
            if float((centre.mean(axis=2) > 225).mean()) >= catalogue.part_glyphe:
                cible = catalogue.demi_cible
                return AccueilIos(Zone(x - cible, y - cible, x + cible, y + cible))
    return AccueilIos(None)
