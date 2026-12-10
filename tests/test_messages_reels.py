"""Les messages et la note joues en reel (chantier M du 2026-11-16) : perception et executant.

Ecrans dessines d'apres le releve du 1953 (`captures/releve_1953_messages/`, hors depot),
qui est relu s'il est present. La note n'est partagee que si le partage est permis ;
sinon elle est abandonnee par la croix et « Discard », et rien n'est publie.
"""

from __future__ import annotations

import io
from pathlib import Path

import pytest
from PIL import Image, ImageDraw

from insta_sender.action.executant import DemandeAction, IssueAction, SessionInterrompue
from insta_sender.action.reel import PARTAGE_DESACTIVE, Catalogues, ExecutantReel, Permissions
from insta_sender.perception.ecran_messages import (
    CATALOGUE_MESSAGES_750X1334,
    lire_ecran_messages,
)
from insta_sender.perception.ecrans import Ecran
from insta_sender.scenario.restriction import ACTIVITES_REELLES
from insta_sender.transport.modeles import Capture, Tap
from tests.test_ecran_reels import CATALOGUE, capture_synthetique
from tests.test_executant_reel import Horloge, _appareil, _main

RELEVE = Path(__file__).resolve().parent.parent / "captures" / "releve_1953_messages"
M = CATALOGUE_MESSAGES_750X1334
LIGNES = (646, 766, 886, 1006, 1126)
DRAPEAUX = (
    "est_messages",
    "est_editeur_note",
    "partage_actif",
    "est_selecteur_musique",
    "lecteur_present",
    "est_choix_extrait",
    "est_abandon",
)

Couleur = tuple[int, int, int]


def _jpeg(image: Image.Image) -> Capture:
    tampon = io.BytesIO()
    image.save(tampon, format="JPEG", quality=92)
    return Capture(tampon.getvalue(), 750, 1334, 0.0)


def ecran_messages() -> Capture:
    """L'onglet Messages : barre claire, l'avion plein ; une conversation en dessous."""
    image = Image.new("RGB", (750, 1334), (254, 254, 254))
    dessin = ImageDraw.Draw(image)
    dessin.ellipse((30, 340, 186, 496), fill=(120, 90, 80))  # sa note
    dessin.ellipse((30, 710, 144, 824), fill=(90, 80, 70))  # une conversation
    dessin.rectangle((0, 1240, 750, 1334), fill=(250, 250, 250))
    for x in (75, 225, 375, 525, 675):
        dessin.rectangle(
            (x - 18, 1268, x + 18, 1304),
            fill=(20, 20, 22) if x == 375 else None,
            outline=(20, 20, 22),
            width=4,
        )
    return _jpeg(image)


def editeur(prete: bool = False) -> Capture:
    """L'editeur de note : blanc, la croix, « Share » pale (vide) ou vif (prete)."""
    image = Image.new("RGB", (750, 1334), (254, 254, 254))
    dessin = ImageDraw.Draw(image)
    dessin.line((45, 70, 75, 100), fill=(15, 15, 15), width=5)
    dessin.line((45, 100, 75, 70), fill=(15, 15, 15), width=5)
    dessin.ellipse((280, 510, 470, 700), fill=(120, 90, 80))
    for x in (270, 375, 480):
        dessin.ellipse((x - 34, 726, x + 34, 794), outline=(230, 230, 230), width=2)
    bouton = (89, 100, 244) if prete else (164, 185, 251)
    dessin.rounded_rectangle((578, 1232, 718, 1308), radius=36, fill=bouton)
    return _jpeg(image)


def selecteur(
    lignes: tuple[int, ...] = LIGNES, pochette_jouee: Couleur | None = None
) -> Capture:
    """La feuille de musique : editeur assombri, « Search music », des lignes a signet.

    `pochette_jouee` dessine le mini-lecteur sombre, avec cette pochette.
    """
    image = Image.new("RGB", (750, 1334), (254, 254, 254))
    dessin = ImageDraw.Draw(image)
    dessin.rectangle((0, 0, 750, 132), fill=(88, 88, 92))
    dessin.rounded_rectangle((33, 222, 717, 292), radius=16, fill=(238, 238, 240))
    for rang, y in enumerate(lignes):
        teinte = (40 + 40 * rang, 160 - 20 * rang, 90 + 25 * rang)
        dessin.rectangle((33, y - 44, 120, y + 44), fill=teinte)
        dessin.rectangle((146, y - 22, 420, y - 8), fill=(30, 30, 30))
        dessin.rectangle((681, y - 19, 709, y + 19), outline=(15, 15, 15), width=3)
    if pochette_jouee is not None:
        dessin.rounded_rectangle((18, 1205, 732, 1318), radius=20, fill=(28, 28, 30))
        dessin.rectangle((48, 1230, 112, 1294), fill=pochette_jouee)
        dessin.ellipse((646, 1236, 702, 1290), fill=(250, 250, 250))
    return _jpeg(image)


