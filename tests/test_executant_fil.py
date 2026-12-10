"""L'executant reel sur le fil d'accueil (chantier F, 2026-11-13), contre des ecrans dessines.

L'appareil de rejeu sert les captures dans l'ordre : chaque test les compte, une
capture avant le geste, une apres, et une seconde lecture quand l'action relit.
"""

from __future__ import annotations

from dataclasses import replace

import pytest

from insta_sender.action.executant import DemandeAction, IssueAction, SessionInterrompue
from insta_sender.action.reel import Catalogues, ExecutantReel
from insta_sender.perception.ecran_fil import CATALOGUE_FIL_750X1334
from insta_sender.perception.ecran_profil import CATALOGUE_PROFIL_750X1334
from insta_sender.perception.ecrans import Ecran
from insta_sender.perception.geometrie import Zone
from insta_sender.transport.modeles import Balayage, Capture, Tap
from insta_sender.transport.rejeu import AppareilRejeu
from tests.test_ecran_fil import fil_synthetique
from tests.test_ecran_profil import profil_synthetique
from tests.test_ecran_reels import CATALOGUE, capture_synthetique
from tests.test_executant_reel import Horloge, _appareil, _main

ALLER_FIL = DemandeAction("aller_onglet_fil", 0.0)
ALLER_REELS = DemandeAction("aller_onglet_reels", 0.0)
AIMER = DemandeAction("aimer_contenu", 1.0, "tap")
DEFILER = DemandeAction(
    "scroller_fil_suivant", 1.0, "swipe_vertical_haut / normal", vitesse="normal"
)
SLIDE = DemandeAction("regarder_slide_carrousel", 3.0, "passe 1/2, swipe_horizontal")
OUVRIR = DemandeAction("ouvrir_profil_auteur", 0.0)
REVENIR = DemandeAction("revenir_en_arriere", 0.0)

POST = fil_synthetique(rangees=((900, False, None),), entetes=(150,))
POST_AIME = fil_synthetique(rangees=((900, True, None),), entetes=(150,))
REELS = capture_synthetique()


def _executant(
    appareil: AppareilRejeu, humain: bool = False, graine: int = 3
) -> tuple[ExecutantReel, Horloge]:
    horloge = Horloge()
    executant = ExecutantReel(
        appareil,
        Catalogues(reels=CATALOGUE),
        attendre=horloge.attendre,
        horloge=horloge,
        main=_main(graine) if humain else None,
    )
    return executant, horloge


def _sur_le_fil(
    *captures: Capture, humain: bool = False
) -> tuple[ExecutantReel, AppareilRejeu]:
    """Un executant passe sur le fil (une capture des Reels, une du fil), puis `captures`."""
    appareil = _appareil(REELS, POST, *captures)
    executant, _ = _executant(appareil, humain)
    assert executant.executer(ALLER_FIL).issue is IssueAction.FAITE
    appareil.primitives.clear()
    return executant, appareil


# -- l'onglet ----------------------------------------------------------------------


def test_depuis_les_reels_on_tape_l_accueil_et_on_arrive_sur_le_fil() -> None:
    appareil = _appareil(REELS, POST)
    executant, _ = _executant(appareil)
    assert executant.executer(ALLER_FIL).issue is IssueAction.FAITE
    (tap,) = appareil.primitives
    assert isinstance(tap, Tap)
    assert CATALOGUE_FIL_750X1334.cible_onglet_accueil.contient(tap.x, tap.y)
    assert executant.ecran_cru is Ecran.FIL


def test_sans_barre_d_onglets_on_ne_tape_pas_l_accueil() -> None:
    appareil = _appareil(capture_synthetique(sans_barre=True))
    executant, _ = _executant(appareil)
    resultat = executant.executer(ALLER_FIL)
    assert resultat.issue is IssueAction.ECHOUEE
    assert resultat.raison == "pas de barre d'onglets"
    assert appareil.primitives == []


