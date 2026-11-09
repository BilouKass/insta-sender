"""Les pilotes et le capteur, sur le rejeu, sous les deux profils de plateforme.

Ce sont les deux points ou le haut de la pile touche l'appareil. S'ils tiennent
sur le rejeu au profil d'ALI comme a celui d'iRemotech, une action ecrite
au-dessus tiendra sur l'une ou l'autre sans changer.
"""

from __future__ import annotations

import pytest

from insta_sender.geste.pilotes import (
    PiloteRejeu,
    PiloteRest,
    PiloteTempsReel,
    choisir_pilote,
)
from insta_sender.geste.reduction import Fidelite
from insta_sender.geste.trajectoire import Trajectoire, TypeGeste
from insta_sender.perception.perception import (
    BesoinPerception,
    CapteurAppareil,
    zones_masquees,
)
from insta_sender.transport.consommation import Poste
from insta_sender.transport.modeles import Balayage
from insta_sender.transport.profils import (
    CAPACITES_ALIREMOTE,
    CAPACITES_IREMOTECH,
    MODELE_COUT_ALIREMOTE,
    MODELE_COUT_IREMOTECH,
)
from insta_sender.transport.rejeu import AppareilRejeu

BALAYAGE = Trajectoire(
    TypeGeste.BALAYAGE,
    tuple((t, 0.5, 0.8 - 0.6 * t / 300) for t in range(0, 301, 5)),
)


def _ali() -> AppareilRejeu:
    return AppareilRejeu("ali", CAPACITES_ALIREMOTE, MODELE_COUT_ALIREMOTE)


def _iremotech() -> AppareilRejeu:
    return AppareilRejeu("irt", CAPACITES_IREMOTECH, MODELE_COUT_IREMOTECH)


class _Horloge:
    """Une horloge qui n'avance que quand on attend."""

    def __init__(self) -> None:
        self.maintenant = 100.0
        self.attentes: list[float] = []

    def __call__(self) -> float:
        return self.maintenant

    def attendre(self, secondes: float) -> None:
        assert secondes >= 0
        self.attentes.append(secondes)
        self.maintenant += secondes


def test_choisir_pilote_prend_le_temps_reel_quand_il_existe() -> None:
    assert isinstance(choisir_pilote(_iremotech()), PiloteTempsReel)
    assert isinstance(choisir_pilote(_ali()), PiloteRest)


def test_le_pilote_rest_chez_ali_envoie_une_marche_fixe() -> None:
    appareil = _ali()
    geste = PiloteRest(appareil).jouer(BALAYAGE)
    assert geste.pilote == "rest" and geste.reduction.fidelite is Fidelite.MARCHE_FIXE
    (envoye,) = appareil.primitives
    assert isinstance(envoye, Balayage) and len(geste.accuses) == 1


def test_le_pilote_temps_reel_appuie_suit_et_relache_a_l_heure() -> None:
    appareil = _iremotech()
    horloge = _Horloge()
    assert appareil.canal is not None
    pilote = PiloteTempsReel(appareil.canal, appareil.capacites, horloge, horloge.attendre)
    geste = pilote.jouer(BALAYAGE)
    positions = appareil.canal.positions
    assert positions[0][2] is False, "le pointeur rejoint le depart sans appuyer"
    assert all(appuye for _, _, appuye in positions[1:-1])
    assert positions[-1][2] is False, "le bouton est relache a la fin"
    assert positions[-1][:2] == positions[-2][:2], "la levee a lieu au dernier point"
    assert horloge.maintenant - 100.0 == pytest.approx(BALAYAGE.duree_ms / 1000)
    assert geste.pilote == "temps_reel" and not appareil.primitives


def test_le_bouton_est_relache_meme_si_le_canal_casse() -> None:
    class _CanalFragile:
        cadence_max_hz = 120

        def __init__(self) -> None:
            self.positions: list[tuple[int, int, bool]] = []

        def deplacer(self, x: int, y: int, appuye: bool) -> None:
            self.positions.append((x, y, appuye))
            if len(self.positions) == 4:
                raise ConnectionError("canal coupe")

    canal = _CanalFragile()
    horloge = _Horloge()
    pilote = PiloteTempsReel(canal, CAPACITES_IREMOTECH, horloge, horloge.attendre)
    with pytest.raises(ConnectionError):
        pilote.jouer(BALAYAGE)
    assert canal.positions[-1][2] is False


@pytest.mark.parametrize(
    ("cap", "attendu"),
    [(CAPACITES_IREMOTECH, Fidelite.TEMPS_REEL), (CAPACITES_ALIREMOTE, Fidelite.MARCHE_FIXE)],
    ids=["iremotech", "aliremote"],
)
def test_le_pilote_de_rejeu_reduit_comme_l_appareil(cap: object, attendu: Fidelite) -> None:
    pilote = PiloteRejeu(cap)  # type: ignore[arg-type]
    assert pilote.jouer(BALAYAGE).reduction.fidelite is attendu
    assert len(pilote.joues) == 1


def test_le_capteur_prend_la_trame_du_flux_quand_il_est_ouvert() -> None:
    appareil = _ali()
    capteur = CapteurAppareil(appareil)
    flux = appareil.flux()
    assert flux is not None
    flux.ouvrir()
    observation = capteur.observer(BesoinPerception.TRAME)
    assert observation.image is not None
    assert appareil.consommation().compteurs == MODELE_COUT_ALIREMOTE.charge(Poste.TRAME)


def test_le_capteur_prend_une_capture_sans_flux_ou_pour_verifier() -> None:
    appareil = _ali()
    capteur = CapteurAppareil(appareil)
    capteur.observer(BesoinPerception.TRAME)
    capteur.observer(BesoinPerception.CAPTURE)
    assert appareil.consommation().compteurs == {"credits": 20}
    assert capteur.observer(BesoinPerception.AUCUN).image is None


def test_les_zones_masquees_suivent_le_dernier_geste() -> None:
    au_repos = zones_masquees(CAPACITES_ALIREMOTE)
    assert au_repos == [(625, 295, 120, 120)], "AssistiveTouch, toujours"
    apres_geste = zones_masquees(CAPACITES_ALIREMOTE, dernier_point=(10, 10))
    assert (0, 0, 30, 30) in apres_geste, "le curseur, rogne au bord"
    assert zones_masquees(CAPACITES_IREMOTECH, dernier_point=(10, 10)) == []