def choix_extrait() -> Capture:
    """« New song » et « Done » : l'editeur assombri jusqu'a y 700, la feuille blanche."""
    image = Image.new("RGB", (750, 1334), (254, 254, 254))
    dessin = ImageDraw.Draw(image)
    dessin.rectangle((0, 0, 750, 700), fill=(88, 88, 92))
    dessin.rectangle((34, 782, 180, 808), fill=(30, 30, 30))
    dessin.rectangle((640, 782, 705, 808), fill=(70, 90, 240))
    dessin.rectangle((333, 905, 418, 990), fill=(90, 140, 80))
    return _jpeg(image)


def abandon() -> Capture:
    """« Discard note? » : la carte claire, « Discard » en rouge, « Keep editing » sombre."""
    image = Image.new("RGB", (750, 1334), (145, 145, 148))
    dessin = ImageDraw.Draw(image)
    dessin.rounded_rectangle((75, 487, 675, 850), radius=40, fill=(225, 225, 228))
    dessin.rectangle((270, 552, 480, 578), fill=(20, 20, 20))
    dessin.rectangle((320, 683, 430, 703), fill=(255, 40, 48))
    dessin.rectangle((290, 792, 460, 802), fill=(20, 20, 20))
    return _jpeg(image)


def _drapeaux(capture: Capture) -> set[str]:
    ecran = lire_ecran_messages(capture)
    return {nom for nom in DRAPEAUX if getattr(ecran, nom)}


# -- la perception -----------------------------------------------------------------


@pytest.mark.parametrize(
    ("capture", "attendu"),
    [
        (ecran_messages(), {"est_messages"}),
        (editeur(), {"est_editeur_note"}),
        (editeur(prete=True), {"est_editeur_note", "partage_actif"}),
        (selecteur(), {"est_selecteur_musique"}),
        (selecteur(pochette_jouee=(200, 60, 60)), {"est_selecteur_musique", "lecteur_present"}),
        (choix_extrait(), {"est_choix_extrait"}),
        (abandon(), {"est_abandon"}),
        (capture_synthetique(), set()),
    ],
    ids=["messages", "editeur", "prete", "selecteur", "lecteur", "extrait", "abandon", "reels"],
)
def test_les_ecrans_dessines_se_lisent(capture: Capture, attendu: set[str]) -> None:
    assert _drapeaux(capture) == attendu


def test_les_lignes_de_musique_se_trouvent_a_leur_signet() -> None:
    lignes = lire_ecran_messages(selecteur()).lignes_musique
    assert len(lignes) == len(LIGNES)
    assert all(abs(lu - attendu) <= 3 for lu, attendu in zip(lignes, LIGNES, strict=True))


def test_une_capture_d_une_autre_taille_est_refusee() -> None:
    with pytest.raises(ValueError, match="catalogue attend"):
        tampon = io.BytesIO()
        Image.new("RGB", (1170, 2532), (254, 254, 254)).save(tampon, format="JPEG")
        lire_ecran_messages(Capture(tampon.getvalue(), 1170, 2532, 0.0))


RELEVE_ATTENDU = {
    "00_depart.jpg": set(),
    "01_page2.jpg": set(),
    "02_ouvert.jpg": set(),
    "03_messages.jpg": {"est_messages"},
    "04_creation_note.jpg": {"est_editeur_note"},
    "05_musique.jpg": {"est_selecteur_musique"},
    "06_pochette.jpg": {"est_selecteur_musique", "lecteur_present"},
    "07_extrait.jpg": {"est_choix_extrait"},
    "08_note_prete.jpg": {"est_editeur_note", "partage_actif"},
    "09_fermer_editeur.jpg": {"est_abandon"},
    "10_apres_abandon.jpg": {"est_messages"},
    "11_ferme.jpg": set(),
}