def test_un_accueil_qui_n_arrive_pas_est_un_echec() -> None:
    appareil = _appareil(REELS, REELS, REELS)
    executant, _ = _executant(appareil)
    resultat = executant.executer(ALLER_FIL)
    assert resultat.issue is IssueAction.ECHOUEE
    assert resultat.raison == "pas arrive sur le fil"


def test_trois_accueils_qui_n_arrivent_pas_arretent_la_session() -> None:
    # Essai a blanc du 2026-11-13 : l'accueil retape a chaque activite, avec geste,
    # jusqu'au plafond de credits. Trois echecs identiques d'affilee suffisent.
    appareil = _appareil(REELS)
    executant, _ = _executant(appareil)
    for _ in range(2):
        assert executant.executer(ALLER_FIL).raison == "pas arrive sur le fil"
    with pytest.raises(SessionInterrompue, match="3 fois de suite"):
        executant.executer(ALLER_FIL)
    assert len(appareil.primitives) == 3


# -- aimer ---------------------------------------------------------------------------


def test_sur_le_fil_le_like_tape_le_coeur_de_la_rangee() -> None:
    executant, appareil = _sur_le_fil(POST, POST_AIME)
    assert executant.executer(AIMER).issue is IssueAction.FAITE
    (tap,) = appareil.primitives
    assert isinstance(tap, Tap)
    assert 18 <= tap.x < 78 and 874 <= tap.y < 926


def test_sur_le_fil_une_pub_n_est_ni_aimee_ni_enregistree_ni_ouverte() -> None:
    # Consigne de Baptiste du 2026-11-17 : jamais les pubs.
    pub = fil_synthetique(rangees=((900, False, None),), entetes=(150,), pubs=(900,))
    for demande in (AIMER, DemandeAction("sauvegarder_contenu", 1.0), OUVRIR):
        executant, appareil = _sur_le_fil(pub)
        resultat = executant.executer(demande)
        assert resultat.issue is IssueAction.ECHOUEE, demande.nom
        assert resultat.raison in {"publicite", "pseudo introuvable"}, demande.nom
        assert appareil.primitives == [], demande.nom


def test_sur_le_fil_un_coeur_deja_rouge_n_est_jamais_touche() -> None:
    executant, appareil = _sur_le_fil(POST_AIME)
    resultat = executant.executer(AIMER)
    assert resultat.issue is IssueAction.ECHOUEE and resultat.raison == "deja aime"
    assert appareil.primitives == []


def test_sur_le_fil_un_like_jamais_vu_est_incertain() -> None:
    executant, appareil = _sur_le_fil(POST, POST, POST)
    resultat = executant.executer(AIMER)
    assert resultat.issue is IssueAction.INCERTAINE
    assert len(appareil.primitives) == 1


def test_un_coeur_sous_assistivetouch_n_est_pas_tape() -> None:
    # Le bouton au bord gauche, la ou il etait du 2026-11-11 au 2026-11-15.
    sous_le_bouton = fil_synthetique(rangees=((800, False, None),))
    appareil = _appareil(REELS, POST, sous_le_bouton)
    horloge = Horloge()
    executant = ExecutantReel(
        appareil,
        Catalogues(reels=replace(CATALOGUE, zones_interdites=(Zone(0, 735, 130, 865),))),
        attendre=horloge.attendre,
        horloge=horloge,
    )
    assert executant.executer(ALLER_FIL).issue is IssueAction.FAITE
    appareil.primitives.clear()
    resultat = executant.executer(AIMER)
    assert resultat.issue is IssueAction.ECHOUEE
    assert resultat.raison == "coeur hors d'atteinte"
    assert appareil.primitives == []


def test_sans_rangee_le_coeur_est_introuvable() -> None:
    executant, appareil = _sur_le_fil(fil_synthetique(entetes=(150,)))
    resultat = executant.executer(AIMER)
    assert resultat.issue is IssueAction.ECHOUEE
    assert resultat.raison == "coeur introuvable"
    assert appareil.primitives == []


