"""Enregistrer (T4, 2026-11-15) et le garde-fou des echecs sans progres.

Le signet du contenu courant, sur les Reels, le fil et la visionneuse de la recherche ;
jamais un signet deja plein, qu'un tap viderait.
"""

from __future__ import annotations

import io
from pathlib import Path

import pytest
from PIL import Image, ImageDraw

from insta_sender.action.executant import DemandeAction, IssueAction, SessionInterrompue
from insta_sender.action.reel import ECHECS_SANS_PROGRES_MAX, Catalogues, ExecutantReel
from insta_sender.perception.ecran_recherche import CATALOGUE_VISIONNEUSE_750X1334
from insta_sender.transport.modeles import Capture, Tap
from tests.test_ecran_fil import fil_synthetique
from tests.test_ecran_reels import CATALOGUE, capture_synthetique
from tests.test_executant_reel import Horloge, _appareil
from tests.test_recherche_reelle import ecran_recherche, visionneuse

ENREGISTRER = DemandeAction("sauvegarder_contenu", 0.0)
Rect = tuple[int, int, int, int]


def _plein(capture: Capture, zone: Rect, couleur: tuple[int, int, int]) -> Capture:
    """La meme capture, l'interieur du signet rempli de `couleur`."""
    image = Image.open(io.BytesIO(capture.donnees)).convert("RGB")
    ImageDraw.Draw(image).rectangle(zone, fill=couleur)
    tampon = io.BytesIO()
    image.save(tampon, format="JPEG", quality=95)
    return Capture(tampon.getvalue(), capture.largeur, capture.hauteur, capture.prise_le)


def _interieur(dy: int = 0) -> Rect:
    z = CATALOGUE.interieur_signet
    return (z.x0 - 4, z.y0 - 4 + dy, z.x1 + 4, z.y1 + 4 + dy)


def _executant(*captures: Capture) -> tuple[ExecutantReel, object]:
    appareil = _appareil(*captures)
    horloge = Horloge()
    executant = ExecutantReel(
        appareil,  # type: ignore[arg-type]
        Catalogues(reels=CATALOGUE),
        attendre=horloge.attendre,
        horloge=horloge,
    )
    return executant, appareil


# -- les Reels ----------------------------------------------------------------------

REEL = capture_synthetique()
REEL_ENREGISTRE = _plein(REEL, _interieur(), (255, 255, 255))


def test_sur_les_reels_le_signet_se_tape_et_se_remplit() -> None:
    executant, appareil = _executant(REEL, REEL_ENREGISTRE)
    assert executant.executer(ENREGISTRER).issue is IssueAction.FAITE
    (tap,) = appareil.primitives  # type: ignore[attr-defined]
    assert isinstance(tap, Tap) and CATALOGUE.cible_signet.contient(tap.x, tap.y)


def test_un_signet_deja_plein_n_est_jamais_touche() -> None:
    executant, appareil = _executant(REEL_ENREGISTRE)
    resultat = executant.executer(ENREGISTRER)
    assert resultat.issue is IssueAction.ECHOUEE and resultat.raison == "deja enregistre"
    assert appareil.primitives == []  # type: ignore[attr-defined]


def test_un_signet_qui_reste_vide_est_incertain_donc_compte() -> None:
    executant, appareil = _executant(REEL, REEL, REEL)
    resultat = executant.executer(ENREGISTRER)
    assert resultat.issue is IssueAction.INCERTAINE
    assert len(appareil.primitives) == 1  # type: ignore[attr-defined]


def test_le_signet_suit_la_colonne_quand_une_banniere_la_remonte() -> None:
    remonte = capture_synthetique(decalage=-96)
    executant, appareil = _executant(remonte, _plein(remonte, _interieur(-96), (255,) * 3))
    assert executant.executer(ENREGISTRER).issue is IssueAction.FAITE
    (tap,) = appareil.primitives  # type: ignore[attr-defined]
    assert CATALOGUE.cible_signet.decaler(-96).contient(tap.x, tap.y)


