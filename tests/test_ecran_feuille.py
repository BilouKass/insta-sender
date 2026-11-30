"""Les feuilles ouvertes par-dessus les Reels : commentaires, partage, menu du reel.

Releve du 2026-11-12 sur le 1953 (`captures/releve_1953_t4/`, hors depot) : une
feuille se reconnait a sa poignee, un court trait centre sur un fond uni, et la
barre d'onglets a disparu. Une demi-feuille (commentaires, partage) se ferme par un
tap au-dessus d'elle ; une feuille pleine (le menu « ≡ ») par un long balayage parti
de son contenu.
"""

from __future__ import annotations

import io
from pathlib import Path

import pytest
from PIL import Image, ImageDraw

from insta_sender.perception.ecran_feuille import CATALOGUE_FEUILLE_750X1334, lire_ecran_feuille
from insta_sender.perception.ecran_messages import lire_ecran_messages
from insta_sender.perception.ecran_post import lire_ecran_post
from insta_sender.transport.modeles import Capture

CAPTURES = Path(__file__).resolve().parent.parent / "captures"
RELEVE_T4 = CAPTURES / "releve_1953_t4"


def _jpeg(image: Image.Image) -> Capture:
    tampon = io.BytesIO()
    image.save(tampon, format="JPEG", quality=90)
    return Capture(tampon.getvalue(), 750, 1334, 0.0)


def demi_feuille_synthetique(poignee_y: int = 566) -> Capture:
    """Une feuille sombre sous une video reduite, sa poignee claire, sans barre d'onglets."""
    image = Image.new("RGB", (750, 1334), (20, 20, 22))
    dessin = ImageDraw.Draw(image)
    dessin.rectangle((200, 45, 550, poignee_y - 50), fill=(110, 130, 90))
    dessin.rectangle((0, poignee_y - 26, 750, 1334), fill=(30, 31, 36))
    dessin.rectangle((342, poignee_y - 2, 408, poignee_y + 2), fill=(150, 150, 155))
    for y in range(poignee_y + 60, 1100, 130):
        dessin.rectangle((100, y, 650, y + 30), fill=(45, 46, 52))
    return _jpeg(image)


def feuille_pleine_synthetique() -> Capture:
    """Le menu du reel : une feuille blanche presque plein ecran, sa poignee grise."""
    image = Image.new("RGB", (750, 1334), (250, 250, 250))
    dessin = ImageDraw.Draw(image)
    dessin.rectangle((0, 0, 750, 40), fill=(20, 120, 230))
    dessin.rectangle((342, 70, 408, 74), fill=(110, 110, 112))
    for y in range(140, 1300, 110):
        dessin.rectangle((34, y, 700, y + 24), fill=(30, 30, 30))
    return _jpeg(image)


def test_une_demi_feuille_synthetique_se_reconnait() -> None:
    feuille = lire_ecran_feuille(demi_feuille_synthetique())
    assert feuille.est_feuille and not feuille.est_pleine
    assert feuille.poignee_y is not None and abs(feuille.poignee_y - 566) <= 4


def test_une_feuille_pleine_synthetique_se_reconnait() -> None:
    feuille = lire_ecran_feuille(feuille_pleine_synthetique())
    assert feuille.est_feuille and feuille.est_pleine


def test_le_tap_de_fermeture_tombe_au_dessus_de_la_feuille() -> None:
    feuille = lire_ecran_feuille(demi_feuille_synthetique(poignee_y=432))
    zone = feuille.zone_au_dessus
    assert zone is not None
    # Sous la barre d'etat et le bord haut (Centre de notifications), au-dessus de la
    # feuille, loin de ses bords.
    assert zone.y0 >= CATALOGUE_FEUILLE_750X1334.haut_sur and zone.y1 <= 432 - 40


def test_une_feuille_pleine_n_a_pas_de_place_au_dessus() -> None:
    assert lire_ecran_feuille(feuille_pleine_synthetique()).zone_au_dessus is None


