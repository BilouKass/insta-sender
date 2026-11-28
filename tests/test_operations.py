"""Les operations communes a la CLI et a l'API : codes stables et statuts HTTP."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
from pydantic import ValidationError

from insta_sender.compte.etat import nouvel_etat
from insta_sender.configuration.parametres import Parametres
from insta_sender.interface import operations
from insta_sender.interface.operations import (
    STATUT_HTTP,
    Contexte,
    EchecOperation,
    ErreurOperation,
    traduire_erreur,
)
from insta_sender.persistance.depot import DepotFichiers
from insta_sender.scenario import edition
from insta_sender.scenario.edition import ErreurEdition
from insta_sender.scenario.schema import ErreurRegles, ReglesWarmup


@pytest.fixture
def contexte(tmp_path: Path, chemin_regles: Path) -> Contexte:
    """Un contexte sur un dossier temporaire, sans lecture de l'environnement."""
    parametres = Parametres(_env_file=None, dossier_donnees=tmp_path, regles=chemin_regles)  # type: ignore[call-arg]
    return Contexte(parametres, DepotFichiers(parametres.dossier_comptes))


def _echec(contexte: Contexte, operation) -> operations.Echec:  # type: ignore[no-untyped-def]
    with pytest.raises(EchecOperation) as capture:
        operations.executer(lambda: contexte, operation)
    return capture.value.echec


def test_valider_et_lister_sans_typer(contexte: Contexte, regles: ReglesWarmup) -> None:
    resume = operations.executer(lambda: contexte, operations.valider_regles)
    assert resume["fichier"] == str(contexte.parametres.regles)
    assert 11 in resume["jours"] and "prudent" in resume["profils"]

    contexte.depot.enregistrer(nouvel_etat(regles, "compte_op"))
    lignes = operations.executer(lambda: contexte, operations.lister_comptes)
    assert [ligne["identifiant"] for ligne in lignes] == ["compte_op"]
    json.dumps(lignes)  # serialisable tel quel, pour l'API


def test_chaque_echec_porte_son_statut_http(contexte: Contexte, tmp_path: Path) -> None:
    echec = _echec(contexte, lambda c: operations.etat_compte(c, "inconnu"))
    assert echec.erreurs[0]["code"] == "compte.inconnu" and echec.statut_http == 404

    absent = tmp_path / "absent.yaml"
    echec = _echec(contexte, lambda c: operations.valider_regles(c, fichier=absent))
    assert echec.erreurs[0]["code"] == "fichier.introuvable" and echec.statut_http == 404

    echec = _echec(contexte, lambda c: operations.valider_regles(c, variante="inexistante"))
    assert echec.erreurs[0]["code"] == "regles.semantique" and echec.statut_http == 422

    casse = tmp_path / "casse.yaml"
    casse.write_text("version: '1'\nprogramme: []\n", encoding="utf-8")
    echec = _echec(contexte, lambda c: operations.valider_regles(c, fichier=casse))
    assert {e["code"] for e in echec.erreurs} == {"regles.structure"}
    assert echec.statut_http == 422 and "champs" in echec.enveloppe()["donnees"]

    echec = _echec(
        contexte, lambda c: operations.simuler(c, operations.DemandeSimulation.lire(comptes=0))
    )
    assert echec.erreurs[0]["code"] == "argument" and echec.statut_http == 400

    demande = {"comptes": 1, "jours": "5-3", "debut": "hier"}
    echec = _echec(
        contexte, lambda c: operations.simuler(c, operations.DemandeSimulation.lire(**demande))
    )
    assert echec.erreurs[0]["code"] == "argument"
    champs = [c["champ"] for c in echec.enveloppe()["donnees"]["champs"]]
    assert champs == ["jours", "debut"]


def test_une_demande_de_simulation_lit_ses_jours_et_sa_date_une_fois() -> None:
    demande = operations.DemandeSimulation(jours="2-4", debut="2026-10-01")
    assert demande.plage == range(2, 5) and demande.date_debut.isoformat() == "2026-10-01"
    with pytest.raises(ValidationError):
        demande.comptes = 3  # type: ignore[misc]


def test_l_en_tete_de_la_validation_semantique_est_retire() -> None:
    erreur = ErreurRegles("Validation semantique echouee :\n  - premier\n  - second")
    echec = traduire_erreur(erreur)
    assert [e["message"] for e in echec.erreurs] == ["premier", "second"]


def test_une_erreur_imprevue_sort_en_interne() -> None:
    echec = traduire_erreur(RuntimeError("panne"))
    assert echec.erreurs == [{"code": "interne", "message": "RuntimeError: panne"}]
    assert echec.statut_http == 500


def test_une_erreur_prevue_garde_ses_donnees() -> None:
    echec = traduire_erreur(ErreurOperation("compte.inconnu", "absent", {"identifiant": "x"}))
    assert echec.enveloppe() == {
        "ok": False,
        "donnees": {"identifiant": "x"},
        "erreurs": [{"code": "compte.inconnu", "message": "absent"}],
    }


def test_des_parametres_invalides_ne_recopient_aucune_valeur() -> None:
    def fabrique() -> Contexte:
        return Contexte(Parametres(_env_file=None, depot="oracle"), None)  # type: ignore[arg-type,call-arg]

    with pytest.raises(EchecOperation) as capture:
        operations.executer(fabrique, operations.lister_comptes)
    echec = capture.value.echec
    assert echec.erreurs[0]["code"] == "parametres.invalides" and echec.statut_http == 422
    assert "oracle" not in json.dumps(echec.enveloppe())
    assert isinstance(capture.value.__cause__, ValidationError)


def test_tout_code_emis_par_les_operations_a_un_statut() -> None:
    paquet = Path(operations.__file__).parent
    source = "\n".join(f.read_text(encoding="utf-8") for f in sorted(paquet.rglob("*.py")))
    codes = set(re.findall(r'(?:une_erreur|ErreurOperation)\(\s*"([^"]+)"', source))
    codes |= set(re.findall(r'\{"code": "([^"]+)"', source))
    edition_source = Path(edition.__file__).read_text(encoding="utf-8")
    codes |= set(re.findall(r'ErreurEdition\(\s*"([^"]+)"', edition_source))
    assert {"compte.inconnu", "parametres.invalides", "regles.version_perimee"} <= codes
    assert codes <= set(STATUT_HTTP), codes - set(STATUT_HTTP)


def test_une_erreur_d_edition_garde_son_code() -> None:
    echec = traduire_erreur(ErreurEdition("regles.version_perimee", "relire"))
    assert echec.erreurs == [{"code": "regles.version_perimee", "message": "relire"}]
    assert echec.statut_http == 412
