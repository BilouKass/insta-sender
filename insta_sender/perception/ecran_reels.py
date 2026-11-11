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
- **Aime** : le coeur, plein, est rouge vif, rose-magenta ou orange-rouge en degrade (les
  trois vus sur le 1953) ; vide, c'est un contour blanc sur la video. On compte les
  pixels vifs de teinte magenta a orange (300 a 40 degres, saturation et valeur
  fortes) : 97 % de la
  zone une fois aime, 0 % sinon, releve. L'erreur va du cote sur : une video rose vif
  derriere un coeur vide le fait prendre pour aime et l'on saute un like, alors qu'un
  coeur aime pris pour vide ferait taper, donc retirer le like.
- **Reel suivant** : le pseudo et la legende de l'auteur, du texte blanc, ne bougent pas
  tant qu'on reste sur le meme reel (0,6 % de pixels changes) alors que la video bouge ;
  ils changent au reel suivant (5,1 %). Recale le 2026-11-11 sur l'essai du moteur, avec
  banniere : meme reel 0,62 % au plus, reel suivant 2,16 % au moins (la banniere, fixe,
  dilue la zone). Seuil a 1,2 %. Se tromper vers « change » est sans danger : le moteur
  croit voir un nouveau reel et regarde encore le meme.
- **La colonne de droite bouge** (essai du 2026-11-11) : une banniere « Not interested /
  Interested » remonte la colonne, le coeur et l'auteur de 96 px. Les coordonnees du
  catalogue sont celles de la mise en page de reference, sans banniere ; on retrouve le
  decalage sur chaque capture en correlant le profil des pixels blancs de la colonne
  (icones commentaire, repartage, envoi, enregistrement, menu et leurs compteurs) avec
  un profil de reference, `catalogue/colonne_reels_750x1334.json`. Sur les 41 captures
  reelles : 0,83 a 0,98 sur les Reels, 0,20 au plus pour le second pic, 0,16 au plus
  sans colonne (feuille ouverte, encart « Boost reel »). La recherche se limite a
  [-130, +40] px : les icones se repetent tous les 146 px, un decalage d'une icone
  ferait taper le commentaire au lieu du coeur. Sans colonne, le coeur est introuvable.

Une fonction pure : une capture et un catalogue en entree, aucun acces a l'appareil.
"""

from __future__ import annotations

import colorsys
import io
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Final

import numpy as np

from insta_sender.transport.modeles import Capture

PROFIL_COLONNE_750X1334: Final = (
    Path(__file__).resolve().parent / "catalogue" / "colonne_reels_750x1334.json"
)


@dataclass(frozen=True)
class Zone:
    """Un rectangle de la capture, bornes basses incluses et hautes exclues."""

    x0: int
    y0: int
    x1: int
    y1: int

    def decaler(self, dy: int) -> Zone:
        """La meme zone, deplacee verticalement de `dy` pixels."""
        return Zone(self.x0, self.y0 + dy, self.x1, self.y1 + dy)

    def contient(self, x: int, y: int) -> bool:
        """Vrai si le point est dans la zone."""
        return self.x0 <= x < self.x1 and self.y0 <= y < self.y1


@dataclass(frozen=True)
class ProfilColonne:
    """Le profil de reference de la colonne de droite : pixels blancs par ligne."""

    x0: int
    x1: int
    y0: int
    """Premiere ligne du profil dans la mise en page de reference."""
    seuil_blanc: int
    """Un pixel est blanc si sa plus faible composante depasse ce seuil."""
    profil: tuple[int, ...]


def charger_profil_colonne(chemin: Path = PROFIL_COLONNE_750X1334) -> ProfilColonne:
    """Lit le profil de reference ; leve `ValueError` si sa longueur ne colle pas."""
    donnees = json.loads(chemin.read_text(encoding="utf-8"))
    profil = tuple(int(v) for v in donnees["profil"])
    if len(profil) != donnees["y1"] - donnees["y0"]:
        raise ValueError(f"{chemin.name} : {len(profil)} lignes pour y0..y1")
    return ProfilColonne(
        x0=donnees["x0"],
        x1=donnees["x1"],
        y0=donnees["y0"],
        seuil_blanc=donnees["seuil_blanc"],
        profil=profil,
    )


@dataclass(frozen=True)
class CatalogueReels:
    """Ou regarder et ou toucher sur l'ecran des Reels, pour une taille de capture."""

    largeur: int
    hauteur: int
    coeur: Zone
    """L'interieur du coeur, la ou il se remplit de rouge, dans la mise en page de
    reference ; deplace du decalage de la colonne sur chaque capture."""
    point_coeur: tuple[int, int]
    """Ou taper pour aimer, dans la mise en page de reference."""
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
    cible_coeur: Zone
    """Le bouton coeur entier, dans la mise en page de reference : la main humaine y
    tire son tap, deplace du decalage de la colonne."""
    cible_onglet_reels: Zone
    """L'icone de l'onglet Reels, ou la main humaine tire son tap."""
    zone_balayage: Zone
    """Ou un balayage peut partir et arriver : la video, hors de la colonne de droite,
    de l'en-tete et de la barre d'onglets."""
    colonne: ProfilColonne
    """Le profil de reference de la colonne de droite, pour retrouver son decalage."""
    zones_interdites: tuple[Zone, ...] = ()
    """Ou aucun geste ne part : le bouton AssistiveTouch, dont un tap ouvre le menu."""
    px_par_mm: float = 326 / 25.4
    """La densite de l'ecran, pour mettre en pixels des gestes mesures en mm."""
    decalages: tuple[int, int] = (-130, 40)
    """Les decalages cherches, bornes comprises : moins d'une icone de part et d'autre."""
    seuil_colonne: float = 0.6
    """Correlation en dessous de laquelle la colonne est introuvable."""
    ecart_max_barre: float = 6.0
    """Ecart-type de luminosite au-dela duquel une bande n'est pas le fond de la barre,
    et ecart maximal entre les moyennes des deux bandes."""
    seuil_coeur_rouge: float = 0.5
    """Part de pixels rouges francs au-dela de laquelle le coeur est aime."""
    seuil_barre_sombre: float = 100.0
    """Luminosite moyenne de la barre en dessous de laquelle on est sur les Reels."""
    seuil_changement: float = 0.012
    """Part de pixels blancs changes dans la zone de l'auteur pour un reel suivant."""

    def point_coeur_a(self, decalage: int) -> tuple[int, int]:
        """Ou taper pour aimer quand la colonne est decalee de `decalage` pixels."""
        x, y = self.point_coeur
        return x, y + decalage

    def interdit(self, x: int, y: int) -> bool:
        """Vrai si un geste en ce point tomberait dans une zone interdite."""
        return any(zone.contient(x, y) for zone in self.zones_interdites)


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
    cible_coeur=Zone(665, 420, 716, 471),
    cible_onglet_reels=Zone(197, 1262, 254, 1308),
    zone_balayage=Zone(60, 300, 640, 1120),
    colonne=charger_profil_colonne(),
    zones_interdites=(Zone(0, 735, 130, 865),),
)
"""Releve sur le telephone 1953 le 2026-11-11 : iPhone SE, Instagram sous iOS 26.1.
La zone interdite est le bouton AssistiveTouch, marge comprise. Il etait en haut a
droite (628-745 x 297-415), ou la banniere remonte le coeur ; deplace le 2026-11-11 au
bord gauche (8-122 x 742-858), ou les Reels ne demandent aucun geste."""


