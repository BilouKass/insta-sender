"""La page de demonstration et le bac a sable de `insta api servir --bac-a-sable`.

Sans chaine d'outils JavaScript dans le projet, deux controles statiques gardent
la page coherente : chaque route qu'elle appelle existe dans l'API, et chaque
element qu'elle vise par son identifiant existe dans le HTML.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from insta_sender.configuration.parametres import Parametres
from insta_sender.interface.api import (
    COMPTES_DE_DEMONSTRATION,
    DOSSIER_DEMO,
    ConfigurationApi,
    creer_application,
    preparer_bac_a_sable,
)
from insta_sender.interface.operations import ErreurOperation, construire_contexte
from insta_sender.scenario.edition import lire_fichier

SCRIPT = (DOSSIER_DEMO / "demo.js").read_text(encoding="utf-8")
PAGE = (DOSSIER_DEMO / "index.html").read_text(encoding="utf-8")


@pytest.fixture
def parametres(tmp_path: Path, chemin_regles: Path) -> Parametres:
    """Des parametres sur une copie des regles : on verifie qu'on n'y touche pas."""
    regles = tmp_path / "vraies_regles.yaml"
    regles.write_bytes(chemin_regles.read_bytes())
    return Parametres(_env_file=None, dossier_donnees=tmp_path / "donnees", regles=regles)  # type: ignore[call-arg]


def test_les_routes_appelees_par_la_page_existent() -> None:
    application = creer_application(construire_contexte, ConfigurationApi())
    application.state.registre.fermer()
    application.state.telephones.fermer()
    routes = {
        f"{methode} {route.path}"
        for route in application.routes
        if isinstance(route, APIRoute)
        for methode in route.methods
    }
    appels = set(re.findall(r'api\(\s*"(GET|POST|PUT|PATCH|DELETE)",\s*"([^"]+)"', SCRIPT))
    assert len(appels) >= 17
    assert ("DELETE", "/appareils/{identifiant}/session") in appels
    inconnus = sorted(f"{m} {c}" for m, c in appels if f"{m} {c}" not in routes)
    assert not inconnus, f"routes appelees par demo.js et absentes de l'API : {inconnus}"


def test_les_elements_vises_par_le_script_existent_dans_la_page() -> None:
    identifiants = set(re.findall(r'id="([^"]+)"', PAGE))
    vises = set(re.findall(r'\$\("#([\w-]+)', SCRIPT))
    vises |= set(re.findall(r'"#([\w-]+)"', SCRIPT))
    manquants = sorted(vises - identifiants - {"puce-version"})  # cree par le script
    assert not manquants, (
        f"identifiants vises par demo.js et absents de index.html : {manquants}"
    )


def test_la_page_est_servie_et_la_racine_y_mene(parametres: Parametres) -> None:
    bac = preparer_bac_a_sable(parametres)
    client = TestClient(
        creer_application(bac.fabrique, ConfigurationApi(bac_a_sable=True)),
        base_url="http://localhost",
    )
    racine = client.get("/", follow_redirects=False)
    assert racine.status_code == 307 and racine.headers["location"] == "/demo/"
    page = client.get("/demo/")
    assert page.status_code == 200 and "demo.js" in page.text
    assert client.get("/demo/demo.js").status_code == 200
    assert client.get("/etat").json()["donnees"]["bac_a_sable"] is True
    # La page reste derriere le controle de l'en-tete Host.
    etranger = TestClient(client.app, base_url="http://evil.example")
    assert etranger.get("/demo/").status_code == 400


def test_le_bac_a_sable_ne_touche_jamais_aux_vraies_donnees(parametres: Parametres) -> None:
    avant = parametres.regles.read_bytes()
    bac = preparer_bac_a_sable(parametres)
    assert bac.regles != parametres.regles and bac.regles.read_bytes() == avant
    assert (bac.dossier / ".bac_a_sable").exists()

    client = TestClient(
        creer_application(
            bac.fabrique, ConfigurationApi(fichier_env=bac.fichier_env, bac_a_sable=True)
        ),
        base_url="http://localhost",
    )
    comptes = [c["identifiant"] for c in client.get("/comptes").json()["donnees"]]
    assert comptes == list(COMPTES_DE_DEMONSTRATION)

    version = client.get("/regles").headers["etag"]
    lot = {"operations": [{"op": "definir", "chemin": "meta.nom", "valeur": "bac"}]}
    assert client.patch("/regles", json=lot, headers={"If-Match": version}).status_code == 200
    assert client.patch("/parametres", json={"valeurs": {"api_port": 8799}}).status_code == 200

    assert parametres.regles.read_bytes() == avant
    assert b"nom: bac" in bac.regles.read_bytes()
    assert "INSTA_API_PORT=8799" in bac.fichier_env.read_text(encoding="utf-8")

    # Un nouveau lancement repart de zero.
    neuf = preparer_bac_a_sable(parametres)
    assert lire_fichier(neuf.regles).texte == lire_fichier(parametres.regles).texte
    assert "INSTA_API_PORT" not in neuf.fichier_env.read_text(encoding="utf-8")


def test_un_dossier_sans_marque_n_est_jamais_efface(parametres: Parametres) -> None:
    dossier = parametres.dossier_donnees / "bac_a_sable"
    dossier.mkdir(parents=True)
    precieux = dossier / "a_garder.txt"
    precieux.write_text("ne pas effacer", encoding="utf-8")
    with pytest.raises(ErreurOperation) as capture:
        preparer_bac_a_sable(parametres)
    assert capture.value.code == "argument"
    assert precieux.read_text(encoding="utf-8") == "ne pas effacer"