def test_sans_colonne_le_signet_est_introuvable() -> None:
    executant, appareil = _executant(capture_synthetique(decalage=None))
    resultat = executant.executer(ENREGISTRER)
    assert resultat.issue is IssueAction.ECHOUEE and resultat.raison == "signet introuvable"
    assert appareil.primitives == []  # type: ignore[attr-defined]


# -- le fil -------------------------------------------------------------------------


def _signet_du_fil_rempli(capture: Capture, y: int) -> Capture:
    """Le signet de la rangee `y` rempli de noir, ligne par ligne entre ses deux bords."""
    image = Image.open(io.BytesIO(capture.donnees)).convert("RGB")
    pixels = image.load()
    assert pixels is not None
    for ligne in range(y - 26, y + 27):
        sombres = [x for x in range(680, 726) if sum(pixels[x, ligne][:3]) < 384]
        if len(sombres) >= 2:
            for x in range(sombres[0], sombres[-1] + 1):
                pixels[x, ligne] = (12, 12, 12)
    tampon = io.BytesIO()
    image.save(tampon, format="JPEG", quality=95)
    return Capture(tampon.getvalue(), capture.largeur, capture.hauteur, capture.prise_le)


def test_sur_le_fil_le_signet_de_la_rangee_se_tape_et_noircit() -> None:
    post = fil_synthetique(rangees=((900, False, None),))
    enregistre = _signet_du_fil_rempli(post, 900)
    executant, appareil = _executant(capture_synthetique(), post, post, enregistre)
    assert executant.executer(DemandeAction("aller_onglet_fil", 0.0)).issue is IssueAction.FAITE
    appareil.primitives.clear()  # type: ignore[attr-defined]
    assert executant.executer(ENREGISTRER).issue is IssueAction.FAITE
    (tap,) = appareil.primitives  # type: ignore[attr-defined]
    assert isinstance(tap, Tap) and 678 <= tap.x < 726 and 872 <= tap.y < 928


# -- la visionneuse de la recherche ---------------------------------------------------


def test_dans_la_visionneuse_le_signet_se_tape_et_se_remplit() -> None:
    v = CATALOGUE_VISIONNEUSE_750X1334
    z = v.interieur_signet
    pleine = _plein(visionneuse(), (z.x0 - 4, z.y0 - 4, z.x1 + 4, z.y1 + 4), (255, 255, 255))
    executant, appareil = _executant(
        ecran_recherche("resultats"), visionneuse(), visionneuse(), pleine
    )
    ouvrir = DemandeAction("ouvrir_reel_depuis_resultats", 0.0)
    assert executant.executer(ouvrir).issue is IssueAction.FAITE
    appareil.primitives.clear()  # type: ignore[attr-defined]
    assert executant.executer(ENREGISTRER).issue is IssueAction.FAITE
    (tap,) = appareil.primitives  # type: ignore[attr-defined]
    assert v.cible_signet.contient(tap.x, tap.y)


# -- le garde-fou des echecs sans progres --------------------------------------------


def test_le_meme_echec_entre_des_attentes_finit_par_arreter_la_session() -> None:
    # Essai du 2026-11-14 : un ecran non reconnu, des « regarder » reussis entre chaque
    # echec sans geste ; l'ancien compte, remis a zero par les attentes, ne voyait rien.
    executant, _ = _executant(capture_synthetique(decalage=None))
    regarder = DemandeAction("regarder_reel", 1.0)
    for _ in range(ECHECS_SANS_PROGRES_MAX - 1):
        assert executant.executer(ENREGISTRER).raison == "signet introuvable"
        executant.executer(regarder)
    with pytest.raises(SessionInterrompue, match="sans geste reussi"):
        executant.executer(ENREGISTRER)


