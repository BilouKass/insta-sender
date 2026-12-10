"""L'executant reel des Reels, joue contre un appareil de rejeu nourri d'ecrans dessines.

Aucun telephone, aucun reseau : `AppareilRejeu` sert les captures dans l'ordre et
retient chaque primitive, ce qui permet de verifier qu'un coeur deja rouge n'est
jamais touche.
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from insta_sender.action.executant import (
    DemandeAction,
    IssueAction,
    NatureInterruption,
    SessionInterrompue,
)
from insta_sender.action.reel import PUBS_GARDEES_MAX, Catalogues, ExecutantReel
from insta_sender.action.reel.constantes import (
    ECHAPPEMENTS_MAX,
    RETOURS_PAR_ECHAPPEMENT,
    SORTI_PAR_RETOUR,
)
from insta_sender.comportement.aleatoire import Aleatoire
from insta_sender.geste.configuration_humaine import charger_config_gestes
from insta_sender.geste.humain import MainHumaine, tirer_style
from insta_sender.perception.ecran_feuille import CATALOGUE_FEUILLE_750X1334, lire_ecran_feuille
from insta_sender.perception.ecran_profil import CATALOGUE_PROFIL_750X1334
from insta_sender.perception.ecran_reels import CatalogueReels
from insta_sender.perception.ecrans import Ecran
from insta_sender.perception.geometrie import Zone
from insta_sender.transport.erreurs import (
    ControleRepris,
    ForfaitEpuise,
    PlateformeInjoignable,
)
from insta_sender.transport.modeles import Accuse, Balayage, Capture, Primitive, Tap
from insta_sender.transport.profils import CAPACITES_ALIREMOTE, MODELE_COUT_ALIREMOTE
from insta_sender.transport.rejeu import AppareilRejeu
from tests.test_ecran_feuille import demi_feuille_synthetique, feuille_pleine_synthetique
from tests.test_ecran_profil import (
    abonnements_synthetique,
    accueil_synthetique,
    profil_a_la_une,
    profil_synthetique,
    visionneuse_synthetique,
)
from tests.test_ecran_reels import CATALOGUE, capture_synthetique


class Horloge:
    """Une horloge qui n'avance que quand on attend, ou quand on la pousse."""

    def __init__(self) -> None:
        self.maintenant = 100.0
        self.attentes: list[float] = []

    def __call__(self) -> float:
        return self.maintenant

    def attendre(self, secondes: float) -> None:
        self.attentes.append(secondes)
        self.maintenant += secondes


def _appareil(*captures: Capture) -> AppareilRejeu:
    return AppareilRejeu(
        "rejeu-01",
        CAPACITES_ALIREMOTE,
        MODELE_COUT_ALIREMOTE,
        images=[capture.donnees for capture in captures],
    )


def _executant(appareil: object, horloge: Horloge | None = None) -> ExecutantReel:
    horloge = horloge or Horloge()
    return ExecutantReel(
        appareil,  # type: ignore[arg-type]
        Catalogues(reels=CATALOGUE),
        attendre=horloge.attendre,
        horloge=horloge,
    )


AIMER = DemandeAction("aimer_contenu", 1.0, "tap")
DEFILER = DemandeAction(
    "scroller_reel_suivant", 1.0, "swipe_vertical_haut / normal", vitesse="normal"
)


# -- aimer -----------------------------------------------------------------------


def test_un_like_pris_est_fait() -> None:
    appareil = _appareil(capture_synthetique(), capture_synthetique(coeur_rouge=True))
    resultat = _executant(appareil).executer(AIMER)
    assert resultat.issue is IssueAction.FAITE
    assert appareil.primitives == [Tap(*CATALOGUE.point_coeur)]


def test_un_coeur_deja_rouge_n_est_jamais_touche() -> None:
    appareil = _appareil(capture_synthetique(coeur_rouge=True))
    resultat = _executant(appareil).executer(AIMER)
    assert resultat.issue is IssueAction.ECHOUEE
    assert resultat.raison == "deja aime"
    assert appareil.primitives == []


def test_un_coeur_lent_a_se_remplir_a_une_seconde_lecture_sans_second_tap() -> None:
    # Essai E du 2026-11-13 : deux likes « rates » sur 19, le coeur se remplissant
    # apres la capture de verification. Une autre pause, une autre capture.
    appareil = _appareil(
        capture_synthetique(), capture_synthetique(), capture_synthetique(coeur_rouge=True)
    )
    resultat = _executant(appareil).executer(AIMER)
    assert resultat.issue is IssueAction.FAITE
    assert appareil.primitives == [Tap(*CATALOGUE.point_coeur)]


def test_un_like_que_l_ecran_ne_montre_jamais_est_incertain_donc_compte() -> None:
    # Le tap est parti : le like a peut-etre eu lieu. Incertain, il compte dans les
    # quotas ; mieux vaut un like compte pour rien qu'un vrai like hors quota.
    appareil = _appareil(capture_synthetique(), capture_synthetique(), capture_synthetique())
    resultat = _executant(appareil).executer(AIMER)
    assert resultat.issue is IssueAction.INCERTAINE
    assert resultat.raison == "coeur toujours vide"
    assert len(appareil.primitives) == 1


def test_hors_des_reels_trois_retours_sans_tap_puis_la_session_s_arrete() -> None:
    # Un ecran que l'on ne sait pas refermer ; un autre onglet, lui, se quitte. Depuis D7
    # (2026-12-10), le geste de retour est tente avant l'arret, et jamais un tap.
    appareil = _appareil(_ecran_inconnu())
    with pytest.raises(SessionInterrompue, match="pas sur les Reels") as arret:
        _executant(appareil).executer(AIMER)
    assert arret.value.nature is NatureInterruption.ECRAN
    assert _que_des_retours(appareil.primitives, RETOURS_PAR_ECHAPPEMENT)


