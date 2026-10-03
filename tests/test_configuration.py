"""Parametres lus dans l'environnement, et journal JSON sur l'erreur standard."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from insta_sender.configuration.journalisation import journal
from insta_sender.configuration.parametres import (
    RACINE_PROJET,
    URL_GEELARK_PAR_DEFAUT,
    Parametres,
    charger_parametres,
)

VARIABLES = (
    "GEELARK_TOKEN",
    "GEELARK_APP_ID",
    "GEELARK_API_KEY",
    "GEELARK_URL",
    "DELAI_HTTP_S",
    "ADB",
    "DOSSIER_DONNEES",
)


def _parametres(monkeypatch: pytest.MonkeyPatch, **surcharges: object) -> Parametres:
    """Des parametres sans `.env` et sans variable GEELARK_* heritee du poste."""
    for nom in VARIABLES:
        monkeypatch.delenv(nom, raising=False)
    return Parametres(_env_file=None, **surcharges)  # type: ignore[call-arg]


def test_les_chemins_ne_dependent_pas_du_dossier_courant(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Lancee d'ailleurs, une commande lit le `.env` de la racine et balaie ses baux.

    Avant la correction, elle lisait le `.env` du dossier courant et balayait un
    dossier de baux vide : un telephone laisse allume restait allume sans un mot.
    """
    for nom in VARIABLES:
        monkeypatch.delenv(nom, raising=False)
    monkeypatch.setenv("GEELARK_TOKEN", "x")
    (tmp_path / ".env").write_text("GEELARK_URL=https://ailleurs.example/open/v1\n")
    monkeypatch.chdir(tmp_path)

    parametres = charger_parametres()

    assert parametres.dossier_baux == RACINE_PROJET / "donnees" / "baux"
    assert parametres.geelark_url != "https://ailleurs.example/open/v1"


