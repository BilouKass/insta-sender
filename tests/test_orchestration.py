"""L'orchestration des sessions reelles : la main d'un compte, d'une session a l'autre.

Chantier du 2026-11-12 (sessions reelles par compte, etape A1) : correlation forte a
l'interieur d'un compte (meme style de main, persiste), decorrelation entre comptes
(chaque graine tire sa main), et jamais deux sessions aux memes traits.
"""

from __future__ import annotations

import pytest

from insta_sender.compte.etat import nouvel_etat
from insta_sender.geste.configuration_humaine import ConfigGestesHumains, charger_config_gestes
from insta_sender.geste.humain import StyleMoteur, style_depuis_graine
from insta_sender.orchestration.main import main_de_session
from insta_sender.scenario.schema import ReglesWarmup
from tests.test_persistance import STYLE

ECRAN = (750, 1334, 326 / 25.4)
"""L'iPhone SE du 1953 : largeur, hauteur, pixels par mm."""


@pytest.fixture(scope="module")
def config() -> ConfigGestesHumains:
    return charger_config_gestes()


def test_la_premiere_session_tire_la_main_du_compte_et_la_garde(
    regles: ReglesWarmup, config: ConfigGestesHumains
) -> None:
    etat = nouvel_etat(regles, "compte_a")
    assert etat.style_geste is None
    main = main_de_session(etat, config, "2026-11-12", 1, *ECRAN)
    attendu = style_depuis_graine(config, etat.graine)
    assert etat.style_geste == attendu.vers_dict()
    assert main.style == attendu
    # La session suivante garde la meme main.
    assert main_de_session(etat, config, "2026-11-12", 2, *ECRAN).style == attendu


def test_une_main_persistee_ne_bouge_plus_si_le_fichier_change(
    regles: ReglesWarmup, config: ConfigGestesHumains
) -> None:
    etat = nouvel_etat(regles, "compte_a")
    etat.style_geste = dict(STYLE)
    autre = config.model_copy(
        update={"doigts": {"pouce_droit": 0.0, "pouce_gauche": 0.0, "index": 1.0}}
    )
    main = main_de_session(etat, autre, "2026-11-12", 1, *ECRAN)
    assert main.style == StyleMoteur.depuis_dict(STYLE)
    assert etat.style_geste == STYLE


def test_deux_comptes_ont_deux_mains(regles: ReglesWarmup, config: ConfigGestesHumains) -> None:
    mains = [
        main_de_session(nouvel_etat(regles, f"compte_{n}"), config, "2026-11-12", 1, *ECRAN)
        for n in range(20)
    ]
    assert len({main.style for main in mains}) == 20


def test_la_main_d_une_session_se_rejoue_a_l_identique(
    regles: ReglesWarmup, config: ConfigGestesHumains
) -> None:
    def gestes(rang: int) -> list[object]:
        etat = nouvel_etat(regles, "compte_a")
        main = main_de_session(etat, config, "2026-11-12", rang, *ECRAN)
        return [main.balayer_vers_le_haut() for _ in range(8)]

    assert gestes(1) == gestes(1)
    assert not set(gestes(1)) & set(gestes(2))