def test_une_capture_d_une_autre_taille_arrete_la_session() -> None:
    class AutreTaille(AppareilRejeu):
        def capture(self) -> Capture:
            capture = super().capture()
            return Capture(capture.donnees, 1170, 2532, capture.prise_le)

    appareil = AutreTaille(
        "rejeu-01",
        CAPACITES_ALIREMOTE,
        MODELE_COUT_ALIREMOTE,
        images=[capture_synthetique().donnees],
    )
    with pytest.raises(SessionInterrompue, match="illisible"):
        _executant(appareil).executer(AIMER)
    assert appareil.primitives == []


def test_un_coeur_remonte_par_une_banniere_est_tape_la_ou_il_est() -> None:
    sans_zone = replace(CATALOGUE, zones_interdites=())
    appareil = _appareil(
        capture_synthetique(decalage=-60), capture_synthetique(decalage=-60, coeur_rouge=True)
    )
    executant = ExecutantReel(
        appareil, Catalogues(reels=sans_zone), attendre=Horloge().attendre
    )
    resultat = executant.executer(AIMER)
    assert resultat.issue is IssueAction.FAITE
    assert appareil.primitives == [Tap(*CATALOGUE.point_coeur_a(-60))]


@pytest.mark.parametrize(
    "demande",
    [
        AIMER,
        DemandeAction("sauvegarder_contenu", 1.0),
        DemandeAction("ouvrir_profil_auteur", 1.0),
    ],
)
def test_sur_une_pub_on_n_aime_n_enregistre_ni_n_ouvre_rien(demande: DemandeAction) -> None:
    # Consigne de Baptiste du 2026-11-17 : jamais les pubs. Un refus voulu, sans geste,
    # qui ne compte pas comme un echec.
    sans_zone = replace(CATALOGUE, zones_interdites=())
    appareil = _appareil(capture_synthetique(decalage=-71, pub=True))
    executant = ExecutantReel(
        appareil, Catalogues(reels=sans_zone), attendre=Horloge().attendre
    )
    resultat = executant.executer(demande)
    assert resultat.issue is IssueAction.ECHOUEE and resultat.raison == "publicite"
    assert appareil.primitives == []


def test_les_pubs_refusees_gardent_leur_capture_cinq_fois_au_plus(tmp_path: Path) -> None:
    # 2026-11-18 : la regle du fil n'est calee que sur une pub ; ces captures la jugeront.
    appareil = _appareil(capture_synthetique(decalage=-71, pub=True))
    executant = ExecutantReel(
        appareil,
        Catalogues(reels=replace(CATALOGUE, zones_interdites=())),
        attendre=Horloge().attendre,
        dossier_echecs=tmp_path,
    )
    for _ in range(PUBS_GARDEES_MAX + 2):
        assert executant.executer(AIMER).raison == "publicite"
    gardees = sorted(p.name for p in tmp_path.iterdir())
    assert len(gardees) == PUBS_GARDEES_MAX
    assert gardees[0] == "001_aimer_contenu_publicite.jpg"


def test_un_defilement_vers_une_carte_sans_colonne_est_un_reel_suivant() -> None:
    # Vraie journee du 2026-11-16 : une carte « Lately you've been into » entre deux
    # reels, sans colonne ni pseudo, etait lue « meme reel ».
    appareil = _appareil(capture_synthetique(), capture_synthetique(decalage=None))
    executant = ExecutantReel(
        appareil,
        Catalogues(reels=replace(CATALOGUE, zones_interdites=())),
        attendre=Horloge().attendre,
    )
    resultat = executant.executer(DemandeAction("scroller_reel_suivant", 1.0))
    assert resultat.issue is IssueAction.FAITE


CARTE = Path(__file__).resolve().parent.parent / "captures" / "releve_1953_compteurs"


@pytest.mark.skipif(not (CARTE / "carte_interets.jpg").is_file(), reason="capture absente")
def test_la_carte_d_interets_relevee_est_un_reel_suivant() -> None:
    carte = Capture((CARTE / "carte_interets.jpg").read_bytes(), 750, 1334, 0.0)
    appareil = _appareil(capture_synthetique(), carte)
    executant = ExecutantReel(
        appareil,
        Catalogues(reels=replace(CATALOGUE, zones_interdites=())),
        attendre=Horloge().attendre,
    )
    resultat = executant.executer(DemandeAction("scroller_reel_suivant", 1.0))
    assert resultat.issue is IssueAction.FAITE


def test_un_coeur_sous_assistivetouch_n_est_jamais_tape() -> None:
    # Essai du 2026-11-11 : la banniere remontait le coeur sous le bouton AssistiveTouch,
    # alors en haut a droite ; le taper ouvrirait son menu. On saute le like.
    ancien = replace(CATALOGUE, zones_interdites=(Zone(628, 297, 745, 415),))
    appareil = _appareil(capture_synthetique(decalage=-96))
    executant = ExecutantReel(appareil, Catalogues(reels=ancien), attendre=Horloge().attendre)
    resultat = executant.executer(AIMER)
    assert resultat.issue is IssueAction.ECHOUEE
    assert resultat.raison == "geste dans une zone interdite"
    assert appareil.primitives == []


def test_sans_colonne_le_coeur_est_introuvable_et_on_ne_tape_rien() -> None:
    appareil = _appareil(capture_synthetique(decalage=None))
    resultat = _executant(appareil).executer(AIMER)
    assert resultat.issue is IssueAction.ECHOUEE
    assert resultat.raison == "coeur introuvable"
    assert appareil.primitives == []


def test_aucun_geste_ne_part_dans_une_zone_interdite() -> None:
    x, y = CATALOGUE.point_onglet_reels
    bouchee = replace(CATALOGUE, zones_interdites=(Zone(x - 5, y - 5, x + 5, y + 5),))
    appareil = _appareil(capture_synthetique(**FIL))
    executant = ExecutantReel(appareil, Catalogues(reels=bouchee), attendre=Horloge().attendre)
    resultat = executant.executer(DemandeAction("aller_onglet_reels", 1.0))
    assert resultat.issue is IssueAction.ECHOUEE
    assert resultat.raison == "geste dans une zone interdite"
    assert appareil.primitives == []


# -- defiler ---------------------------------------------------------------------