def test_un_dossier_de_donnees_relatif_se_lit_depuis_la_racine(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """`DOSSIER_DONNEES=donnees_test` vise la racine ; un chemin absolu reste tel quel."""
    monkeypatch.chdir(tmp_path)
    relatif = _parametres(monkeypatch, geelark_token="x", dossier_donnees="donnees_test")
    assert relatif.dossier_donnees == RACINE_PROJET / "donnees_test"
    absolu = _parametres(monkeypatch, geelark_token="x", dossier_donnees=tmp_path)
    assert absolu.dossier_donnees == tmp_path


@pytest.mark.parametrize(
    "url",
    [
        "http://openapi.geelark.com/open/v1",
        "ftp://openapi.geelark.com/open/v1",
        "openapi.geelark.com/open/v1",
    ],
)
def test_le_jeton_ne_part_jamais_en_clair(monkeypatch: pytest.MonkeyPatch, url: str) -> None:
    """Un `s` oublie enverrait le jeton et les mots de passe en clair avant toute erreur."""
    with pytest.raises(ValidationError, match="https"):
        _parametres(monkeypatch, geelark_token="x", geelark_url=url)


@pytest.mark.parametrize(
    "url", ["https://openapi.geelark.cn/open/v1", "http://127.0.0.1:8080/open/v1"]
)
def test_https_et_la_machine_locale_passent(monkeypatch: pytest.MonkeyPatch, url: str) -> None:
    """La Chine en https, et un serveur de test local en http."""
    assert _parametres(monkeypatch, geelark_token="x", geelark_url=url).geelark_url == url


def test_le_jeton_est_obligatoire_et_jamais_affiche(monkeypatch: pytest.MonkeyPatch) -> None:
    """Sans jeton ni paire, rien ne demarre ; avec, le jeton ne fuit pas dans le repr."""
    with pytest.raises(ValidationError):
        _parametres(monkeypatch)
    parametres = _parametres(monkeypatch, geelark_token="secret-123")
    assert parametres.geelark_token is not None
    assert parametres.geelark_token.get_secret_value() == "secret-123"
    assert "secret-123" not in repr(parametres)
    assert parametres.mode_authentification == "jeton"
    assert parametres.geelark_url == URL_GEELARK_PAR_DEFAUT
    assert parametres.dossier_baux.name == "baux"


def test_la_paire_app_id_et_cle_remplace_le_jeton(monkeypatch: pytest.MonkeyPatch) -> None:
    """Le mode cle, verifie sur l'API reelle le 2026-10-02, suffit sans `GEELARK_TOKEN`.

    Le `.env` du poste de Baptiste portait la cle d'API sous le nom du jeton : le
    client repondait 40003 avant le premier appel utile. La cle ne fuit pas plus
    que le jeton.
    """
    monkeypatch.setenv("GEELARK_APP_ID", "equipe-abc")
    monkeypatch.setenv("GEELARK_API_KEY", "cle-secrete-456")
    parametres = Parametres(_env_file=None)  # type: ignore[call-arg]
    assert parametres.geelark_token is None
    assert parametres.mode_authentification == "cle"
    assert parametres.geelark_app_id == "equipe-abc"
    assert parametres.geelark_api_key is not None
    assert parametres.geelark_api_key.get_secret_value() == "cle-secrete-456"
    assert "cle-secrete-456" not in repr(parametres)


def test_une_variable_vide_compte_comme_absente(monkeypatch: pytest.MonkeyPatch) -> None:
    """`GEELARK_TOKEN=` sans valeur laisse la place a la paire, ou echoue clairement.

    Sans cela, un jeton vide partait en Bearer et chaque appel repondait 40003.
    """
    for nom in VARIABLES:
        monkeypatch.delenv(nom, raising=False)
    monkeypatch.setenv("GEELARK_TOKEN", "")
    monkeypatch.setenv("GEELARK_APP_ID", "equipe-abc")
    monkeypatch.setenv("GEELARK_API_KEY", "cle-secrete-456")
    assert Parametres(_env_file=None).mode_authentification == "cle"  # type: ignore[call-arg]
    monkeypatch.delenv("GEELARK_API_KEY")
    with pytest.raises(ValidationError, match="GEELARK_API_KEY"):
        Parametres(_env_file=None)  # type: ignore[call-arg]


def test_le_jeton_l_emporte_sur_la_paire(monkeypatch: pytest.MonkeyPatch) -> None:
    """Les deux poses : le mode jeton, sans empreinte a calculer."""
    parametres = _parametres(
        monkeypatch, geelark_token="t", geelark_app_id="a", geelark_api_key="k"
    )
    assert parametres.mode_authentification == "jeton"


@pytest.mark.parametrize(
    "surcharges",
    [
        {"geelark_app_id": "equipe-abc"},
        {"geelark_api_key": "cle-secrete-456"},
        {"geelark_app_id": "", "geelark_api_key": "cle-secrete-456"},
    ],
)
def test_une_paire_incomplete_echoue_sur_le_champ_du_jeton(
    monkeypatch: pytest.MonkeyPatch, surcharges: dict[str, str]
) -> None:
    """L'erreur nomme `geelark_token`, ce qu'un poste neuf cherche, et les deux noms
    de la paire ; elle ne recopie aucune valeur lue."""
    with pytest.raises(ValidationError) as info:
        _parametres(monkeypatch, **surcharges)
    erreurs = info.value.errors(include_input=False, include_url=False)
    assert [e["loc"] for e in erreurs] == [("geelark_token",)]
    assert "GEELARK_APP_ID" in erreurs[0]["msg"]
    assert "GEELARK_API_KEY" in erreurs[0]["msg"]
    assert "cle-secrete-456" not in str(info.value)


def test_l_environnement_est_lu_sous_le_nom_du_champ(monkeypatch: pytest.MonkeyPatch) -> None:
    """`GEELARK_TOKEN` est le nom du CLI officiel : un poste configure pour lui nous sert."""
    monkeypatch.setenv("GEELARK_TOKEN", "jeton-env")
    monkeypatch.setenv("GEELARK_URL", "https://openapi.geelark.cn/open/v1")
    monkeypatch.setenv("DELAI_HTTP_S", "12.5")
    parametres = Parametres(_env_file=None)  # type: ignore[call-arg]
    assert parametres.geelark_token.get_secret_value() == "jeton-env"
    assert parametres.geelark_url.endswith(".cn/open/v1")
    assert parametres.delai_http_s == 12.5


def test_un_delai_illisible_echoue_avant_le_premier_appel(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """On ne decouvre pas un delai nul au milieu d'une session facturee."""
    with pytest.raises(ValidationError):
        _parametres(monkeypatch, geelark_token="x", delai_http_s=0)


def test_le_journal_ecrit_une_ligne_json_sur_l_erreur_standard(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """La sortie standard reste aux reponses ; le reste est du JSON sur l'erreur standard."""
    journal("test.configuration").info("appel", chemin="/phone/start", duree_ms=12)
    sortie = capsys.readouterr()
    assert sortie.out == ""
    ligne = json.loads(sortie.err.strip().splitlines()[-1])
    assert ligne["event"] == "appel"
    assert ligne["sous_systeme"] == "test.configuration"
    assert ligne["chemin"] == "/phone/start"
    assert ligne["level"] == "info"
    assert ligne["horodatage"].endswith("Z")
