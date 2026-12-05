"""Lire les ecrans de la recherche d'Instagram : Explorer, champ actif, resultats, visionneuse.

Recherche thematique, etape R3 (2026-11-14). Releve sur le 1953 (iPhone SE 750 x 1334,
mode clair), `captures/releve_1953_recherche/`, hors depot : l'onglet Recherche, le champ
tape, la page de resultats apres Entree, un resultat ouvert, un reel ouvert depuis
Explorer, et les retours.

- **Explorer** (l'onglet) : barre d'onglets claire, accueil vide (0,26 de pixels sombres,
  0,61 sur le fil), loupe en gras (0,30 a 0,33 contre 0,20 a 0,21 ailleurs) et un signet en
  haut a droite (0,29 ; 0,06 au plus sur les autres ecrans de la recherche). Le champ
  « Search with Meta AI » est une pilule grise qui part de x 35.
- **Champ actif** : la barre est toujours la, mais un chevron de retour pousse la pilule a
  droite : son bord gauche (x 40 a 80, y 52 a 62) devient blanc (254, contre 243 sur
  Explorer), et le signet disparait. Le clavier ne s'affiche pas : ALI tape comme un
  clavier externe, sans correction automatique (« #jeeplife » arrive tel quel).
- **Resultats** (apres Entree) : plus de barre d'onglets (un champ « Ask a follow up » de
  Meta AI la recouvre : zone interdite), le chevron, la pilule decalee, des puces « For
  you, Profiles, Audio, Tags », un resume de Meta AI, puis une grille de deux colonnes.
- **Visionneuse** : un resultat ouvert s'affiche en plein ecran sur fond noir (bande y 130
  a 200 noire), defile verticalement, colonne de droite a son propre profil
  (`catalogue/colonne_visionneuse_750x1334.json`, coeur centre en y 711).
- **Reel plein ecran** : un reel ouvert depuis Explorer garde la mise en page des Reels,
  sans barre, colonne decalee de +98 px (correlation 0,61) : le catalogue des Reels,
  fenetre de decalage elargie.

Deux retours par le chevron (x 35 a 80, y 68 a 112) ramenent d'une visionneuse a Explorer.

- **Resultat ouvert, par son chevron** (2026-11-18) : une pub ouverte depuis la recherche
  n'a ni compteurs ni signet, sa colonne ne se reconnait pas, et l'on restait bloque sans
  barre d'onglets. Le chevron blanc de retour, lui, ne change pas : son masque
  (`catalogue/chevron_ouvert_750x1334.json`) colle a 0,73 et plus sur les resultats
  ouverts, a 0,2 au plus sur les 298 autres captures sans barre (stories, profils,
  feuilles).

Une fonction pure : une capture et un catalogue en entree, aucun acces a l'appareil.
"""

from __future__ import annotations

import io
import json
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Final

import numpy as np

from insta_sender.perception.ecran_reels import (
    CATALOGUE_REELS_750X1334,
    CatalogueReels,
    charger_profil_colonne,
    lire_ecran_reels,
)
from insta_sender.perception.geometrie import Zone
from insta_sender.transport.modeles import Capture

PROFIL_VISIONNEUSE_750X1334: Final = (
    Path(__file__).resolve().parent / "catalogue" / "colonne_visionneuse_750x1334.json"
)
CHEVRON_OUVERT_750X1334: Final = (
    Path(__file__).resolve().parent / "catalogue" / "chevron_ouvert_750x1334.json"
)

CATALOGUE_VISIONNEUSE_750X1334 = replace(
    CATALOGUE_REELS_750X1334,
    coeur=Zone(676, 698, 705, 726),
    point_coeur=(690, 711),
    cible_coeur=Zone(665, 686, 716, 737),
    # Le signet : x 670 a 708, y 1169 a 1213 (releve du 2026-11-14, capture 06).
    cible_signet=Zone(664, 1162, 716, 1220),
    interieur_signet=Zone(680, 1179, 698, 1202),
    colonne=charger_profil_colonne(PROFIL_VISIONNEUSE_750X1334),
    # La colonne ne bouge pas (decalage -2 a 0 sur dix captures de deux jours), mais une
    # photo claire derriere les icones fait tomber la correlation a 0,58 (essai du
    # 2026-11-14) ; le second pic ne depasse jamais 0,25.
    decalages=(-30, 30),
    seuil_colonne=0.45,
    # Son profil, plus court, n'a ni le menu ni les bandes des compteurs de celui des
    # Reels : la colonne reste rigide, le coeur la suit.
    compteurs=(),
    lignes_coeur=None,
    fin_sans_menu=None,
    # Le pseudo (y 1163) et la legende ; + 60 au plus reste dans l'ecran.
    auteur=Zone(20, 1130, 460, 1270),
    fenetre_pseudo=Zone(20, 1120, 400, 1230),
    zone_balayage=Zone(140, 300, 600, 1050),
)
"""La visionneuse d'un resultat de recherche : sa colonne, son coeur, son auteur."""

