"""La creation d'un post, et la place d'AssistiveTouch apres un glissement.

Releve du 2026-11-30 sur le 1953 (`captures/releve_publication/`, hors depot), avec une
capture d'ecran deposee par ALI dans la galerie. Rien n'a ete publie. Sans le releve,
les tests sur captures reelles sont sautes ; les tests synthetiques tournent toujours.
"""

from __future__ import annotations

import io
from pathlib import Path

import pytest
from PIL import Image, ImageDraw

from insta_sender.perception import assistive
from insta_sender.perception.ecran_post import (
    CATALOGUE_POST_750X1334,
    RESSEMBLANCE_MIN,
    grille_du_fichier,
    lire_ecran_post,
    ressemblance,
)
from insta_sender.transport.modeles import Capture

RELEVE = Path(__file__).resolve().parent.parent / "captures" / "releve_publication"
releve = pytest.mark.skipif(not RELEVE.is_dir(), reason="releve du 2026-11-30 absent")

ECRANS = (
    "est_selecteur",
    "suivant_visible",
    "est_editeur",
    "est_legende",
    "audio_propose",
    "est_saisie",
    "est_feuille_musique",
    "est_abandon",
)
ATTENDUS = {
    "02_apres_cookies.jpg": set(),
    "03_creation_ouverte.jpg": set(),
    "04_story_galerie.jpg": set(),
    "05_story_editeur.jpg": set(),
    "08_post_galerie.jpg": {"est_selecteur"},  # « Next » sous AssistiveTouch
    "12_profil.jpg": set(),
    "15_instagram_ferme.jpg": set(),
    "32_creation.jpg": set(),
    "33_new_post.jpg": {"est_selecteur", "suivant_visible"},
    "34_post_edition.jpg": {"est_editeur"},
    "35_post_legende.jpg": {"est_legende", "audio_propose"},
    "36_post_legende_saisie.jpg": {"est_saisie"},
    "37_post_legende_ok.jpg": {"est_legende", "audio_propose"},
    "38_post_musique.jpg": {"est_feuille_musique"},
    "39_post_avec_musique.jpg": {"est_legende"},
    "40_retour_1.jpg": {"est_editeur"},
    "41_retour_2.jpg": {"est_abandon"},
    "42_retour_3.jpg": {"est_selecteur", "suivant_visible"},
    "43_retour_4.jpg": set(),
    "44_post_propre.jpg": set(),
    # Essai a blanc du 2026-11-30 : le fondu apres « Discard », puis « New post » avec
    # la barre d'etat, bouton AssistiveTouch revenu sur « Next ».
    "50_transition_discard.jpg": set(),
    "51_new_post_bouton_au_coin.jpg": {"est_selecteur"},
}


def _capture(nom: str) -> Capture:
    return Capture((RELEVE / nom).read_bytes(), 750, 1334, 0.0)


def _jpeg(image: Image.Image) -> Capture:
    tampon = io.BytesIO()
    image.save(tampon, format="JPEG", quality=90)
    return Capture(tampon.getvalue(), 750, 1334, 0.0)


@releve
@pytest.mark.parametrize(("nom", "attendus"), sorted(ATTENDUS.items()))
def test_chaque_ecran_du_releve_est_reconnu_et_lui_seul(nom: str, attendus: set[str]) -> None:
    ecran = lire_ecran_post(_capture(nom))
    assert {e for e in ECRANS if getattr(ecran, e)} == attendus


@releve
def test_l_en_tete_de_new_post_se_lit_avec_ou_sans_barre_d_etat() -> None:
    assert lire_ecran_post(_capture("33_new_post.jpg")).decalage == 0
    assert lire_ecran_post(_capture("42_retour_3.jpg")).decalage == 40


@releve
def test_le_media_depose_se_reconnait_sous_le_voile_de_la_selection() -> None:
    attendue = grille_du_fichier(
        (RELEVE / "medias" / "capture_post_1.jpg").read_bytes(),
        CATALOGUE_POST_750X1334.case_recente,
    )
    for nom in ("33_new_post.jpg", "42_retour_3.jpg"):
        grille = lire_ecran_post(_capture(nom)).grille_recente
        assert grille is not None and ressemblance(attendue, grille) >= RESSEMBLANCE_MIN
    autre = grille_du_fichier(
        (RELEVE / "medias" / "neutre_a.jpg").read_bytes(), CATALOGUE_POST_750X1334.case_recente
    )
    grille = lire_ecran_post(_capture("33_new_post.jpg")).grille_recente
    assert grille is not None and ressemblance(autre, grille) < RESSEMBLANCE_MIN


