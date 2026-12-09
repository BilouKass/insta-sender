"""La recherche jouee en reel (R3, R4 du 2026-11-14) : perception et executant.

Ecrans dessines d'apres le releve du 1953 (`captures/releve_1953_recherche/`, hors depot),
qui est relu s'il est present.
"""

from __future__ import annotations

import io
from pathlib import Path

import pytest
from PIL import Image, ImageDraw

from insta_sender.action.executant import DemandeAction, IssueAction, SessionInterrompue
from insta_sender.action.reel import NON_JOUE_PLEIN_ECRAN, Catalogues, ExecutantReel
from insta_sender.perception.ecran_recherche import (
    CATALOGUE_RECHERCHE_750X1334,
    CATALOGUE_VISIONNEUSE_750X1334,
    lire_ecran_recherche,
)
from insta_sender.perception.ecran_reels import lire_ecran_reels
from insta_sender.perception.ecrans import Ecran
from insta_sender.transport.modeles import Balayage, Capture, NomTouche, Tap, Texte, Touche
from tests.test_ecran_reels import CATALOGUE, capture_synthetique
from tests.test_executant_reel import Horloge, _appareil, _main

RELEVE = Path(__file__).resolve().parent.parent / "captures" / "releve_1953_recherche"
R = CATALOGUE_RECHERCHE_750X1334
V = CATALOGUE_VISIONNEUSE_750X1334
DRAPEAUX = ("est_explorer", "est_champ_actif", "est_resultats", "est_visionneuse")


def _jpeg(image: Image.Image) -> Capture:
    tampon = io.BytesIO()
    image.save(tampon, format="JPEG", quality=92)
    return Capture(tampon.getvalue(), 750, 1334, 0.0)


def _barre(dessin: ImageDraw.ImageDraw) -> None:
    """La barre claire : accueil en contour, loupe pleine (l'onglet actif)."""
    dessin.rectangle((0, 1240, 750, 1334), fill=(250, 250, 250))
    for x in (75, 225, 375, 525, 675):
        dessin.rectangle(
            (x - 18, 1268, x + 18, 1304),
            fill=(20, 20, 22) if x == 525 else None,
            outline=(20, 20, 22),
            width=4,
        )


def _chevron(dessin: ImageDraw.ImageDraw, couleur: tuple[int, int, int]) -> None:
    dessin.line((70, 72, 45, 90, 70, 108), fill=couleur, width=6)


def ecran_recherche(quoi: str) -> Capture:
    """`explorer`, `champ` ou `resultats`, dessines d'apres le releve."""
    image = Image.new("RGB", (750, 1334), (254, 254, 254))
    dessin = ImageDraw.Draw(image)
    for x in range(0, 750, 250):  # une grille de vignettes
        dessin.rectangle((x + 4, 420, x + 246, 1200), fill=(120, 90, 70))
    if quoi == "explorer":
        dessin.rounded_rectangle((35, 45, 640, 130), radius=40, fill=(238, 238, 240))
        dessin.rectangle((680, 70, 710, 108), fill=(15, 15, 15))  # le signet
        _barre(dessin)
    elif quoi == "champ":
        dessin.rounded_rectangle((95, 45, 700, 130), radius=40, fill=(238, 238, 240))
        _chevron(dessin, (15, 15, 15))
        _barre(dessin)
    elif quoi == "resultats":
        dessin.rounded_rectangle((110, 45, 715, 130), radius=40, fill=(238, 238, 240))
        _chevron(dessin, (15, 15, 15))
        dessin.rounded_rectangle((30, 1240, 720, 1325), radius=40, fill=(245, 245, 245))
    else:
        raise ValueError(quoi)
    return _jpeg(image)


def visionneuse(auteur: str = "spensah", coeur_rouge: bool = False) -> Capture:
    """Un resultat ouvert : fond noir, colonne de la visionneuse, auteur, coeur."""
    image = Image.new("RGB", (750, 1334), (0, 0, 0))
    dessin = ImageDraw.Draw(image)
    colonne = V.colonne
    for rang, blancs in enumerate(colonne.profil):
        n = round(blancs)
        if n:
            y = colonne.y0 + rang
            dessin.line((colonne.x0, y, colonne.x0 + n - 1, y), fill=(255, 255, 255))
    coeur = V.coeur
    if coeur_rouge:
        dessin.rectangle((coeur.x0, coeur.y0, coeur.x1, coeur.y1), fill=(252, 54, 87))
    else:
        dessin.rectangle(
            (coeur.x0, coeur.y0, coeur.x1, coeur.y1), outline=(255, 255, 255), width=3
        )
    for rang, lettre in enumerate(auteur):
        hauteur = 14 + (ord(lettre) % 7) * 6
        x = 40 + rang * 22
        dessin.rectangle((x, 1150, x + 14, 1150 + hauteur), fill=(255, 255, 255))
    _chevron(dessin, (255, 255, 255))
    return _jpeg(image)