def test_retour_aux_reels_le_like_redevient_celui_des_reels() -> None:
    executant, appareil = _sur_le_fil(
        POST, REELS, capture_synthetique(), capture_synthetique(coeur_rouge=True)
    )
    assert executant.executer(ALLER_REELS).issue is IssueAction.FAITE
    assert executant.executer(AIMER).issue is IssueAction.FAITE
    assert appareil.primitives[-1] == Tap(*CATALOGUE.point_coeur)


# -- defiler -------------------------------------------------------------------------


def test_un_fil_qui_bouge_a_defile() -> None:
    avant = fil_synthetique(image=(0, 200, 750, 700))
    apres = fil_synthetique(image=(0, 700, 750, 1200))
    executant, appareil = _sur_le_fil(avant, apres)
    assert executant.executer(DEFILER).issue is IssueAction.FAITE
    (balayage,) = appareil.primitives
    assert isinstance(balayage, Balayage) and balayage.y2 < balayage.y1
    zone = CATALOGUE_FIL_750X1334.zone_balayage
    assert zone.contient(balayage.x1, balayage.y1) and zone.contient(balayage.x2, balayage.y2)


def test_un_fil_immobile_n_a_pas_defile() -> None:
    meme = fil_synthetique(image=(0, 200, 750, 700))
    executant, _ = _sur_le_fil(meme, meme)
    resultat = executant.executer(DEFILER)
    assert resultat.issue is IssueAction.ECHOUEE
    assert resultat.raison == "le fil n'a pas bouge"


@pytest.mark.parametrize("graine", range(6))
def test_la_main_balaie_le_fil_dans_sa_zone(graine: int) -> None:
    avant = fil_synthetique(image=(0, 200, 750, 700))
    apres = fil_synthetique(image=(0, 700, 750, 1200))
    appareil = _appareil(REELS, POST, avant, apres)
    executant, _ = _executant(appareil, humain=True, graine=graine)
    executant.executer(ALLER_FIL)
    assert executant.executer(DEFILER).issue is IssueAction.FAITE
    balayage = appareil.primitives[-1]
    assert isinstance(balayage, Balayage)
    zone = CATALOGUE_FIL_750X1334.zone_balayage
    assert zone.contient(balayage.x1, balayage.y1) and zone.contient(balayage.x2, balayage.y2)


def test_hors_du_fil_un_autre_onglet_se_quitte_par_l_accueil() -> None:
    # La surface est le fil, l'ecran est celui des Reels : on retape l'accueil.
    avant = fil_synthetique(image=(0, 200, 750, 700))
    apres = fil_synthetique(image=(0, 700, 750, 1200))
    executant, appareil = _sur_le_fil(REELS, avant, avant, apres)
    assert executant.executer(DEFILER).issue is IssueAction.FAITE
    retour, balayage = appareil.primitives
    assert isinstance(retour, Tap)
    assert CATALOGUE_FIL_750X1334.cible_onglet_accueil.contient(retour.x, retour.y)
    assert isinstance(balayage, Balayage)


# -- carrousel -----------------------------------------------------------------------


def test_un_carrousel_passe_a_la_diapositive_suivante() -> None:
    premiere = fil_synthetique(rangees=((900, False, 335),))
    seconde = fil_synthetique(rangees=((900, False, 355),))
    executant, appareil = _sur_le_fil(premiere, seconde)
    assert executant.executer(SLIDE).issue is IssueAction.FAITE
    (balayage,) = appareil.primitives
    assert isinstance(balayage, Balayage)
    assert balayage.x2 < balayage.x1 and balayage.y1 < 900 - 80