@pytest.mark.skipif(not RELEVE.is_dir(), reason="releve des messages absent")
@pytest.mark.parametrize("nom", sorted(RELEVE_ATTENDU))
def test_le_releve_des_messages_se_lit(nom: str) -> None:
    capture = Capture((RELEVE / nom).read_bytes(), 750, 1334, 0.0)
    assert _drapeaux(capture) == RELEVE_ATTENDU[nom]
    if nom in ("05_musique.jpg", "06_pochette.jpg"):
        # Cinq chansons au-dessus du mini-lecteur ; le bandeau Spotify n'est pas une ligne.
        assert lire_ecran_messages(capture).lignes_musique == (646, 766, 886, 1006, 1126)


# -- l'executant -------------------------------------------------------------------


def _executant(
    *captures: Capture, humain: bool = False, partager: bool = False, a_blanc: bool = True
) -> tuple[ExecutantReel, object]:
    """Par defaut, la note se joue a blanc : jusqu'a « Share », jamais au-dela."""
    appareil = _appareil(*captures)
    horloge = Horloge()
    executant = ExecutantReel(
        appareil,
        Catalogues(reels=CATALOGUE),
        attendre=horloge.attendre,
        horloge=horloge,
        main=_main() if humain else None,
        permissions=Permissions(partager_les_notes=partager, note_a_blanc=a_blanc),
    )
    return executant, appareil


def _taps(appareil: object) -> list[Tap]:
    primitives = appareil.primitives  # type: ignore[attr-defined]
    assert all(isinstance(p, Tap) for p in primitives)
    return list(primitives)


def test_les_messages_sont_joues_en_reel() -> None:
    assert "consulter_messages" in ACTIVITES_REELLES


@pytest.mark.parametrize("humain", [False, True])
def test_depuis_les_reels_l_avion_mene_aux_messages(humain: bool) -> None:
    executant, appareil = _executant(capture_synthetique(), ecran_messages(), humain=humain)
    resultat = executant.executer(DemandeAction("aller_onglet_messages", 0.0))
    assert resultat.issue is IssueAction.FAITE
    (tap,) = _taps(appareil)
    assert M.cible_onglet.contient(tap.x, tap.y)
    assert executant.ecran_cru is Ecran.MESSAGES


def test_parcourir_les_notes_laisse_passer_la_duree_sans_toucher() -> None:
    executant, appareil = _executant(ecran_messages())
    resultat = executant.executer(DemandeAction("parcourir_notes", 6.0))
    assert resultat.issue is IssueAction.FAITE and resultat.duree_s >= 6.0
    assert appareil.primitives == []  # type: ignore[attr-defined]


def test_hors_des_messages_parcourir_les_notes_echoue_sans_toucher() -> None:
    executant, appareil = _executant(capture_synthetique())
    resultat = executant.executer(DemandeAction("parcourir_notes", 6.0))
    assert resultat.issue is IssueAction.ECHOUEE
    assert appareil.primitives == []  # type: ignore[attr-defined]


@pytest.mark.parametrize("humain", [False, True])
def test_la_note_s_ouvre_par_son_avatar_puis_la_musique(humain: bool) -> None:
    executant, appareil = _executant(
        ecran_messages(), editeur(), editeur(), selecteur(), humain=humain
    )
    assert executant.executer(DemandeAction("ouvrir_creation_note", 0.0)).issue is (
        IssueAction.FAITE
    )
    assert executant.executer(DemandeAction("ouvrir_selecteur_musique", 0.0)).issue is (
        IssueAction.FAITE
    )
    avatar, musique = _taps(appareil)
    assert M.cible_ma_note.contient(avatar.x, avatar.y)
    assert M.cible_musique.contient(musique.x, musique.y)


def test_sans_partage_permis_la_note_ne_s_ouvre_meme_pas(tmp_path: Path) -> None:
    # En production (ni partage, ni essai a blanc) : aucun geste, aucune capture gardee,
    # et ce n'est pas un blocage, meme repete.
    appareil = _appareil(ecran_messages())
    horloge = Horloge()
    executant = ExecutantReel(
        appareil,
        Catalogues(reels=CATALOGUE),
        attendre=horloge.attendre,
        horloge=horloge,
        dossier_echecs=tmp_path,
    )
    for _ in range(6):
        resultat = executant.executer(DemandeAction("ouvrir_creation_note", 0.0))
        assert resultat.issue is IssueAction.ECHOUEE and resultat.raison == PARTAGE_DESACTIVE
    assert appareil.primitives == []
    assert list(tmp_path.iterdir()) == []


