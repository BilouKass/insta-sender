"""La ligne de commande : enveloppe JSON, codes d'erreur stables, depot injecte."""

from __future__ import annotations

import json
from collections.abc import Callable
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
FABRIQUE: dict[str, Callable[[], cli.Contexte]] = {}
"""La fabrique de contexte du test en cours, passee a la CLI par `obj` ; vide hors test."""


@pytest.fixture
def contexte(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, chemin_regles: Path
) -> cli.Contexte:
    """Un contexte sur un dossier temporaire, sans lecture de l'environnement."""
    for nom in ("INSTA_DOSSIER_DONNEES", "INSTA_REGLES", "INSTA_DEPOT"):
        monkeypatch.delenv(nom, raising=False)
    parametres = Parametres(_env_file=None, dossier_donnees=tmp_path, regles=chemin_regles)  # type: ignore[call-arg]
    contexte = cli.Contexte(parametres, DepotFichiers(parametres.dossier_comptes))
    monkeypatch.setitem(FABRIQUE, "contexte", lambda: contexte)
    return contexte


def _lancer(*arguments: str) -> tuple[int, dict[str, Any]]:
    resultat = lanceur.invoke(cli.application, list(arguments), obj=FABRIQUE.get("contexte"))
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

    monkeypatch.setitem(FABRIQUE, "contexte", fabrique)
    code, reponse = _lancer("compte", "lister")
    assert code == 1 and reponse["erreurs"][0]["code"] == "parametres.invalides"
    assert "oracle" not in json.dumps(reponse)
    assert reponse["donnees"]["champs"][0]["champ"] == "depot"


# ---------------------------------------------------------------------------
# Edition du fichier de regles, toujours sur une copie
# ---------------------------------------------------------------------------


@pytest.fixture
def copie(contexte: cli.Contexte, tmp_path: Path, chemin_regles: Path) -> Path:
    """Les commandes visent une copie : jamais le fichier du client."""
    fichier = tmp_path / "regles_copie.yaml"
    fichier.write_bytes(chemin_regles.read_bytes())
    contexte.parametres.regles = fichier
    return fichier


@pytest.mark.usefixtures("copie")
def test_lire_le_fichier_un_element_ou_le_texte() -> None:
    code, reponse = _lancer("regles", "lire")
    assert code == 0 and len(reponse["donnees"]["version"]) == 16
    assert reponse["donnees"]["document"]["meta"]["langue_interface"] == "en"

    code, reponse = _lancer("regles", "lire", "--chemin", "creneaux_horaires.soir.poids")
    assert code == 0 and reponse["donnees"]["valeur"] == 1.8
    assert isinstance(reponse["donnees"]["ligne"], int)

    code, reponse = _lancer("regles", "lire", "--texte")
    assert code == 0 and reponse["donnees"]["texte"].startswith("# yaml-language-server")

    code, reponse = _lancer("regles", "lire", "--chemin", "creneaux_horaires.nuit")
    assert code == 1 and reponse["erreurs"][0]["code"] == "regles.chemin"


def test_modifier_a_blanc_puis_pour_de_vrai_puis_restaurer(copie: Path, tmp_path: Path) -> None:
    avant = copie.read_bytes()
    _, lecture = _lancer("regles", "lire")
    version = lecture["donnees"]["version"]
    lot = tmp_path / "lot.json"
    lot.write_text(
        json.dumps(
            {"operations": [{"op": "definir", "chemin": "meta.nom", "valeur": "par_la_cli"}]}
        ),
        encoding="utf-8",
    )

    code, reponse = _lancer("regles", "modifier", str(lot), "--a-blanc")
    assert code == 0 and reponse["donnees"]["ecrit"] is False
    assert "+  nom: par_la_cli" in reponse["donnees"]["diff"] and copie.read_bytes() == avant

    code, reponse = _lancer("regles", "modifier", str(lot), "--si-version", version)
    assert code == 0 and reponse["donnees"]["ecrit"] is True
    assert reponse["donnees"]["version_avant"] == version != reponse["donnees"]["version"]

    code, reponse = _lancer("regles", "modifier", str(lot), "--si-version", version)
    assert code == 1 and reponse["erreurs"][0]["code"] == "regles.version_perimee"

    code, reponse = _lancer("regles", "historique")
    assert code == 0 and [e["avant"] for e in reponse["donnees"]] == [version]

    code, reponse = _lancer("regles", "restaurer", version)
    assert code == 0 and reponse["donnees"]["version"] == version
    assert copie.read_bytes() == avant


@pytest.mark.usefixtures("copie")
def test_modifier_refuse_un_lot_invalide(tmp_path: Path) -> None:
    lot = tmp_path / "lot.json"
    lot.write_text('{"pas": "de liste"}', encoding="utf-8")
    code, reponse = _lancer("regles", "modifier", str(lot))
    assert code == 1 and reponse["erreurs"][0]["code"] == "argument"

    lot.write_text('[{"op": "definir", "chemin": "meta.nom"}]', encoding="utf-8")
    code, reponse = _lancer("regles", "modifier", str(lot))
    assert code == 1 and reponse["erreurs"][0]["code"] == "regles.operation"

    code, reponse = _lancer("regles", "modifier", str(tmp_path / "absent.json"))
    assert code == 1 and reponse["erreurs"][0]["code"] == "fichier.introuvable"


def test_remplacer_par_un_texte_invalide_n_ecrit_rien(copie: Path, tmp_path: Path) -> None:
    avant = copie.read_bytes()
    casse = tmp_path / "casse.yaml"
    casse.write_text("version_schema: '2.0'\n", encoding="utf-8")
    code, reponse = _lancer("regles", "remplacer", str(casse))
    assert code == 1 and reponse["erreurs"][0]["code"] == "regles.structure"
    assert copie.read_bytes() == avant