def test_un_geste_reussi_remet_le_compte_sans_progres_a_zero() -> None:
    sans_colonne = capture_synthetique(decalage=None)
    executant, _ = _executant(
        *([sans_colonne] * (ECHECS_SANS_PROGRES_MAX - 1)),
        capture_synthetique(barre_sombre=False),
        capture_synthetique(),
        *([sans_colonne] * (ECHECS_SANS_PROGRES_MAX - 1)),
    )
    regarder = DemandeAction("regarder_reel", 1.0)
    for _ in range(ECHECS_SANS_PROGRES_MAX - 1):
        executant.executer(ENREGISTRER)
        executant.executer(regarder)
    # Un onglet tape avec succes : un geste qui reussit.
    aller = executant.executer(DemandeAction("aller_onglet_reels", 0.0))
    assert aller.issue is IssueAction.FAITE
    for _ in range(ECHECS_SANS_PROGRES_MAX - 1):
        assert executant.executer(ENREGISTRER).issue is IssueAction.ECHOUEE
        executant.executer(regarder)


# -- les captures des echecs ----------------------------------------------------------


def test_la_capture_d_un_echec_est_gardee_pas_celle_d_une_reussite(tmp_path: Path) -> None:
    appareil = _appareil(capture_synthetique(decalage=None), REEL, REEL_ENREGISTRE)
    horloge = Horloge()
    executant = ExecutantReel(
        appareil,  # type: ignore[arg-type]
        Catalogues(reels=CATALOGUE),
        attendre=horloge.attendre,
        horloge=horloge,
        dossier_echecs=tmp_path / "echecs",
    )
    assert executant.executer(ENREGISTRER).issue is IssueAction.ECHOUEE
    assert executant.executer(ENREGISTRER).issue is IssueAction.FAITE
    executant.executer(DemandeAction("republier_contenu", 0.0))  # non supportee
    gardees = sorted(p.name for p in (tmp_path / "echecs").iterdir())
    assert gardees == ["001_sauvegarder_contenu_signet_introuvable.jpg"]
    assert (tmp_path / "echecs" / gardees[0]).read_bytes()[:2] == b"\xff\xd8"


def test_au_dela_du_plafond_plus_rien_n_est_garde(tmp_path: Path) -> None:
    import insta_sender.action.reel.suivi as module

    executant, _ = _executant(capture_synthetique(decalage=None))
    executant._suivi.dossier_echecs = tmp_path
    plafond = module.ECHECS_GARDES_MAX
    module.ECHECS_GARDES_MAX = 2
    try:
        for _ in range(3):
            executant.executer(ENREGISTRER)
            executant.executer(DemandeAction("regarder_reel", 1.0))
    finally:
        module.ECHECS_GARDES_MAX = plafond
    assert len(list(tmp_path.iterdir())) == 2


def test_la_feuille_des_collections_qui_suit_l_enregistrement_se_referme() -> None:
    # Sonde du 2026-11-15 : sur les Reels, enregistrer ouvre « Add to collection ».
    from tests.test_ecran_feuille import demi_feuille_synthetique

    feuille = demi_feuille_synthetique()
    executant, appareil = _executant(REEL, feuille, feuille, REEL_ENREGISTRE)
    assert executant.executer(ENREGISTRER).issue is IssueAction.FAITE
    signet, fermeture = appareil.primitives  # type: ignore[attr-defined]
    assert CATALOGUE.cible_signet.contient(signet.x, signet.y)
    assert isinstance(fermeture, Tap) and fermeture.y < 700


def test_un_coeur_sous_assistivetouch_n_empeche_pas_d_enregistrer() -> None:
    # Sonde du 2026-11-15 : le coeur au bord gauche sous le bouton, le signet a droite.
    post = fil_synthetique(rangees=((800, False, None),))
    enregistre = _signet_du_fil_rempli(post, 800)
    executant, appareil = _executant(capture_synthetique(), post, post, enregistre)
    assert executant.executer(DemandeAction("aller_onglet_fil", 0.0)).issue is IssueAction.FAITE
    appareil.primitives.clear()  # type: ignore[attr-defined]
    assert executant.executer(ENREGISTRER).issue is IssueAction.FAITE
    (tap,) = appareil.primitives  # type: ignore[attr-defined]
    assert isinstance(tap, Tap) and 678 <= tap.x < 726 and 772 <= tap.y < 828
