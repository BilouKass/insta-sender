"""Ouvrir Instagram par son icone et le fermer en fin de session (2026-11-14).

Instagram se ferme a la fin de chaque session, a la demande de Baptiste, et se rouvre au
debut de la suivante par un tap sur son icone, jamais par l'application d'aide d'ALI.
"""

from __future__ import annotations

import io
from pathlib import Path

import pytest
from PIL import Image, ImageDraw

from insta_sender.action.reel import Catalogues, ExecutantReel
from insta_sender.interface.actions import primitive_depuis
from insta_sender.perception.ecran_accueil_ios import lire_accueil_ios
from insta_sender.perception.ecran_selecteur_ios import icone_instagram_au_selecteur
from insta_sender.perception.ecrans import Ecran
from insta_sender.transport.aliremote.traduction import vers_action
from insta_sender.transport.capacites import CapacitesAppareil
from insta_sender.transport.erreurs import ErreurPlateforme, PrimitiveNonSupportee
from insta_sender.transport.modeles import (
    Accuse,
    Balayage,
    Capture,
    FermerApplication,
    NomTouche,
    Primitive,
    Tap,
    Touche,
)
from insta_sender.transport.profils import CAPACITES_ALIREMOTE, MODELE_COUT_ALIREMOTE
from insta_sender.transport.rejeu import AppareilRejeu
from tests.test_ecran_reels import CATALOGUE, capture_synthetique
from tests.test_executant_reel import Horloge, _appareil, _main

CAPTURES = Path(__file__).resolve().parent.parent / "captures"


def _jpeg(image: Image.Image) -> Capture:
    tampon = io.BytesIO()
    image.save(tampon, format="JPEG", quality=92)
    return Capture(tampon.getvalue(), 750, 1334, 0.0)


def accueil_ios_synthetique(icone: tuple[int, int] | None = (288, 808)) -> Capture:
    """L'ecran d'accueil : fond sombre, des icones unies, et celle d'Instagram si demandee.

    Les voisines singent celles du 1953 : une orange seule (Brave, Livres), une magenta et
    violette sans orange (iTunes), une orange et magenta sans glyphe blanc (un reel rose).
    """
    image = Image.new("RGB", (750, 1334), (20, 30, 50))
    dessin = ImageDraw.Draw(image)

    Couleur = tuple[int, int, int]

    def carre(x: int, y: int, gauche: Couleur, droite: Couleur) -> None:
        dessin.rectangle((x - 58, y - 58, x, y + 58), fill=gauche)
        dessin.rectangle((x, y - 58, x + 58, y + 58), fill=droite)

    carre(633, 980, (250, 110, 20), (250, 110, 20))  # orange seule
    carre(116, 636, (220, 40, 170), (140, 60, 220))  # magenta et violet
    carre(461, 464, (250, 120, 20), (220, 40, 170))  # orange et magenta, sans glyphe
    if icone is not None:
        x, y = icone
        carre(x, y, (250, 120, 20), (220, 40, 170))
        dessin.rectangle((x - 20, y - 20, x + 20, y + 20), outline=(255, 255, 255), width=6)
    return _jpeg(image)


# -- la perception de l'ecran d'accueil -------------------------------------------


def test_l_icone_d_instagram_se_trouve_et_pas_ses_voisines() -> None:
    icone = lire_accueil_ios(accueil_ios_synthetique()).icone_instagram
    assert icone is not None and icone.contient(288, 808)
    assert lire_accueil_ios(accueil_ios_synthetique(icone=None)).icone_instagram is None


def test_un_ecran_des_reels_n_a_pas_d_icone_d_instagram() -> None:
    assert lire_accueil_ios(capture_synthetique()).icone_instagram is None


ACCUEILS = {
    "releve_1953_recherche/00_depart.jpg",
    "releve_1953_recherche/12_ferme.jpg",
    "releve_1953_t4/09_accueil_ios.jpg",
    "releve_1953_messages/01_page2.jpg",
    "releve_1953_messages/11_ferme.jpg",
    "essai_reel/20261112T085611Z/001_initiale.jpg",
    "essai_reel/20261112T085611Z/002_remise_en_ordre.jpg",
}


@pytest.mark.skipif(not CAPTURES.is_dir(), reason="captures absentes")
def test_sur_les_captures_l_icone_n_est_trouvee_que_sur_l_ecran_d_accueil() -> None:
    # Releve du 2026-11-14 : 628 captures, l'icone sur les cinq ecrans d'accueil et
    # nulle part ailleurs (des reels roses et orange passaient le seul test des couleurs).
    # Les releves figes et les essais horodates d'avant le 2026-11-14 : les essais
    # suivants ouvrent et ferment Instagram, et ajoutent des ecrans d'accueil.
    figees = [
        *CAPTURES.glob("releve_1953*/*.jpg"),
        *CAPTURES.glob("essai_reel/2026111[0-3]T*/*.jpg"),
        *CAPTURES.glob("essai_reel/fil_*/*.jpg"),
    ]
    for chemin in sorted(figees):
        relatif = chemin.relative_to(CAPTURES).as_posix()
        if relatif.startswith("releve_1953_assistivetouch"):
            continue  # le deplacement du bouton, sur l'ecran d'accueil (2026-11-15)
        try:
            icone = lire_accueil_ios(Capture(chemin.read_bytes(), 750, 1334, 0.0))
        except ValueError:
            continue  # une capture d'une autre taille
        if relatif in ACCUEILS:
            assert icone.icone_instagram is not None, relatif
            assert icone.icone_instagram.contient(288, 808), relatif
        else:
            assert icone.icone_instagram is None, relatif


