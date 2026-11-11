"""La perception minimale de l'ecran des Reels : sommes-nous sur les Reels, le reel est-il aime.

Images synthetiques pour les regles, et, si elles sont presentes, les captures relevees
sur le telephone 1953 le 2026-11-11 (`captures/releve_1953/`, hors depot : elles
montrent des comptes tiers).
"""

from __future__ import annotations

import io
from pathlib import Path

import pytest
from PIL import Image, ImageDraw

from insta_sender.perception.ecran_reels import (
    CATALOGUE_REELS_750X1334,
    EcranReels,
    a_change_de_reel,
    lire_ecran_reels,
)
from insta_sender.transport.modeles import Capture

CATALOGUE = CATALOGUE_REELS_750X1334
RELEVE = Path(__file__).resolve().parent.parent / "captures" / "releve_1953"


def capture_synthetique(
    *,
    barre_sombre: bool = True,
    coeur_rouge: bool = False,
    fond_coeur: tuple[int, int, int] = (90, 70, 60),
    auteur: str = "ba.byfacee",
    sans_barre: bool = False,
) -> Capture:
    """Un ecran des Reels dessine : barre, coeur et pseudo de l'auteur.

    `sans_barre` peint le bas de l'ecran en bandes, comme une grille de profil ou une
    video : la barre d'onglets n'y est pas.
    """
    image = Image.new("RGB", (750, 1334), (120, 110, 100))
    dessin = ImageDraw.Draw(image)
    dessin.rectangle(
        (0, 1240, 750, 1334), fill=(20, 20, 22) if barre_sombre else (250, 250, 250)
    )
    # Les icones des onglets, au milieu de la barre, comme sur le 1953.
    icone = (250, 250, 250) if barre_sombre else (20, 20, 22)
    for x in (75, 225, 375, 525, 675):
        dessin.rectangle((x - 18, 1268, x + 18, 1304), fill=icone)
    if sans_barre:
        for x in range(0, 750, 50):
            teinte = (x * 3) % 256
            dessin.rectangle((x, 1180, x + 49, 1334), fill=(teinte, teinte, 90))
    zone = CATALOGUE.coeur
    dessin.rectangle((zone.x0 - 6, zone.y0 - 6, zone.x1 + 6, zone.y1 + 6), fill=fond_coeur)
    if coeur_rouge:
        dessin.rectangle((zone.x0, zone.y0, zone.x1, zone.y1), fill=(252, 54, 87))
    else:
        dessin.rectangle((zone.x0, zone.y0, zone.x1, zone.y1), outline=(255, 255, 255), width=3)
    # Le pseudo de l'auteur : des barres blanches dont la place depend du nom.
    for rang, lettre in enumerate(auteur):
        x = 40 + rang * 22
        hauteur = 20 + (ord(lettre) % 7) * 6
        dessin.rectangle((x, 1080, x + 14, 1080 + hauteur), fill=(255, 255, 255))
    tampon = io.BytesIO()
    image.save(tampon, format="JPEG", quality=90)
    return Capture(tampon.getvalue(), 750, 1334, 0.0)


# -- regles sur images synthetiques ----------------------------------------------


def test_la_barre_sombre_dit_qu_on_est_sur_les_reels() -> None:
    assert lire_ecran_reels(capture_synthetique(barre_sombre=True), CATALOGUE).est_reels
    assert not lire_ecran_reels(capture_synthetique(barre_sombre=False), CATALOGUE).est_reels


def test_la_barre_d_onglets_se_voit_claire_ou_sombre() -> None:
    assert lire_ecran_reels(capture_synthetique(barre_sombre=True), CATALOGUE).barre_presente
    assert lire_ecran_reels(capture_synthetique(barre_sombre=False), CATALOGUE).barre_presente


def test_sans_barre_d_onglets_on_le_sait() -> None:
    ecran = lire_ecran_reels(capture_synthetique(sans_barre=True), CATALOGUE)
    assert not ecran.barre_presente


def test_le_coeur_rouge_dit_que_le_reel_est_aime() -> None:
    assert lire_ecran_reels(capture_synthetique(coeur_rouge=True), CATALOGUE).coeur_aime
    assert not lire_ecran_reels(capture_synthetique(coeur_rouge=False), CATALOGUE).coeur_aime


def test_un_fond_terne_autour_du_coeur_vide_n_est_pas_un_like() -> None:
    capture = capture_synthetique(coeur_rouge=False, fond_coeur=(219, 193, 218))
    assert not lire_ecran_reels(capture, CATALOGUE).coeur_aime


def test_un_coeur_rose_magenta_est_aime() -> None:
    """Le 2026-11-11, le like reel a pris en rose-magenta (242, 55, 146), pas en rouge."""
    capture = capture_synthetique(coeur_rouge=False, fond_coeur=(242, 55, 146))
    assert lire_ecran_reels(capture, CATALOGUE).coeur_aime


def test_une_video_rose_vif_derriere_un_coeur_vide_fait_sauter_le_like() -> None:
    """L'erreur va du cote sur : on saute un like plutot que d'en retirer un."""
    capture = capture_synthetique(coeur_rouge=False, fond_coeur=(230, 70, 150))
    assert lire_ecran_reels(capture, CATALOGUE).coeur_aime


def test_un_autre_auteur_dit_qu_on_a_change_de_reel() -> None:
    avant = lire_ecran_reels(capture_synthetique(auteur="ba.byfacee"), CATALOGUE)
    meme = lire_ecran_reels(
        capture_synthetique(auteur="ba.byfacee", coeur_rouge=True), CATALOGUE
    )
    suivant = lire_ecran_reels(capture_synthetique(auteur="lilbayliie"), CATALOGUE)
    assert not a_change_de_reel(avant, meme, CATALOGUE)
    assert a_change_de_reel(avant, suivant, CATALOGUE)


def test_une_capture_d_une_autre_taille_est_refusee() -> None:
    capture = capture_synthetique()
    with pytest.raises(ValueError, match="750 x 1334"):
        lire_ecran_reels(Capture(capture.donnees, 1170, 2532, 0.0), CATALOGUE)


# -- etalonnage sur les captures reelles du 1953 ---------------------------------


@pytest.mark.skipif(not RELEVE.is_dir(), reason="captures du 1953 absentes (hors depot)")
def test_les_captures_du_1953_se_lisent_comme_relevees() -> None:
    def lire(nom: str) -> EcranReels:
        donnees = (RELEVE / nom).read_bytes()
        return lire_ecran_reels(Capture(donnees, 750, 1334, 0.0), CATALOGUE)

    accueil = lire("accueil_fil.jpg")
    vide = lire("reels_coeur_vide.jpg")
    rouge = lire("reels_coeur_rouge.jpg")
    rose = lire("reels_suivant_fond_rose.jpg")
    rose_aime = lire("reels_coeur_rose_aime.jpg")
    assert rose_aime.est_reels and rose_aime.coeur_aime
    assert not accueil.est_reels
    assert vide.est_reels and not vide.coeur_aime
    assert rouge.est_reels and rouge.coeur_aime
    assert rose.est_reels and not rose.coeur_aime
    assert not a_change_de_reel(vide, rouge, CATALOGUE)
    assert a_change_de_reel(rouge, rose, CATALOGUE)
    # La barre d'onglets, claire sur le fil, sombre sur les Reels.
    assert all(e.barre_presente for e in (accueil, vide, rouge, rose, rose_aime))
