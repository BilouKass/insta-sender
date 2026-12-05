"""La perception minimale de l'ecran des Reels : sommes-nous sur les Reels, le reel est-il aime.

Images synthetiques pour les regles, et, si elles sont presentes, les captures relevees
sur le telephone 1953 le 2026-11-11 (`captures/releve_1953/`, hors depot : elles
montrent des comptes tiers).
"""

from __future__ import annotations

import io
from pathlib import Path

import numpy as np
import pytest
from PIL import Image, ImageDraw

from insta_sender.perception.ecran_recherche import CATALOGUE_REEL_PLEIN_ECRAN_750X1334
from insta_sender.perception.ecran_reels import (
    CATALOGUE_REELS_750X1334,
    EcranReels,
    a_change_de_reel,
    lire_ecran_reels,
    lire_zone_rvb,
)
from insta_sender.perception.geometrie import Zone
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
    pseudo_y: int | None = None,
    curseur: tuple[int, int] | None = None,
    sans_compteurs: tuple[int, ...] = (),
    pub: bool = False,
) -> Capture:
    """Un ecran des Reels dessine : barre, colonne de droite, coeur et pseudo de l'auteur.

    `sans_barre` peint le bas de l'ecran en bandes, comme une grille de profil ou une
    video : la barre d'onglets n'y est pas. `decalage` deplace la colonne, le coeur et
    l'auteur, comme le fait une banniere (-96 sur le 1953) ; None retire la colonne et
    le coeur, comme un encart publicitaire glisse dans le flux. `sans_compteurs` retire
    des compteurs de la colonne (le haut de leur bande, 483 pour celui du coeur) : ce
    qui est au-dessus descend de 51 px, coeur compris.
    """
    image = Image.new("RGB", (750, 1334), (120, 110, 100))
    dessin = ImageDraw.Draw(image)
    if decalage is not None:
        dessiner_colonne(dessin, decalage, sans_compteurs)
    dy = decalage or 0
    dy_coeur = dy + CATALOGUE.pas_compteur * len(sans_compteurs)
    if pub:
        # Le libelle « Ad », 88 px sous le trait haut du menu (y 1157 a la reference).
        dessin.rectangle((683, 1157 + dy + 88, 693, 1157 + dy + 100), fill=(255, 255, 255))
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
        x0, y0, x1, y1 = zone.x0, zone.y0 + dy_coeur, zone.x1, zone.y1 + dy_coeur
        dessin.rectangle((x0 - 6, y0 - 6, x1 + 6, y1 + 6), fill=fond_coeur)
        if coeur_rouge:
            dessin.rectangle((x0, y0, x1, y1), fill=(252, 54, 87))
        else:
            dessin.rectangle((x0, y0, x1, y1), outline=(255, 255, 255), width=3)
    if pseudo_y is not None:
        dessiner_pseudo(dessin, pseudo_y, auteur)
    # Le pseudo de l'auteur : des barres blanches dont la place depend du nom.
    for rang, lettre in enumerate(auteur):
        x = 40 + rang * 22
        hauteur = 20 + (ord(lettre) % 7) * 6
        dessin.rectangle((x, 1080 + dy, x + 14, 1080 + dy + hauteur), fill=(255, 255, 255))
    if curseur is not None:
        # Le point gris du pointeur d'AssistiveTouch, la ou le dernier geste l'a laisse.
        x, y = curseur
        dessin.ellipse((x - 17, y - 17, x + 17, y + 17), fill=(95, 95, 95))
    tampon = io.BytesIO()
    image.save(tampon, format="JPEG", quality=90)
    return Capture(tampon.getvalue(), 750, 1334, 0.0)


