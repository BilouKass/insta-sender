"""L'API HTTP : routes, versions par ETag et If-Match, securite locale, parametres."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from typer.testing import CliRunner

from insta_sender.compte.etat import nouvel_etat
from insta_sender.configuration.parametres import Parametres
from insta_sender.interface import cli, operations
from insta_sender.interface.api import ConfigurationApi, creer_application, version_exigee
from insta_sender.interface.operations import Contexte, ErreurOperation
from insta_sender.persistance.depot import DepotFichiers
from insta_sender.scenario.schema import ReglesWarmup

ORIGINE = "http://localhost:5173"
TRANSITIONS = "plans_journee.standard.enchainement.transitions.parcourir_reels"


@pytest.fixture
def contexte(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, chemin_regles: Path) -> Contexte:
    """Un contexte sur une copie des regles et un depot temporaire."""
    for nom in ("INSTA_DOSSIER_DONNEES", "INSTA_REGLES", "INSTA_DEPOT", "INSTA_API_PORT"):
        monkeypatch.delenv(nom, raising=False)
    regles = tmp_path / "regles.yaml"
    regles.write_bytes(chemin_regles.read_bytes())
    parametres = Parametres(_env_file=None, dossier_donnees=tmp_path / "donnees", regles=regles)  # type: ignore[call-arg]
    return Contexte(parametres, DepotFichiers(parametres.dossier_comptes))


@pytest.fixture
def env(tmp_path: Path) -> Path:
    """Un `.env` avec des lignes que l'outil ne gere pas, et une variable en double."""
    fichier = tmp_path / ".env"
    fichier.write_bytes(
        b"# Acces d'un autre outil\r\nGEELARK_TOKEN=jeton_factice\r\n"
        b"INSTA_API_PORT=1111\r\nINSTA_NIVEAU_JOURNAL=debug\r\nINSTA_API_PORT=2222\r\n"
    )
    return fichier


def _client(
    contexte: Contexte, env: Path, mode: str = "local", hote: str = "localhost"
) -> TestClient:
    configuration = ConfigurationApi(mode=mode, origines=(ORIGINE,), fichier_env=env)
    application = creer_application(lambda: contexte, configuration)
    return TestClient(application, base_url=f"http://{hote}")


@pytest.fixture
def client(contexte: Contexte, env: Path) -> TestClient:
    """Le client de test, sur `localhost`."""
    return _client(contexte, env)


def _version(client: TestClient) -> str:
    reponse = client.get("/regles")
    return reponse.headers["etag"]


def test_etat_et_lecture_avec_etag(client: TestClient) -> None:
    etat = client.get("/etat").json()
    assert etat["ok"] and etat["donnees"]["mode"] == "local"
    assert len(etat["donnees"]["version_regles"]) == 16

    reponse = client.get("/regles")
    assert reponse.status_code == 200
    corps = reponse.json()
    assert reponse.headers["etag"] == f'"{corps["donnees"]["version"]}"'
    assert corps["donnees"]["document"]["meta"]["langue_interface"] == "en"

    element = client.get("/regles", params={"chemin": "creneaux_horaires.soir.poids"}).json()
    assert element["donnees"]["valeur"] == 1.8
    ligne = element["donnees"]["ligne"]
    texte_regles = client.get("/regles", params={"texte": True}).json()["donnees"]["texte"]
    assert "{nom: soir," in texte_regles.splitlines()[ligne - 1]

    morceaux = ["profils", "prudent", "surcharges", "distributions.follows_par_jour.valeurs"]
    pointee = client.get("/regles", params={"morceau": morceaux}).json()
    assert pointee["donnees"]["valeur"] == {"1": 0.7, "2": 0.3}

    texte = client.get("/regles", params={"texte": True}).json()
    assert texte["donnees"]["texte"].startswith("# yaml-language-server")

    assert "properties" in client.get("/regles/schema").json()["donnees"]["schema"]


