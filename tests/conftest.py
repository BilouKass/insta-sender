"""Fixtures partagees par les modules de tests.

Le fichier de regles du client est charge une seule fois pour toute la session de
tests, au lieu d'une fois par module.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from ruamel.yaml import YAML

from insta_sender.scenario.chargeur import charger_regles
from insta_sender.scenario.schema import ReglesWarmup

_FICHIER = Path(__file__).resolve().parent.parent / "regles" / "warmup_client.yaml"


@pytest.fixture(scope="session")
def chemin_regles() -> Path:
    """Chemin du fichier de regles du client."""
    return _FICHIER


@pytest.fixture(scope="session")
def regles(chemin_regles: Path) -> ReglesWarmup:
    """Le jeu de regles du client, charge et valide."""
    return charger_regles(chemin_regles)


@pytest.fixture(scope="session")
def brut(chemin_regles: Path) -> dict:
    """Le fichier de regles en dictionnaire brut, pour les tests negatifs.

    Partage par toute la session : un test qui le modifie doit d'abord le copier.
    """
    return YAML(typ="rt").load(chemin_regles.read_text(encoding="utf-8"))