# -- l'executant -----------------------------------------------------------------


def _executant(*captures: Capture, humain: bool = False) -> tuple[ExecutantReel, object]:
    appareil = _appareil(*captures)
    horloge = Horloge()
    executant = ExecutantReel(
        appareil,  # type: ignore[arg-type]
        Catalogues(reels=CATALOGUE),
        attendre=horloge.attendre,
        horloge=horloge,
        main=_main() if humain else None,
    )
    return executant, appareil


def test_deja_ouvert_on_ne_touche_a_rien() -> None:
    executant, appareil = _executant(capture_synthetique())
    assert executant.ouvrir_instagram()
    assert appareil.primitives == []  # type: ignore[attr-defined]


@pytest.mark.parametrize("humain", [False, True])
def test_depuis_l_ecran_d_accueil_on_tape_l_icone(humain: bool) -> None:
    executant, appareil = _executant(
        accueil_ios_synthetique(), capture_synthetique(), humain=humain
    )
    assert executant.ouvrir_instagram()
    (tap,) = appareil.primitives  # type: ignore[attr-defined]
    assert isinstance(tap, Tap) and abs(tap.x - 288) <= 44 and abs(tap.y - 808) <= 44
    assert executant.ecran_cru is Ecran.FIL


def test_une_autre_application_devant_on_passe_par_la_touche_accueil() -> None:
    autre = capture_synthetique(sans_barre=True)
    executant, appareil = _executant(autre, accueil_ios_synthetique(), capture_synthetique())
    assert executant.ouvrir_instagram()
    touche, tap = appareil.primitives  # type: ignore[attr-defined]
    assert touche == Touche(NomTouche.ACCUEIL) and isinstance(tap, Tap)


def test_une_icone_sur_une_autre_page_se_cherche_par_un_balayage() -> None:
    page_1 = accueil_ios_synthetique(icone=None)
    executant, appareil = _executant(
        page_1, page_1, accueil_ios_synthetique(), capture_synthetique()
    )
    assert executant.ouvrir_instagram()
    _, balayage, tap = appareil.primitives  # type: ignore[attr-defined]
    assert isinstance(balayage, Balayage) and balayage.x2 < balayage.x1
    assert isinstance(tap, Tap)


def test_sans_icone_nulle_part_on_abandonne_sans_taper() -> None:
    page = accueil_ios_synthetique(icone=None)
    executant, appareil = _executant(page)
    assert not executant.ouvrir_instagram()
    assert not any(isinstance(p, Tap) for p in appareil.primitives)  # type: ignore[attr-defined]


def test_fermer_lance_la_carte_et_l_ecran_d_accueil_revient() -> None:
    executant, appareil = _executant(capture_synthetique(), accueil_ios_synthetique())
    assert executant.fermer_instagram()
    assert appareil.primitives == [FermerApplication()]  # type: ignore[attr-defined]


def test_deja_sur_l_ecran_d_accueil_on_ne_ferme_rien() -> None:
    # Un lancer de carte depuis l'ecran d'accueil fermerait une autre application.
    executant, appareil = _executant(accueil_ios_synthetique())
    assert executant.fermer_instagram()
    assert appareil.primitives == []  # type: ignore[attr-defined]


def test_une_fermeture_qui_laisse_instagram_devant_est_un_echec() -> None:
    executant, _ = _executant(capture_synthetique(), capture_synthetique())
    assert not executant.fermer_instagram()


def selecteur_synthetique(x_icone: int | None = 156) -> Capture:
    """Le selecteur d'apps : fond sombre, une carte claire, et son icone au-dessus.

    `x_icone` None : la carte d'une autre application, a l'icone bleue.
    """
    image = Image.new("RGB", (750, 1334), (12, 18, 30))
    dessin = ImageDraw.Draw(image)
    x = x_icone if x_icone is not None else 156
    dessin.rectangle((x - 56, 166, min(750, x + 494), 1142), fill=(250, 250, 252))
    if x_icone is None:
        dessin.rectangle((x - 28, 93, x + 28, 149), fill=(30, 120, 240))
    else:
        dessin.rectangle((x - 28, 93, x, 149), fill=(250, 120, 20))
        dessin.rectangle((x, 93, x + 28, 149), fill=(220, 40, 170))
    return _jpeg(image)


