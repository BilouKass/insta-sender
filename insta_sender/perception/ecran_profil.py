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
    Zone,
    lire_ecran_reels,
)
from insta_sender.transport.modeles import Capture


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
    return EcranProfil(
        est_profil=(
            not ecran_reels.barre_presente
            and blanc >= catalogue.part_blanche_entete
            and sombres >= catalogue.pixels_sombres_chevron
        )
    )
