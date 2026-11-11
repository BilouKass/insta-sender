"""Les gestes humains : la configuration sourcee, le style par compte, les tirages par geste.

Chantier du 2026-11-11 (plan G1 a G5). Les valeurs vivent dans
`regles/gestes_humains.yaml`, chacune avec sa source ou l'etiquette « hypothese ».
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError
from ruamel.yaml import YAML

from insta_sender.geste.configuration_humaine import (
    FICHIER_GESTES_HUMAINS,
    ConfigGestesHumains,
    charger_config_gestes,
)

# -- G1 : la configuration ------------------------------------------------------


@pytest.fixture(scope="module")
def config() -> ConfigGestesHumains:
    return charger_config_gestes()


def _brut() -> dict[str, Any]:
    donnees: dict[str, Any] = YAML(typ="safe").load(
        FICHIER_GESTES_HUMAINS.read_text(encoding="utf-8")
    )
    return donnees


def _ecrire(tmp_path: Path, donnees: dict[str, Any]) -> Path:
    chemin = tmp_path / "gestes.yaml"
    with chemin.open("w", encoding="utf-8") as fichier:
        YAML(typ="safe").dump(donnees, fichier)
    return chemin


def test_le_fichier_du_depot_se_charge(config: ConfigGestesHumains) -> None:
    assert set(config.doigts) == {"pouce_droit", "pouce_gauche", "index"}
    assert sum(config.doigts.values()) == pytest.approx(1.0)


def test_la_dispersion_du_tap_est_celle_de_bayesian_touch(config: ConfigGestesHumains) -> None:
    # Bi et Zhai, UIST 2013, tableau 2 : pouce et index, en mm.
    pouce = config.tap.dispersion["pouce"]
    assert (pouce.alpha_x, pouce.sigma_a2_x) == (0.0073, 1.35)
    assert (pouce.alpha_y, pouce.sigma_a2_y) == (0.0113, 1.18)
    index = config.tap.dispersion["index"]
    assert (index.alpha_x, index.sigma_a2_x) == (0.0075, 1.24)


def test_un_balayage_est_toujours_un_lancer(config: ConfigGestesHumains) -> None:
    # Sonde du 2026-11-09 : un balayage de 8 pas est lu comme un lancer au-dela
    # d'environ 150 a 200 px, soit 12 a 16 mm sur le SE.
    assert config.balayage.borne_longueur_mm.min >= 16.0
    assert config.balayage.longueur_mm.min >= config.balayage.borne_longueur_mm.min


def test_des_probabilites_de_doigt_qui_ne_somment_pas_a_un_sont_refusees(
    tmp_path: Path,
) -> None:
    donnees = _brut()
    donnees["doigts"]["index"] = 0.9
    with pytest.raises(ValidationError, match="somment"):
        charger_config_gestes(_ecrire(tmp_path, donnees))


def test_un_intervalle_renverse_est_refuse(tmp_path: Path) -> None:
    donnees = _brut()
    donnees["balayage"]["depart_y"] = {"min": 0.8, "max": 0.6}
    with pytest.raises(ValidationError, match="min"):
        charger_config_gestes(_ecrire(tmp_path, donnees))


def test_une_cle_inconnue_est_refusee(tmp_path: Path) -> None:
    donnees = _brut()
    donnees["tap"]["tremblement"] = 1.0
    with pytest.raises(ValidationError):
        charger_config_gestes(_ecrire(tmp_path, donnees))


def test_chaque_doigt_a_sa_dispersion_et_son_couloir(config: ConfigGestesHumains) -> None:
    for doigt in config.doigts:
        assert config.doigt_du_tap(doigt) in config.tap.dispersion
        assert doigt in config.balayage.depart_x
        assert doigt in config.balayage.angle_degres
