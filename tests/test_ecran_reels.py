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
    decalage: int | None = 0,
) -> Capture:
    """Un ecran des Reels dessine : barre, colonne de droite, coeur et pseudo de l'auteur.

    `sans_barre` peint le bas de l'ecran en bandes, comme une grille de profil ou une
    video : la barre d'onglets n'y est pas. `decalage` deplace la colonne, le coeur et
    l'auteur, comme le fait une banniere (-96 sur le 1953) ; None retire la colonne et
    le coeur, comme un encart publicitaire glisse dans le flux.
    """
    image = Image.new("RGB", (750, 1334), (120, 110, 100))
    dessin = ImageDraw.Draw(image)
    if decalage is not None:
        dessiner_colonne(dessin, decalage)
    dy = decalage or 0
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
    if decalage is not None:
        zone = CATALOGUE.coeur
        x0, y0, x1, y1 = zone.x0, zone.y0 + dy, zone.x1, zone.y1 + dy
        dessin.rectangle((x0 - 6, y0 - 6, x1 + 6, y1 + 6), fill=fond_coeur)
        if coeur_rouge:
            dessin.rectangle((x0, y0, x1, y1), fill=(252, 54, 87))
        else:
            dessin.rectangle((x0, y0, x1, y1), outline=(255, 255, 255), width=3)
    # Le pseudo de l'auteur : des barres blanches dont la place depend du nom.
    for rang, lettre in enumerate(auteur):
        x = 40 + rang * 22
        hauteur = 20 + (ord(lettre) % 7) * 6
        dessin.rectangle((x, 1080 + dy, x + 14, 1080 + dy + hauteur), fill=(255, 255, 255))
    tampon = io.BytesIO()
    image.save(tampon, format="JPEG", quality=90)
    return Capture(tampon.getvalue(), 750, 1334, 0.0)


def dessiner_colonne(dessin: ImageDraw.ImageDraw, decalage: int) -> None:
    """La colonne de droite d'apres le profil de reference, deplacee de `decalage`."""
    colonne = CATALOGUE.colonne
    milieu = (colonne.x0 + colonne.x1) // 2
    for rang, blancs in enumerate(colonne.profil):
        if blancs:
            y = colonne.y0 + rang + decalage
            gauche = milieu - blancs // 2
            dessin.rectangle((gauche, y, gauche + blancs - 1, y), fill=(255, 255, 255))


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


def test_la_colonne_de_droite_est_retrouvee_a_sa_place() -> None:
    assert lire_ecran_reels(capture_synthetique(), CATALOGUE).decalage == 0


@pytest.mark.parametrize("decalage", [-96, -40, 25])
def test_une_banniere_deplace_la_colonne_et_on_la_suit(decalage: int) -> None:
    ecran = lire_ecran_reels(capture_synthetique(decalage=decalage), CATALOGUE)
    assert ecran.decalage == decalage
    aime = lire_ecran_reels(capture_synthetique(decalage=decalage, coeur_rouge=True), CATALOGUE)
    assert aime.coeur_aime and not ecran.coeur_aime


def test_le_coeur_se_cherche_la_ou_la_colonne_l_a_mis() -> None:
    assert CATALOGUE.point_coeur_a(0) == CATALOGUE.point_coeur
    x, y = CATALOGUE.point_coeur
    assert CATALOGUE.point_coeur_a(-96) == (x, y - 96)


def test_aucun_geste_du_catalogue_ne_tombe_sous_assistivetouch() -> None:
    # Le coeur, a tous les decalages cherches, l'onglet Reels et le balayage.
    bas, haut = CATALOGUE.decalages
    points = [CATALOGUE.point_coeur_a(d) for d in range(bas, haut + 1)]
    x, y_depart, y_arrivee = CATALOGUE.balayage
    points += [CATALOGUE.point_onglet_reels, (x, y_depart), (x, y_arrivee)]
    assert CATALOGUE.zones_interdites, "le bouton AssistiveTouch doit etre declare"
    assert not [p for p in points if CATALOGUE.interdit(*p)]
    # Les cibles de la main humaine, a tous les decalages, n'y touchent pas non plus.
    cibles = [CATALOGUE.cible_coeur.decaler(d) for d in range(bas, haut + 1)]
    cibles.append(CATALOGUE.cible_onglet_reels)
    for cible in cibles:
        coins = [(cible.x0, cible.y0), (cible.x1 - 1, cible.y0)]
        coins += [(cible.x0, cible.y1 - 1), (cible.x1 - 1, cible.y1 - 1)]
        assert not [c for c in coins if CATALOGUE.interdit(*c)], cible
    # Le centre des cibles est le point de reference.
    coeur, onglet = CATALOGUE.cible_coeur, CATALOGUE.cible_onglet_reels
    assert coeur.contient(*CATALOGUE.point_coeur)
    assert onglet.contient(*CATALOGUE.point_onglet_reels)