def test_une_ecriture_exige_la_version_lue(client: TestClient, contexte: Contexte) -> None:
    lot = {"operations": [{"op": "definir", "chemin": "meta.nom", "valeur": "par_l_api"}]}
    avant = contexte.parametres.regles.read_bytes()

    sans = client.patch("/regles", json=lot)
    assert sans.status_code == 428
    assert sans.json()["erreurs"][0]["code"] == "regles.version_requise"

    a_blanc = client.patch("/regles", json=lot, params={"a_blanc": True})
    assert a_blanc.status_code == 200 and a_blanc.json()["donnees"]["ecrit"] is False
    assert contexte.parametres.regles.read_bytes() == avant

    version = _version(client)
    ecrite = client.patch("/regles", json=lot, headers={"If-Match": version})
    assert ecrite.status_code == 200 and ecrite.json()["donnees"]["ecrit"] is True
    assert ecrite.headers["etag"] != version
    assert "+  nom: par_l_api" in ecrite.json()["donnees"]["diff"]

    perimee = client.patch("/regles", json=lot, headers={"If-Match": version})
    assert perimee.status_code == 412
    assert perimee.json()["erreurs"][0]["code"] == "regles.version_perimee"

    tout = client.patch("/regles", json=lot, headers={"If-Match": "*"})
    assert tout.status_code == 200


def test_les_refus_de_l_edition_ont_leur_statut(client: TestClient) -> None:
    entetes = {"If-Match": _version(client)}
    cas: list[tuple[Any, int, str]] = [
        (
            {
                "operations": [
                    {"op": "definir", "chemin": "creneaux_horaires.nuit", "valeur": 1}
                ]
            },
            404,
            "regles.chemin",
        ),
        (
            {
                "operations": [
                    {"op": "definir", "chemin": f"{TRANSITIONS}.parcourir_reels", "valeur": 0.9}
                ]
            },
            422,
            "regles.semantique",
        ),
        ({"operations": [{"op": "renommer", "chemin": "meta"}]}, 400, "regles.operation"),
        ({"operations": "pas une liste"}, 400, "argument"),
        ({"autre": []}, 400, "argument"),
    ]
    for corps, statut, code in cas:
        reponse = client.patch("/regles", json=corps, headers=entetes)
        assert reponse.status_code == statut, (corps, reponse.json())
        assert reponse.json()["ok"] is False
        assert reponse.json()["erreurs"][0]["code"] == code


def test_valider_remplacer_historique_restaurer(client: TestClient, contexte: Contexte) -> None:
    assert client.post("/regles/valider").json()["ok"] is True
    profil = client.post("/regles/valider", json={"profil": "prudent"}).json()
    assert profil["donnees"]["profil"] == "prudent"
    casse = client.post("/regles/valider", json={"texte": "version_schema: '2.0'\n"})
    assert casse.status_code == 422
    assert casse.json()["erreurs"][0]["code"] == "regles.structure"

    lecture = client.get("/regles", params={"texte": True})
    version = lecture.headers["etag"]
    texte = lecture.json()["donnees"]["texte"].replace(
        "nom: warmup_client_modele_us", "nom: par_le_texte"
    )
    valide = client.post("/regles/valider", json={"texte": texte}).json()
    assert valide["ok"] and len(valide["donnees"]["version"]) == 16

    remplace = client.put("/regles/texte", json={"texte": texte}, headers={"If-Match": version})
    assert remplace.status_code == 200 and remplace.json()["donnees"]["ecrit"] is True
    assert b"nom: par_le_texte" in contexte.parametres.regles.read_bytes()

    historique = client.get("/regles/historique").json()["donnees"]
    assert [e["nature"] for e in historique] == ["texte"]
    ancienne = historique[0]["avant"]

    restaure = client.post(
        "/regles/restaurer", json={"version": ancienne}, headers={"If-Match": _version(client)}
    )
    assert restaure.status_code == 200 and restaure.headers["etag"] == f'"{ancienne}"'

    inconnue = client.post(
        "/regles/restaurer", json={"version": "0" * 16}, headers={"If-Match": "*"}
    )
    assert inconnue.status_code == 404
    assert inconnue.json()["erreurs"][0]["code"] == "regles.version_inconnue"