def test_un_media_uniforme_ne_ressemble_a_rien() -> None:
    assert ressemblance((128.0,) * 64, tuple(float(i) for i in range(64))) == 0.0


def test_les_boutons_qui_publient_ou_gardent_sont_dans_les_zones_interdites() -> None:
    cat = CATALOGUE_POST_750X1334
    assert any(z.contient(375, 1264) for z in cat.interdits_legende)  # Share
    assert any(z.contient(375, 1122) for z in cat.interdits_abandon)  # Save draft
    assert any(z.contient(696, 1277) for z in cat.interdits_selecteur)  # LIVE
    for x, y in ((375, 1137), (581, 1277)):  # declencheur, LIVE de la camera
        assert any(z.contient(x, y) for z in cat.interdits_camera)
    assert not any(z.contient(257, 1277) for z in cat.interdits_camera)  # POST


def test_une_capture_d_une_autre_taille_est_refusee() -> None:
    tampon = io.BytesIO()
    Image.new("RGB", (100, 100)).save(tampon, format="JPEG")
    with pytest.raises(ValueError, match="catalogue attend"):
        lire_ecran_post(Capture(tampon.getvalue(), 100, 100, 0.0))


# -- AssistiveTouch --------------------------------------------------------------


def _ecran_avec_bouton(y: int) -> Image.Image:
    """Un ecran immobile, des bandes grises, et un bouton sombre au bord droit en `y`."""
    image = Image.new("RGB", (750, 1334), (240, 240, 240))
    dessin = ImageDraw.Draw(image)
    for haut in range(0, 1334, 90):
        dessin.rectangle((20, haut, 600, haut + 40), fill=(120, 120, 120))
    dessin.rounded_rectangle((628, y - 59, 745, y + 59), radius=25, fill=(70, 70, 70))
    dessin.ellipse((656, y - 30, 716, y + 30), fill=(250, 250, 250))
    return image


def test_un_bouton_glisse_du_coin_se_retrouve_au_milieu() -> None:
    avant, apres = _jpeg(_ecran_avec_bouton(64)), _jpeg(_ecran_avec_bouton(504))
    y = assistive.position_apres_glissement(avant, apres, assistive.Y_COIN)
    assert y is not None and abs(y - 504) <= 4
    retour = assistive.position_apres_glissement(apres, avant, 504)
    assert retour is not None and abs(retour - 64) <= 4


def test_un_bouton_qui_n_a_pas_bouge_n_a_pas_de_nouvelle_place() -> None:
    ecran = _jpeg(_ecran_avec_bouton(64))
    assert assistive.position_apres_glissement(ecran, ecran, assistive.Y_COIN) is None


def test_un_ecran_qui_a_defile_ne_dit_rien_du_bouton() -> None:
    avant = _ecran_avec_bouton(64)
    apres = Image.new("RGB", (750, 1334), (240, 240, 240))
    apres.paste(avant.crop((0, 200, 750, 1334)), (0, 0))  # tout est monte de 200
    assert assistive.position_apres_glissement(_jpeg(avant), _jpeg(apres), 64) is None


@releve
def test_sur_l_ecran_d_accueil_releve_le_bouton_se_retrouve() -> None:
    ecarte = assistive.position_apres_glissement(
        _capture("15_instagram_ferme.jpg"), _capture("30_assistive_deplace.jpg"), 64
    )
    assert ecarte is not None and abs(ecarte - 504) <= 10
    range_ = assistive.position_apres_glissement(
        _capture("48_ferme.jpg"), _capture("49_assistive_retour_1.jpg"), 504
    )
    assert range_ is not None and range_ < 120


def test_la_zone_interdite_suit_le_bouton() -> None:
    zone = assistive.zone_du_bouton(504)
    assert zone.contient(686, 504) and not zone.contient(675, 610)  # « Done » reste libre