def test_sans_colonne_le_coeur_est_introuvable() -> None:
    # Un encart glisse dans le flux des Reels : barre sombre, mais aucun coeur.
    ecran = lire_ecran_reels(capture_synthetique(decalage=None), CATALOGUE)
    assert ecran.est_reels
    assert ecran.decalage is None
    assert not ecran.coeur_aime


def test_le_changement_de_reel_suit_la_banniere() -> None:
    def lire(auteur: str) -> EcranReels:
        return lire_ecran_reels(capture_synthetique(auteur=auteur, decalage=-96), CATALOGUE)

    avant, meme, suivant = lire("ba.byfacee"), lire("ba.byfacee"), lire("lilbayliie")
    assert not a_change_de_reel(avant, meme, CATALOGUE)
    assert a_change_de_reel(avant, suivant, CATALOGUE)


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


def test_un_coeur_orange_rouge_est_aime() -> None:
    """Le 2026-11-11 a 16 h 15, le like reel a pris en orange-rouge (254, 89, 0)."""
    capture = capture_synthetique(coeur_rouge=False, fond_coeur=(254, 89, 0))
    assert lire_ecran_reels(capture, CATALOGUE).coeur_aime


@pytest.mark.skipif(
    not (RELEVE.parent / "essai_reel" / "20261111T161225Z").is_dir(),
    reason="captures de l'essai des gestes humains absentes",
)
def test_le_like_orange_de_l_essai_des_gestes_humains_est_lu_aime() -> None:
    dossier = RELEVE.parent / "essai_reel" / "20261111T161225Z"

    def lire(nom: str) -> EcranReels:
        return lire_ecran_reels(
            Capture((dossier / nom).read_bytes(), 750, 1334, 0.0), CATALOGUE
        )

    assert not lire("018_r08_aimer_contenu.jpg").coeur_aime
    assert lire("019_r08_aimer_contenu.jpg").coeur_aime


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
    # Sans banniere, la colonne est a sa place de reference.
    assert all(e.decalage == 0 for e in (vide, rouge, rose, rose_aime))


ESSAI_MOTEUR = RELEVE.parent / "essai_reel" / "20261111T141756Z"


@pytest.mark.skipif(not ESSAI_MOTEUR.is_dir(), reason="captures de l'essai moteur absentes")
def test_les_captures_avec_banniere_se_lisent_avec_leur_decalage() -> None:
    """Essai du 2026-11-11 : la banniere « Not interested » remonte tout de 96 px."""

    def lire(numero: int) -> EcranReels:
        (chemin,) = ESSAI_MOTEUR.glob(f"{numero:03d}_*.jpg")
        return lire_ecran_reels(Capture(chemin.read_bytes(), 750, 1334, 0.0), CATALOGUE)

    sans_banniere, avec = lire(3), [lire(n) for n in range(4, 13)]
    assert sans_banniere.decalage is not None and abs(sans_banniere.decalage) <= 6
    assert all(e.decalage is not None and abs(e.decalage + 96) <= 2 for e in avec)
    assert not any(e.coeur_aime for e in avec)
    # Les trois defilements avaient bien change de reel ; lus « meme reel » a l'essai.
    for avant, apres in ((4, 5), (6, 7), (8, 9)):
        assert a_change_de_reel(lire(avant), lire(apres), CATALOGUE)
    # Entre deux defilements, on regarde le meme reel.
    for avant, apres in ((5, 6), (7, 8), (9, 10)):
        assert not a_change_de_reel(lire(avant), lire(apres), CATALOGUE)
    # La feuille « Likes and views » ouverte par erreur : pas de colonne, pas de coeur.
    feuille = lire(13)
    assert feuille.decalage is None and not feuille.coeur_aime


ESSAI_PUB = RELEVE.parent / "essai_reel" / "20261111T125951Z"


@pytest.mark.skipif(not ESSAI_PUB.is_dir(), reason="captures du premier essai absentes")
def test_un_encart_boost_reel_n_a_pas_de_colonne() -> None:
    (chemin,) = ESSAI_PUB.glob("007_*.jpg")
    ecran = lire_ecran_reels(Capture(chemin.read_bytes(), 750, 1334, 0.0), CATALOGUE)
    assert ecran.est_reels and ecran.decalage is None
