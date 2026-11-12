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
from insta_sender.perception.ecran_reels import CATALOGUE_REELS_750X1334, lire_ecran_reels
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


def _jpeg(image: Image.Image) -> Capture:
    tampon = io.BytesIO()
    image.save(tampon, format="JPEG", quality=90)
    return Capture(tampon.getvalue(), 750, 1334, 0.0)


def profil_a_la_une() -> Capture:
    """Un profil dessine avec une pastille a la une en (255, 770)."""
    image = Image.open(io.BytesIO(profil_synthetique().donnees)).convert("RGB")
    dessin = ImageDraw.Draw(image)
    dessin.rectangle((150, 720, 360, 830), fill=(250, 250, 252))
    dessin.ellipse((195, 710, 315, 830), outline=(222, 222, 228), width=7)
    dessin.ellipse((205, 720, 305, 820), fill=(60, 50, 55))
    return _jpeg(image)


def visionneuse_synthetique() -> Capture:
    """Une story ouverte : une photo plein ecran, sans barre d'etat ni d'onglets, et
    en haut la barre de progression, blanche pour ce qui est vu, grise pour le reste."""
    image = Image.new("RGB", (750, 1334), (90, 85, 95))
    dessin = ImageDraw.Draw(image)
    dessin.rectangle((20, 17, 300, 19), fill=(240, 240, 240))
    dessin.rectangle((301, 17, 730, 19), fill=(170, 170, 170))
    return _jpeg(image)


def accueil_synthetique() -> Capture:
    """L'ecran d'accueil d'iOS : un fond sombre, la barre d'etat en texte blanc, des
    icones ; ni barre bleue, ni barre de progression, ni barre d'onglets."""
    image = Image.new("RGB", (750, 1334), (20, 30, 50))
    dessin = ImageDraw.Draw(image)
    for x in (14, 60, 330, 640, 690):  # « orange 4G », l'heure, la batterie
        dessin.rectangle((x, 12, x + 30, 30), fill=(245, 245, 245))
    for ligne in range(6):
        for colonne in range(4):
            x, y = 60 + 172 * colonne, 60 + 172 * ligne
            dessin.rectangle((x, y, x + 116, y + 116), fill=(200, 120, 60))
    return _jpeg(image)


def abonnements_synthetique() -> Capture:
    """La liste des abonnements : en-tete et chevron, colonne de boutons bleus."""
    image = Image.open(io.BytesIO(profil_synthetique().donnees)).convert("RGB")
    dessin = ImageDraw.Draw(image)
    dessin.rectangle((0, 140, 750, 1334), fill=(250, 250, 252))
    for y in range(380, 1330, 144):
        dessin.rectangle((520, y, 725, y + 64), fill=(76, 91, 240))
    return _jpeg(image)


def test_les_ecrans_synthetiques_du_profil_se_lisent() -> None:
    a_la_une = lire_ecran_profil(profil_a_la_une())
    assert a_la_une.est_profil and len(a_la_une.pastilles) == 1
    assert lire_ecran_profil(visionneuse_synthetique()).est_visionneuse
    liste = lire_ecran_profil(abonnements_synthetique())
    assert liste.est_abonnements and not liste.est_profil


def test_l_ecran_d_accueil_n_est_pas_une_visionneuse() -> None:
    # Essai du 2026-11-12 : Instagram ferme, l'accueil n'a pas de barre bleue ; lu
    # visionneuse a ce seul signe, il a pris quatre balayages et ouvert Spotlight.
    ecran = lire_ecran_profil(accueil_synthetique())
    assert not (ecran.est_visionneuse or ecran.est_profil or ecran.est_abonnements)


ESSAI_ACCUEIL = RELEVE / "essai_reel" / "20261112T085611Z"


@pytest.mark.skipif(not ESSAI_ACCUEIL.is_dir(), reason="captures du 2026-11-12 absentes")
@pytest.mark.parametrize("nom", ["001_initiale.jpg", "005_remise_en_ordre.jpg"])
def test_l_accueil_et_spotlight_reels_ne_sont_pas_une_visionneuse(nom: str) -> None:
    capture = Capture((ESSAI_ACCUEIL / nom).read_bytes(), 750, 1334, 0.0)
    assert not lire_ecran_profil(capture).est_visionneuse


def test_un_profil_se_reconnait() -> None:
    assert lire_ecran_profil(profil_synthetique()).est_profil


def test_avec_la_barre_d_onglets_ce_n_est_pas_un_profil_ouvert_depuis_un_reel() -> None:
    assert not lire_ecran_profil(profil_synthetique(barre=True)).est_profil


def test_sans_chevron_ce_n_est_pas_un_profil() -> None:
    assert not lire_ecran_profil(profil_synthetique(chevron=False)).est_profil