def test_un_defilement_qui_change_d_auteur_est_fait() -> None:
    appareil = _appareil(
        capture_synthetique(auteur="ba.byfacee"), capture_synthetique(auteur="lilbayliie")
    )
    resultat = _executant(appareil).executer(DEFILER)
    assert resultat.issue is IssueAction.FAITE
    x, y0, y1 = CATALOGUE.balayage
    assert appareil.primitives == [Balayage(x, y0, x, y1)]


def test_un_defilement_qui_revient_sur_le_meme_reel_est_un_echec() -> None:
    appareil = _appareil(capture_synthetique(), capture_synthetique())
    resultat = _executant(appareil).executer(DEFILER)
    assert resultat.issue is IssueAction.ECHOUEE
    assert resultat.raison == "meme reel"


def test_hors_des_reels_on_ne_balaie_pas() -> None:
    # Aucun defilement : seulement les gestes de retour, depuis le bord gauche.
    appareil = _appareil(_ecran_inconnu())
    with pytest.raises(SessionInterrompue):
        _executant(appareil).executer(DEFILER)
    assert _que_des_retours(appareil.primitives, RETOURS_PAR_ECHAPPEMENT)


def _que_des_retours(primitives: list[Primitive], nombre: int) -> bool:
    """Vrai si ce sont `nombre` gestes de retour : balayages partis du bord gauche."""
    return len(primitives) == nombre and all(
        isinstance(p, Balayage) and p.x1 < 30 and p.x2 > p.x1 and p.y1 == p.y2
        for p in primitives
    )


def test_un_ecran_inconnu_dont_le_retour_fait_sortir_n_arrete_pas_la_session() -> None:
    # Definition d'un incident (D7) : un ecran sans issue n'en est un que si le retour
    # echoue. Ici, un retour ramene les Reels : l'action echoue, la session continue.
    appareil = _appareil(_ecran_inconnu(), _ecran_inconnu(), capture_synthetique())
    executant = _executant(appareil)
    resultat = executant.executer(AIMER)
    assert resultat.issue is IssueAction.ECHOUEE
    assert resultat.raison.startswith(SORTI_PAR_RETOUR)
    assert _que_des_retours(appareil.primitives, 1)
    assert executant.ecran_cru is Ecran.REELS_ONGLET


def test_au_dela_de_trois_echappements_l_ecran_sans_issue_arrete_la_session() -> None:
    tour = (_ecran_inconnu(), _ecran_inconnu(), capture_synthetique())
    appareil = _appareil(*tour)
    executant = _executant(appareil)
    for _ in range(ECHAPPEMENTS_MAX):
        assert executant.executer(AIMER).raison.startswith(SORTI_PAR_RETOUR)
    with pytest.raises(SessionInterrompue, match="pas sur les Reels"):
        executant.executer(AIMER)


# -- aller sur l'onglet Reels ------------------------------------------------------

ALLER = DemandeAction("aller_onglet_reels", 1.0)
FIL = {"barre_sombre": False}


def test_depuis_le_fil_on_tape_l_onglet_et_on_arrive_sur_les_reels() -> None:
    appareil = _appareil(capture_synthetique(**FIL), capture_synthetique())
    resultat = _executant(appareil).executer(ALLER)
    assert resultat.issue is IssueAction.FAITE
    assert appareil.primitives == [Tap(*CATALOGUE.point_onglet_reels)]


def test_sur_les_reels_on_retape_l_onglet_comme_un_humain() -> None:
    appareil = _appareil(capture_synthetique(), capture_synthetique())
    resultat = _executant(appareil).executer(ALLER)
    assert resultat.issue is IssueAction.FAITE
    assert appareil.primitives == [Tap(*CATALOGUE.point_onglet_reels)]


def test_sans_barre_d_onglets_on_ne_tape_rien() -> None:
    # Un profil ou un reel plein ecran : l'onglet n'est pas la, taper toucherait
    # une vignette ou la video. Echec simple : le moteur coupe l'activite.
    appareil = _appareil(capture_synthetique(sans_barre=True))
    resultat = _executant(appareil).executer(ALLER)
    assert resultat.issue is IssueAction.ECHOUEE
    assert resultat.raison == "pas de barre d'onglets"
    assert appareil.primitives == []


def test_un_onglet_lent_a_s_afficher_est_relu_une_fois() -> None:
    horloge = Horloge()
    appareil = _appareil(
        capture_synthetique(**FIL), capture_synthetique(**FIL), capture_synthetique()
    )
    resultat = _executant(appareil, horloge).executer(ALLER)
    assert resultat.issue is IssueAction.FAITE
    assert len(appareil.primitives) == 1  # relu, jamais retape
    assert len(horloge.attentes) == 2


def test_un_onglet_qui_n_arrive_pas_est_un_echec() -> None:
    appareil = _appareil(*(capture_synthetique(**FIL) for _ in range(3)))
    resultat = _executant(appareil).executer(ALLER)
    assert resultat.issue is IssueAction.ECHOUEE
    assert resultat.raison == "pas arrive sur les Reels"
    assert len(appareil.primitives) == 1


def test_un_tap_d_onglet_sans_reponse_se_tranche_a_l_ecran() -> None:
    appareil = FauxAppareil([capture_synthetique(**FIL), capture_synthetique()], _injoignable())
    resultat = _executant(appareil).executer(ALLER)
    assert resultat.issue is IssueAction.FAITE
    assert len(appareil.primitives) == 1


# -- visionner, attendre, le reste -------------------------------------------------


@pytest.mark.parametrize(
    "nom", ["regarder_reel", "revisionner_reel", "depasser_reprise_boucle", "charger_reel"]
)
def test_regarder_attend_la_duree_prevue_et_rend_le_temps_mesure(nom: str) -> None:
    horloge = Horloge()
    appareil = _appareil()
    resultat = _executant(appareil, horloge).executer(DemandeAction(nom, 7.5))
    assert resultat.issue is IssueAction.FAITE
    assert resultat.duree_s == pytest.approx(7.5)
    assert horloge.attentes == [7.5]
    assert appareil.primitives == []


