"""La perception du fil d'accueil : sur des ecrans dessines, et sur le releve du 1953.

Chantier F du 2026-11-13. Les ecrans dessines collent le signet de reference du
catalogue la ou doit etre une rangee d'actions ; le releve, hors depot, est lu s'il
est present.
"""

from __future__ import annotations

import io
from pathlib import Path

import pytest
from PIL import Image, ImageDraw

from insta_sender.perception.ecran_fil import (
    CATALOGUE_FIL_750X1334,
    a_defile,
    lire_ecran_fil,
    rangee_courante,
)
from insta_sender.perception.ecran_reels import Zone
from insta_sender.transport.modeles import Capture

RELEVE_FIL = Path(__file__).resolve().parent.parent / "captures" / "releve_1953_fil"
SIGNET = CATALOGUE_FIL_750X1334.signet


def fil_synthetique(
    *,
    rangees: tuple[tuple[int, bool, int | None], ...] = (),
    entetes: tuple[int, ...] = (),
    accueil_plein: bool = True,
    fond: tuple[int, int, int] = (254, 254, 254),
    image: tuple[int, int, int, int] | None = None,
    pubs: tuple[int, ...] = (),
) -> Capture:
    """Un fil dessine : barre claire, rangees d'actions, en-tetes de post.

    `rangees` : (centre, coeur aime, abscisse du point bleu ou None). `entetes` : le
    haut de chaque ligne de pseudo. `accueil_plein` faux dessine l'icone de l'accueil
    en contour, comme sur la messagerie. `image` peint un rectangle de couleur (x0,
    y0, x1, y1), pour qu'un fil defile se distingue d'un autre.
    """
    picture = Image.new("RGB", (750, 1334), fond)
    dessin = ImageDraw.Draw(picture)
    if image is not None:
        dessin.rectangle(image, fill=(150, 90, 60))
    for centre in pubs:
        # La bande « Sign up > » d'une pub, comme celle de hofstrau le 2026-11-13.
        dessin.rectangle((0, centre - 132, 750, centre - 48), fill=(13, 53, 125))
        dessin.rectangle((35, centre - 98, 131, centre - 82), fill=(255, 255, 255))
        dessin.rectangle((696, centre - 100, 708, centre - 80), fill=(255, 255, 255))
    dessin.rectangle((0, 1240, 750, 1334), fill=(250, 250, 250))
    for x in (75, 225, 375, 525, 675):
        plein = x == 75 and accueil_plein
        dessin.rectangle(
            (x - 18, 1268, x + 18, 1304),
            fill=(20, 20, 22) if plein else None,
            outline=(20, 20, 22),
            width=4,
        )
    signet = Image.new("L", (SIGNET.x1 - SIGNET.x0, SIGNET.hauteur))
    signet.putdata([v for ligne in SIGNET.gris for v in ligne])
    for centre, aime, point in rangees:
        picture.paste(signet.convert("RGB"), (SIGNET.x0, centre - SIGNET.centre))
        if aime:
            dessin.ellipse((28, centre - 18, 66, centre + 18), fill=(255, 48, 64))
        else:
            dessin.ellipse((28, centre - 18, 66, centre + 18), outline=(10, 10, 10), width=4)
        if point is not None:
            for x in range(point - 40, point + 60, 20):
                couleur = (85, 95, 255) if x == point else (225, 222, 228)
                dessin.ellipse((x - 5, centre - 59, x + 5, centre - 49), fill=couleur)
    for haut in entetes:
        dessin.ellipse((22, haut - 18, 84, haut + 44), fill=(160, 110, 90))
        for rang in range(9):
            x = 107 + rang * 16
            dessin.rectangle((x, haut, x + 11, haut + 20), fill=(15, 15, 15))
    tampon = io.BytesIO()
    picture.save(tampon, format="JPEG", quality=92)
    return Capture(tampon.getvalue(), 750, 1334, 0.0)