def test_deux_extraits_ecoutes_sont_deux_lignes_differentes() -> None:
    rouge, vert = (200, 60, 60), (60, 200, 90)
    executant, appareil = _executant(
        selecteur(),
        selecteur(pochette_jouee=rouge),
        selecteur(pochette_jouee=rouge),
        selecteur(pochette_jouee=vert),
    )
    for _ in range(2):
        resultat = executant.executer(DemandeAction("ecouter_extrait_suggere", 5.0))
        assert resultat.issue is IssueAction.FAITE
    premier, second = _taps(appareil)
    assert M.cible_pochette(LIGNES[0]).contient(premier.x, premier.y)
    assert M.cible_pochette(LIGNES[1]).contient(second.x, second.y)


def test_un_extrait_qui_ne_joue_pas_echoue() -> None:
    rouge = (200, 60, 60)
    executant, _ = _executant(selecteur(pochette_jouee=rouge), selecteur(pochette_jouee=rouge))
    resultat = executant.executer(DemandeAction("ecouter_extrait_suggere", 5.0))
    assert resultat.issue is IssueAction.ECHOUEE and resultat.raison == "extrait muet"


def test_choisir_la_musique_passe_par_la_fleche_puis_done() -> None:
    executant, appareil = _executant(
        selecteur(pochette_jouee=(200, 60, 60)), choix_extrait(), editeur(prete=True)
    )
    resultat = executant.executer(DemandeAction("choisir_musique_suggeree", 0.0))
    assert resultat.issue is IssueAction.FAITE
    fleche, termine = _taps(appareil)
    assert M.cible_fleche.contient(fleche.x, fleche.y)
    assert M.cible_termine.contient(termine.x, termine.y)


def test_sans_extrait_en_lecture_on_ne_choisit_rien() -> None:
    executant, appareil = _executant(selecteur())
    resultat = executant.executer(DemandeAction("choisir_musique_suggeree", 0.0))
    assert resultat.issue is IssueAction.ECHOUEE
    assert appareil.primitives == []  # type: ignore[attr-defined]


def test_partage_non_permis_la_note_est_abandonnee_sans_share() -> None:
    executant, appareil = _executant(
        editeur(prete=True), editeur(prete=True), abandon(), ecran_messages()
    )
    resultat = executant.executer(DemandeAction("partager_note", 0.0))
    assert resultat.issue is IssueAction.ECHOUEE and resultat.raison == PARTAGE_DESACTIVE
    croix, discard = _taps(appareil)
    assert M.cible_croix.contient(croix.x, croix.y)
    assert M.cible_abandon.contient(discard.x, discard.y)
    assert executant.ecran_cru is Ecran.MESSAGES


def test_partage_permis_share_ramene_aux_messages() -> None:
    executant, appareil = _executant(editeur(prete=True), ecran_messages(), partager=True)
    resultat = executant.executer(DemandeAction("partager_note", 0.0))
    assert resultat.issue is IssueAction.FAITE
    (share,) = _taps(appareil)
    assert M.cible_partager.contient(share.x, share.y)


def test_partage_permis_une_note_vide_n_est_jamais_partagee() -> None:
    executant, appareil = _executant(
        editeur(), editeur(), abandon(), ecran_messages(), partager=True
    )
    resultat = executant.executer(DemandeAction("partager_note", 0.0))
    assert resultat.issue is IssueAction.ECHOUEE and resultat.raison == "note sans musique"
    assert not any(M.cible_partager.contient(tap.x, tap.y) for tap in _taps(appareil))


def test_hors_de_la_note_partager_ne_touche_rien() -> None:
    executant, appareil = _executant(ecran_messages(), partager=True)
    resultat = executant.executer(DemandeAction("partager_note", 0.0))
    assert resultat.issue is IssueAction.ECHOUEE
    assert appareil.primitives == []  # type: ignore[attr-defined]


def test_bloque_dans_la_note_la_session_s_arrete() -> None:
    # Apres la croix, un ecran inconnu : ni la note, ni les messages, ni les onglets,
    # et les gestes de retour n'en sortent pas (D7).
    inconnu = capture_synthetique(sans_barre=True)
    executant, _ = _executant(editeur(prete=True), editeur(prete=True), *[inconnu] * 8)
    with pytest.raises(SessionInterrompue, match="bloque dans la note"):
        executant.executer(DemandeAction("partager_note", 0.0))