def _drapeaux(capture: Capture) -> set[str]:
    ecran = lire_ecran_recherche(capture)
    return {k for k in DRAPEAUX if getattr(ecran, k)}


# -- la perception ------------------------------------------------------------------


@pytest.mark.parametrize(
    ("quoi", "attendu"),
    [
        ("explorer", "est_explorer"),
        ("champ", "est_champ_actif"),
        ("resultats", "est_resultats"),
    ],
)
def test_les_ecrans_dessines_de_la_recherche_se_lisent(quoi: str, attendu: str) -> None:
    assert _drapeaux(ecran_recherche(quoi)) == {attendu}


def test_la_visionneuse_dessinee_se_lit_avec_sa_colonne() -> None:
    capture = visionneuse()
    assert _drapeaux(capture) == {"est_visionneuse"}
    ecran = lire_ecran_reels(capture, V)
    assert ecran.decalage == 0 and not ecran.coeur_aime
    assert lire_ecran_reels(visionneuse(coeur_rouge=True), V).coeur_aime


RELEVE_ATTENDU = {
    "00_depart.jpg": None,
    "01_ouverture.jpg": None,
    "02_onglet.jpg": "est_explorer",
    "03_champ.jpg": "est_champ_actif",
    "04_saisi.jpg": "est_champ_actif",
    "05_entree.jpg": "est_resultats",
    "06_ouvert.jpg": "est_visionneuse",
    "07_suivant.jpg": "est_visionneuse",
    "08_retour1.jpg": "est_resultats",
    "09_retour2.jpg": "est_explorer",
    "10_reel_explorer.jpg": None,
    "11_retour_explorer.jpg": "est_explorer",
}


@pytest.mark.skipif(not RELEVE.is_dir(), reason="releve de la recherche absent")
@pytest.mark.parametrize("nom", sorted(RELEVE_ATTENDU))
def test_le_releve_de_la_recherche_se_lit(nom: str) -> None:
    attendu = RELEVE_ATTENDU[nom]
    capture = Capture((RELEVE / nom).read_bytes(), 750, 1334, 0.0)
    assert _drapeaux(capture) == ({attendu} if attendu else set())


# -- l'executant ------------------------------------------------------------------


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


ALLER = DemandeAction("aller_onglet_recherche", 0.0)
SAISIR = DemandeAction("saisir_terme_recherche", 4.0, "hashtag #jeeplife", "#jeeplife")
PARCOURIR = DemandeAction("parcourir_resultats", 3.0)
OUVRIR = DemandeAction("ouvrir_reel_depuis_resultats", 0.0)
QUITTER = DemandeAction("quitter_recherche", 0.0)


def test_depuis_les_reels_la_loupe_mene_a_explorer() -> None:
    executant, appareil = _executant(capture_synthetique(), ecran_recherche("explorer"))
    assert executant.executer(ALLER).issue is IssueAction.FAITE
    (tap,) = appareil.primitives  # type: ignore[attr-defined]
    assert isinstance(tap, Tap) and R.cible_onglet.contient(tap.x, tap.y)
    assert executant.ecran_cru is Ecran.RECHERCHE


def test_sans_terme_on_ne_tape_rien() -> None:
    executant, appareil = _executant(ecran_recherche("explorer"))
    resultat = executant.executer(DemandeAction("saisir_terme_recherche", 4.0))
    assert resultat.issue is IssueAction.ECHOUEE and resultat.raison == "aucun terme"
    assert appareil.primitives == []  # type: ignore[attr-defined]


@pytest.mark.parametrize("humain", [False, True])
def test_le_terme_se_tape_puis_entree_donne_les_resultats(humain: bool) -> None:
    executant, appareil = _executant(
        ecran_recherche("explorer"),
        ecran_recherche("champ"),
        ecran_recherche("champ"),
        ecran_recherche("resultats"),
        humain=humain,
    )
    resultat = executant.executer(SAISIR)
    assert resultat.issue is IssueAction.FAITE, resultat.raison
    tap, texte, entree = appareil.primitives  # type: ignore[attr-defined]
    assert isinstance(tap, Tap) and R.cible_champ.contient(tap.x, tap.y)
    assert texte == Texte("#jeeplife")
    assert entree == Touche(NomTouche.ENTREE)
    assert resultat.duree_s >= 4.0