@dataclass(frozen=True)
class EcranReels:
    """Ce que la capture dit de l'ecran."""

    est_reels: bool
    coeur_aime: bool
    """Faux si la colonne est introuvable : sans coeur, rien a dire."""
    decalage: int | None
    """Le deplacement vertical de la colonne de droite par rapport a la reference ;
    None si elle est introuvable (feuille ouverte, encart sans colonne)."""
    barre_presente: bool
    """La barre d'onglets du bas est la : un onglet est a un tap."""
    texte_auteur: tuple[bool, ...]
    """Les pixels blancs de la zone de l'auteur, un sur deux, pour comparer deux reels."""


def _rouge_franc(pixel: tuple[int, int, int]) -> bool:
    """Un pixel du coeur aime : vif, de teinte magenta a orange.

    Instagram remplit le coeur d'un degrade qui varie : rouge vif, rose-magenta
    (242, 55, 146) et orange-rouge (254, 89, 0), vus sur le 1953 le 2026-11-11, ce
    dernier en teintes de 5 a 25 degres. Elargir la plage fait sauter un like devant
    une video orange, jamais en retirer un.
    """
    teinte, saturation, valeur = colorsys.rgb_to_hsv(*(c / 255 for c in pixel))
    degres = teinte * 360
    return saturation >= 0.5 and valeur >= 0.75 and (degres >= 300 or degres <= 40)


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
    decalage = _decalage_colonne(np.asarray(image), catalogue)
    dy = decalage or 0
    coeur = lire_zone(catalogue.coeur.decaler(dy))
    part_rouge = sum(_rouge_franc(p) for p in coeur) / len(coeur)
    texte = tuple(min(p) > 225 for p in lire_zone(catalogue.auteur.decaler(dy), 2))
    return EcranReels(
        est_reels=luminosite < catalogue.seuil_barre_sombre,
        coeur_aime=decalage is not None and part_rouge > catalogue.seuil_coeur_rouge,
        decalage=decalage,
        barre_presente=_barre_presente(
            [lire_zone(z, 3) for z in catalogue.bandes_barre], catalogue
        ),
        texte_auteur=texte,
    )


def _decalage_colonne(pixels: np.ndarray, catalogue: CatalogueReels) -> int | None:
    """Le decalage qui aligne le mieux la colonne sur sa reference, ou None.

    Correlation normalisee du nombre de pixels blancs par ligne ; le premier
    meilleur decalage l'emporte, s'il depasse le seuil.
    """
    colonne = catalogue.colonne
    blancs = (pixels[:, colonne.x0 : colonne.x1].min(axis=2) > colonne.seuil_blanc).sum(axis=1)
    reference = np.asarray(colonne.profil, dtype=float)
    reference = (reference - reference.mean()) / reference.std()
    longueur = len(reference)
    meilleur: int | None = None
    score_max = catalogue.seuil_colonne
    bas, haut = catalogue.decalages
    for decalage in range(bas, haut + 1):
        debut = colonne.y0 + decalage
        if debut < 0 or debut + longueur > len(blancs):
            continue
        fenetre = blancs[debut : debut + longueur].astype(float)
        ecart = fenetre.std()
        if ecart == 0:
            continue
        score = float(((fenetre - fenetre.mean()) / ecart * reference).mean())
        if score > score_max:
            meilleur, score_max = decalage, score
    return meilleur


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