@pytest.mark.skipif(not RELEVE_T4.is_dir(), reason="releve du 2026-11-12 absent")
@pytest.mark.parametrize(
    ("nom", "poignee", "pleine"),
    [
        ("01_feuille_commentaires.jpg", 566, False),
        ("03_feuille_partage.jpg", 432, False),
        ("04_feuille_partage_balayage_rate.jpg", 432, False),
        ("06_menu_reel.jpg", 72, True),
        ("10_menu_reel_retour.jpg", 72, True),
    ],
)
def test_les_feuilles_relevees_se_reconnaissent(nom: str, poignee: int, pleine: bool) -> None:
    capture = Capture((RELEVE_T4 / nom).read_bytes(), 750, 1334, 0.0)
    feuille = lire_ecran_feuille(capture)
    assert feuille.est_feuille and feuille.est_pleine is pleine
    assert feuille.poignee_y is not None and abs(feuille.poignee_y - poignee) <= 6


LIKES_ET_VUES = CAPTURES / "essai_reel" / "20261111T141756Z"


@pytest.mark.skipif(not LIKES_ET_VUES.is_dir(), reason="captures de l'essai absentes")
@pytest.mark.parametrize(
    "nom", ["013_r01_aimer_contenu.jpg", "014_r01_scroller_reel_suivant.jpg"]
)
def test_la_feuille_likes_and_views_se_reconnait_sans_avoir_ete_relevee(nom: str) -> None:
    # Essai du 2026-11-11 : un tap sur le coeur etait tombe sur le compteur de likes.
    capture = Capture((LIKES_ET_VUES / nom).read_bytes(), 750, 1334, 0.0)
    feuille = lire_ecran_feuille(capture)
    assert feuille.est_feuille and not feuille.est_pleine
    assert feuille.poignee_y is not None and abs(feuille.poignee_y - 430) <= 6


FEUILLES_RELEVEES = {
    ("releve_1953_t4", "01_feuille_commentaires.jpg"),
    ("releve_1953_t4", "03_feuille_partage.jpg"),
    ("releve_1953_t4", "04_feuille_partage_balayage_rate.jpg"),
    ("releve_1953_t4", "06_menu_reel.jpg"),
    ("releve_1953_t4", "07_menu_reel_balayage_rate.jpg"),
    ("releve_1953_t4", "10_menu_reel_retour.jpg"),
    ("20261111T141756Z", "013_r01_aimer_contenu.jpg"),
    ("20261111T141756Z", "014_r01_scroller_reel_suivant.jpg"),
    # Journee du 2026-11-18 : « Likes » ouverte par un like tombe sur le compteur.
    ("releve_1953_compteurs", "feuille_likes_plein_ecran.jpg"),
}


@pytest.mark.skipif(not CAPTURES.is_dir(), reason="captures absentes (hors depot)")
def test_aucun_autre_ecran_n_est_pris_pour_une_feuille() -> None:
    """Reels, profils, listes, stories, accueil, Messages, Centre de notifications :
    plus de 300 captures du 1953, aucune feuille."""
    fausses = []
    for chemin in sorted(CAPTURES.rglob("*.jpg")):
        if (chemin.parent.name, chemin.name) in FEUILLES_RELEVEES:
            continue
        if chemin.parent.name.startswith("enregistrer"):
            continue  # sondes du 2026-11-15 : enregistrer ouvre « Add to collection »
        capture = Capture(chemin.read_bytes(), 750, 1334, 0.0)
        try:
            feuille = lire_ecran_feuille(capture)
        except ValueError:
            continue  # une autre taille d'ecran
        if (
            feuille.est_feuille
            and not lire_ecran_messages(capture).est_selecteur_musique
            and not lire_ecran_post(capture).est_feuille_musique
        ):
            # Le selecteur de musique de la note (2026-11-16) et celui du post
            # (2026-11-30) sont de vraies feuilles.
            fausses.append(f"{chemin.parent.name}/{chemin.name}")
    assert fausses == []
