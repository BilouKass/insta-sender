"""Lire l'ecran du profil d'un autre compte : y sommes-nous, ou est le retour.

Releve sur le telephone 1953 le 2026-11-11 (`captures/releve_1953_t2/`, hors depot) :
un profil ouvert depuis un reel n'a PAS de barre d'onglets ; son en-tete est blanc,
avec un chevron de retour sombre en haut a gauche et le pseudo. Trois traits a la
fois, parce que chacun seul se retrouve ailleurs : l'accueil a un en-tete blanc et un
logo sombre au meme endroit, mais la barre ; les Messages ont l'en-tete, ni chevron
ni absence de barre.

Le gros bouton bleu « Follow » vers (182, 674) ne se touche jamais depuis ici :
aucun geste n'y est prevu, un test le garde.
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

_SUIVRE_ENTETE = Zone(560, 45, 728, 125)
_CIBLE_ABONNEMENTS = Zone(565, 248, 680, 310)
_COLONNE_BOUTONS = Zone(520, 240, 726, 1334)
_BANDE_ETAT = Zone(0, 2, 750, 38)
_ZONE_VISIONNEUSE = Zone(80, 160, 680, 1150)
_ZONE_GRILLE = Zone(150, 300, 620, 1250)
_ZONE_LISTE = Zone(110, 420, 470, 1250)


@dataclass(frozen=True)
class CatalogueProfil:
    """Ou regarder et ou toucher sur le profil d'un autre compte, pour une taille."""

    entete: Zone
    """La bande blanche du haut, chevron et pseudo compris."""
    chevron: Zone
    """La ou le chevron de retour est sombre."""
    cible_chevron: Zone
    """Ou la main tire son tap pour revenir en arriere."""
    bouton_suivre: Zone
    """Le bouton « Follow » : jamais touche depuis cet ecran."""
    part_blanche_entete: float = 0.8
    pixels_sombres_chevron: int = 60
    suivre_entete: Zone = _SUIVRE_ENTETE
    """Le bouton « Follow » qui apparait en haut a droite quand la grille defile."""
    cible_abonnements: Zone = _CIBLE_ABONNEMENTS
    """Le compteur « following » : il ouvre la liste des abonnements."""
    colonne_boutons: Zone = _COLONNE_BOUTONS
    """La colonne des boutons bleus « Follow » de la liste des abonnements."""
    part_bleue_colonne: float = 0.2
    """Releve : 0,37 a 0,41 sur la liste des abonnements, 0 partout ailleurs."""
    bande_etat: Zone = _BANDE_ETAT
    """La barre d'etat bleue qu'iOS dessine pendant la recopie d'ecran ; la visionneuse
    de story la cache."""
    part_bleue_etat: float = 0.4
    """Releve : 0,81 a 0,85 sur tous les ecrans, 0 dans la visionneuse de story."""
    bande_progression: tuple[int, int] = (12, 25)
    """Les lignes ou chercher la barre de progression des stories (y 19 a 20 releves)."""
    part_progression: float = 0.6
    """La part de la largeur ou une ligne se detache de ses voisines a 5 px. Releve du
    2026-11-12 sur 328 captures : 0,85 a 1,0 dans la visionneuse, 0,32 au plus partout
    ailleurs, accueil et Spotlight compris (le texte de la barre d'etat, plus bas)."""
    centres_pastilles: tuple[int, ...] = (92, 255, 420, 585)
    """Le x du centre des pastilles a la une, de gauche a droite."""
    hauteurs_pastilles: tuple[int, int] = (560, 1100)
    """Ou chercher la rangee des pastilles : elle suit la longueur de la bio."""
    anneau_pastille: tuple[int, int] = (57, 64)
    """Les rayons de l'anneau gris clair d'une pastille ; le blanc commence a 68."""
    seuil_pastille: float = 0.6
    """Releve : 0,64 a 1,0 sur les vraies pastilles (AssistiveTouch en masque une
    partie), 0,43 au plus ailleurs."""
    rayon_tap_pastille: int = 32
    """La demi-largeur de la cible d'un tap dans une pastille."""
    zone_visionneuse: Zone = _ZONE_VISIONNEUSE
    """Ou balayer pour fermer une story : ni l'en-tete, ni le bas (coeur, reponse)."""
    zone_grille: Zone = _ZONE_GRILLE
    """Ou balayer la grille d'un profil ; les boutons « Follow » sont interdits a part."""
    zone_liste: Zone = _ZONE_LISTE
    """Ou balayer la liste des abonnements : a gauche des boutons « Follow »."""


CATALOGUE_PROFIL_750X1334 = CatalogueProfil(
    entete=Zone(0, 45, 750, 140),
    chevron=Zone(38, 62, 72, 108),
    cible_chevron=Zone(30, 58, 80, 112),
    bouton_suivre=Zone(30, 640, 336, 710),
)
"""Releve sur le 1953 le 2026-11-11 : en-tete blanc a 94 %, 173 pixels sombres au chevron."""