@pytest.mark.parametrize("nom", ["visionner_reel", "defiler_reels", "parcourir_reels"])
def test_un_nom_d_activite_n_est_pas_une_action(nom: str) -> None:
    # Le moteur n'emet que des actions ; une activite n'arrive jamais a l'executant.
    appareil = _appareil(capture_synthetique())
    resultat = _executant(appareil).executer(DemandeAction(nom, 2.0))
    assert resultat.issue is IssueAction.ECHOUEE
    assert resultat.raison == "non supportee"
    assert appareil.primitives == []


def test_l_executant_dit_quelles_actions_il_joue() -> None:
    assert _executant(_appareil()).actions_supportees == frozenset(
        {
            "charger_reel",
            "regarder_reel",
            "revisionner_reel",
            "depasser_reprise_boucle",
            "scroller_reel_suivant",
            "aimer_contenu",
            "aller_onglet_reels",
            "scroller_reel_precedent",
            "repasser_reel_deja_vu",
            "ouvrir_profil_auteur",
            "revenir_en_arriere",
            "regarder_stories_a_la_une",
            "parcourir_posts_recents",
            "consulter_abonnements",
            # Le fil, chantier F du 2026-11-13.
            "aller_onglet_fil",
            "scroller_fil_suivant",
            "afficher_photo",
            "regarder_photo",
            "afficher_carrousel",
            "charger_video",
            "regarder_video",
            "regarder_slide_carrousel",
            # La recherche, 2026-11-14.
            "aller_onglet_recherche",
            "saisir_terme_recherche",
            "parcourir_resultats",
            "ouvrir_reel_depuis_resultats",
            "quitter_recherche",
            # Enregistrer, 2026-11-15.
            "sauvegarder_contenu",
            # Les messages et la note, 2026-11-16.
            "aller_onglet_messages",
            "parcourir_notes",
            "ouvrir_creation_note",
            "ouvrir_selecteur_musique",
            "ecouter_extrait_suggere",
            "choisir_musique_suggeree",
            "partager_note",
            # La publication des stories et les stats, 2026-11-30.
            "publier_story_modele",
            "publier_story_lifestyle",
            "consulter_stats",
            # Le post, AssistiveTouch ecarte le temps du parcours, 2026-11-30.
            "publier_post",
            # Le carrousel, en selection multiple, 2026-12-01.
            "publier_carrousel",
        }
    )


def test_la_duree_rendue_est_le_temps_ecoule_pas_la_duree_prevue() -> None:
    horloge = Horloge()
    appareil = _appareil(capture_synthetique(), capture_synthetique(coeur_rouge=True))
    resultat = _executant(appareil, horloge).executer(DemandeAction("aimer_contenu", 42.0))
    assert resultat.duree_s == pytest.approx(0.5)  # la seule pause : la stabilisation


def test_trois_echecs_identiques_sans_geste_arretent_la_session() -> None:
    # Essai du 2026-11-12 : 28 « pas de barre d'onglets » d'affilee, une capture chacun.
    sans_barre = capture_synthetique(sans_barre=True)
    appareil = _appareil(sans_barre, sans_barre, sans_barre)
    executant = _executant(appareil)
    onglet = DemandeAction("aller_onglet_reels", 0.0)
    for _ in range(2):
        assert executant.executer(onglet).raison == "pas de barre d'onglets"
    with pytest.raises(SessionInterrompue, match="3 fois de suite"):
        executant.executer(onglet)
    # Aucune barre d'onglets : avant l'arret, seulement les gestes de retour (D7).
    assert _que_des_retours(appareil.primitives, RETOURS_PAR_ECHAPPEMENT)


def test_un_succes_entre_deux_echecs_remet_le_compte_a_zero() -> None:
    sans_barre = capture_synthetique(sans_barre=True)
    appareil = _appareil(sans_barre, sans_barre, sans_barre, sans_barre)
    executant = _executant(appareil)
    onglet = DemandeAction("aller_onglet_reels", 0.0)
    for _ in range(2):
        executant.executer(onglet)
        executant.executer(DemandeAction("regarder_reel", 1.0))
    assert executant.executer(onglet).issue is IssueAction.ECHOUEE


def test_une_action_non_supportee_repetee_n_arrete_pas_la_session() -> None:
    executant = _executant(_appareil())
    for _ in range(5):
        resultat = executant.executer(DemandeAction("republier_contenu", 0.0))
        assert resultat.raison == "non supportee"


def test_une_attente_qui_deborde_de_loin_arrete_la_session() -> None:
    # Essai du 2026-11-12 : un reel « regarde » 4 821 s, l'ordinateur s'etait endormi.
    horloge = Horloge()

    def attendre_et_dormir(secondes: float) -> None:
        horloge.attendre(secondes + 4800.0)

    executant = ExecutantReel(
        _appareil(),  # type: ignore[arg-type]
        Catalogues(reels=CATALOGUE),
        attendre=attendre_et_dormir,
        horloge=horloge,
    )
    with pytest.raises(SessionInterrompue, match="veille"):
        executant.executer(DemandeAction("regarder_reel", 7.5))


def test_attendre_rend_le_temps_mesure() -> None:
    horloge = Horloge()
    assert _executant(_appareil(), horloge).attendre(3.25) == pytest.approx(3.25)
    assert horloge.attentes == [3.25]


def test_une_action_inconnue_est_refusee_sans_rien_toucher() -> None:
    appareil = _appareil(capture_synthetique())
    resultat = _executant(appareil).executer(DemandeAction("suivre_compte", 2.0))
    assert resultat.issue is IssueAction.ECHOUEE
    assert resultat.raison == "non supportee"
    assert appareil.primitives == []
    assert appareil.consommation().compteurs == {}


# -- erreurs de la plateforme ----------------------------------------------------


class FauxAppareil:
    """Le strict necessaire : des captures dans l'ordre, une erreur au geste."""

    def __init__(self, captures: list[Capture | Exception], erreur: Exception | None) -> None:
        self.captures = captures
        self.erreur = erreur
        self.primitives: list[Primitive] = []

    def capture(self) -> Capture:
        suivante = self.captures.pop(0)
        if isinstance(suivante, Exception):
            raise suivante
        return suivante

    def executer(self, primitive: Primitive) -> Accuse:
        self.primitives.append(primitive)
        if self.erreur is not None:
            raise self.erreur
        return Accuse(primitive, confirme=True)


