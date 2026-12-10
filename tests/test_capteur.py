"""Le capteur, sur le rejeu au profil d'ALI : le point ou la perception touche l'appareil.

Les tests des pilotes de trajectoire sont partis avec eux dans `archive/temps_reel/`
le 2026-12-10 ; ceux du capteur restent ici.
"""

from __future__ import annotations

from insta_sender.perception.perception import (
    BesoinPerception,
    CapteurAppareil,
    zones_masquees,
)
from insta_sender.transport.consommation import Poste
from insta_sender.transport.profils import (
    CAPACITES_ALIREMOTE,
    CAPACITES_IREMOTECH,
    MODELE_COUT_ALIREMOTE,
)
from insta_sender.transport.rejeu import AppareilRejeu


def _ali() -> AppareilRejeu:
    return AppareilRejeu("ali", CAPACITES_ALIREMOTE, MODELE_COUT_ALIREMOTE)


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