def test_l_icone_d_instagram_se_trouve_au_selecteur_et_pas_une_autre() -> None:
    trouvee = icone_instagram_au_selecteur(selecteur_synthetique())
    assert trouvee is not None and abs(trouvee - 156) <= 8
    assert icone_instagram_au_selecteur(selecteur_synthetique(None)) is None
    assert icone_instagram_au_selecteur(capture_synthetique()) is None


RELEVE_SELECTEUR = CAPTURES / "releve_statut_compte/20261211/14_selecteur.jpg"


@pytest.mark.skipif(not RELEVE_SELECTEUR.is_file(), reason="captures absentes")
def test_sur_le_releve_la_carte_est_trouvee() -> None:
    capture = Capture(RELEVE_SELECTEUR.read_bytes(), 750, 1334, 0.0)
    trouvee = icone_instagram_au_selecteur(capture)
    assert trouvee is not None and abs(trouvee - 156) <= 8


def test_app_close_sans_effet_la_carte_est_lancee_de_la_ou_elle_est() -> None:
    # Releve du 2026-12-11 : seule application ouverte, sa carte est centree et
    # `app_close` la manque. Une seule fois `app_close` : il fermerait une autre carte.
    executant, appareil = _executant(
        capture_synthetique(),
        capture_synthetique(),
        selecteur_synthetique(),
        accueil_ios_synthetique(),
    )
    assert executant.fermer_instagram()
    fermer, selecteur, lancer = appareil.primitives  # type: ignore[attr-defined]
    assert fermer == FermerApplication() and selecteur == Touche(NomTouche.MULTITACHE)
    assert isinstance(lancer, Balayage) and lancer.x1 == lancer.x2 and lancer.y2 < lancer.y1
    assert 100 < lancer.x1 < 650, "dans la carte centree"


def test_une_carte_qui_reste_est_un_echec_et_le_selecteur_est_quitte() -> None:
    executant, appareil = _executant(
        capture_synthetique(),
        capture_synthetique(),
        selecteur_synthetique(),
        selecteur_synthetique(),
    )
    assert not executant.fermer_instagram()
    assert appareil.primitives[-1] == Touche(NomTouche.ACCUEIL)  # type: ignore[attr-defined]


def test_un_ecran_sans_barre_n_est_plus_pris_pour_une_fermeture() -> None:
    # Le menu du profil ou une story n'ont pas de barre d'onglets : Instagram est devant.
    sans_barre = capture_synthetique(sans_barre=True)
    executant, appareil = _executant(
        sans_barre, sans_barre, selecteur_synthetique(), accueil_ios_synthetique()
    )
    assert executant.fermer_instagram()
    assert any(isinstance(p, Balayage) for p in appareil.primitives)  # type: ignore[attr-defined]


def test_instagram_absent_du_selecteur_est_deja_ferme() -> None:
    autre = selecteur_synthetique(None)
    executant, appareil = _executant(
        capture_synthetique(sans_barre=True), accueil_ios_synthetique(icone=None), autre, autre
    )
    assert executant.fermer_instagram()
    primitives = appareil.primitives  # type: ignore[attr-defined]
    assert not any(isinstance(p, Balayage) for p in primitives), "la carte d'une autre app"
    assert primitives[-1] == Touche(NomTouche.ACCUEIL)


@pytest.mark.parametrize(("code", "ferme"), [("command_rejected", True), ("autre", False)])
def test_seul_le_refus_de_fermeture_d_ali_mene_au_selecteur(code: str, ferme: bool) -> None:
    class Refuse(AppareilRejeu):
        def executer(self, primitive: Primitive) -> Accuse:
            accuse = super().executer(primitive)
            if isinstance(primitive, FermerApplication):
                raise ErreurPlateforme("refuse", code_plateforme=code)
            return accuse

    horloge = Horloge()
    images = (
        capture_synthetique(),
        capture_synthetique(),
        selecteur_synthetique(),
        accueil_ios_synthetique(),
    )
    appareil = Refuse(
        "rejeu-01",
        CAPACITES_ALIREMOTE,
        MODELE_COUT_ALIREMOTE,
        images=[image.donnees for image in images],
    )
    executant = ExecutantReel(
        appareil, Catalogues(reels=CATALOGUE), attendre=horloge.attendre, horloge=horloge
    )
    assert executant.fermer_instagram() is ferme


# -- le transport et l'action en JSON --------------------------------------------


def test_chez_ali_fermer_est_app_close() -> None:
    assert vers_action(FermerApplication()) == {"type": "app_close"}


def test_une_plateforme_qui_ne_ferme_pas_refuse_la_primitive() -> None:
    with pytest.raises(PrimitiveNonSupportee, match="fermeture"):
        CapacitesAppareil(largeur=750, hauteur=1334).verifier(FermerApplication())


def test_l_action_json_fermer_application() -> None:
    assert primitive_depuis({"type": "fermer_application"}) == FermerApplication()