def dessiner_pseudo(dessin: ImageDraw.ImageDraw, haut: int, nom: str = "ba.byfacee") -> None:
    """Un avatar rond a gauche et une ligne de pseudo de 16 px qui commence en x 124.

    Dix-huit signes, chacun un trait plein et un bloc en haut ou en bas selon la
    lettre : deux noms differents ne dessinent pas le meme pseudo (plus de 13 % de la
    signature differe, comme entre deux vrais pseudos).
    """
    centre_y = haut + 12
    dessin.ellipse((32, centre_y - 38, 108, centre_y + 38), fill=(40, 40, 45))
    dessin.ellipse((32, centre_y - 38, 108, centre_y + 38), outline=(250, 250, 250), width=4)
    for rang, lettre in enumerate((nom * 2)[:SIGNES_PSEUDO].ljust(SIGNES_PSEUDO, "a")):
        x, code = 124 + rang * 15, ord(lettre)
        dessin.rectangle((x, haut, x + 1, haut + 15), fill=(255, 255, 255))
        if code % 2:
            dessin.rectangle((x + 2, haut, x + 12, haut + 7), fill=(255, 255, 255))
        else:
            dessin.rectangle((x + 2, haut + 8, x + 12, haut + 15), fill=(255, 255, 255))
        if code % 3 == 0:
            dessin.rectangle((x + 2, haut, x + 12, haut + 15), fill=(255, 255, 255))


SIGNES_PSEUDO = 18
"""La longueur du pseudo synthetique : il s'etend de x 124 a 124 + 18 x 15."""


def dessiner_colonne(
    dessin: ImageDraw.ImageDraw, decalage: int, sans_compteurs: tuple[int, ...] = ()
) -> None:
    """La colonne de droite d'apres le profil de reference, deplacee de `decalage`.

    Sans un compteur, sa bande de 51 px disparait et ce qui est au-dessus descend.
    """
    colonne = CATALOGUE.colonne
    pas = CATALOGUE.pas_compteur
    milieu = (colonne.x0 + colonne.x1) // 2
    for rang, blancs in enumerate(colonne.profil):
        source = colonne.y0 + rang
        if not blancs or any(haut <= source < haut + pas for haut in sans_compteurs):
            continue
        y = source + decalage + pas * sum(1 for haut in sans_compteurs if haut > source)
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


@pytest.mark.parametrize("curseur", [(233, 1307), (225, 1320), (675, 1245)])
def test_le_curseur_laisse_sur_la_barre_ne_la_cache_pas(curseur: tuple[int, int]) -> None:
    # Essai du 2026-11-12 : apres le tap sur l'onglet, le point du curseur debordait
    # dans la bande du bas ; la barre a ete lue absente 28 fois de suite.
    ecran = lire_ecran_reels(capture_synthetique(curseur=curseur), CATALOGUE)
    assert ecran.barre_presente and ecran.est_reels


ESSAI_CURSEUR = RELEVE.parent / "essai_reel" / "20261112T092926Z"


@pytest.mark.skipif(not ESSAI_CURSEUR.is_dir(), reason="captures du 2026-11-12 absentes")
@pytest.mark.parametrize(
    "nom", ["003_r01_aller_onglet_reels.jpg", "005_r01_aller_onglet_reels.jpg"]
)
def test_les_reels_au_curseur_sous_l_onglet_sont_les_reels(nom: str) -> None:
    capture = Capture((ESSAI_CURSEUR / nom).read_bytes(), 750, 1334, 0.0)
    assert lire_ecran_reels(capture, CATALOGUE).est_reels


def test_la_colonne_de_droite_est_retrouvee_a_sa_place() -> None:
    assert lire_ecran_reels(capture_synthetique(), CATALOGUE).decalage == 0


@pytest.mark.parametrize("decalage", [-96, -40, 25])
def test_une_banniere_deplace_la_colonne_et_on_la_suit(decalage: int) -> None:
    ecran = lire_ecran_reels(capture_synthetique(decalage=decalage), CATALOGUE)
    assert ecran.decalage == decalage
    aime = lire_ecran_reels(capture_synthetique(decalage=decalage, coeur_rouge=True), CATALOGUE)
    assert aime.coeur_aime and not ecran.coeur_aime