def _injoignable() -> PlateformeInjoignable:
    return PlateformeInjoignable("coupure apres envoi", effet_incertain=True)


def test_quelqu_un_qui_prend_la_main_interrompt_la_session() -> None:
    appareil = FauxAppareil([capture_synthetique()], ControleRepris("device_in_use"))
    with pytest.raises(SessionInterrompue, match=r"appareil.controle_repris") as info:
        _executant(appareil).executer(AIMER)
    assert isinstance(info.value.__cause__, ControleRepris)
    # Le canal n'est pas un ecran : aucun geste de retour, ce n'est pas un incident (D7).
    assert info.value.nature is NatureInterruption.CANAL


def test_un_geste_sans_reponse_dont_l_effet_se_voit_est_fait() -> None:
    appareil = FauxAppareil(
        [capture_synthetique(), capture_synthetique(coeur_rouge=True)], _injoignable()
    )
    resultat = _executant(appareil).executer(AIMER)
    assert resultat.issue is IssueAction.FAITE
    assert len(appareil.primitives) == 1  # jamais rejoue


def test_un_geste_sans_reponse_dont_l_effet_ne_se_voit_pas_est_incertain() -> None:
    appareil = FauxAppareil([capture_synthetique(), capture_synthetique()], _injoignable())
    resultat = _executant(appareil).executer(AIMER)
    assert resultat.issue is IssueAction.INCERTAINE
    assert len(appareil.primitives) == 1


def test_un_geste_sans_reponse_et_un_ecran_illisible_restent_incertains() -> None:
    relecture = PlateformeInjoignable("toujours coupe", effet_incertain=False)
    appareil = FauxAppareil([capture_synthetique(), relecture], _injoignable())
    resultat = _executant(appareil).executer(AIMER)
    assert resultat.issue is IssueAction.INCERTAINE
    assert len(appareil.primitives) == 1


def test_une_autre_erreur_rend_l_action_echouee_avec_son_code() -> None:
    appareil = FauxAppareil([ForfaitEpuise("plafond de session atteint")], None)
    resultat = _executant(appareil).executer(DEFILER)
    assert resultat.issue is IssueAction.ECHOUEE
    assert resultat.raison == "plateforme.forfait_epuise"
    assert appareil.primitives == []


def test_une_requete_perdue_avant_envoi_est_un_echec_simple() -> None:
    perdue = PlateformeInjoignable("rien n'est parti", effet_incertain=False)
    appareil = FauxAppareil([capture_synthetique()], perdue)
    resultat = _executant(appareil).executer(AIMER)
    assert resultat.issue is IssueAction.ECHOUEE
    assert resultat.raison == "plateforme.injoignable"


# -- la main humaine du compte ---------------------------------------------------


def _main(graine: int = 3) -> MainHumaine:
    config = charger_config_gestes()
    alea = Aleatoire(graine).derive("geste")
    style = tirer_style(config, alea)
    return MainHumaine(
        config, style, alea, CATALOGUE.largeur, CATALOGUE.hauteur, CATALOGUE.px_par_mm
    )


def _humain(
    appareil: object, catalogue: CatalogueReels = CATALOGUE, graine: int = 3
) -> tuple[ExecutantReel, Horloge]:
    horloge = Horloge()
    executant = ExecutantReel(
        appareil,  # type: ignore[arg-type]
        Catalogues(reels=catalogue),
        attendre=horloge.attendre,
        horloge=horloge,
        main=_main(graine),
    )
    return executant, horloge


def _dans(zone: Zone, x: int, y: int) -> bool:
    return zone.x0 <= x < zone.x1 and zone.y0 <= y < zone.y1


def test_la_main_tape_le_coeur_dans_sa_cible_decalee_jamais_au_meme_pixel() -> None:
    sans_zone = replace(CATALOGUE, zones_interdites=())
    points = set()
    for graine in range(12):
        appareil = _appareil(
            capture_synthetique(decalage=-60),
            capture_synthetique(decalage=-60, coeur_rouge=True),
        )
        executant, _ = _humain(appareil, sans_zone, graine)
        assert executant.executer(AIMER).issue is IssueAction.FAITE
        (tap,) = appareil.primitives
        assert isinstance(tap, Tap)
        assert _dans(CATALOGUE.cible_coeur.decaler(-60), tap.x, tap.y)
        points.add((tap.x, tap.y))
    assert len(points) > 8


def test_la_main_tape_l_onglet_dans_sa_cible() -> None:
    appareil = _appareil(capture_synthetique(**FIL), capture_synthetique())
    executant, _ = _humain(appareil)
    assert executant.executer(ALLER).issue is IssueAction.FAITE
    (tap,) = appareil.primitives
    assert isinstance(tap, Tap)
    assert _dans(CATALOGUE.cible_onglet_reels, tap.x, tap.y)


def test_la_main_balaie_dans_sa_zone_et_pas_au_trait_fixe() -> None:
    traits = set()
    for graine in range(8):
        appareil = _appareil(
            capture_synthetique(auteur="ba.byfacee"), capture_synthetique(auteur="lilbayliie")
        )
        executant, _ = _humain(appareil, graine=graine)
        assert executant.executer(DEFILER).issue is IssueAction.FAITE
        (balayage,) = appareil.primitives
        assert isinstance(balayage, Balayage)
        zone = CATALOGUE.zone_balayage
        for x, y in ((balayage.x1, balayage.y1), (balayage.x2, balayage.y2)):
            assert _dans(zone, x, y)
            assert not CATALOGUE.interdit(x, y)
        assert balayage.y2 < balayage.y1
        traits.add(balayage)
    x, y0, y1 = CATALOGUE.balayage
    assert Balayage(x, y0, x, y1) not in traits
    assert len(traits) == 8