CATALOGUE_REEL_PLEIN_ECRAN_750X1334 = replace(
    CATALOGUE_REELS_750X1334,
    # +98 releve ; + 130 au plus garde la zone de l'auteur dans l'ecran. Le decalage est
    # celui du bas de la colonne (le menu, y 1255 a +98) ; le coeur descend de 51 px par
    # compteur absent (kandycars_uae, 2026-11-16 : +200).
    decalages=(-40, 130),
    zone_balayage=Zone(140, 300, 600, 1050),
)
"""Un reel ouvert depuis Explorer : les Reels sans barre, colonne plus basse."""


@dataclass(frozen=True, kw_only=True)
class CatalogueRecherche:
    """Ou regarder et ou toucher dans la recherche, pour une taille de capture."""

    largeur: int = 750
    hauteur: int = 1334
    icone_accueil: Zone
    part_accueil_max: float = 0.45
    """Au-dessus, l'accueil est plein : c'est le fil, pas la recherche."""
    icone_loupe: Zone
    part_loupe: float = 0.27
    """La loupe en gras de l'onglet actif : 0,30 a 0,33 releves, 0,21 au plus ailleurs."""
    signet: Zone
    part_signet: float = 0.18
    bord_pilule: Zone
    seuil_bord_blanc: float = 249.0
    """Le bord gauche de la pilule est blanc quand le chevron la pousse (254 contre 243)."""
    bande_noire: Zone
    seuil_noir: float = 30.0
    """La visionneuse est sur fond noir (0 releve), les autres ecrans clairs (185 et plus)."""
    cible_onglet: Zone
    cible_champ: Zone
    """La pilule d'Explorer, loin de son icone et du signet."""
    cible_chevron: Zone
    part_chevron: float = 0.05
    """Le chevron sombre des resultats : 0,09 a 0,11 releves, 0 sur une feuille de menu
    blanche, qui passait sinon pour une page de resultats."""
    zone_grille: Zone
    """Ou balayer une grille de resultats : sous les puces et le resume, au-dessus du
    champ « Ask a follow up »."""
    cible_vignette: Zone
    """Ou ouvrir un resultat : la colonne de droite de la grille, loin d'AssistiveTouch."""
    seuil_chevron_ouvert: float = 0.5
    """Accord avec le chevron de reference au-dela duquel un resultat est ouvert : 0,73
    et plus releves, 0,2 au plus ailleurs."""


CATALOGUE_RECHERCHE_750X1334 = CatalogueRecherche(
    icone_accueil=Zone(52, 1262, 98, 1306),
    icone_loupe=Zone(502, 1262, 548, 1306),
    signet=Zone(676, 68, 714, 110),
    bord_pilule=Zone(40, 52, 80, 62),
    bande_noire=Zone(0, 130, 750, 200),
    cible_onglet=Zone(502, 1262, 548, 1306),
    cible_champ=Zone(180, 64, 520, 112),
    cible_chevron=Zone(35, 68, 80, 112),
    zone_grille=Zone(150, 460, 600, 1150),
    cible_vignette=Zone(430, 540, 700, 1150),
)
"""Releve sur le telephone 1953 le 2026-11-14 : iPhone SE, Instagram sous iOS 26.1."""


@dataclass(frozen=True)
class EcranRecherche:
    """Ce que la capture dit de la recherche."""

    barre_presente: bool
    est_explorer: bool
    est_champ_actif: bool
    est_resultats: bool
    est_visionneuse: bool
    """Un ecran sans barre sur fond noir : un resultat ouvert, ou autre chose de sombre
    (le centre de notifications) ; la colonne de droite tranche, voir l'executant."""
    resultat_ouvert: bool = False
    """Sans barre, le chevron blanc de retour en haut a gauche : un resultat ouvert depuis
    la recherche, colonne lisible ou non. Un tap sur le chevron y ramene aux resultats."""

    @property
    def dans_la_recherche(self) -> bool:
        """Un des ecrans de la recherche, d'ou le chevron ramene vers Explorer."""
        return self.est_explorer or self.est_champ_actif or self.est_resultats


