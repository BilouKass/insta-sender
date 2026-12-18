"""Retrouver AssistiveTouch a sa forme, et y placer la zone interdite (2026-12-11).

Le bouton avait quitte son coin pour (686, 1060) sans que le code le sache : un tap d'une
session y aurait ouvert son menu.
"""

from __future__ import annotations

import io
from pathlib import Path

import pytest
from PIL import Image, ImageDraw

from insta_sender.action.reel import Catalogues, ExecutantReel
from insta_sender.perception.assistive import PAS_PROFIL, PROFIL, reperer, zone_du_bouton
from insta_sender.transport.modeles import Capture, Tap
from tests.test_ecran_reels import CATALOGUE, capture_synthetique
from tests.test_executant_reel import Horloge, _appareil

RELEVE = Path(__file__).resolve().parent.parent / "captures/releve_statut_compte/20261211"


def avec_bouton(y: int | None, x: int = 686, sombre: float = 1.0) -> Capture:
    """Un ecran des Reels avec le bouton en (x, y) ; `sombre` palit ses gris."""
    image = Image.open(io.BytesIO(capture_synthetique().donnees)).convert("RGB")
    if y is not None:
        dessin = ImageDraw.Draw(image)
        for rang in reversed(range(len(PROFIL))):
            rayon, gris = (rang + 1) * PAS_PROFIL, round(PROFIL[rang] * sombre)
            dessin.ellipse((x - rayon, y - rayon, x + rayon, y + rayon), fill=(gris,) * 3)
    tampon = io.BytesIO()
    image.save(tampon, format="JPEG", quality=92)
    return Capture(tampon.getvalue(), 750, 1334, 0.0)


@pytest.mark.parametrize("sombre", [1.0, 0.45])
@pytest.mark.parametrize("y", [64, 504, 1060])
def test_le_bouton_se_retrouve_au_bord_droit_meme_pali(y: int, sombre: float) -> None:
    zone = reperer(avec_bouton(y, sombre=sombre))
    assert zone is not None and zone.x0 == 610
    assert abs(zone.y1 - zone_du_bouton(y).y1) <= 4


def test_le_bouton_se_retrouve_au_bord_gauche() -> None:
    zone = reperer(avec_bouton(800, x=64))
    assert zone is not None and zone.x0 == 0 and zone.contient(64, 800)


def test_sans_bouton_ou_capture_illisible_rien() -> None:
    assert reperer(avec_bouton(None)) is None
    assert reperer(Capture(b"pas une image", 750, 1334, 0.0)) is None


@pytest.mark.skipif(not RELEVE.is_dir(), reason="captures absentes")
def test_sur_le_releve_le_bouton_est_en_bas_a_droite() -> None:
    for nom in ("03_instagram", "04_profil", "07_menu_charge", "11_avant_fermeture"):
        zone = reperer(Capture((RELEVE / f"{nom}.jpg").read_bytes(), 750, 1334, 0.0))
        assert zone is not None and zone.contient(686, 1060), nom


def _executant(*captures: Capture) -> ExecutantReel:
    horloge = Horloge()
    return ExecutantReel(
        _appareil(*captures),
        Catalogues(reels=CATALOGUE),
        attendre=horloge.attendre,
        horloge=horloge,
    )


def test_deux_captures_de_suite_deplacent_la_zone_interdite() -> None:
    executant = _executant(avec_bouton(1060), avec_bouton(1060))
    pilote = executant._p
    assert not pilote.interdit(Tap(686, 1060))
    pilote.capturer()
    assert not pilote.interdit(Tap(686, 1060)), "une seule capture ne suffit pas"
    pilote.capturer()
    assert pilote.interdit(Tap(686, 1060))
    assert not pilote.interdit(Tap(694, 91)), "le coin est libere"


def test_tant_qu_il_ne_se_voit_pas_la_zone_du_catalogue_reste() -> None:
    sans, bas, milieu = avec_bouton(None), avec_bouton(1060), avec_bouton(504)
    executant = _executant(sans, bas, sans, bas, milieu)
    for _ in range(5):
        executant._p.capturer()
    assert executant._p.interdit(Tap(694, 91))
    assert not executant._p.interdit(Tap(686, 1060))


def test_la_zone_d_un_executant_ne_passe_pas_au_suivant() -> None:
    catalogues = Catalogues(reels=CATALOGUE)
    premier = ExecutantReel(_appareil(avec_bouton(1060)), catalogues)
    premier._p.capturer()
    premier._p.capturer()
    assert premier._p.interdit(Tap(686, 1060))
    assert catalogues.reels.zones_interdites == CATALOGUE.zones_interdites