def test_un_second_terme_repart_d_explorer_par_le_chevron() -> None:
    executant, appareil = _executant(
        ecran_recherche("resultats"),
        ecran_recherche("explorer"),
        ecran_recherche("champ"),
        ecran_recherche("champ"),
        ecran_recherche("resultats"),
    )
    assert executant.executer(SAISIR).issue is IssueAction.FAITE
    chevron = appareil.primitives[0]  # type: ignore[attr-defined]
    assert isinstance(chevron, Tap) and R.cible_chevron.contient(chevron.x, chevron.y)


def test_des_resultats_se_parcourent_par_un_balayage_dans_la_grille() -> None:
    executant, appareil = _executant(ecran_recherche("resultats"), ecran_recherche("resultats"))
    assert executant.executer(PARCOURIR).issue is IssueAction.FAITE
    (balayage,) = appareil.primitives  # type: ignore[attr-defined]
    assert isinstance(balayage, Balayage) and balayage.y2 < balayage.y1
    zone = R.zone_grille
    assert zone.contient(balayage.x1, balayage.y1) and zone.contient(balayage.x2, balayage.y2)


def test_un_resultat_ouvert_passe_en_plein_ecran() -> None:
    executant, appareil = _executant(ecran_recherche("resultats"), visionneuse())
    assert executant.executer(OUVRIR).issue is IssueAction.FAITE
    (tap,) = appareil.primitives  # type: ignore[attr-defined]
    assert isinstance(tap, Tap) and R.cible_vignette.contient(tap.x, tap.y)
    assert executant.ecran_cru is Ecran.REELS_PLEIN_ECRAN


def _en_plein_ecran(*captures: Capture) -> tuple[ExecutantReel, object]:
    executant, appareil = _executant(ecran_recherche("resultats"), visionneuse(), *captures)
    assert executant.executer(OUVRIR).issue is IssueAction.FAITE
    appareil.primitives.clear()  # type: ignore[attr-defined]
    return executant, appareil


def test_en_plein_ecran_on_defile_au_resultat_suivant() -> None:
    executant, appareil = _en_plein_ecran(visionneuse("spensah"), visionneuse("godzilla"))
    resultat = executant.executer(
        DemandeAction("scroller_reel_suivant", 1.0, "x / moyen", vitesse="moyen")
    )
    assert resultat.issue is IssueAction.FAITE
    (balayage,) = appareil.primitives  # type: ignore[attr-defined]
    assert isinstance(balayage, Balayage) and balayage.y2 < balayage.y1


def test_en_plein_ecran_on_aime_le_coeur_de_la_visionneuse() -> None:
    executant, appareil = _en_plein_ecran(visionneuse(), visionneuse(coeur_rouge=True))
    assert executant.executer(DemandeAction("aimer_contenu", 1.0)).issue is IssueAction.FAITE
    (tap,) = appareil.primitives  # type: ignore[attr-defined]
    # Le coeur se lit d'abord avec le catalogue a variantes (2026-11-19) : a 1 px pres
    # du point de la visionneuse, dans le coeur.
    assert isinstance(tap, Tap) and V.cible_coeur.contient(tap.x, tap.y)


def test_en_plein_ecran_un_coeur_rouge_n_est_jamais_touche() -> None:
    executant, appareil = _en_plein_ecran(visionneuse(coeur_rouge=True))
    resultat = executant.executer(DemandeAction("aimer_contenu", 1.0))
    assert resultat.issue is IssueAction.ECHOUEE and resultat.raison == "deja aime"
    assert appareil.primitives == []  # type: ignore[attr-defined]


@pytest.mark.parametrize(
    "action", ["ouvrir_profil_auteur", "scroller_reel_precedent", "repasser_reel_deja_vu"]
)
def test_en_plein_ecran_profil_et_remontee_ne_sont_pas_joues(action: str) -> None:
    executant, appareil = _en_plein_ecran()
    resultat = executant.executer(DemandeAction(action, 0.0))
    assert resultat.issue is IssueAction.ECHOUEE and resultat.raison == NON_JOUE_PLEIN_ECRAN
    assert appareil.primitives == []  # type: ignore[attr-defined]


def test_quitter_la_recherche_revient_jusqu_a_la_barre() -> None:
    executant, appareil = _en_plein_ecran(
        visionneuse(), ecran_recherche("resultats"), ecran_recherche("explorer")
    )
    assert executant.executer(QUITTER).issue is IssueAction.FAITE
    taps = appareil.primitives  # type: ignore[attr-defined]
    assert len(taps) == 2 and all(R.cible_chevron.contient(t.x, t.y) for t in taps)


def test_deja_sur_explorer_quitter_ne_touche_rien() -> None:
    executant, appareil = _executant(ecran_recherche("explorer"))
    assert executant.executer(QUITTER).issue is IssueAction.FAITE
    assert appareil.primitives == []  # type: ignore[attr-defined]