def test_un_profil_qui_charge_encore_est_un_profil() -> None:
    # Essai du 2026-11-11 : la grille grise d'un profil en chargement, unie en bas,
    # passait pour le fond d'une barre d'onglets. Une barre a ses cinq icones.
    image = Image.new("RGB", (750, 1334), (250, 250, 252))
    dessin = ImageDraw.Draw(image)
    dessin.line((66, 66, 44, 85), fill=(15, 15, 15), width=6)
    dessin.line((44, 85, 66, 104), fill=(15, 15, 15), width=6)
    dessin.rectangle((0, 920, 750, 1334), fill=(238, 240, 244))
    tampon = io.BytesIO()
    image.save(tampon, format="JPEG", quality=90)
    assert lire_ecran_profil(Capture(tampon.getvalue(), 750, 1334, 0.0)).est_profil


ESSAI_T2 = RELEVE / "essai_reel" / "20261111T183211Z"


@pytest.mark.skipif(not ESSAI_T2.is_dir(), reason="captures de l'essai T2 absentes")
def test_le_profil_en_chargement_de_l_essai_t2_est_reconnu() -> None:
    for nom in ("020_r03_ouvrir_profil_auteur.jpg", "021_r03_ouvrir_profil_auteur.jpg"):
        capture = Capture((ESSAI_T2 / nom).read_bytes(), 750, 1334, 0.0)
        assert lire_ecran_profil(capture).est_profil, nom


RELEVE_T3 = RELEVE / "releve_1953_t3"


@pytest.mark.skipif(not RELEVE_T3.is_dir(), reason="releve T3 absent")
@pytest.mark.parametrize(
    ("nom", "attendu"),
    [
        ("1_profil_avec_a_la_une.jpg", ("profil", 4)),
        ("2_profil_une_pastille.jpg", ("profil", 1)),
        ("3_visionneuse_story.jpg", ("visionneuse", 0)),
        ("4_menu_profil_DANGER.jpg", ("rien", 0)),
        ("5_abonnements.jpg", ("abonnements", 0)),
        ("6_abonnements_defiles.jpg", ("abonnements", 0)),
        ("8_profil_grille_defilee.jpg", ("profil", 0)),
        ("9_profil_remonte.jpg", ("profil", 1)),
    ],
)
def test_les_ecrans_du_profil_se_lisent_comme_releves(
    nom: str, attendu: tuple[str, int]
) -> None:
    """Releve du 2026-11-11 : profil, pastilles a la une, visionneuse, abonnements."""
    ecran = lire_ecran_profil(Capture((RELEVE_T3 / nom).read_bytes(), 750, 1334, 0.0))
    lu = (
        "profil"
        if ecran.est_profil
        else "abonnements"
        if ecran.est_abonnements
        else "visionneuse"
        if ecran.est_visionneuse
        else "rien"
    )
    assert (lu, len(ecran.pastilles)) == attendu
    assert sum((ecran.est_profil, ecran.est_abonnements, ecran.est_visionneuse)) <= 1


def test_aucune_cible_du_profil_ne_touche_un_bouton_suivre() -> None:
    cibles = (CATALOGUE.cible_chevron, CATALOGUE.cible_abonnements)
    for cible in cibles:
        for bouton in (CATALOGUE.bouton_suivre, CATALOGUE.suivre_entete):
            disjoints = (
                cible.x1 <= bouton.x0
                or bouton.x1 <= cible.x0
                or cible.y1 <= bouton.y0
                or bouton.y1 <= cible.y0
            )
            assert disjoints, (cible, bouton)


def test_le_retour_et_le_bouton_suivre_sont_loin_l_un_de_l_autre() -> None:
    cible, suivre = CATALOGUE.cible_chevron, CATALOGUE.bouton_suivre
    assert cible.y1 + 400 < suivre.y0


@pytest.mark.skipif(not (RELEVE / "releve_1953_t2").is_dir(), reason="releve T2 absent")
def test_les_releves_se_lisent_profil_ou_non_comme_ils_sont() -> None:
    def est_profil(relatif: str) -> bool:
        capture = Capture((RELEVE / relatif).read_bytes(), 750, 1334, 0.0)
        return lire_ecran_profil(capture).est_profil

    assert est_profil("releve_1953_t2/2_profil_autre.jpg")
    autres = [p.relative_to(RELEVE).as_posix() for p in (RELEVE / "releve_1953").glob("*.jpg")]
    autres += [
        f"releve_1953_t2/{nom}"
        for nom in ("1_reel_suivi_par.jpg", "3_retour_meme_reel.jpg", "6_messages.jpg")
    ]
    assert not [relatif for relatif in autres if est_profil(relatif)]


@pytest.mark.skipif(not (RELEVE / "essai_reel").is_dir(), reason="essais absents")
def test_un_ecran_n_est_jamais_a_la_fois_un_profil_et_les_reels() -> None:
    for chemin in sorted((RELEVE / "essai_reel").glob("*/*.jpg")):
        capture = Capture(chemin.read_bytes(), 750, 1334, 0.0)
        if lire_ecran_profil(capture).est_profil:
            assert not lire_ecran_reels(capture, CATALOGUE_REELS_750X1334).est_reels, chemin