def test_un_fil_dessine_se_lit() -> None:
    ecran = lire_ecran_fil(fil_synthetique(rangees=((500, False, None),), entetes=(180,)))
    assert ecran.est_fil and ecran.barre_presente
    assert [r.y for r in ecran.rangees] == [500]
    rangee = ecran.rangees[0]
    assert not rangee.coeur_aime and rangee.point_carrousel is None
    assert rangee.coeur.contient(47, 500)
    assert len(ecran.pseudos) == 1 and ecran.pseudos[0].contient(120, 190)


def test_un_coeur_rouge_est_aime() -> None:
    ecran = lire_ecran_fil(fil_synthetique(rangees=((500, True, None),)))
    assert ecran.rangees[0].coeur_aime


def test_l_accueil_en_contour_n_est_pas_le_fil() -> None:
    # La messagerie : barre claire aussi, mais l'icone de l'accueil est vide.
    assert not lire_ecran_fil(fil_synthetique(accueil_plein=False)).est_fil


def test_un_carrousel_a_son_point_bleu_et_une_image_a_balayer() -> None:
    ecran = lire_ecran_fil(fil_synthetique(rangees=((900, False, 335),)))
    rangee = ecran.rangees[0]
    assert rangee.point_carrousel is not None and abs(rangee.point_carrousel - 335) <= 2
    assert rangee.image is not None and rangee.image.y1 <= 900 - 80


def test_un_carrousel_trop_haut_n_a_pas_d_image_a_balayer() -> None:
    ecran = lire_ecran_fil(fil_synthetique(rangees=((200, False, 335),)))
    assert ecran.rangees[0].point_carrousel is not None
    assert ecran.rangees[0].image is None


def test_la_rangee_courante_est_la_plus_basse_hors_des_zones_interdites() -> None:
    ecran = lire_ecran_fil(fil_synthetique(rangees=((300, False, None), (800, False, None))))
    assert [r.y for r in ecran.rangees] == [300, 800]
    courante = rangee_courante(ecran)
    assert courante is not None and courante.y == 800
    # Le coeur du bas sous AssistiveTouch, a sa place du 2026-11-11 au 2026-11-15 :
    # on prend celui du haut.
    sous_le_bouton = rangee_courante(ecran, (Zone(0, 735, 130, 865),))
    assert sous_le_bouton is not None and sous_le_bouton.y == 300
    assert rangee_courante(ecran, (Zone(0, 0, 750, 1334),)) is None


def test_un_fil_qui_bouge_a_defile_un_fil_immobile_non() -> None:
    avant = lire_ecran_fil(fil_synthetique(image=(0, 200, 750, 700)))
    meme = lire_ecran_fil(fil_synthetique(image=(0, 200, 750, 700)))
    apres = lire_ecran_fil(fil_synthetique(image=(0, 700, 750, 1200)))
    assert a_defile(avant, apres, CATALOGUE_FIL_750X1334)
    assert not a_defile(avant, meme, CATALOGUE_FIL_750X1334)


def test_une_capture_d_une_autre_taille_est_refusee() -> None:
    capture = fil_synthetique()
    with pytest.raises(ValueError, match="catalogue attend"):
        lire_ecran_fil(Capture(capture.donnees, 1170, 2532, 0.0))


# -- le releve du 2026-11-13 ------------------------------------------------------

ATTENDU = {
    # capture : (centres des rangees a 3 px pres, carrousels, haut des pseudos)
    "00_accueil.jpg": ([], [], [171]),
    "01_rangee.jpg": ([405], [405], [591]),
    "02_haut.jpg": ([], [], []),
    "03_fil.jpg": ([], [], []),
    "04_fil.jpg": ([1063], [], []),
    "05_fil.jpg": ([388], [], []),
    "06_fil.jpg": ([], [], [905]),
    "07_fil.jpg": ([], [], [220]),
    "08_fil.jpg": ([684], [684], []),
    "09_fil.jpg": ([], [], [140]),
    "10_fil.jpg": ([703], [703], [925]),
    "11_fil.jpg": ([843], [843], [224]),
    "12_fil.jpg": ([159], [159], []),
    "13_fil.jpg": ([694], [], [914]),
    "14_fil.jpg": ([1189], [], [229]),
}