@pytest.mark.parametrize("decalage", [0, -96])
@pytest.mark.parametrize(
    "sans", [(623,), (777,), (623, 777), (917, 1063), (623, 777, 917, 1063)]
)
def test_un_compteur_absent_fait_descendre_le_haut_de_la_colonne(
    decalage: int, sans: tuple[int, ...]
) -> None:
    # Vraie journee du 2026-11-16 : sans compteur sous le commentaire et le repartage,
    # le coeur de kandycars_uae etait 102 px plus bas ; le bas, lui, ne bouge pas.
    ecran = lire_ecran_reels(
        capture_synthetique(decalage=decalage, sans_compteurs=sans), CATALOGUE
    )
    assert ecran.decalage_colonne == decalage
    assert ecran.decalage == decalage + 51 * len(sans)
    assert ecran.decalage_signet == decalage + (51 if 1063 in sans else 0)
    aime = lire_ecran_reels(
        capture_synthetique(decalage=decalage, sans_compteurs=sans, coeur_rouge=True),
        CATALOGUE,
    )
    assert aime.coeur_aime and not ecran.coeur_aime


def test_un_coeur_sans_compteur_se_voit_plus_bas() -> None:
    # Le compteur des likes masque par l'auteur : rien a la place habituelle du coeur,
    # le coeur 51 px plus bas.
    ecran = lire_ecran_reels(capture_synthetique(sans_compteurs=(483,)), CATALOGUE)
    assert ecran.decalage_colonne == 0 and ecran.decalage == 51


def test_un_fond_clair_a_la_place_du_coeur_garde_sa_place_habituelle() -> None:
    # Dans le doute, le coeur reste a sa place habituelle, comme avant le 2026-11-17.
    ecran = lire_ecran_reels(capture_synthetique(fond_coeur=(250, 250, 250)), CATALOGUE)
    assert ecran.decalage == 0


COMPTEURS = RELEVE.parent / "releve_1953_compteurs"


@pytest.mark.skipif(not COMPTEURS.is_dir(), reason="releve du 2026-11-17 absent")
@pytest.mark.parametrize("nom", ["kandycars_plein_ecran.jpg", "kandycars_plein_ecran_2.jpg"])
def test_le_reel_de_la_journee_du_16_se_lit_avec_son_coeur_102_px_plus_bas(nom: str) -> None:
    capture = Capture((COMPTEURS / nom).read_bytes(), 750, 1334, 0.0)
    ecran = lire_ecran_reels(capture, CATALOGUE_REEL_PLEIN_ECRAN_750X1334)
    assert not ecran.barre_presente
    assert ecran.decalage_colonne == 98 and ecran.decalage == 200
    # Le coeur est releve en y 623 a 666 ; son interieur doit tomber dedans.
    zone = CATALOGUE_REEL_PLEIN_ECRAN_750X1334.coeur.decaler(ecran.decalage)
    assert zone.y0 >= 623 and zone.y1 <= 666


def test_le_libelle_ad_sous_le_menu_dit_une_pub() -> None:
    # Les pubs des Reels ont la colonne plus haute (menu en y 1086 au lieu de 1157).
    assert lire_ecran_reels(capture_synthetique(decalage=-71, pub=True), CATALOGUE).est_pub
    assert not lire_ecran_reels(capture_synthetique(decalage=-71), CATALOGUE).est_pub
    assert not lire_ecran_reels(capture_synthetique(), CATALOGUE).est_pub


PUBS = {
    ("20261112T112302Z", "001_initiale.jpg"),  # soluna.app
    ("20261112T092926Z", "039_r03_scroller_reel_suivant.jpg"),  # soluna.app
    ("20261113T093407Z", "001_initiale.jpg"),  # burburcare
}


ESSAIS_DES_PUBS = RELEVE.parent / "essai_reel"


@pytest.mark.skipif(not ESSAIS_DES_PUBS.is_dir(), reason="captures des essais absentes")
def test_seules_les_pubs_relevees_sont_des_pubs() -> None:
    """Toutes les captures des essais : le libelle « Ad » sur les pubs, nulle part ailleurs."""
    trouvees = set()
    for chemin in sorted(ESSAIS_DES_PUBS.glob("2026111*/*.jpg")):
        capture = Capture(chemin.read_bytes(), 750, 1334, 0.0)
        try:
            ecran = lire_ecran_reels(capture, CATALOGUE)
        except ValueError:
            continue
        if ecran.est_pub:
            trouvees.add((chemin.parent.name, chemin.name))
    assert trouvees >= PUBS
    assert {essai for essai, _ in trouvees} <= {essai for essai, _ in PUBS}


