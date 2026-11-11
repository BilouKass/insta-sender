"""Les telephones par l'API et la CLI : flux relaye, prise de main, actions, garde-fous.

Sur le rejeu (ecran synthetique) et sur le faux serveur ALI : aucun telephone,
aucun credit. On verifie surtout ce qui protege les comptes reels et le forfait :
pas d'action sans session, pas de prise de main sur un telephone tenu, flux
ferme quand plus personne ne le lit, tout rendu a l'arret du serveur.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from typer.testing import CliRunner

from insta_sender.configuration.parametres import Parametres
from insta_sender.interface import cli
from insta_sender.interface.api import ConfigurationApi, creer_application
from insta_sender.interface.appareils import RegistreAppareils
from insta_sender.interface.operations import Contexte
from insta_sender.persistance.depot import DepotFichiers
from insta_sender.transport.appareil import Plateforme
from insta_sender.transport.fabrique import ouvrir_plateforme
from tests.aliremote_simule import CLE, ServeurAli

ORIGINE = "http://localhost:5173"
TELEPHONE = "rejeu-01"


@pytest.fixture
def contexte(tmp_path: Path, chemin_regles: Path) -> Contexte:
    parametres = Parametres(  # type: ignore[call-arg]
        _env_file=None,
        dossier_donnees=tmp_path / "donnees",
        regles=chemin_regles,
        plateforme="rejeu",
    )
    return Contexte(parametres, DepotFichiers(parametres.dossier_comptes))


def _rejeu() -> Plateforme:
    return ouvrir_plateforme("rejeu", imiter="aliremote", appareils=2, dessin=True)


def _registre(fabrique: Callable[[], Plateforme] = _rejeu, **options: Any) -> RegistreAppareils:
    options.setdefault("nettoyage_auto", False)
    options.setdefault("ips", 20.0)
    return RegistreAppareils(fabrique, **options)


def _client(
    contexte: Contexte,
    registre: RegistreAppareils,
    configuration: ConfigurationApi | None = None,
) -> TestClient:
    application = creer_application(
        lambda: contexte,
        configuration or ConfigurationApi(origines=(ORIGINE,)),
        telephones=registre,
    )
    return TestClient(application, base_url="http://localhost")


def _ali(serveur: ServeurAli) -> Callable[[], Plateforme]:
    return lambda: ouvrir_plateforme(
        "aliremote",
        cle=CLE,
        url="https://api.aliremote.com/api/v1",
        temps_reel=False,
        transport=serveur.transport(),
        fabrique_ws=serveur.fabrique_ws,
        ips_flux=5,
    )


# -- lecture ---------------------------------------------------------------------


def test_la_liste_et_l_etat_d_un_telephone(contexte: Contexte) -> None:
    client = _client(contexte, _registre())
    liste = client.get("/appareils").json()
    assert liste["ok"] and [t["identifiant"] for t in liste["donnees"]] == [
        "rejeu-01",
        "rejeu-02",
    ]
    assert liste["donnees"][0]["plateforme"] == "rejeu"
    etat = client.get(f"/appareils/{TELEPHONE}").json()["donnees"]
    assert etat["capacites"]["largeur"] == 750 and etat["session"] is None
    assert etat["flux"] == {"spectateurs": 0, "ouvert_depuis_s": None, "duree_max_s": 600.0}


def test_un_telephone_inconnu_est_un_404(contexte: Contexte) -> None:
    reponse = _client(contexte, _registre()).get("/appareils/absent")
    assert reponse.status_code == 404
    assert reponse.json()["erreurs"][0]["code"] == "appareil.inconnu"


def test_une_capture_est_un_jpeg(contexte: Contexte) -> None:
    reponse = _client(contexte, _registre()).get(f"/appareils/{TELEPHONE}/capture")
    assert reponse.status_code == 200 and reponse.headers["content-type"] == "image/jpeg"
    assert reponse.content[:2] == b"\xff\xd8"


# -- session et actions ------------------------------------------------------------


def test_pas_d_action_sans_prendre_la_main(contexte: Contexte) -> None:
    reponse = _client(contexte, _registre()).post(
        f"/appareils/{TELEPHONE}/actions", json={"type": "tap", "x": 10, "y": 10}
    )
    assert reponse.status_code == 409
    assert reponse.json()["erreurs"][0]["code"] == "appareil.session_requise"


def test_prendre_agir_rendre(contexte: Contexte) -> None:
    registre = _registre()
    client = _client(contexte, registre)
    prise = client.post(f"/appareils/{TELEPHONE}/session", json={"etiquette": "test site"})
    assert prise.json()["donnees"] == {"identifiant": TELEPHONE, "etiquette": "test site"}
    assert client.get(f"/appareils/{TELEPHONE}").json()["donnees"]["controle"] == "nous"
    actions = [
        {"type": "tap", "x": 100, "y": 200},
        {"type": "appui_long", "x": 100, "y": 200, "appui_ms": 800},
        {"type": "balayage", "x1": 375, "y1": 1000, "x2": 375, "y2": 300},
        {"type": "defilement", "x": 375, "y": 600, "dy": 300},
        {"type": "texte", "texte": "bonjour"},
        {"type": "touche", "nom": "accueil"},
        {"type": "recentrer"},
    ]
    for action in actions:
        reponse = client.post(f"/appareils/{TELEPHONE}/actions", json=action)
        assert reponse.status_code == 200, reponse.json()
        assert reponse.json()["donnees"]["confirme"] is True
    appareil = registre.plateforme().appareil(TELEPHONE)
    assert len(appareil.primitives) == len(actions)  # type: ignore[attr-defined]
    rendue = client.delete(f"/appareils/{TELEPHONE}/session").json()["donnees"]
    assert rendue == {"identifiant": TELEPHONE, "rendue": True}
    refus = client.post(f"/appareils/{TELEPHONE}/actions", json={"type": "recentrer"})
    assert refus.status_code == 409


@pytest.mark.parametrize(
    "action",
    [
        {"type": "glisser", "x": 1, "y": 1},
        {"type": "tap", "x": -1, "y": 1},
        {"type": "tap", "x": 1},
        {"type": "touche", "nom": "volume"},
        {"type": "texte", "texte": ""},
    ],
    ids=["type_inconnu", "negatif", "champ_manquant", "touche_inconnue", "texte_vide"],
)
def test_une_action_mal_formee_est_refusee(contexte: Contexte, action: dict[str, Any]) -> None:
    client = _client(contexte, _registre())
    client.post(f"/appareils/{TELEPHONE}/session", json={})
    reponse = client.post(f"/appareils/{TELEPHONE}/actions", json=action)
    assert reponse.status_code == 400 and reponse.json()["erreurs"][0]["code"] == "argument"


@pytest.mark.parametrize(
    "action",
    [
        {"type": "texte", "texte": "a" * 5000},
        {"type": "appui_long", "x": 100, "y": 200, "appui_ms": 20_000},
        {"type": "tap", "x": 5000, "y": 10},
    ],
    ids=["texte_trop_long", "appui_trop_long", "hors_ecran"],
)
def test_les_bornes_d_une_action_sont_celles_de_l_appareil(
    contexte: Contexte, action: dict[str, Any]
) -> None:
    """La forme se valide a l'entree, les bornes de la plateforme a l'appel : 422."""
    registre = _registre()
    client = _client(contexte, registre)
    client.post(f"/appareils/{TELEPHONE}/session", json={})
    reponse = client.post(f"/appareils/{TELEPHONE}/actions", json=action)
    assert reponse.status_code == 422, reponse.json()
    assert reponse.json()["erreurs"][0]["code"] == "primitive.non_supportee"
    assert registre.plateforme().appareil(TELEPHONE).primitives == []  # type: ignore[attr-defined]


def test_on_ne_prend_jamais_la_main_a_quelqu_un(contexte: Contexte) -> None:
    serveur = ServeurAli()
    serveur.telephones["ph_simule_01"].detenteur = "person"
    client = _client(contexte, _registre(_ali(serveur)))
    reponse = client.post("/appareils/ph_simule_01/session", json={})
    assert reponse.status_code == 409
    assert reponse.json()["erreurs"][0]["code"] == "appareil.controle_repris"
    assert not [
        r
        for r in serveur.requetes
        if r.method == "POST" and r.url.path.endswith("/control-session")
    ]


def test_l_arret_du_serveur_rend_la_main_cote_ali(contexte: Contexte) -> None:
    serveur = ServeurAli()
    with _client(contexte, _registre(_ali(serveur))) as client:
        assert client.post("/appareils/ph_simule_01/session", json={}).status_code == 200
        assert serveur.telephones["ph_simule_01"].detenteur == "automation"
    assert serveur.telephones["ph_simule_01"].detenteur == "free"


# -- flux --------------------------------------------------------------------------


def test_le_flux_est_un_mjpeg_et_se_ferme_seul(contexte: Contexte) -> None:
    registre = _registre(duree_max_flux_s=0.3)
    reponse = _client(contexte, registre).get(f"/appareils/{TELEPHONE}/flux")
    assert reponse.status_code == 200
    assert reponse.headers["content-type"].startswith(
        "multipart/x-mixed-replace; boundary=image"
    )
    parties = reponse.content.split(b"--image\r\n")[1:]
    assert parties and all(
        b"Content-Type: image/jpeg" in p and b"\xff\xd8" in p for p in parties
    )
    etat = _client(contexte, registre).get(f"/appareils/{TELEPHONE}").json()["donnees"]["flux"]
    assert etat["spectateurs"] == 0 and etat["ouvert_depuis_s"] is None


def test_deux_spectateurs_partagent_un_seul_flux_ali() -> None:
    serveur = ServeurAli()
    registre = _registre(_ali(serveur))
    premier = registre.regarder("ph_simule_01")
    second = registre.regarder("ph_simule_01")
    assert b"\xff\xd8" in next(premier) and b"\xff\xd8" in next(second)
    flux = [c for c in serveur.connexions if "/stream" in c.url]
    assert len(flux) == 1 and flux[0].url.endswith("fps=5")
    premier.close()
    assert not flux[0].fermee, "le second regarde encore"
    second.close()
    assert flux[0].fermee


def test_le_nettoyage_evince_les_absents_et_rend_les_sessions_oisives() -> None:
    horloge = [1000.0]
    registre = _registre(
        horloge=lambda: horloge[0], abandon_flux_s=10, inactivite_session_s=120
    )
    images = registre.regarder(TELEPHONE)
    next(images)
    registre.prendre(TELEPHONE, "test")
    horloge[0] += 11
    registre.nettoyer()
    description = registre.decrire(TELEPHONE)
    assert description["flux"]["spectateurs"] == 0 and description["session"] is not None
    horloge[0] += 120
    registre.nettoyer()
    assert registre.decrire(TELEPHONE)["session"] is None
    assert list(images) == [], "un spectateur evince s'arrete a sa prochaine lecture"


# -- securite ----------------------------------------------------------------------


def test_le_site_peut_rendre_la_main_par_delete(contexte: Contexte) -> None:
    reponse = _client(contexte, _registre()).options(
        f"/appareils/{TELEPHONE}/session",
        headers={"Origin": ORIGINE, "Access-Control-Request-Method": "DELETE"},
    )
    assert reponse.status_code == 200
    assert "DELETE" in reponse.headers["access-control-allow-methods"]


def test_le_bac_a_sable_impose_le_rejeu(contexte: Contexte) -> None:
    contexte.parametres = contexte.parametres.model_copy(update={"plateforme": "aliremote"})
    application = creer_application(
        lambda: contexte, ConfigurationApi(origines=(ORIGINE,), bac_a_sable=True)
    )
    with TestClient(application, base_url="http://localhost") as client:
        assert client.get("/appareils").json()["donnees"][0]["plateforme"] == "rejeu"


# -- ligne de commande --------------------------------------------------------------


@pytest.fixture
def lanceur(monkeypatch: pytest.MonkeyPatch, contexte: Contexte) -> CliRunner:
    monkeypatch.setattr(cli, "FABRIQUE_CONTEXTE", lambda: contexte)
    return CliRunner()


def _sortie(resultat: Any) -> dict[str, Any]:
    return json.loads(resultat.stdout)  # type: ignore[no-any-return]


def test_la_cli_liste_lit_capture_et_agit(lanceur: CliRunner, tmp_path: Path) -> None:
    liste = _sortie(lanceur.invoke(cli.application, ["appareil", "lister"]))
    assert liste["ok"] and len(liste["donnees"]) == 2
    etat = _sortie(lanceur.invoke(cli.application, ["appareil", "etat", TELEPHONE]))
    assert etat["donnees"]["controle"] == "libre"
    fichier = tmp_path / "ecran.jpg"
    capture = _sortie(
        lanceur.invoke(
            cli.application, ["appareil", "capture", TELEPHONE, "--sortie", str(fichier)]
        )
    )
    assert capture["ok"] and fichier.read_bytes()[:2] == b"\xff\xd8"
    action = '{"type": "touche", "nom": "accueil"}'
    a_blanc = _sortie(
        lanceur.invoke(cli.application, ["appareil", "action", TELEPHONE, action, "--a-blanc"])
    )
    assert a_blanc["donnees"]["a_blanc"] is True
    joue = _sortie(lanceur.invoke(cli.application, ["appareil", "action", TELEPHONE, action]))
    assert joue["ok"] and joue["donnees"]["primitive"] == "Touche"


def test_la_cli_refuse_une_action_illisible(lanceur: CliRunner) -> None:
    resultat = lanceur.invoke(
        cli.application, ["appareil", "action", TELEPHONE, "{pas du json"]
    )
    assert resultat.exit_code == 1 and _sortie(resultat)["erreurs"][0]["code"] == "argument"


def test_la_cli_valide_une_action_comme_l_api(lanceur: CliRunner) -> None:
    """Le meme modele lit l'action des deux cotes : meme refus, memes champs nommes."""
    action = '{"type": "touche", "nom": "volume"}'
    resultat = lanceur.invoke(cli.application, ["appareil", "action", TELEPHONE, action])
    sortie = _sortie(resultat)
    assert resultat.exit_code == 1 and sortie["erreurs"][0]["code"] == "argument"
    assert [c["champ"] for c in sortie["donnees"]["champs"]] == ["touche.nom"]
    assert "volume" not in sortie["erreurs"][0]["message"]
