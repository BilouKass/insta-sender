"""Lire l'ecran des Reels d'Instagram sur une capture : y sommes-nous, le reel est-il aime.

Perception minimale de la premiere tranche reelle (2026-11-11), sans gabarit ni lecture
de texte : des zones et des couleurs relevees sur l'iPhone SE du telephone 1953
(750 x 1334, iOS 26.1), dans `captures/releve_1953/`, hors depot.

- **Sur les Reels** : la barre d'onglets du bas est sombre (luminosite d'environ 50),
  elle est claire ailleurs (environ 226 sur le fil d'accueil).
- **Barre d'onglets presente** : elle occupe le bas de l'ecran (y 1236 a 1334) ; au-dessus
  et au-dessous des icones, son fond est uni (ecart-type sous 2, a 254 sur le fil et
  16 sur les Reels) et de meme teinte. Une grille de profil ou une video n'a pas ces
  deux bandes unies et egales : sans barre, on ne tape pas d'onglet.
- **Aime** : le coeur, plein, est rouge vif ou rose-magenta en degrade (les deux vus sur
  le 1953) ; vide, c'est un contour blanc sur la video. On compte les pixels vifs de
  teinte magenta a rouge (300 a 20 degres, saturation et valeur fortes) : 97 % de la
  zone une fois aime, 0 % sinon, releve. L'erreur va du cote sur : une video rose vif
  derriere un coeur vide le fait prendre pour aime et l'on saute un like, alors qu'un
  coeur aime pris pour vide ferait taper, donc retirer le like.
- **Reel suivant** : le pseudo et la legende de l'auteur, du texte blanc, ne bougent pas
  tant qu'on reste sur le meme reel (0,6 % de pixels changes) alors que la video bouge ;
  ils changent au reel suivant (5,1 %). Seuil a 2,5 %, a recaler par l'essai reel.

Une fonction pure : une capture et un catalogue en entree, aucun acces a l'appareil.
"""

from __future__ import annotations

import colorsys
import io
from dataclasses import dataclass

from insta_sender.transport.modeles import Capture


@dataclass(frozen=True)
class Zone:
    """Un rectangle de la capture, bornes basses incluses et hautes exclues."""

    x0: int
    y0: int
    x1: int
    y1: int


@dataclass(frozen=True)
class CatalogueReels:
    """Ou regarder et ou toucher sur l'ecran des Reels, pour une taille de capture."""

    largeur: int
    hauteur: int
    coeur: Zone
    """L'interieur du coeur, la ou il se remplit de rouge."""
    point_coeur: tuple[int, int]
    """Ou taper pour aimer ; sous le bouton AssistiveTouch, jamais dedans."""
    barre: Zone
    """Une bande de la barre d'onglets du bas."""
    auteur: Zone
    """Le pseudo et la legende de l'auteur du reel."""
    balayage: tuple[int, int, int]
    """`x`, `y` de depart et `y` d'arrivee d'un passage au reel suivant (250 px)."""
    bandes_barre: tuple[Zone, Zone]
    """Le fond de la barre d'onglets au-dessus et au-dessous des icones."""
    point_onglet_reels: tuple[int, int]
    """Ou taper pour aller sur l'onglet Reels."""
    ecart_max_barre: float = 6.0
    """Ecart-type de luminosite au-dela duquel une bande n'est pas le fond de la barre,
    et ecart maximal entre les moyennes des deux bandes."""
    seuil_coeur_rouge: float = 0.5
    """Part de pixels rouges francs au-dela de laquelle le coeur est aime."""
    seuil_barre_sombre: float = 100.0
    """Luminosite moyenne de la barre en dessous de laquelle on est sur les Reels."""
    seuil_changement: float = 0.025
    """Part de pixels blancs changes dans la zone de l'auteur pour un reel suivant."""


