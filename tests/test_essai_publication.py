"""La garde de `--publier` dans l'outil d'essai de publication (roadmap V1, B8).

Publier est public et irreversible : l'outil ne le fait qu'apres le nom du compte tape
au clavier, dans un terminal. On verifie ici que tout refus arrive avant le moindre
appel a la plateforme ; le vrai telephone n'est jamais appele.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from types import ModuleType

import pytest

OUTIL = Path(__file__).resolve().parent.parent / "outils" / "essai_publication.py"


@pytest.fixture(scope="module")
def outil() -> ModuleType:
    spec = importlib.util.spec_from_file_location("essai_publication", OUTIL)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _jamais(_: str) -> str:
    raise AssertionError("la confirmation ne doit pas etre demandee")


def test_sans_compte_on_refuse_sans_rien_demander(outil: ModuleType) -> None:
    refus = outil.confirmer_publication(None, "story", entree=_jamais, terminal=lambda: True)
    assert refus is not None and "--compte" in refus


def test_sans_terminal_on_refuse_meme_le_bon_nom(outil: ModuleType) -> None:
    # Un tube (`echo compte | ...`) ou un agent n'a pas de terminal : il ne publie pas.
    refus = outil.confirmer_publication(
        "avacamroll7", "post", entree=_jamais, terminal=lambda: False
    )
    assert refus is not None and "terminal" in refus


def test_un_nom_different_refuse(outil: ModuleType) -> None:
    refus = outil.confirmer_publication(
        "avacamroll7", "post", entree=lambda _: "avacamroll", terminal=lambda: True
    )
    assert refus is not None and "refusee" in refus


def test_le_bon_nom_tape_confirme(outil: ModuleType) -> None:
    questions: list[str] = []

    def entree(question: str) -> str:
        questions.append(question)
        return " avacamroll7 \n"

    assert (
        outil.confirmer_publication(
            "avacamroll7", "story", entree=entree, terminal=lambda: True
        )
        is None
    )
    assert "REELLE" in questions[0] and "avacamroll7" in questions[0]


def test_une_confirmation_interrompue_refuse(outil: ModuleType) -> None:
    def entree(_: str) -> str:
        raise EOFError

    refus = outil.confirmer_publication("c", "post", entree=entree, terminal=lambda: True)
    assert refus == "confirmation interrompue"


def test_un_refus_arrive_avant_la_plateforme(
    outil: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    def interdit(*_: object, **__: object) -> None:
        raise AssertionError("aucun parametre ni appel a ALI avant la confirmation")

    monkeypatch.setattr(outil, "charger_parametres", interdit)
    monkeypatch.setattr(outil, "depuis_options", interdit)
    monkeypatch.setattr(outil.sys.stdin, "isatty", lambda: False, raising=False)
    code = outil.principal(
        ["--appareil", "ph_x", "--media", "a.jpg", "--publier", "--compte", "c"]
    )
    assert code == 4


def test_le_releve_garde_une_capture_par_pas(outil: ModuleType) -> None:
    class Gardees:
        rang = 0

        def capture(self) -> None:
            self.rang += 1

    attentes: list[float] = []
    rangs = outil.relever(Gardees(), 7.0, dormir=attentes.append)
    assert rangs == [1, 2, 3]
    assert attentes == [outil.PAS_RELEVE_S] * 3
    assert outil.relever(Gardees(), 0.0, dormir=attentes.append) == []
