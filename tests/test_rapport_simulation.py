"""Le simulateur de flotte : agregation par jour, histogrammes, relachements, cout, rendu."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pytest

from insta_sender.simulation.rapport_simulation import (
    HISTOGRAMMES,
    RapportSimulation,
    rendre_texte,
    simuler_rapport,
)
from insta_sender.simulation.variabilite import METRIQUES

DEBUT = date(2026, 9, 12)


@pytest.fixture(scope="module")
def rapport(chemin_regles: Path) -> RapportSimulation:
    """Trente comptes sur J0 a J11, dans ce processus pour rester deterministe et rapide."""
    return simuler_rapport(
        chemin_regles, comptes=30, jours=range(0, 12), debut=DEBUT, processus=1
    )


def test_chaque_compte_jour_est_compte_une_fois(rapport: RapportSimulation) -> None:
    assert rapport.comptes == 30 and rapport.jours == tuple(range(12))
    assert rapport.journees == 30 * 12
    assert rapport.cout.jours == 30 * 12
    for numero, bilan in rapport.par_jour.items():
        assert bilan.journees + bilan.repos == 30, numero
    assert rapport.par_jour[0].repos == 30, "le jour 0 est un jour de repos du protocole"
    assert rapport.par_jour[3].journees == 30


def test_apres_le_warmup_chaque_jour_garde_son_numero(chemin_regles: Path) -> None:
    # Le 2026-12-18, J12 affichait 29 comptes actifs pour un seul : tout le maintien de
    # J12 a J40 s'y empilait, et J13 a J40 restaient vides.
    rapport = simuler_rapport(
        chemin_regles, comptes=2, jours=range(10, 31), debut=DEBUT, processus=1
    )
    assert list(rapport.par_jour) == list(range(10, 31))
    for numero, bilan in rapport.par_jour.items():
        assert bilan.journees + bilan.repos == 2, numero
        assert bilan.moyennes["minutes_budget"] >= 15, numero


def test_les_moyennes_tiennent_dans_les_bornes_du_client(rapport: RapportSimulation) -> None:
    for numero in range(1, 12):
        bilan = rapport.par_jour[numero]
        assert 15 <= bilan.moyennes["minutes_budget"] <= 25, numero
        assert 2 <= bilan.moyennes["nb_sessions"] <= 4, numero
        assert 0 <= bilan.part_trois_sessions <= 1
    assert set(rapport.par_jour[3].moyennes) == set(METRIQUES)


def test_les_histogrammes_comptent_les_journees_avec_plan(rapport: RapportSimulation) -> None:
    journees_avec_plan = sum(b.journees for b in rapport.par_jour.values())
    assert set(rapport.histogrammes) == set(HISTOGRAMMES) | {"actions_par_jour"}
    actions = rapport.histogrammes["actions_par_jour"]
    assert actions.total == journees_avec_plan
    au_dela = [
        e for b, e in zip(actions.bornes[:-1], actions.effectifs, strict=True) if b >= 500
    ]
    assert sum(au_dela) == 0, (
        "sur trente comptes, aucune journee ne devrait depasser le forfait"
    )
    minutes = rapport.histogrammes["minutes_budget"]
    assert minutes.total == journees_avec_plan
    assert minutes.hors_bornes == 0
    assert len(minutes.bornes) == len(minutes.effectifs) + 1
    sessions = rapport.histogrammes["nb_sessions"]
    assert sessions.effectifs[2] > sessions.effectifs[1], (
        "trois sessions dans la majorite des cas"
    )


def test_les_relachements_restent_rares(rapport: RapportSimulation) -> None:
    for nom, nombre in rapport.relachements.items():
        assert nombre / rapport.journees < 0.2, (nom, nombre)


def test_le_rapport_se_serialise_et_se_lit(rapport: RapportSimulation, tmp_path: Path) -> None:
    texte = json.dumps(rapport.vers_dict(), ensure_ascii=False)
    relu = json.loads(texte)
    assert relu["journees"] == 360 and relu["par_jour"]["3"]["journees"] == 30
    assert relu["cout"]["cout_usd"] == pytest.approx(360 * 49 / 30, abs=0.01)
    rendu = rendre_texte(rapport)
    assert "HISTOGRAMME minutes_budget" in rendu
    assert "CONTRAINTES RELACHEES" in rendu and "COUT ESTIME" in rendu
    (tmp_path / "rapport.txt").write_text(rendu, encoding="utf-8")


def test_le_meme_appel_rend_le_meme_rapport(chemin_regles: Path) -> None:
    un = simuler_rapport(chemin_regles, comptes=5, jours=range(2, 6), debut=DEBUT, processus=1)
    deux = simuler_rapport(
        chemin_regles, comptes=5, jours=range(2, 6), debut=DEBUT, processus=1
    )
    assert un.vers_dict() | {"duree_s": 0} == deux.vers_dict() | {"duree_s": 0}


def test_un_appel_vide_est_refuse(chemin_regles: Path) -> None:
    with pytest.raises(ValueError):
        simuler_rapport(chemin_regles, comptes=0, jours=range(0, 3), debut=DEBUT, processus=1)