def test_la_main_tire_la_pause_de_stabilisation() -> None:
    appareil = _appareil(capture_synthetique(), capture_synthetique(coeur_rouge=True))
    executant, horloge = _humain(appareil)
    executant.executer(AIMER)
    (pause,) = horloge.attentes
    reglage = charger_config_gestes().pause_stabilisation
    assert reglage.min_s <= pause <= reglage.max_s
    assert pause != pytest.approx(0.5)


# -- T2 : le reel precedent, le profil de l'auteur, le retour -------------------

PRECEDENT = DemandeAction(
    "scroller_reel_precedent", 1.0, "swipe_vertical_bas / rapide", vitesse="rapide"
)
REPASSER = DemandeAction(
    "repasser_reel_deja_vu", 1.0, "swipe_vertical_haut / rapide", vitesse="rapide"
)
OUVRIR = DemandeAction("ouvrir_profil_auteur", 1.0)
REVENIR = DemandeAction("revenir_en_arriere", 1.0)
A, B, C = "ba.byfacee", "lilbayliie", "zoeyiso.xx"


def _reel(auteur: str = A, pseudo: bool = True) -> Capture:
    return capture_synthetique(auteur=auteur, pseudo_y=990 if pseudo else None)


def test_le_reel_precedent_est_celui_qu_on_vient_de_quitter() -> None:
    appareil = _appareil(_reel(A), _reel(B), _reel(B), _reel(A))
    executant = _executant(appareil)
    assert executant.executer(DEFILER).issue is IssueAction.FAITE
    resultat = executant.executer(PRECEDENT)
    assert resultat.issue is IssueAction.FAITE
    descente = appareil.primitives[-1]
    assert isinstance(descente, Balayage) and descente.y2 > descente.y1


def test_sans_reel_quitte_on_ne_remonte_pas() -> None:
    appareil = _appareil(_reel(A))
    resultat = _executant(appareil).executer(PRECEDENT)
    assert resultat.issue is IssueAction.ECHOUEE
    assert resultat.raison == "aucun reel quitte"
    assert appareil.primitives == []


def test_une_remontee_qui_tombe_ailleurs_est_un_echec() -> None:
    appareil = _appareil(_reel(A), _reel(B), _reel(B), _reel(C))
    executant = _executant(appareil)
    executant.executer(DEFILER)
    resultat = executant.executer(PRECEDENT)
    assert resultat.issue is IssueAction.ECHOUEE
    assert resultat.raison == "pas sur le reel quitte"


def test_repasser_ramene_sur_le_reel_qu_on_avait_quitte_pour_remonter() -> None:
    appareil = _appareil(_reel(A), _reel(B), _reel(B), _reel(A), _reel(A), _reel(B))
    executant = _executant(appareil)
    executant.executer(DEFILER)
    executant.executer(PRECEDENT)
    resultat = executant.executer(REPASSER)
    assert resultat.issue is IssueAction.FAITE
    montee = appareil.primitives[-1]
    assert isinstance(montee, Balayage) and montee.y2 < montee.y1


def test_sans_remontee_on_ne_repasse_pas() -> None:
    appareil = _appareil(_reel(A))
    resultat = _executant(appareil).executer(REPASSER)
    assert resultat.issue is IssueAction.ECHOUEE
    assert resultat.raison == "aucun reel a repasser"
    assert appareil.primitives == []


def test_le_pseudo_ouvre_le_profil_et_la_pile_le_sait() -> None:
    appareil = _appareil(_reel(A), profil_synthetique())
    executant = _executant(appareil)
    resultat = executant.executer(OUVRIR)
    assert resultat.issue is IssueAction.FAITE
    (tap,) = appareil.primitives
    assert isinstance(tap, Tap)
    assert 120 <= tap.x < 124 + 18 * 15 and 988 <= tap.y <= 1008
    assert executant.ecran_cru is Ecran.PROFIL_AUTRE


def test_sans_pseudo_lisible_on_n_ouvre_rien() -> None:
    # Un reel en collaboration, un encart : le pseudo ouvrirait autre chose.
    appareil = _appareil(_reel(A, pseudo=False))
    resultat = _executant(appareil).executer(OUVRIR)
    assert resultat.issue is IssueAction.ECHOUEE
    assert resultat.raison == "pseudo introuvable"
    assert appareil.primitives == []


def test_un_profil_qui_ne_s_ouvre_pas_est_un_echec() -> None:
    appareil = _appareil(_reel(A), _reel(A), _reel(A))
    resultat = _executant(appareil).executer(OUVRIR)
    assert resultat.issue is IssueAction.ECHOUEE
    assert resultat.raison == "pas arrive sur le profil"
    assert len(appareil.primitives) == 1


def test_le_retour_ramene_sur_le_meme_reel() -> None:
    appareil = _appareil(_reel(A), profil_synthetique(), profil_synthetique(), _reel(A))
    executant = _executant(appareil)
    executant.executer(OUVRIR)
    resultat = executant.executer(REVENIR)
    assert resultat.issue is IssueAction.FAITE
    tap = appareil.primitives[-1]
    assert isinstance(tap, Tap)
    cible = CATALOGUE_PROFIL_750X1334.cible_chevron
    assert cible.contient(tap.x, tap.y)
    assert executant.ecran_cru is Ecran.REELS_ONGLET


def test_hors_d_un_profil_on_ne_revient_pas() -> None:
    appareil = _appareil(_reel(A))
    resultat = _executant(appareil).executer(REVENIR)
    assert resultat.issue is IssueAction.ECHOUEE
    assert resultat.raison == "pas sur un profil"
    assert appareil.primitives == []


def test_bloque_sur_un_profil_la_session_s_arrete_apres_deux_retours() -> None:
    appareil = _appareil(*(profil_synthetique() for _ in range(8)))
    with pytest.raises(SessionInterrompue, match="profil"):
        _executant(appareil).executer(REVENIR)
    # Deux chevrons, puis les gestes de retour du bord gauche avant l'arret (D7).
    assert all(isinstance(p, Tap) for p in appareil.primitives[:2])
    assert _que_des_retours(appareil.primitives[2:], RETOURS_PAR_ECHAPPEMENT)