ESSAIS_COMPTEURS = {
    # (essai, capture) : (decalage du bas, du coeur), releves a l'oeil le 2026-11-17.
    ("20261111T161225Z", "007_r02_scroller_reel_suivant.jpg"): (-97, -46),
    ("20261113T093407Z", "046_r09_scroller_reel_suivant.jpg"): (0, 51),
    ("20261111T210954Z", "003_r01_aller_onglet_reels.jpg"): (10, 61),
}


@pytest.mark.parametrize(("essai", "nom"), sorted(ESSAIS_COMPTEURS))
def test_les_reels_sans_un_compteur_ont_leur_coeur_a_sa_place(essai: str, nom: str) -> None:
    # highway.darling (envoi sans compteur), gialayn (commentaire sans compteur),
    # brook_crapo en plein defilement (signet sans compteur).
    chemin = RELEVE.parent / "essai_reel" / essai / nom
    if not chemin.is_file():
        pytest.skip("capture absente")
    ecran = lire_ecran_reels(Capture(chemin.read_bytes(), 750, 1334, 0.0), CATALOGUE)
    assert (ecran.decalage_colonne, ecran.decalage) == ESSAIS_COMPTEURS[(essai, nom)]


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


@pytest.mark.parametrize("haut", [930, 990, 1040])
def test_le_pseudo_se_trouve_a_droite_de_l_avatar(haut: int) -> None:
    ecran = lire_ecran_reels(capture_synthetique(pseudo_y=haut), CATALOGUE)
    assert ecran.pseudo is not None
    assert 120 <= ecran.pseudo.x0 <= 128
    assert abs(ecran.pseudo.y0 - haut) <= 2 and abs(ecran.pseudo.y1 - (haut + 16)) <= 2
    # On ne tape que dans le debut du nom.
    assert ecran.pseudo.x1 < 124 + SIGNES_PSEUDO * 15


def test_le_meme_pseudo_deplace_par_la_mise_en_page_reste_le_meme_auteur() -> None:
    # La banniere qui disparait ou l'anneau de story deplacent le pseudo : on le
    # reconnait cale sur sa position, pas a une place fixe.
    def lire(auteur: str, haut: int) -> EcranReels:
        return lire_ecran_reels(capture_synthetique(auteur=auteur, pseudo_y=haut), CATALOGUE)

    avant = lire("ba.byfacee", 930)
    assert not a_change_de_reel(avant, lire("ba.byfacee", 1040), CATALOGUE)
    assert a_change_de_reel(avant, lire("lilbayliie", 930), CATALOGUE)
    assert a_change_de_reel(avant, lire("zoeyiso.xx", 1040), CATALOGUE)


def test_sans_avatar_ni_pseudo_rien_n_est_trouve() -> None:
    # La legende synthetique commence en x 40 : ce n'est pas un pseudo.
    assert lire_ecran_reels(capture_synthetique(), CATALOGUE).pseudo is None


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


def test_un_coeur_rouge_sombre_est_aime() -> None:
    """Le 2026-11-11 a 20 h 12, le like reel a pris en rouge sombre (153, 43, 40)."""
    capture = capture_synthetique(coeur_rouge=False, fond_coeur=(153, 43, 40))
    assert lire_ecran_reels(capture, CATALOGUE).coeur_aime


ESSAI_ROUGE_SOMBRE = RELEVE.parent / "essai_reel" / "20261111T200944Z"


@pytest.mark.skipif(not ESSAI_ROUGE_SOMBRE.is_dir(), reason="captures de l'essai absentes")
def test_le_like_rouge_sombre_de_l_essai_est_lu_aime() -> None:
    def lire(nom: str) -> EcranReels:
        donnees = (ESSAI_ROUGE_SOMBRE / nom).read_bytes()
        return lire_ecran_reels(Capture(donnees, 750, 1334, 0.0), CATALOGUE)

    assert not lire("029_r08_aimer_contenu.jpg").coeur_aime
    assert lire("030_r08_aimer_contenu.jpg").coeur_aime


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


RELEVE_T2 = RELEVE.parent / "releve_1953_t2"