def lire_ecran_recherche(
    capture: Capture,
    catalogue: CatalogueRecherche = CATALOGUE_RECHERCHE_750X1334,
    reels: CatalogueReels = CATALOGUE_REELS_750X1334,
) -> EcranRecherche:
    """Lit la capture ; leve `ValueError` si sa taille n'est pas celle du catalogue."""
    from PIL import Image

    barre = lire_ecran_reels(capture, reels).barre_presente
    image = Image.open(io.BytesIO(capture.donnees)).convert("L")
    if image.size != (catalogue.largeur, catalogue.hauteur):
        raise ValueError(
            f"capture de {image.size[0]} x {image.size[1]}, le catalogue attend "
            f"{catalogue.largeur} x {catalogue.hauteur}"
        )
    gris = np.asarray(image).astype(float)

    def part_sombre(zone: Zone) -> float:
        return float((gris[zone.y0 : zone.y1, zone.x0 : zone.x1] < 100).mean())

    def moyenne(zone: Zone) -> float:
        return float(gris[zone.y0 : zone.y1, zone.x0 : zone.x1].mean())

    loupe = part_sombre(catalogue.icone_loupe) >= catalogue.part_loupe
    accueil_vide = part_sombre(catalogue.icone_accueil) <= catalogue.part_accueil_max
    pilule_poussee = moyenne(catalogue.bord_pilule) >= catalogue.seuil_bord_blanc
    noire = moyenne(catalogue.bande_noire) < catalogue.seuil_noir
    chevron = part_sombre(catalogue.cible_chevron) >= catalogue.part_chevron
    onglet = barre and loupe and accueil_vide
    accord = _accord_chevron(gris, CHEVRON_OUVERT) if not barre else 0.0
    ouvert = accord >= catalogue.seuil_chevron_ouvert
    return EcranRecherche(
        barre_presente=barre,
        # Le signet d'Explorer est sous AssistiveTouch depuis le 2026-11-15 : la pilule
        # seule tranche (243 sur Explorer, 254 quand le chevron la pousse).
        est_explorer=onglet and not pilule_poussee,
        est_champ_actif=onglet and pilule_poussee,
        est_resultats=not barre and pilule_poussee and not noire and chevron,
        est_visionneuse=not barre and noire,
        resultat_ouvert=ouvert,
    )


@dataclass(frozen=True)
class MasqueChevron:
    """Le chevron blanc de retour d'un resultat ouvert, et ou il se trouve."""

    zone: Zone
    seuil_blanc: int
    masque: tuple[tuple[bool, ...], ...]


def charger_chevron(chemin: Path = CHEVRON_OUVERT_750X1334) -> MasqueChevron:
    """Lit le masque de reference ; leve `ValueError` si sa taille ne colle pas."""
    donnees = json.loads(chemin.read_text(encoding="utf-8"))
    zone = Zone(donnees["x0"], donnees["y0"], donnees["x1"], donnees["y1"])
    masque = tuple(tuple(c == "#" for c in ligne) for ligne in donnees["masque"])
    largeur = zone.x1 - zone.x0
    if len(masque) != zone.y1 - zone.y0 or any(len(ligne) != largeur for ligne in masque):
        raise ValueError(f"{chemin.name} : masque de taille inattendue")
    return MasqueChevron(zone=zone, seuil_blanc=donnees["seuil_blanc"], masque=masque)


CHEVRON_OUVERT = charger_chevron()


def _accord_chevron(gris: np.ndarray, chevron: MasqueChevron, glissement: int = 2) -> float:
    """L'accord (intersection sur union) du blanc lu avec le chevron de reference, au
    meilleur glissement de `glissement` px dans chaque sens."""
    reference = np.asarray(chevron.masque)
    zone = chevron.zone
    meilleur = 0.0
    for dy in range(-glissement, glissement + 1):
        for dx in range(-glissement, glissement + 1):
            y0, x0 = zone.y0 + dy, zone.x0 + dx
            if y0 < 0 or x0 < 0:
                continue
            lu = gris[y0 : y0 + reference.shape[0], x0 : x0 + reference.shape[1]]
            if lu.shape != reference.shape:
                continue
            blanc = lu > chevron.seuil_blanc
            union = int((blanc | reference).sum())
            if union:
                meilleur = max(meilleur, int((blanc & reference).sum()) / union)
    return meilleur