@dataclass(frozen=True)
class EcranProfil:
    """Ce que la capture dit de l'ecran."""

    est_profil: bool
    est_abonnements: bool = False
    """La liste des abonnements d'un compte : meme en-tete qu'un profil, mais une
    colonne de boutons bleus « Follow » a droite, jamais touchee."""
    est_visionneuse: bool = False
    """La visionneuse de story : sa barre de progression en haut, ni barre d'etat bleue
    ni barre d'onglets. L'absence de barre bleue seule ne suffit pas : l'ecran d'accueil
    d'iOS n'en a pas non plus (essai du 2026-11-12)."""
    pastilles: tuple[Zone, ...] = ()
    """Les cibles de tap des pastilles a la une trouvees, de gauche a droite."""


def lire_ecran_profil(
    capture: Capture,
    catalogue: CatalogueProfil = CATALOGUE_PROFIL_750X1334,
    reels: CatalogueReels = CATALOGUE_REELS_750X1334,
) -> EcranProfil:
    """Lit la capture ; leve `ValueError` si sa taille n'est pas celle du catalogue."""
    from PIL import Image

    ecran_reels = lire_ecran_reels(capture, reels)
    pixels = np.asarray(Image.open(io.BytesIO(capture.donnees)).convert("RGB")).astype(int)
    entete = catalogue.entete
    blanc = float(
        (pixels[entete.y0 : entete.y1, entete.x0 : entete.x1].min(axis=2) > 235).mean()
    )
    chevron = catalogue.chevron
    sombres = int(
        (pixels[chevron.y0 : chevron.y1, chevron.x0 : chevron.x1].max(axis=2) < 90).sum()
    )
    en_tete_de_profil = (
        not ecran_reels.barre_presente
        and blanc >= catalogue.part_blanche_entete
        and sombres >= catalogue.pixels_sombres_chevron
    )
    colonne = _part_bleue(pixels, catalogue.colonne_boutons)
    est_abonnements = en_tete_de_profil and colonne >= catalogue.part_bleue_colonne
    est_profil = en_tete_de_profil and not est_abonnements
    return EcranProfil(
        est_profil=est_profil,
        est_abonnements=est_abonnements,
        est_visionneuse=(
            not en_tete_de_profil
            and not ecran_reels.barre_presente
            and _part_bleue(pixels, catalogue.bande_etat) < catalogue.part_bleue_etat
            and _barre_de_progression(pixels, catalogue) >= catalogue.part_progression
        ),
        pastilles=_pastilles(pixels, catalogue) if est_profil else (),
    )


def _barre_de_progression(pixels: np.ndarray, catalogue: CatalogueProfil) -> float:
    """La meilleure part de largeur ou une ligne du haut est plus claire que ses
    voisines a 5 px : la barre de progression d'une story, vue ou a voir."""
    luminosite = pixels.astype(float).mean(axis=2)
    haut, bas = catalogue.bande_progression
    largeur = slice(24, pixels.shape[1] - 24)
    meilleure = 0.0
    for y in range(haut, bas):
        voisines = (luminosite[y - 5, largeur] + luminosite[y + 5, largeur]) / 2
        meilleure = max(meilleure, float((luminosite[y, largeur] - voisines >= 12).mean()))
    return meilleure


def _part_bleue(pixels: np.ndarray, zone: Zone) -> float:
    """La part des pixels d'un bleu franc dans la zone : boutons, barre d'etat."""
    region = pixels[zone.y0 : zone.y1, zone.x0 : zone.x1]
    rouge, vert, bleu = region[..., 0], region[..., 1], region[..., 2]
    return float(((bleu > 180) & (bleu - rouge > 90) & (bleu - vert > 60)).mean())


def _pastilles(pixels: np.ndarray, catalogue: CatalogueProfil) -> tuple[Zone, ...]:
    """Les pastilles a la une : un anneau gris clair, du blanc juste au-dela.

    Pour chaque colonne de pastille, la meilleure hauteur de la fenetre ; retenue si
    l'anneau se voit sur assez de sa circonference.
    """
    angles = np.linspace(0, 2 * np.pi, 72, endpoint=False)
    hauteur, largeur = pixels.shape[:2]

    def autour(xc: int, yc: int, rayon: int) -> np.ndarray:
        xs = np.rint(xc + rayon * np.cos(angles)).astype(int).clip(0, largeur - 1)
        ys = np.rint(yc + rayon * np.sin(angles)).astype(int).clip(0, hauteur - 1)
        return np.asarray(pixels[ys, xs])

    def score(xc: int, yc: int) -> float:
        bas, haut = catalogue.anneau_pastille
        gris = [
            (p.min(axis=1) >= 170) & (p.max(axis=1) <= 238)
            for p in (autour(xc, yc, r) for r in range(bas, haut))
        ]
        blanc = [autour(xc, yc, r).min(axis=1) > 240 for r in (68, 70)]
        return float((np.any(gris, axis=0) & np.all(blanc, axis=0)).mean())

    trouvees = []
    debut, fin = catalogue.hauteurs_pastilles
    demi = catalogue.rayon_tap_pastille
    for xc in catalogue.centres_pastilles:
        meilleur, yc = max((score(xc, y), y) for y in range(debut, fin, 2))
        if meilleur >= catalogue.seuil_pastille:
            trouvees.append(Zone(xc - demi, yc - demi, xc + demi, yc + demi))
    return tuple(trouvees)