@pytest.mark.skipif(not RELEVE_T2.is_dir(), reason="captures du releve T2 absentes")
def test_le_pseudo_des_reels_releves_est_trouve_a_sa_ligne() -> None:
    """Releve du 2026-11-11 : la ligne du pseudo bouge independamment de la colonne."""

    def pseudo(chemin: Path) -> Zone | None:
        capture = Capture(chemin.read_bytes(), 750, 1334, 0.0)
        return lire_ecran_reels(capture, CATALOGUE).pseudo

    attendus = {
        RELEVE_T2 / "1_reel_suivi_par.jpg": 1019,  # « Followed by » sous la legende
        RELEVE_T2 / "3_retour_meme_reel.jpg": 1019,  # avatar a photo claire
        RELEVE_T2 / "4_reel_precedent.jpg": 978,  # banniere
        RELEVE / "reels_coeur_vide.jpg": 1082,  # mise en page de reference
    }
    for chemin, milieu in attendus.items():
        zone = pseudo(chemin)
        assert zone is not None, chemin.name
        assert abs((zone.y0 + zone.y1) / 2 - milieu) <= 6, chemin.name
        assert 118 <= zone.x0 <= 146, chemin.name
    # Ni sur le profil, ni dans les Messages : pas de pseudo de reel a taper.
    assert pseudo(RELEVE_T2 / "2_profil_autre.jpg") is None
    assert pseudo(RELEVE_T2 / "6_messages.jpg") is None


ESSAI_T2 = RELEVE.parent / "essai_reel" / "20261111T184153Z"


@pytest.mark.skipif(not ESSAI_T2.is_dir(), reason="captures du second essai T2 absentes")
def test_l_anneau_de_story_disparu_ne_change_pas_l_auteur() -> None:
    """Essai T2 du 2026-11-11 : revenu sur linnynova, le pseudo avait bouge de 8 et 16 px."""

    def lire(nom: str) -> EcranReels:
        return lire_ecran_reels(
            Capture((ESSAI_T2 / nom).read_bytes(), 750, 1334, 0.0), CATALOGUE
        )

    quitte = lire("042_r08_scroller_reel_suivant.jpg")
    revenu = lire("046_r09_scroller_reel_precedent.jpg")
    assert not a_change_de_reel(quitte, revenu, CATALOGUE)


ESSAIS = RELEVE.parent / "essai_reel"
COLLABORATIONS = [
    ("20261111T161225Z", "001_initiale.jpg"),  # rollergirlvtg and _calipop
    ("20261111T184153Z", "044_r09_ouvrir_profil_auteur.jpg"),  # dancin_ellie and 2 others
]


@pytest.mark.skipif(not ESSAIS.is_dir(), reason="captures des essais absentes")
@pytest.mark.parametrize(
    "nom", ["005_r01_scroller_reel_suivant.jpg", "009_r03_scroller_reel_precedent.jpg"]
)
def test_la_legende_sous_un_avatar_a_anneau_n_est_pas_prise_pour_le_pseudo(nom: str) -> None:
    # 2026-11-12 : sauter le cercle blanc d'un avatar a anneau faisait prendre la
    # legende de sydneylint (y 1068) pour son pseudo (y 985). Mieux vaut rien.
    capture = Capture((ESSAIS / "20261111T200944Z" / nom).read_bytes(), 750, 1334, 0.0)
    pseudo = lire_ecran_reels(capture, CATALOGUE).pseudo
    assert pseudo is None or pseudo.y1 < 1040


@pytest.mark.skipif(not ESSAIS.is_dir(), reason="captures des essais absentes")
@pytest.mark.parametrize(("essai", "nom"), COLLABORATIONS)
def test_un_reel_en_collaboration_reste_sans_pseudo(essai: str, nom: str) -> None:
    capture = Capture((ESSAIS / essai / nom).read_bytes(), 750, 1334, 0.0)
    assert lire_ecran_reels(capture, CATALOGUE).pseudo is None


ESSAI_PLAFOND = RELEVE.parent / "essai_reel" / "20261111T221231Z"


