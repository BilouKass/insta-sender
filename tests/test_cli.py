"""La ligne de commande : enveloppe JSON, codes d'erreur stables, depot injecte."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from insta_sender.compte.etat import nouvel_etat
from insta_sender.configuration.parametres import Parametres
from insta_sender.interface import cli
from insta_sender.persistance.depot import DepotFichiers
from insta_sender.scenario.schema import ReglesWarmup

lanceur = CliRunner()


@pytest.fixture
def contexte(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, chemin_regles: Path
) -> cli.Contexte:
    """Un contexte sur un dossier temporaire, sans lecture de l'environnement."""
    for nom in ("INSTA_DOSSIER_DONNEES", "INSTA_REGLES", "INSTA_DEPOT"):
        monkeypatch.delenv(nom, raising=False)
    parametres = Parametres(_env_file=None, dossier_donnees=tmp_path, regles=chemin_regles)  # type: ignore[call-arg]
    contexte = cli.Contexte(parametres, DepotFichiers(parametres.dossier_comptes))
    monkeypatch.setattr(cli, "FABRIQUE_CONTEXTE", lambda: contexte)
    return contexte


def _lancer(*arguments: str) -> tuple[int, dict[str, Any]]:
    resultat = lanceur.invoke(cli.application, list(arguments))
    assert resultat.stdout.strip(), resultat.output
    return resultat.exit_code, json.loads(resultat.stdout.strip().splitlines()[-1])


@pytest.mark.usefixtures("contexte")
def test_valider_le_fichier_du_client() -> None:
    code, reponse = _lancer("regles", "valider")
    assert code == 0 and reponse["ok"] is True and reponse["erreurs"] == []
    donnees = reponse["donnees"]
    assert donnees["jours"][0] == 0 and 11 in donnees["jours"]
    assert "prudent" in donnees["profils"]
    assert donnees["facturation"] is True


@pytest.mark.usefixtures("contexte")
def test_valider_un_profil_et_une_variante_inconnue() -> None:
    code, reponse = _lancer("regles", "valider", "--profil", "prudent")
    assert code == 0 and reponse["donnees"]["profil"] == "prudent"
    code, reponse = _lancer("regles", "valider", "--variante", "inexistante")
    assert code == 1 and reponse["ok"] is False
    assert reponse["erreurs"][0]["code"] == "regles.semantique"
    assert "inexistante" in reponse["erreurs"][0]["message"]


@pytest.mark.usefixtures("contexte")
def test_valider_un_fichier_absent_ou_casse(tmp_path: Path) -> None:
    code, reponse = _lancer("regles", "valider", str(tmp_path / "absent.yaml"))
    assert code == 1 and reponse["erreurs"][0]["code"] == "fichier.introuvable"

    casse = tmp_path / "casse.yaml"
    casse.write_text("version: '1'\nprogramme: []\n", encoding="utf-8")
    code, reponse = _lancer("regles", "valider", str(casse))
    assert code == 1 and reponse["ok"] is False
    assert {e["code"] for e in reponse["erreurs"]} == {"regles.structure"}
    assert any("programme" in e["message"] for e in reponse["erreurs"])
    assert "champs" in reponse["donnees"]


@pytest.mark.usefixtures("contexte")
def test_schema_sur_la_sortie_ou_dans_un_fichier(tmp_path: Path) -> None:
    code, reponse = _lancer("regles", "schema")
    assert code == 0 and "properties" in reponse["donnees"]["schema"]
    assert "facturation" in reponse["donnees"]["schema"]["properties"]

    sortie = tmp_path / "sous" / "schema.json"
    code, reponse = _lancer("regles", "schema", "--sortie", str(sortie))
    assert code == 0 and reponse["donnees"]["octets"] > 1000
    assert json.loads(sortie.read_text(encoding="utf-8")) == ReglesWarmup.model_json_schema()


def test_lister_et_lire_les_comptes_du_depot(
    contexte: cli.Contexte, regles: ReglesWarmup
) -> None:
    code, reponse = _lancer("compte", "lister")
    assert code == 0 and reponse["donnees"] == []

    etat = nouvel_etat(regles, "compte_cli")
    contexte.depot.enregistrer(etat)
    code, reponse = _lancer("compte", "lister")
    assert code == 0
    assert [ligne["identifiant"] for ligne in reponse["donnees"]] == ["compte_cli"]
    assert reponse["donnees"][0]["dernier_jour"] is None

    code, reponse = _lancer("compte", "etat", "compte_cli")
    assert code == 0 and reponse["donnees"] == etat.vers_dict()

    code, reponse = _lancer("compte", "etat", "inconnu")
    assert code == 1 and reponse["erreurs"][0]["code"] == "compte.inconnu"


@pytest.mark.usefixtures("contexte")
def test_simuler_ecrit_un_rapport_json_et_texte(tmp_path: Path) -> None:
    sortie = tmp_path / "rapports" / "petit.json"
    code, reponse = _lancer(
        "simuler",
        "--comptes",
        "4",
        "--jours",
        "0-3",
        "--processus",
        "1",
        "--rapport",
        str(sortie),
    )
    assert code == 0, reponse
    donnees = reponse["donnees"]
    assert donnees["comptes"] == 4 and donnees["journees"] == 16
    assert "histogrammes" not in donnees and "par_jour" in donnees
    assert json.loads(sortie.read_text(encoding="utf-8"))["journees"] == 16
    assert "HISTOGRAMME" in sortie.with_suffix(".txt").read_text(encoding="utf-8")

    code, reponse = _lancer("simuler", "--comptes", "2", "--jours", "5-3", "--processus", "1")
    assert code == 1 and reponse["erreurs"][0]["code"] == "argument"


def test_des_parametres_invalides_ne_recopient_aucune_valeur(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fabrique() -> cli.Contexte:
        return cli.Contexte(Parametres(_env_file=None, depot="oracle"), None)  # type: ignore[arg-type,call-arg]

    monkeypatch.setattr(cli, "FABRIQUE_CONTEXTE", fabrique)
    code, reponse = _lancer("compte", "lister")
    assert code == 1 and reponse["erreurs"][0]["code"] == "parametres.invalides"
    assert "oracle" not in json.dumps(reponse)
    assert reponse["donnees"]["champs"][0]["champ"] == "depot"