@pytest.mark.skipif(not RELEVE_FIL.is_dir(), reason="releve du fil du 2026-11-13 absent")
@pytest.mark.parametrize("nom", sorted(ATTENDU))
def test_le_releve_du_fil_se_lit(nom: str) -> None:
    rangees, carrousels, pseudos = ATTENDU[nom]
    ecran = lire_ecran_fil(Capture((RELEVE_FIL / nom).read_bytes(), 750, 1334, 0.0))
    assert ecran.est_fil
    assert len(ecran.rangees) == len(rangees)
    for rangee, y in zip(ecran.rangees, rangees, strict=True):
        assert abs(rangee.y - y) <= 3
        assert not rangee.coeur_aime
        assert (rangee.point_carrousel is not None) == (y in carrousels)
    assert [p.y0 for p in ecran.pseudos] == pseudos


def test_la_bande_sign_up_au_dessus_de_la_rangee_dit_une_pub() -> None:
    pub = fil_synthetique(rangees=((900, False, None),), pubs=(900,))
    (rangee,) = lire_ecran_fil(pub).rangees
    assert rangee.est_pub
    (rangee,) = lire_ecran_fil(fil_synthetique(rangees=((900, False, None),))).rangees
    assert not rangee.est_pub
    # Une video sombre unie au-dessus de la rangee, sans texte ni chevron : pas une pub.
    sombre = fil_synthetique(rangees=((900, False, None),), image=(0, 400, 750, 852))
    (rangee,) = lire_ecran_fil(sombre).rangees
    assert not rangee.est_pub


@pytest.mark.skipif(not RELEVE_FIL.is_dir(), reason="releve du fil du 2026-11-13 absent")
def test_le_libelle_ad_sous_le_pseudo_dit_une_pub_meme_sans_bande_visible() -> None:
    # 13_fil : l'en-tete de la pub hofstrau est en bas, sa bande « Sign up » hors ecran.
    entetes = {}
    for chemin in sorted(RELEVE_FIL.glob("*.jpg")):
        ecran = lire_ecran_fil(Capture(chemin.read_bytes(), 750, 1334, 0.0))
        if ecran.entetes_pub:
            entetes[chemin.name] = [p.y0 for p in ecran.entetes_pub]
    assert entetes == {"13_fil.jpg": [914], "14_fil.jpg": [229]}


@pytest.mark.skipif(not RELEVE_FIL.is_dir(), reason="releve du fil du 2026-11-13 absent")
def test_seule_la_pub_du_releve_du_fil_est_une_pub() -> None:
    pubs = {}
    for chemin in sorted(RELEVE_FIL.glob("*.jpg")):
        ecran = lire_ecran_fil(Capture(chemin.read_bytes(), 750, 1334, 0.0))
        pubs[chemin.name] = [r.y for r in ecran.rangees if r.est_pub]
    assert {nom: ys for nom, ys in pubs.items() if ys} == {"14_fil.jpg": [1189]}


RELEVE_T4 = RELEVE_FIL.parent / "releve_1953_t4"


@pytest.mark.skipif(not RELEVE_T4.is_dir(), reason="releve des ecrans inattendus absent")
def test_aucun_ecran_des_reels_ni_feuille_ni_messagerie_n_est_le_fil() -> None:
    for chemin in sorted(RELEVE_T4.glob("*.jpg")):
        ecran = lire_ecran_fil(Capture(chemin.read_bytes(), 750, 1334, 0.0))
        assert not ecran.est_fil, chemin.name
        assert not ecran.rangees and not ecran.pseudos, chemin.name