def test_une_derniere_diapositive_qui_ne_bouge_plus_est_un_echec() -> None:
    derniere = fil_synthetique(rangees=((900, False, 375),))
    executant, appareil = _sur_le_fil(derniere, derniere, derniere)
    resultat = executant.executer(SLIDE)
    assert resultat.issue is IssueAction.ECHOUEE
    assert resultat.raison == "diapositive inchangee"
    assert len(appareil.primitives) == 1


def test_sans_carrousel_la_diapositive_se_regarde_sans_geste() -> None:
    appareil = _appareil(REELS, POST, POST)
    executant, _ = _executant(appareil)
    executant.executer(ALLER_FIL)
    appareil.primitives.clear()
    resultat = executant.executer(SLIDE)
    assert resultat.issue is IssueAction.FAITE
    assert resultat.raison == "pas de carrousel a l'ecran"
    assert appareil.primitives == []
    assert resultat.duree_s == pytest.approx(3.0)


@pytest.mark.parametrize("graine", range(6))
def test_la_main_balaie_le_carrousel_dans_son_image(graine: int) -> None:
    premiere = fil_synthetique(rangees=((900, False, 335),))
    seconde = fil_synthetique(rangees=((900, False, 355),))
    appareil = _appareil(REELS, POST, premiere, seconde)
    executant, _ = _executant(appareil, humain=True, graine=graine)
    executant.executer(ALLER_FIL)
    assert executant.executer(SLIDE).issue is IssueAction.FAITE
    balayage = appareil.primitives[-1]
    assert isinstance(balayage, Balayage) and balayage.x2 < balayage.x1
    assert 420 <= balayage.y1 < 810 and 420 <= balayage.y2 < 810
    assert min(balayage.x1, balayage.x2) >= 150 and max(balayage.x1, balayage.x2) < 720


# -- profil --------------------------------------------------------------------------


def test_le_pseudo_du_fil_ouvre_le_profil_et_le_retour_ramene_au_fil() -> None:
    executant, appareil = _sur_le_fil(POST, profil_synthetique(), profil_synthetique(), POST)
    assert executant.executer(OUVRIR).issue is IssueAction.FAITE
    assert executant.ecran_cru is Ecran.PROFIL_AUTRE
    assert executant.executer(REVENIR).issue is IssueAction.FAITE
    assert executant.ecran_cru is Ecran.FIL
    pseudo, chevron = appareil.primitives
    assert isinstance(pseudo, Tap) and isinstance(chevron, Tap)
    assert 107 <= pseudo.x < 260 and 150 <= pseudo.y < 171
    assert CATALOGUE_PROFIL_750X1334.cible_chevron.contient(chevron.x, chevron.y)


def test_sans_pseudo_lisible_on_n_ouvre_rien_depuis_le_fil() -> None:
    executant, appareil = _sur_le_fil(fil_synthetique(rangees=((900, False, None),)))
    resultat = executant.executer(OUVRIR)
    assert resultat.issue is IssueAction.ECHOUEE
    assert resultat.raison == "pseudo introuvable"
    assert appareil.primitives == []


def test_un_retour_qui_ne_ramene_pas_au_fil_arrete_la_session() -> None:
    profil = profil_synthetique()
    # Assez de profils pour que le rejeu n'en sorte pas pendant les retours (D7).
    executant, _ = _sur_le_fil(POST, profil, *(profil for _ in range(16)))
    assert executant.executer(OUVRIR).issue is IssueAction.FAITE
    with pytest.raises(SessionInterrompue, match="profil"):
        executant.executer(REVENIR)


def test_la_remise_en_ordre_quitte_le_fil_par_l_onglet_reels() -> None:
    executant, appareil = _sur_le_fil(POST, REELS)
    assert executant.ramener_aux_reels()
    (tap,) = appareil.primitives
    assert isinstance(tap, Tap) and CATALOGUE.cible_onglet_reels.contient(tap.x, tap.y)
    assert executant.ecran_cru is Ecran.REELS_ONGLET
