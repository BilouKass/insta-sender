"""Lire une feuille ouverte par-dessus les Reels : commentaires, partage, menu du reel.

Releve sur le telephone 1953 le 2026-11-12 (`captures/releve_1953_t4/`, hors depot).
Une feuille se reconnait a sa poignee : un court trait horizontal centre (x 342 a
408), d'une autre teinte que le fond uni qui l'entoure, et la barre d'onglets a
disparu. Deux formes :

- la demi-feuille (commentaires, poignee vers y 566 ; partage, vers y 432) laisse
  voir la video reduite au-dessus d'elle. Elle se ferme par un tap sur cette video.
  Un balayage depuis la poignee ne la ferme pas toujours : une feuille qui defile
  l'absorbe, et le geste finit sur un contact ou un emoji, qui enverrait quelque
  chose. Jamais de geste dans la feuille elle-meme.
- la feuille pleine (le menu « ≡ », poignee vers y 72) couvre tout. Elle se ferme
  par un long balayage parti de son contenu (y 160) vers la marge droite, ou il n'y
  a rien a toucher. Jamais depuis le bord haut : un balayage parti de y 64 a ouvert
  le Centre de notifications d'iOS.
"""

from __future__ import annotations

import io
from dataclasses import dataclass

import numpy as np

from insta_sender.perception.ecran_reels import (
    CATALOGUE_REELS_750X1334,
    CatalogueReels,
    lire_ecran_reels,
)
from insta_sender.perception.geometrie import Zone
from insta_sender.transport.modeles import Capture


@dataclass(frozen=True)
class CatalogueFeuille:
    """Ou chercher la poignee d'une feuille, et comment la fermer, pour une taille."""

    poignee_x: tuple[int, int] = (348, 402)
    """L'interieur du trait de la poignee (342 a 408 releves)."""
    fonds_x: tuple[tuple[int, int], tuple[int, int]] = ((290, 330), (420, 460))
    """Le fond de la feuille, de part et d'autre de la poignee."""
    hauteurs: tuple[int, int] = (50, 720)
    """Ou chercher la poignee : de la feuille pleine (72) a la plus basse (566)."""
    contraste_min: float = 30.0
    """L'ecart de luminosite entre la poignee et le fond : 110 a 120 releves."""
    ecart_max_fond: float = 6.0
    """Ce qui fait un fond uni : ecart-type, et ecart entre les deux cotes."""
    voisinage: int = 8
    """A cette distance au-dessus et au-dessous, la poignee laisse place au fond."""
    seuil_pleine: int = 200
    """Une poignee plus haute que ceci est celle d'une feuille pleine."""
    haut_sur: int = 120
    """Aucun geste au-dessus : la barre d'etat, et le bord qui ouvre le Centre de
    notifications d'iOS (un balayage parti de y 64 l'a ouvert)."""
    marge_feuille: int = 60
    """L'ecart garde entre le tap de fermeture et le haut de la poignee."""
    zone_video_x: tuple[int, int] = (260, 490)
    """La largeur de la video reduite au-dessus d'une demi-feuille (247 a 503 releves
    au plus etroit, la feuille de partage)."""
    balayage_pleine: tuple[int, int, int, int] = (375, 160, 738, 955)
    """Le balayage qui ferme une feuille pleine : du contenu, sous le bord haut, vers
    la marge droite, entre deux cartes d'options."""


CATALOGUE_FEUILLE_750X1334 = CatalogueFeuille()


@dataclass(frozen=True)
class EcranFeuille:
    """Ce que la capture dit d'une feuille ouverte."""

    poignee_y: int | None
    """Le milieu de la poignee ; None sans feuille."""
    catalogue: CatalogueFeuille = CATALOGUE_FEUILLE_750X1334

    @property
    def est_feuille(self) -> bool:
        """Vrai si une feuille, demi ou pleine, couvre les Reels."""
        return self.poignee_y is not None

    @property
    def est_pleine(self) -> bool:
        """Vrai pour une feuille qui couvre tout, comme le menu « ≡ »."""
        return self.poignee_y is not None and self.poignee_y < self.catalogue.seuil_pleine

    @property
    def zone_au_dessus(self) -> Zone | None:
        """Ou taper pour fermer une demi-feuille : la video reduite au-dessus d'elle.

        None pour une feuille pleine, ou s'il n'y a pas la place d'un tap sur.
        """
        if self.poignee_y is None or self.est_pleine:
            return None
        bas = self.poignee_y - self.catalogue.marge_feuille
        if bas - self.catalogue.haut_sur < 60:
            return None
        x0, x1 = self.catalogue.zone_video_x
        return Zone(x0, self.catalogue.haut_sur, x1, bas)


def lire_ecran_feuille(
    capture: Capture,
    catalogue: CatalogueFeuille = CATALOGUE_FEUILLE_750X1334,
    reels: CatalogueReels = CATALOGUE_REELS_750X1334,
) -> EcranFeuille:
    """Lit la capture ; leve `ValueError` si sa taille n'est pas celle du catalogue.

    Une feuille cache la barre d'onglets : avec la barre, ce n'est pas une feuille.
    """
    from PIL import Image

    if lire_ecran_reels(capture, reels).barre_presente:
        return EcranFeuille(None, catalogue)
    pixels = np.asarray(Image.open(io.BytesIO(capture.donnees)).convert("RGB"))
    luminosite = pixels.astype(float).mean(axis=2)
    return EcranFeuille(_poignee(luminosite, catalogue), catalogue)


def _poignee(luminosite: np.ndarray, catalogue: CatalogueFeuille) -> int | None:
    """La premiere ligne ou un court trait centre tranche sur un fond uni."""
    x0, x1 = catalogue.poignee_x
    (g0, g1), (d0, d1) = catalogue.fonds_x
    ecart = catalogue.ecart_max_fond
    v = catalogue.voisinage
    haut, bas = catalogue.hauteurs
    for y in range(haut, bas):
        # La poignee n'a que 3 px d'epaisseur : sa ligne centrale seule est unie.
        trait = luminosite[y, x0:x1]
        gauche = luminosite[y - 1 : y + 2, g0:g1]
        droite = luminosite[y - 1 : y + 2, d0:d1]
        if trait.std() > 2 * ecart or gauche.std() > ecart or droite.std() > ecart:
            continue
        fond = (float(gauche.mean()) + float(droite.mean())) / 2
        if abs(float(gauche.mean()) - float(droite.mean())) > ecart:
            continue
        if abs(float(trait.mean()) - fond) < catalogue.contraste_min:
            continue
        voisines = (luminosite[y - v, x0:x1], luminosite[y + v, x0:x1])
        if all(
            abs(float(r.mean()) - fond) <= ecart and float(r.std()) <= ecart for r in voisines
        ):
            return y
    return None