CATALOGUE_REELS_750X1334 = CatalogueReels(
    largeur=750,
    hauteur=1334,
    coeur=Zone(676, 432, 705, 460),
    point_coeur=(690, 445),
    barre=Zone(0, 1290, 750, 1310),
    auteur=Zone(20, 1060, 460, 1200),
    balayage=(320, 800, 550),
    bandes_barre=(Zone(0, 1240, 750, 1250), Zone(0, 1316, 750, 1334)),
    point_onglet_reels=(225, 1285),
)
"""Releve sur le telephone 1953 le 2026-11-11 : iPhone SE, Instagram sous iOS 26.1."""


@dataclass(frozen=True)
class EcranReels:
    """Ce que la capture dit de l'ecran."""

    est_reels: bool
    coeur_aime: bool
    barre_presente: bool
    """La barre d'onglets du bas est la : un onglet est a un tap."""
    texte_auteur: tuple[bool, ...]
    """Les pixels blancs de la zone de l'auteur, un sur deux, pour comparer deux reels."""


def _rouge_franc(pixel: tuple[int, int, int]) -> bool:
    """Un pixel du coeur aime : vif, de teinte magenta a rouge."""
    teinte, saturation, valeur = colorsys.rgb_to_hsv(*(c / 255 for c in pixel))
    degres = teinte * 360
    return saturation >= 0.5 and valeur >= 0.75 and (degres >= 300 or degres <= 20)


def lire_ecran_reels(capture: Capture, catalogue: CatalogueReels) -> EcranReels:
    """Lit la capture ; leve `ValueError` si sa taille n'est pas celle du catalogue."""
    from PIL import Image

    image = Image.open(io.BytesIO(capture.donnees)).convert("RGB")
    attendu = (catalogue.largeur, catalogue.hauteur)
    for largeur, hauteur in (image.size, (capture.largeur, capture.hauteur)):
        if (largeur, hauteur) != attendu:
            raise ValueError(
                f"capture de {largeur} x {hauteur}, le catalogue attend "
                f"{catalogue.largeur} x {catalogue.hauteur}"
            )

    def lire_zone(zone: Zone, pas: int = 1) -> list[tuple[int, int, int]]:
        return [
            image.getpixel((x, y))  # type: ignore[misc]
            for x in range(zone.x0, zone.x1, pas)
            for y in range(zone.y0, zone.y1, pas)
        ]

    barre = lire_zone(catalogue.barre, 5)
    luminosite = sum(sum(p) / 3 for p in barre) / len(barre)
    coeur = lire_zone(catalogue.coeur)
    part_rouge = sum(_rouge_franc(p) for p in coeur) / len(coeur)
    texte = tuple(min(p) > 225 for p in lire_zone(catalogue.auteur, 2))
    return EcranReels(
        est_reels=luminosite < catalogue.seuil_barre_sombre,
        coeur_aime=part_rouge > catalogue.seuil_coeur_rouge,
        barre_presente=_barre_presente(
            [lire_zone(z, 3) for z in catalogue.bandes_barre], catalogue
        ),
        texte_auteur=texte,
    )


def _barre_presente(
    bandes: list[list[tuple[int, int, int]]], catalogue: CatalogueReels
) -> bool:
    """Vrai si chaque bande est unie et si toutes ont la meme teinte : le fond de la barre."""
    moyennes = []
    for pixels in bandes:
        luminosites = [sum(p) / 3 for p in pixels]
        moyenne = sum(luminosites) / len(luminosites)
        variance = sum((v - moyenne) ** 2 for v in luminosites) / len(luminosites)
        if variance**0.5 > catalogue.ecart_max_barre:
            return False
        moyennes.append(moyenne)
    return max(moyennes) - min(moyennes) <= catalogue.ecart_max_barre


def a_change_de_reel(avant: EcranReels, apres: EcranReels, catalogue: CatalogueReels) -> bool:
    """Vrai si le pseudo et la legende de l'auteur ont change entre les deux ecrans."""
    differences = sum(
        a != b for a, b in zip(avant.texte_auteur, apres.texte_auteur, strict=True)
    )
    return differences / max(1, len(avant.texte_auteur)) > catalogue.seuil_changement