def test_la_main_tape_le_pseudo_et_le_chevron_dans_leurs_cibles() -> None:
    for graine in range(6):
        appareil = _appareil(_reel(A), profil_synthetique(), profil_synthetique(), _reel(A))
        executant, _ = _humain(appareil, graine=graine)
        assert executant.executer(OUVRIR).issue is IssueAction.FAITE
        assert executant.executer(REVENIR).issue is IssueAction.FAITE
        pseudo, chevron = appareil.primitives
        assert isinstance(pseudo, Tap) and isinstance(chevron, Tap)
        assert 120 <= pseudo.x < 124 + 18 * 15 and 988 <= pseudo.y <= 1008
        assert CATALOGUE_PROFIL_750X1334.cible_chevron.contient(chevron.x, chevron.y)


# -- T3 : le profil en lecture ---------------------------------------------------

STORIES = DemandeAction("regarder_stories_a_la_une", 6.0)
POSTS = DemandeAction("parcourir_posts_recents", 4.0)
ABONNEMENTS = DemandeAction("consulter_abonnements", 4.0)
PROFIL = CATALOGUE_PROFIL_750X1334


def test_une_story_a_la_une_se_regarde_et_se_ferme_par_un_balayage() -> None:
    vue = visionneuse_synthetique()
    appareil = _appareil(profil_a_la_une(), vue, vue, profil_synthetique())
    executant, horloge = _humain(appareil)
    assert executant.executer(STORIES).issue is IssueAction.FAITE
    tap, fermeture = appareil.primitives
    assert isinstance(tap, Tap) and 223 <= tap.x < 287 and 738 <= tap.y < 802
    # Jamais la croix : un balayage vers le bas, loin du bas de la visionneuse.
    assert isinstance(fermeture, Balayage) and fermeture.y2 > fermeture.y1
    assert max(fermeture.y1, fermeture.y2) < 1150
    assert sum(horloge.attentes) >= 6.0 - 0.01
    assert (
        executant.ecran_cru is Ecran.REELS_ONGLET or executant.ecran_cru is Ecran.PROFIL_AUTRE
    )


def test_sans_pastille_on_ne_regarde_rien() -> None:
    appareil = _appareil(profil_synthetique())
    resultat = _executant(appareil).executer(STORIES)
    assert (resultat.issue, resultat.raison) == (IssueAction.ECHOUEE, "pas de story a la une")
    assert appareil.primitives == []


def test_hors_profil_aucune_action_du_profil_ne_touche_l_ecran() -> None:
    for demande in (STORIES, POSTS, ABONNEMENTS):
        appareil = _appareil(_reel(A))
        resultat = _executant(appareil).executer(demande)
        assert (resultat.issue, resultat.raison) == (IssueAction.ECHOUEE, "pas sur un profil")
        assert appareil.primitives == []


def test_les_posts_recents_montent_puis_redescendent() -> None:
    appareil = _appareil(*(profil_synthetique() for _ in range(3)))
    executant, _ = _humain(appareil)
    assert executant.executer(POSTS).issue is IssueAction.FAITE
    montee, descente = appareil.primitives
    assert isinstance(montee, Balayage) and montee.y2 < montee.y1
    assert isinstance(descente, Balayage) and descente.y2 > descente.y1
    for b in (montee, descente):
        for x, y in ((b.x1, b.y1), (b.x2, b.y2)):
            assert not PROFIL.bouton_suivre.contient(x, y)
            assert not PROFIL.suivre_entete.contient(x, y)


def test_la_liste_des_abonnements_s_ouvre_defile_a_gauche_et_se_quitte() -> None:
    liste = abonnements_synthetique()
    appareil = _appareil(profil_synthetique(), liste, liste, liste, profil_synthetique())
    executant, _ = _humain(appareil)
    assert executant.executer(ABONNEMENTS).issue is IssueAction.FAITE
    ouverture, defilement, retour = appareil.primitives
    assert isinstance(ouverture, Tap) and PROFIL.cible_abonnements.contient(
        ouverture.x, ouverture.y
    )
    # Jamais la colonne des boutons « Follow », a droite.
    assert isinstance(defilement, Balayage)
    assert max(defilement.x1, defilement.x2) < PROFIL.colonne_boutons.x0
    assert isinstance(retour, Tap) and PROFIL.cible_chevron.contient(retour.x, retour.y)


@pytest.mark.parametrize("graine", [1275717564, *range(40)])
def test_quelle_que_soit_la_main_la_liste_defile_hors_des_follow(graine: int) -> None:
    # La graine 1275717564 est celle de l'essai du 2026-11-11 : son couloir sortait de
    # la zone de la liste, et le trait de repli finissait dans la colonne des « Follow ».
    liste = abonnements_synthetique()
    appareil = _appareil(profil_synthetique(), liste, liste, liste, profil_synthetique())
    executant, _ = _humain(appareil, graine=graine)
    executant.executer(ABONNEMENTS)
    for primitive in appareil.primitives:
        if isinstance(primitive, Balayage):
            for x, y in ((primitive.x1, primitive.y1), (primitive.x2, primitive.y2)):
                assert PROFIL.zone_liste.contient(x, y)
                assert not PROFIL.colonne_boutons.contient(x, y)


def test_sans_balayage_sur_dans_la_liste_on_ne_defile_pas_et_on_revient() -> None:
    liste = abonnements_synthetique()
    appareil = _appareil(profil_synthetique(), liste, liste, profil_synthetique())
    profil_etroit = replace(PROFIL, zone_liste=Zone(300, 420, 320, 1250))
    horloge = Horloge()
    executant = ExecutantReel(
        appareil,  # type: ignore[arg-type]
        Catalogues(reels=CATALOGUE, profil=profil_etroit),
        attendre=horloge.attendre,
        horloge=horloge,
        main=_main(),
    )
    assert executant.executer(ABONNEMENTS).issue is IssueAction.FAITE
    assert [type(p) for p in appareil.primitives] == [Tap, Tap]


