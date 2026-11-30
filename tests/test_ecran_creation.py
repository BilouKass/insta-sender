"""La creation d'une story : cookies, camera, selecteur, editeur, profil, post propre.

Releve du 2026-11-30 sur le 1953 (`captures/releve_publication/`, hors depot), avec une
image neutre deposee par ALI dans la galerie. Rien n'a ete publie. Sans le releve, les
tests sur captures reelles sont sautes ; les tests synthetiques tournent toujours.
"""

from __future__ import annotations

import io
from pathlib import Path

import pytest
from PIL import Image, ImageDraw

from insta_sender.perception.ecran_creation import (
    CATALOGUE_CREATION_750X1334,
    ecart_vignettes,
    lire_ecran_creation,
    vignette_du_fichier,
)
from insta_sender.transport.modeles import Capture

RELEVE = Path(__file__).resolve().parent.parent / "captures" / "releve_publication"

ATTENDUS = {
    "00_depart.jpg": set(),
    "01_instagram_ouvert.jpg": {"est_cookies"},
    "02_apres_cookies.jpg": set(),
    "03_creation_ouverte.jpg": {"est_camera"},
    "04_story_galerie.jpg": {"est_selecteur_story"},
    "05_story_editeur.jpg": {"est_editeur_story"},
    "06_story_abandon.jpg": {"est_selecteur_story"},
    "07_retour_camera.jpg": {"est_camera"},
    "08_post_galerie.jpg": {"est_selecteur_post"},
    "20_apres_essai.jpg": {"est_selecteur_post"},
    "11_post_quitte.jpg": set(),
    "12_profil.jpg": {"est_profil"},
    "13_profil_post_ouvert.jpg": {"est_post_propre"},
    "14_retour_profil.jpg": {"est_profil"},
    "15_instagram_ferme.jpg": set(),
    "16_pendant_retrait.jpg": set(),
}
ECRANS = (
    "est_cookies",
    "est_selecteur_post",
    "est_camera",
    "est_selecteur_story",
    "est_editeur_story",
    "est_profil",
    "est_post_propre",
)


def _capture(chemin: Path) -> Capture:
    return Capture(chemin.read_bytes(), 750, 1334, 0.0)


def _jpeg(image: Image.Image) -> Capture:
    tampon = io.BytesIO()
    image.save(tampon, format="JPEG", quality=90)
    return Capture(tampon.getvalue(), 750, 1334, 0.0)


@pytest.mark.skipif(not RELEVE.is_dir(), reason="releve du 2026-11-30 absent")
@pytest.mark.parametrize(("nom", "attendus"), sorted(ATTENDUS.items()))
def test_chaque_ecran_du_releve_est_reconnu_et_lui_seul(nom: str, attendus: set[str]) -> None:
    ecran = lire_ecran_creation(_capture(RELEVE / nom))
    assert {e for e in ECRANS if getattr(ecran, e)} == attendus


@pytest.mark.skipif(not RELEVE.is_dir(), reason="releve du 2026-11-30 absent")
def test_le_media_depose_se_reconnait_dans_la_case_la_plus_recente() -> None:
    ecran = lire_ecran_creation(_capture(RELEVE / "04_story_galerie.jpg"))
    assert ecran.vignette_recente is not None
    neutre = vignette_du_fichier(
        (RELEVE / "medias" / "neutre_a.jpg").read_bytes(),
        CATALOGUE_CREATION_750X1334.case_recente,
    )
    assert ecart_vignettes(neutre, ecran.vignette_recente) < 5


def camera_synthetique() -> Capture:
    """Un ecran noir, le declencheur blanc, la barre des modes."""
    image = Image.new("RGB", (750, 1334), (0, 0, 0))
    dessin = ImageDraw.Draw(image)
    dessin.ellipse((300, 1062, 450, 1212), fill=(210, 210, 210))
    dessin.rectangle((33, 1245, 99, 1310), fill=(200, 190, 175))
    return _jpeg(image)


def editeur_synthetique(fond: tuple[int, int, int]) -> Capture:
    """Un media en plein ecran, la pilule sombre « Your story », la fleche bleue."""
    image = Image.new("RGB", (750, 1334), fond)
    dessin = ImageDraw.Draw(image)
    dessin.rounded_rectangle((20, 1228, 320, 1310), radius=40, fill=(60, 60, 60))
    dessin.ellipse((640, 1227, 726, 1313), fill=(70, 90, 240))
    return _jpeg(image)


def test_la_camera_se_reconnait_a_son_declencheur() -> None:
    ecran = lire_ecran_creation(camera_synthetique())
    assert ecran.est_camera and ecran.dans_la_creation
    assert not ecran.est_editeur_story and not ecran.est_selecteur_story


@pytest.mark.parametrize("fond", [(214, 204, 190), (30, 30, 30), (240, 240, 240)])
def test_l_editeur_se_reconnait_quel_que_soit_le_media(fond: tuple[int, int, int]) -> None:
    ecran = lire_ecran_creation(editeur_synthetique(fond))
    assert ecran.est_editeur_story and not ecran.est_camera


def test_un_ecran_blanc_n_est_rien() -> None:
    ecran = lire_ecran_creation(_jpeg(Image.new("RGB", (750, 1334), (255, 255, 255))))
    assert not any(getattr(ecran, e) for e in ECRANS)
    assert not ecran.dans_la_creation


def test_une_capture_d_une_autre_taille_est_refusee() -> None:
    tampon = io.BytesIO()
    Image.new("RGB", (100, 100)).save(tampon, format="JPEG")
    with pytest.raises(ValueError, match="catalogue attend"):
        lire_ecran_creation(Capture(tampon.getvalue(), 100, 100, 0.0))


def test_la_vignette_d_un_fichier_se_recadre_au_centre() -> None:
    # Une image large, sombre a gauche et a droite, claire au centre : la case la rogne
    # au centre et n'en garde que la partie claire.
    image = Image.new("RGB", (2000, 1000), (0, 0, 0))
    ImageDraw.Draw(image).rectangle((700, 0, 1300, 1000), fill=(250, 250, 250))
    tampon = io.BytesIO()
    image.save(tampon, format="JPEG")
    vignette = vignette_du_fichier(tampon.getvalue(), CATALOGUE_CREATION_750X1334.case_recente)
    assert min(vignette) > 200


def test_les_boutons_qui_publient_sont_dans_les_zones_interdites() -> None:
    cat = CATALOGUE_CREATION_750X1334
    for x, y in ((170, 1270), (480, 1270), (683, 1270)):  # Your story, Close Friends, fleche
        assert any(z.x0 <= x < z.x1 and z.y0 <= y < z.y1 for z in cat.interdits_editeur)
    for x, y in ((375, 1137), (581, 1277)):  # declencheur, LIVE
        assert any(z.x0 <= x < z.x1 and z.y0 <= y < z.y1 for z in cat.interdits_camera)
    assert any(
        z.x0 <= 620 < z.x1 and z.y0 <= 1302 < z.y1 for z in cat.interdits_post_propre
    )  # Boost post