def test_comptes(client: TestClient, contexte: Contexte, regles: ReglesWarmup) -> None:
    assert client.get("/comptes").json()["donnees"] == []
    etat = nouvel_etat(regles, "compte_api")
    contexte.depot.enregistrer(etat)
    assert [c["identifiant"] for c in client.get("/comptes").json()["donnees"]] == [
        "compte_api"
    ]
    assert client.get("/comptes/compte_api").json()["donnees"] == etat.vers_dict()
    inconnu = client.get("/comptes/personne")
    assert inconnu.status_code == 404
    assert inconnu.json()["erreurs"][0]["code"] == "compte.inconnu"


def test_un_hote_etranger_est_refuse(contexte: Contexte, env: Path) -> None:
    for hote in ("localhost:8765", "127.0.0.1:8765", "[::1]:8765"):
        assert _client(contexte, env, hote=hote).get("/etat").status_code == 200
    for hote in ("evil.example", "evil.example:8765", "192.168.1.20:8765"):
        reponse = _client(contexte, env, hote=hote).get("/etat")
        assert reponse.status_code == 400
        assert reponse.json()["erreurs"][0]["code"] == "api.hote_refuse"


def test_seule_l_origine_du_site_passe_le_cors(client: TestClient) -> None:
    preflight = {
        "Access-Control-Request-Method": "PATCH",
        "Access-Control-Request-Headers": "if-match",
    }
    admise = client.options("/regles", headers={"Origin": ORIGINE, **preflight})
    assert admise.status_code == 200
    assert admise.headers["access-control-allow-origin"] == ORIGINE

    refusee = client.options(
        "/regles", headers={"Origin": "https://autre.example", **preflight}
    )
    assert "access-control-allow-origin" not in refusee.headers

    lecture = client.get("/regles", headers={"Origin": ORIGINE})
    assert "etag" in lecture.headers["access-control-expose-headers"].lower()


def test_route_et_methode_inconnues_dans_l_enveloppe(client: TestClient) -> None:
    route = client.get("/inexistante")
    assert (
        route.status_code == 404 and route.json()["erreurs"][0]["code"] == "api.route_inconnue"
    )
    methode = client.delete("/regles")
    assert methode.status_code == 405 and methode.json()["erreurs"][0]["code"] == "api.methode"


# ---------------------------------------------------------------------------
# Parametres
# ---------------------------------------------------------------------------


def test_lire_les_parametres_sans_jamais_un_secret(
    client: TestClient, contexte: Contexte
) -> None:
    contexte.parametres.aliremote_cle = SecretStr("ali_live_secret_factice")
    reponse = client.get("/parametres")
    assert "ali_live_secret_factice" not in reponse.text
    parametres = reponse.json()["donnees"]["parametres"]
    assert parametres["aliremote_cle"] == {
        "variable": "INSTA_ALIREMOTE_CLE",
        "description": parametres["aliremote_cle"]["description"],
        "secret": True,
        "masque_par_environnement": False,
        # Le serveur ouvre la plateforme des telephones une fois : la cle est lue au demarrage.
        "au_demarrage": True,
        "defini": True,
    }
    assert parametres["api_port"]["valeur"] == 8765 and parametres["api_port"]["au_demarrage"]
    assert parametres["regles"]["valeur"] == str(contexte.parametres.regles)