def test_bloque_dans_la_recherche_la_session_s_arrete() -> None:
    executant, _ = _executant(*(visionneuse() for _ in range(8)))
    with pytest.raises(SessionInterrompue, match="bloque dans la recherche"):
        executant.executer(QUITTER)


# -- journee du 2026-11-18 : une pub ouverte, une feuille « Likes » -------------------

COMPTEURS = RELEVE.parent / "releve_1953_compteurs"
PUB_OUVERTE = COMPTEURS / "pub_ouverte_recherche.jpg"
FEUILLE_LIKES = COMPTEURS / "feuille_likes_plein_ecran.jpg"


def _releve(chemin: Path) -> Capture:
    return Capture(chemin.read_bytes(), 750, 1334, 0.0)


@pytest.mark.skipif(not PUB_OUVERTE.is_file(), reason="releve du 2026-11-18 absent")
def test_une_pub_ouverte_sans_colonne_lisible_se_reconnait_a_son_chevron() -> None:
    assert lire_ecran_recherche(_releve(PUB_OUVERTE)).resultat_ouvert
    for quoi in ("explorer", "champ", "resultats"):
        assert not lire_ecran_recherche(ecran_recherche(quoi)).resultat_ouvert


@pytest.mark.skipif(not PUB_OUVERTE.is_file(), reason="releve du 2026-11-18 absent")
@pytest.mark.parametrize("onglet", ["aller_onglet_reels", "aller_onglet_fil"])
def test_depuis_une_pub_ouverte_l_onglet_passe_par_les_retours(onglet: str) -> None:
    # Journee du 2026-11-18 : cinq « pas de barre d'onglets » sans geste, session arretee.
    pub = _releve(PUB_OUVERTE)
    executant, appareil = _executant(
        pub,
        pub,
        ecran_recherche("resultats"),
        ecran_recherche("explorer"),
        capture_synthetique(),
    )
    executant.executer(DemandeAction(onglet, 0.0))
    chevron, retour, onglet_tape = appareil.primitives  # type: ignore[attr-defined]
    assert R.cible_chevron.contient(chevron.x, chevron.y)
    assert R.cible_chevron.contient(retour.x, retour.y)
    assert onglet_tape.y > 1240  # la barre d'onglets


@pytest.mark.skipif(not FEUILLE_LIKES.is_file(), reason="releve du 2026-11-18 absent")
def test_en_plein_ecran_une_feuille_likes_se_referme_d_un_tap_au_dessus() -> None:
    # Journee du 2026-11-18 : le like tombe sur le compteur ouvre « Likes », et cinq
    # « pas en plein ecran » arretaient la session.
    executant, appareil = _en_plein_ecran(
        _releve(FEUILLE_LIKES),
        visionneuse("spensah"),
        visionneuse("spensah"),
        visionneuse("godzilla"),
    )
    resultat = executant.executer(
        DemandeAction("scroller_reel_suivant", 1.0, "x / moyen", vitesse="moyen")
    )
    assert resultat.issue is IssueAction.FAITE
    tap, balayage = appareil.primitives  # type: ignore[attr-defined]
    assert isinstance(tap, Tap) and 120 <= tap.y < 370  # au-dessus de la poignee (430)
    assert isinstance(balayage, Balayage)


def test_un_like_incertain_garde_aussi_l_ecran_d_avant(tmp_path: Path) -> None:
    appareil = _appareil(*(capture_synthetique() for _ in range(3)))
    executant = ExecutantReel(
        appareil,  # type: ignore[arg-type]
        Catalogues(reels=CATALOGUE),
        attendre=Horloge().attendre,
        dossier_echecs=tmp_path,
    )
    resultat = executant.executer(DemandeAction("aimer_contenu", 1.0))
    assert resultat.issue is IssueAction.INCERTAINE
    assert sorted(p.name for p in tmp_path.iterdir()) == [
        "001_aimer_contenu_coeur_toujours_vide.jpg",
        "001_aimer_contenu_coeur_toujours_vide_avant.jpg",
    ]


CARROUSEL = COMPTEURS / "carrousel_compteur_repartage.jpg"


@pytest.mark.skipif(not CARROUSEL.is_file(), reason="releve du 2026-11-19 absent")
def test_le_like_d_une_photo_en_carrousel_vise_le_coeur_pas_le_compteur() -> None:
    # Journee du 2026-11-18 : la visionneuse, rigide, placait le coeur 51 px trop bas,
    # sur le compteur des likes (y 717) ; le coeur de katiesliltruck est en y 657.
    carrousel = _releve(CARROUSEL)
    executant, appareil = _en_plein_ecran(carrousel, carrousel, carrousel)
    executant.executer(DemandeAction("aimer_contenu", 1.0))
    (tap,) = appareil.primitives  # type: ignore[attr-defined]
    assert isinstance(tap, Tap) and 635 <= tap.y <= 680