def test_un_geste_impossible_rend_l_action_echouee_sans_rien_toucher() -> None:
    appareil = _appareil(_reel(A))
    horloge = Horloge()
    etroit = replace(CATALOGUE, zone_balayage=Zone(300, 300, 310, 1100))
    executant = ExecutantReel(
        appareil,  # type: ignore[arg-type]
        Catalogues(reels=etroit),
        attendre=horloge.attendre,
        horloge=horloge,
        main=_main(),
    )
    resultat = executant.executer(DemandeAction("scroller_reel_suivant", 0.0))
    assert (resultat.issue, resultat.raison) == (IssueAction.ECHOUEE, "aucun geste sur")
    assert appareil.primitives == []


# -- remise en ordre en fin de session -------------------------------------------


def test_la_remise_en_ordre_quitte_story_et_profil_jusqu_aux_reels() -> None:
    appareil = _appareil(visionneuse_synthetique(), profil_synthetique(), _reel(A))
    assert _executant(appareil).ramener_aux_reels()
    balayage, tap = appareil.primitives
    assert isinstance(balayage, Balayage) and balayage.y2 > balayage.y1
    assert isinstance(tap, Tap) and PROFIL.cible_chevron.contient(tap.x, tap.y)


def test_sur_les_reels_la_remise_en_ordre_ne_touche_rien() -> None:
    appareil = _appareil(_reel(A))
    assert _executant(appareil).ramener_aux_reels()
    assert appareil.primitives == []


def _ecran_inconnu() -> Capture:
    """Un ecran ni Reels, ni profil, ni story : barre d'etat bleue, sans barre d'onglets."""
    import io

    from PIL import Image, ImageDraw

    image = Image.open(io.BytesIO(capture_synthetique(sans_barre=True).donnees)).convert("RGB")
    ImageDraw.Draw(image).rectangle((0, 0, 750, 40), fill=(20, 110, 235))
    tampon = io.BytesIO()
    image.save(tampon, format="JPEG", quality=90)
    return Capture(tampon.getvalue(), 750, 1334, 0.0)


def test_devant_un_ecran_inconnu_la_remise_en_ordre_ne_touche_rien() -> None:
    appareil = _appareil(_ecran_inconnu())
    assert not _executant(appareil).ramener_aux_reels()
    assert appareil.primitives == []


def test_la_remise_en_ordre_ferme_une_demi_feuille_par_un_tap_au_dessus() -> None:
    # Releve du 2026-11-12 : un balayage depuis la poignee finissait sur un contact.
    appareil = _appareil(demi_feuille_synthetique(432), _reel(A))
    executant, _ = _humain(appareil)
    assert executant.ramener_aux_reels()
    (tap,) = appareil.primitives
    zone = lire_ecran_feuille(demi_feuille_synthetique(432)).zone_au_dessus
    assert isinstance(tap, Tap) and zone is not None and zone.contient(tap.x, tap.y)


def test_la_remise_en_ordre_ferme_une_feuille_pleine_par_son_contenu() -> None:
    appareil = _appareil(feuille_pleine_synthetique(), _reel(A))
    assert _executant(appareil).ramener_aux_reels()
    (balayage,) = appareil.primitives
    assert isinstance(balayage, Balayage)
    # Jamais depuis le bord haut : le Centre de notifications s'ouvrirait.
    assert balayage.y1 >= CATALOGUE_FEUILLE_750X1334.haut_sur and balayage.y2 > balayage.y1


def test_la_remise_en_ordre_quitte_un_autre_onglet_par_l_onglet_reels() -> None:
    # Messages, l'accueil d'Instagram : la barre est la, claire, mais pas les Reels.
    appareil = _appareil(capture_synthetique(barre_sombre=False), _reel(A))
    assert _executant(appareil).ramener_aux_reels()
    (tap,) = appareil.primitives
    assert isinstance(tap, Tap) and CATALOGUE.cible_onglet_reels.contient(tap.x, tap.y)


def test_une_feuille_ouverte_avant_un_geste_est_fermee_puis_le_geste_part() -> None:
    appareil = _appareil(demi_feuille_synthetique(), _reel(A), _reel(A), _reel(B))
    executant, _ = _humain(appareil)
    resultat = executant.executer(DemandeAction("scroller_reel_suivant", 0.0))
    assert resultat.issue is IssueAction.FAITE
    fermeture, defilement = appareil.primitives
    assert isinstance(fermeture, Tap) and isinstance(defilement, Balayage)


def test_au_dela_de_trois_retablissements_la_session_s_arrete() -> None:
    tour = (demi_feuille_synthetique(), _reel(A), _reel(A), _reel(B))
    bloque = [demi_feuille_synthetique()] * (RETOURS_PAR_ECHAPPEMENT + 2)
    appareil = _appareil(*tour, *tour, *tour, *bloque)
    executant, _ = _humain(appareil)
    suivant = DemandeAction("scroller_reel_suivant", 0.0)
    for _ in range(3):
        assert executant.executer(suivant).issue is IssueAction.FAITE
    with pytest.raises(SessionInterrompue):
        executant.executer(suivant)
    # Six gestes de jeu, puis les retours tentes sur la feuille qui ne part pas (D7).
    assert _que_des_retours(appareil.primitives[6:], RETOURS_PAR_ECHAPPEMENT)


def test_sur_l_ecran_d_accueil_la_remise_en_ordre_ne_touche_rien() -> None:
    # Essai du 2026-11-12 : l'accueil lu comme une story, quatre balayages, Spotlight.
    appareil = _appareil(accueil_synthetique(), accueil_synthetique())
    assert not _executant(appareil).ramener_aux_reels()
    assert appareil.primitives == []


def test_deux_executants_ne_partagent_jamais_leurs_catalogues() -> None:
    """La publication remplace le catalogue des Reels : chaque executant a sa copie."""
    catalogues = Catalogues(reels=CATALOGUE)
    premier = ExecutantReel(_appareil(), catalogues)  # type: ignore[arg-type]
    second = ExecutantReel(_appareil(), catalogues)  # type: ignore[arg-type]
    premier._c.reels = replace(CATALOGUE, zones_interdites=())
    assert catalogues.reels is CATALOGUE
    assert second._c.reels is CATALOGUE