def test_modifier_les_parametres_reecrit_seulement_ses_lignes(
    client: TestClient, env: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for nom in (
        "INSTA_API_PORT",
        "INSTA_ALIREMOTE_CLE",
        "INSTA_NIVEAU_JOURNAL",
        "INSTA_API_ORIGINES",
    ):
        monkeypatch.delenv(nom, raising=False)
    valeurs = {
        "api_port": 8766,
        "aliremote_cle": "ali_live_nouvelle_cle",
        "niveau_journal": None,
        "api_origines": ["http://localhost:3000", "https://site.example"],
    }
    reponse = client.patch("/parametres", json={"valeurs": valeurs})
    assert reponse.status_code == 200, reponse.json()
    donnees = reponse.json()["donnees"]
    assert "ali_live_nouvelle_cle" not in reponse.text
    assert donnees["au_demarrage"] == ["aliremote_cle", "api_origines", "api_port"]

    texte = env.read_bytes().decode("utf-8")
    assert texte.startswith("# Acces d'un autre outil\r\nGEELARK_TOKEN=jeton_factice\r\n")
    assert texte.count("INSTA_API_PORT=") == 1 and "INSTA_API_PORT=8766\r\n" in texte
    assert "INSTA_NIVEAU_JOURNAL" not in texte
    assert "\n" not in texte.replace("\r\n", "")

    relus = Parametres(_env_file=env)  # type: ignore[call-arg]
    assert relus.api_port == 8766 and relus.niveau_journal == "info"
    assert relus.aliremote_cle is not None
    assert relus.aliremote_cle.get_secret_value() == "ali_live_nouvelle_cle"
    assert relus.api_origines == ["http://localhost:3000", "https://site.example"]


def test_des_parametres_refuses_ne_touchent_pas_au_fichier(
    client: TestClient, env: Path
) -> None:
    avant = env.read_bytes()
    invalide = client.patch("/parametres", json={"valeurs": {"api_port": 0}})
    assert invalide.status_code == 422
    assert invalide.json()["erreurs"][0]["code"] == "parametres.invalides"
    assert invalide.json()["donnees"]["champs"][0]["champ"] == "api_port"

    inconnu = client.patch("/parametres", json={"valeurs": {"mot_de_passe": "x"}})
    assert inconnu.status_code == 400
    assert inconnu.json()["erreurs"][0]["code"] == "parametres.inconnus"

    a_blanc = client.patch(
        "/parametres", json={"valeurs": {"api_port": 9000}}, params={"a_blanc": True}
    )
    assert a_blanc.status_code == 200 and a_blanc.json()["donnees"]["ecrit"] is False
    assert env.read_bytes() == avant


def test_une_variable_d_environnement_masque_le_fichier(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("INSTA_API_PORT", "9999")
    reponse = client.patch("/parametres", json={"valeurs": {"api_port": 8766}}).json()
    assert reponse["donnees"]["masques_par_environnement"] == ["api_port"]
    assert client.get("/parametres").json()["donnees"]["parametres"]["api_port"][
        "masque_par_environnement"
    ]


def test_une_configuration_distante_exige_secret_et_domaine(env: Path) -> None:
    """Depuis le 2026-11-15 : sans secret de jetons ni domaine, pas de mode distant."""
    with pytest.raises(ErreurOperation) as capture:
        ConfigurationApi(mode="distant", origines=(ORIGINE,), fichier_env=env)
    assert capture.value.code == "auth.non_configuree"
    with pytest.raises(ErreurOperation) as capture:
        ConfigurationApi(mode="distant", secret="s" * 31, domaine="insta.exemple.fr")
    assert capture.value.code == "auth.non_configuree"
    with pytest.raises(ErreurOperation) as capture:
        ConfigurationApi(mode="distant", secret="s" * 32, domaine="pas un domaine")
    assert capture.value.code == "parametres.invalides"
    configuration = ConfigurationApi(
        mode="distant", secret="s" * 32, domaine="insta.exemple.fr"
    )
    assert "s" * 32 not in repr(configuration)


# ---------------------------------------------------------------------------
# Demarrage
# ---------------------------------------------------------------------------


def test_le_demarrage_refuse_une_configuration_dangereuse() -> None:
    def parametres(**valeurs: Any) -> Parametres:
        return Parametres(_env_file=None, **valeurs)  # type: ignore[call-arg]

    with pytest.raises(ErreurOperation) as capture:
        ConfigurationApi.depuis_parametres(parametres(api_mode="distant"))
    assert capture.value.code == "parametres.invalides"  # pas de domaine
    with pytest.raises(ErreurOperation) as capture:
        ConfigurationApi.depuis_parametres(
            parametres(api_mode="distant", api_domaine="insta.exemple.fr")
        )
    assert capture.value.code == "auth.non_configuree"  # pas de secret
    for mode in ("local", "distant"):
        for hote in ("0.0.0.0", "192.168.1.20", "site.example"):
            with pytest.raises(ErreurOperation) as capture:
                ConfigurationApi.depuis_parametres(
                    parametres(
                        api_hote=hote,
                        api_mode=mode,
                        api_domaine="insta.exemple.fr",
                        api_jwt_secret="s" * 40,
                    )
                )
            assert capture.value.code == "parametres.invalides"
    distante = ConfigurationApi.depuis_parametres(
        parametres(api_mode="distant", api_domaine="Insta.Exemple.fr", api_jwt_secret="s" * 40)
    )
    assert distante.domaine == distante.rp_id == "insta.exemple.fr"
    assert distante.origines_webauthn == ("https://insta.exemple.fr",)
    assert "insta.exemple.fr" in distante.hotes
    for hote in ("127.0.0.1", "::1", "localhost", "127.0.0.2"):
        configuration = ConfigurationApi.depuis_parametres(parametres(api_hote=hote))
        assert configuration.mode == "local"


def test_version_exigee() -> None:
    assert version_exigee('"abc"', a_blanc=False) == "abc"
    assert version_exigee('W/"abc"', a_blanc=False) == "abc"
    assert version_exigee("*", a_blanc=False) is None
    assert version_exigee(None, a_blanc=True) is None
    with pytest.raises(ErreurOperation):
        version_exigee(None, a_blanc=False)


def test_la_commande_servir_refuse_un_serveur_distant_sans_admin(contexte: Contexte) -> None:
    contexte.parametres.api_mode = "distant"
    contexte.parametres.api_domaine = "insta.exemple.fr"
    contexte.parametres.api_jwt_secret = SecretStr("s" * 40)
    resultat = CliRunner().invoke(cli.application, ["api", "servir"], obj=lambda: contexte)
    reponse = json.loads(resultat.stdout.strip().splitlines()[-1])
    assert resultat.exit_code == 1
    assert reponse["erreurs"][0]["code"] == "parametres.invalides"
    assert "admin" in reponse["erreurs"][0]["message"]


def test_les_codes_de_l_api_ont_un_statut() -> None:
    for code in (
        "api.hote_refuse",
        "api.interdit",
        "regles.version_requise",
        "parametres.inconnus",
    ):
        assert code in operations.STATUT_HTTP


# ---------------------------------------------------------------------------
# Simulations, travaux longs
# ---------------------------------------------------------------------------


def _attendre_fin(client: TestClient, identifiant: str) -> dict[str, Any]:
    client.app.state.registre.attendre(identifiant, 120)  # type: ignore[attr-defined]
    reponse = client.get(f"/simulations/{identifiant}")
    assert reponse.status_code == 200
    travail: dict[str, Any] = reponse.json()["donnees"]
    return travail


def test_une_simulation_tourne_en_fond_sur_la_version_courante(client: TestClient) -> None:
    demande = {"comptes": 2, "jours": "0-1", "processus": 1}
    reponse = client.post("/simulations", json=demande)
    assert reponse.status_code == 202
    identifiant = reponse.json()["donnees"]["identifiant"]
    assert reponse.headers["location"] == f"/simulations/{identifiant}"

    travail = _attendre_fin(client, identifiant)
    assert travail["etat"] == "termine", travail
    rapport = travail["resultat"]
    assert rapport["comptes"] == 2 and rapport["journees"] == 4
    version = _version(client).strip('"')
    assert rapport["version_regles"] == version

    # Apres une modification, la simulation suivante voit les nouvelles regles,
    # meme dans le meme processus : le cache des regles suit la version.
    lot = {"operations": [{"op": "definir", "chemin": "meta.nom", "valeur": "apres"}]}
    assert (
        client.patch("/regles", json=lot, headers={"If-Match": f'"{version}"'}).status_code
        == 200
    )
    suivant = client.post("/simulations", json=demande).json()["donnees"]["identifiant"]
    nouvelle = _version(client).strip('"')
    assert _attendre_fin(client, suivant)["resultat"]["version_regles"] == nouvelle != version

    liste = client.get("/simulations").json()["donnees"]
    assert [t["identifiant"] for t in liste] == [suivant, identifiant]
    assert all("resultat" not in t for t in liste)


def test_une_demande_de_simulation_invalide_est_refusee_tout_de_suite(
    client: TestClient,
) -> None:
    cas: list[tuple[dict[str, Any], int, str]] = [
        ({"jours": "5-3"}, 400, "argument"),
        ({"debut": "hier"}, 400, "argument"),
        ({"comptes": 0}, 400, "argument"),
        ({"profil": "inexistant"}, 422, "regles.semantique"),
        ({"rapport": "C:/ailleurs.json"}, 400, "argument"),
    ]
    for demande, statut, code in cas:
        reponse = client.post("/simulations", json=demande)
        assert reponse.status_code == statut, (demande, reponse.json())
        assert reponse.json()["erreurs"][0]["code"] == code
    assert client.get("/simulations").json()["donnees"] == []


def test_un_travail_inconnu(client: TestClient) -> None:
    reponse = client.get("/simulations/inexistant")
    assert reponse.status_code == 404
    assert reponse.json()["erreurs"][0]["code"] == "travail.inconnu"


def test_l_etag_donne_toujours_la_version_reelle_du_fichier(client: TestClient) -> None:
    """Un apercu ou une validation de texte ne doit pas faire croire a une autre version."""
    version = _version(client)
    lot = {"operations": [{"op": "definir", "chemin": "meta.nom", "valeur": "apercu"}]}
    apercu = client.patch("/regles", json=lot, params={"a_blanc": True})
    assert apercu.json()["donnees"]["version"] != version.strip('"')
    assert apercu.headers["etag"] == version

    texte = client.get("/regles", params={"texte": True}).json()["donnees"]["texte"]
    autre = texte.replace("nom: warmup_client_modele_us", "nom: autre_texte")
    validation = client.post("/regles/valider", json={"texte": autre})
    assert validation.json()["ok"] and "etag" not in validation.headers

    ecrite = client.patch("/regles", json=lot, headers={"If-Match": version})
    assert ecrite.headers["etag"] == f'"{ecrite.json()["donnees"]["version"]}"' != version


def test_affectations(client: TestClient) -> None:
    assert client.get("/affectations").json()["donnees"] == []
    corps = {"telephone": "ph_1", "pseudo": "@Ava.Test", "debut": "2026-11-13"}
    placee = client.put("/affectations/c1", json=corps)
    assert placee.status_code == 200
    assert placee.json()["donnees"] == {
        "compte": "c1",
        "telephone": "ph_1",
        "pseudo": "ava.test",
        "fuseau": "Europe/Paris",
        "debut": "2026-11-13",
        "niche": None,
        "modele": None,
    }
    deja = client.put("/affectations/c1", json=corps)
    assert deja.status_code == 409
    assert deja.json()["erreurs"][0]["code"] == "affectation.existante"
    fautive = client.put("/affectations/c2", json={**corps, "pseudo": "x", "fuseau": "Mars/X"})
    assert fautive.status_code == 422
    assert client.delete("/affectations/c1").status_code == 200
    assert client.delete("/affectations/c1").status_code == 404