@pytest.mark.skipif(
    not (ESSAI_PLAFOND.is_dir() and ESSAI_ROUGE_SOMBRE.is_dir()),
    reason="captures des essais du 2026-11-11 au soir absentes",
)
def test_un_pseudo_lu_3_px_plus_bas_reste_le_meme_auteur() -> None:
    """Essai du 2026-11-11 au soir : revenu sur farming.with.taylor, le haut du pseudo
    etait lu 3 px plus bas sur l'herbe (968 puis 971) ; cale sur son bord, la signature
    differait de 13,3 %, au-dessus du seuil. Toleree en hauteur, elle reconnait l'auteur,
    et separe toujours deux pseudos courts proches (hazey_haley et lilith.moorex)."""

    def lire(dossier: Path, nom: str) -> EcranReels:
        capture = Capture((dossier / nom).read_bytes(), 750, 1334, 0.0)
        return lire_ecran_reels(capture, CATALOGUE)

    quitte = lire(ESSAI_PLAFOND, "004_r01_scroller_reel_suivant.jpg")
    revenu = lire(ESSAI_PLAFOND, "007_r02_scroller_reel_precedent.jpg")
    assert not a_change_de_reel(quitte, revenu, CATALOGUE)
    hazey = lire(ESSAI_ROUGE_SOMBRE, "016_r05_scroller_reel_suivant.jpg")
    lilith = lire(ESSAI_ROUGE_SOMBRE, "020_r06_scroller_reel_precedent.jpg")
    assert a_change_de_reel(hazey, lilith, CATALOGUE)


@pytest.mark.skipif(
    not (RELEVE.parent / "essai_reel" / "20261111T161225Z").is_dir(),
    reason="captures de l'essai des gestes humains absentes",
)
def test_un_reel_en_collaboration_n_a_pas_de_pseudo_a_taper() -> None:
    # Deux avatars qui se chevauchent : le pseudo ouvrirait une feuille de choix.
    chemin = RELEVE.parent / "essai_reel" / "20261111T161225Z" / "001_initiale.jpg"
    ecran = lire_ecran_reels(Capture(chemin.read_bytes(), 750, 1334, 0.0), CATALOGUE)
    assert ecran.est_reels and ecran.pseudo is None


@pytest.mark.skipif(not ESSAI_PUB.is_dir(), reason="captures du premier essai absentes")
def test_un_encart_boost_reel_n_a_pas_de_colonne() -> None:
    (chemin,) = ESSAI_PUB.glob("007_*.jpg")
    ecran = lire_ecran_reels(Capture(chemin.read_bytes(), 750, 1334, 0.0), CATALOGUE)
    assert ecran.est_reels and ecran.decalage is None


# ---------------------------------------------------------------------------
# Lecture des zones : la tranche numpy rend exactement ce que rendait getpixel
# ---------------------------------------------------------------------------

ZONES_A_COMPARER = [
    (Zone(664, 300, 716, 1185), 1),  # la colonne de droite, sur toute sa hauteur
    (Zone(0, 1234, 750, 1334), 5),  # la barre d'onglets, au pas de 5
    (Zone(118, 1100, 400, 1140), 2),  # le pseudo, au pas de 2
    (Zone(0, 0, 750, 1334), 7),  # toute l'image, pas qui ne divise pas les bords
    (Zone(745, 1330, 750, 1334), 1),  # le coin bas droit, au ras du bord
    (Zone(10, 10, 10, 20), 1),  # zone vide en largeur
    (Zone(700, 1300, 760, 1340), 1),  # deborde a droite et en bas : retombe sur getpixel
]


@pytest.mark.parametrize("graine", [0, 1, 2])
@pytest.mark.parametrize(("zone", "pas"), ZONES_A_COMPARER)
def test_la_lecture_d_une_zone_est_celle_de_getpixel(zone: Zone, pas: int, graine: int) -> None:
    rng = np.random.default_rng(graine)
    image = Image.fromarray(rng.integers(0, 256, (1334, 750, 3), dtype=np.uint8), "RGB")
    pixels = np.asarray(image)
    if zone.x1 > 750 or zone.y1 > 1334:
        with pytest.raises(IndexError):
            lire_zone_rvb(image, pixels, zone, pas)
        return
    attendu = [
        image.getpixel((x, y))
        for x in range(zone.x0, zone.x1, pas)
        for y in range(zone.y0, zone.y1, pas)
    ]
    lu = lire_zone_rvb(image, pixels, zone, pas)
    assert lu == attendu
    assert all(type(canal) is int for p in lu for canal in p)
