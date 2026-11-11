"""L'outil d'essai reel des Reels, joue a blanc : `--rejeu`, sans reseau ni attente.

On verifie le journal ecrit, les captures enregistrees et le plafond de likes ;
le vrai telephone n'est jamais appele ici.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path
from types import ModuleType

import pytest

OUTIL = Path(__file__).resolve().parent.parent / "outils" / "essai_reel.py"


def _outil() -> ModuleType:
    spec = importlib.util.spec_from_file_location("essai_reel", OUTIL)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # les dataclasses relisent leur module
    spec.loader.exec_module(module)
    return module


def test_l_essai_a_blanc_va_au_bout_et_ecrit_son_journal(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = _outil().principal(
        ["--rejeu", "--reels", "4", "--aimer", "2", "--graine", "7", "--dossier", str(tmp_path)]
    )
    assert code == 0
    journal = json.loads((tmp_path / "journal.json").read_text(encoding="utf-8"))
    assert journal["mode"] == "rejeu"
    assert journal["arret"] is None
    assert journal["graine"] == 7

    etapes = journal["etapes"]
    actions = [etape["action"] for etape in etapes]
    assert actions.count("regarder_reel") == 4
    assert actions.count("scroller_reel_suivant") == 3
    assert actions.count("aimer_contenu") == 2
    assert all(etape["issue"] == "faite" for etape in etapes)
    assert journal["likes"] == 2
    for etape in etapes:
        if etape["action"] == "regarder_reel":
            assert 4.0 <= etape["duree_s"] <= 10.0
            assert etape["captures"] == []
        else:
            assert len(etape["captures"]) == 2  # avant et apres le geste

    # Une capture initiale, puis deux par geste ; toutes sur le disque, en JPEG.
    assert len(journal["captures"]) == 1 + 2 * (3 + 2)
    for nom in journal["captures"]:
        assert (tmp_path / nom).read_bytes().startswith(b"\xff\xd8")
    assert journal["captures"][0].endswith("_initiale.jpg")

    # Le rejeu decompte au bareme : 11 captures a 10, 5 gestes a 2.
    assert journal["credits"]["consommes"] == pytest.approx(11 * 10 + 5 * 2)
    sortie = capsys.readouterr().out
    assert "session allee au bout" in sortie
    assert "likes : 2" in sortie


def test_la_meme_graine_donne_la_meme_session(tmp_path: Path) -> None:
    outil = _outil()
    for nom in ("a", "b"):
        outil.principal(["--rejeu", "--graine", "11", "--dossier", str(tmp_path / nom)])

    def plan(nom: str) -> list[tuple[str, float]]:
        journal = json.loads((tmp_path / nom / "journal.json").read_text(encoding="utf-8"))
        return [(e["action"], e["duree_prevue_s"]) for e in journal["etapes"]]

    assert plan("a") == plan("b")


def test_sans_like_demande_aucun_coeur_n_est_touche(tmp_path: Path) -> None:
    _outil().principal(["--rejeu", "--aimer", "0", "--graine", "3", "--dossier", str(tmp_path)])
    journal = json.loads((tmp_path / "journal.json").read_text(encoding="utf-8"))
    assert journal["likes"] == 0
    assert "aimer_contenu" not in {etape["action"] for etape in journal["etapes"]}


def test_hors_rejeu_l_appareil_est_obligatoire(tmp_path: Path) -> None:
    with pytest.raises(SystemExit) as sortie:
        _outil().principal(["--dossier", str(tmp_path)])
    assert sortie.value.code == 2
    assert not (tmp_path / "journal.json").exists()
