"""L'ecran du profil d'un autre compte : en-tete blanc, chevron sombre, pas de barre.

Images dessinees pour les regles ; le releve du 1953 du 2026-11-11 s'il est present
(`captures/releve_1953_t2/`, hors depot).
"""

from __future__ import annotations

import io
from pathlib import Path

import pytest
from PIL import Image, ImageDraw

from insta_sender.perception.ecran_profil import CATALOGUE_PROFIL_750X1334, lire_ecran_profil
from insta_sender.transport.modeles import Capture

CATALOGUE = CATALOGUE_PROFIL_750X1334
RELEVE = Path(__file__).resolve().parent.parent / "captures"


def profil_synthetique(*, barre: bool = False, chevron: bool = True) -> Capture:
    """Un profil dessine : en-tete blanc, chevron sombre, grille ; barre en option."""
    image = Image.new("RGB", (750, 1334), (250, 250, 252))
    dessin = ImageDraw.Draw(image)
    if chevron:
        dessin.line((66, 66, 44, 85), fill=(15, 15, 15), width=6)
        dessin.line((44, 85, 66, 104), fill=(15, 15, 15), width=6)
    dessin.rectangle((100, 70, 250, 100), fill=(20, 20, 20))  # le pseudo
    dessin.rectangle((30, 640, 336, 710), fill=(70, 90, 240))  # « Follow »
    for x in range(0, 750, 250):  # la grille de publications
        dessin.rectangle((x, 820, x + 245, 1334), fill=(120 + x // 10, 90, 100))
    if barre:
        dessin.rectangle((0, 1240, 750, 1334), fill=(252, 252, 252))
        for x in (75, 225, 375, 525, 675):
            dessin.rectangle((x - 18, 1268, x + 18, 1304), fill=(20, 20, 22))
    tampon = io.BytesIO()
    image.save(tampon, format="JPEG", quality=90)
    return Capture(tampon.getvalue(), 750, 1334, 0.0)


def test_un_profil_se_reconnait() -> None:
    assert lire_ecran_profil(profil_synthetique()).est_profil


def test_avec_la_barre_d_onglets_ce_n_est_pas_un_profil_ouvert_depuis_un_reel() -> None:
    assert not lire_ecran_profil(profil_synthetique(barre=True)).est_profil


def test_sans_chevron_ce_n_est_pas_un_profil() -> None:
    assert not lire_ecran_profil(profil_synthetique(chevron=False)).est_profil


def test_le_retour_et_le_bouton_suivre_sont_loin_l_un_de_l_autre() -> None:
    cible, suivre = CATALOGUE.cible_chevron, CATALOGUE.bouton_suivre
    assert cible.y1 + 400 < suivre.y0


@pytest.mark.skipif(not (RELEVE / "releve_1953_t2").is_dir(), reason="releve T2 absent")
def test_seul_le_profil_releve_est_un_profil() -> None:
    profils = [
        chemin.relative_to(RELEVE).as_posix()
        for chemin in sorted(RELEVE.glob("**/*.jpg"))
        if lire_ecran_profil(Capture(chemin.read_bytes(), 750, 1334, 0.0)).est_profil
    ]
    assert profils == ["releve_1953_t2/2_profil_autre.jpg"]
