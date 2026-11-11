"""L'executant reel des Reels, joue contre un appareil de rejeu nourri d'ecrans dessines.

Aucun telephone, aucun reseau : `AppareilRejeu` sert les captures dans l'ordre et
retient chaque primitive, ce qui permet de verifier qu'un coeur deja rouge n'est
jamais touche.
"""

from __future__ import annotations

from dataclasses import replace

import pytest

from insta_sender.action.executant import DemandeAction, IssueAction, SessionInterrompue
from insta_sender.action.reel import ExecutantReel
from insta_sender.perception.ecran_reels import Zone
from insta_sender.transport.erreurs import (
    ControleRepris,
    ForfaitEpuise,
    PlateformeInjoignable,
)
from insta_sender.transport.modeles import Accuse, Balayage, Capture, Primitive, Tap
from insta_sender.transport.profils import CAPACITES_ALIREMOTE, MODELE_COUT_ALIREMOTE
from insta_sender.transport.rejeu import AppareilRejeu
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
        CATALOGUE,
        attendre=horloge.attendre,
        horloge=horloge,
    )


AIMER = DemandeAction("aimer_contenu", 1.0, "tap")
DEFILER = DemandeAction("scroller_reel_suivant", 1.0, "swipe_vertical_haut / normal")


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


def test_un_like_que_l_ecran_ne_montre_pas_est_un_echec() -> None:
    appareil = _appareil(capture_synthetique(), capture_synthetique())
    resultat = _executant(appareil).executer(AIMER)
    assert resultat.issue is IssueAction.ECHOUEE
    assert resultat.raison == "coeur toujours vide"
    assert len(appareil.primitives) == 1


def test_hors_des_reels_la_session_s_arrete_sans_geste() -> None:
    appareil = _appareil(capture_synthetique(barre_sombre=False))
    with pytest.raises(SessionInterrompue, match="pas sur les Reels"):
        _executant(appareil).executer(AIMER)
    assert appareil.primitives == []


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
    executant = ExecutantReel(appareil, sans_zone, attendre=Horloge().attendre)
    resultat = executant.executer(AIMER)
    assert resultat.issue is IssueAction.FAITE
    assert appareil.primitives == [Tap(*CATALOGUE.point_coeur_a(-60))]


def test_un_coeur_sous_assistivetouch_n_est_jamais_tape() -> None:
    # Essai du 2026-11-11 : la banniere remontait le coeur sous le bouton AssistiveTouch,
    # alors en haut a droite ; le taper ouvrirait son menu. On saute le like.
    ancien = replace(CATALOGUE, zones_interdites=(Zone(628, 297, 745, 415),))
    appareil = _appareil(capture_synthetique(decalage=-96))
    executant = ExecutantReel(appareil, ancien, attendre=Horloge().attendre)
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
    executant = ExecutantReel(appareil, bouchee, attendre=Horloge().attendre)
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
    appareil = _appareil(capture_synthetique(barre_sombre=False))
    with pytest.raises(SessionInterrompue):
        _executant(appareil).executer(DEFILER)
    assert appareil.primitives == []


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
        }
    )


def test_la_duree_rendue_est_le_temps_ecoule_pas_la_duree_prevue() -> None:
    horloge = Horloge()
    appareil = _appareil(capture_synthetique(), capture_synthetique(coeur_rouge=True))
    resultat = _executant(appareil, horloge).executer(DemandeAction("aimer_contenu", 42.0))
    assert resultat.duree_s == pytest.approx(0.5)  # la seule pause : la stabilisation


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
