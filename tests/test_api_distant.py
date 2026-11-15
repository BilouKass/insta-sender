"""Le mode distant de bout en bout : HTTPS, jetons, roles, cle SSH, passkeys, audit.

Ecrit le 2026-11-15 (W1 a W3, W2 bis). Le serveur tourne dans le client de test, sur
`https://insta.exemple.fr`, comme derriere Caddy. Les connexions SSH passent par le
vrai `ssh-keygen` ; les passkeys par un authentificateur logiciel.
"""

from __future__ import annotations

import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import jwt
import pytest
from fastapi.testclient import TestClient

from insta_sender.acces.client import se_connecter, signer_avec_ssh_keygen
from insta_sender.acces.utilisateurs import ErreurAcces
from insta_sender.interface.api import ConfigurationApi, creer_application
from insta_sender.interface.operations import Contexte
from insta_sender.interface.operations.utilisateurs import (
    ajouter_utilisateur,
    inviter_utilisateur,
    journal_audit,
    registre_utilisateurs,
    reinitialiser_utilisateur,
)
from tests.outils_acces import SSH_KEYGEN, Authentificateur, cle_ssh
from tests.test_api import contexte, env  # noqa: F401 : fixtures

DOMAINE = "insta.exemple.fr"
SITE = f"https://{DOMAINE}"
SECRET = "un-secret-de-test-assez-long-pour-hs256-0123456789"


def _application(contexte: Contexte, env: Path) -> Any:  # noqa: F811
    configuration = ConfigurationApi(
        mode="distant",
        origines=(SITE,),
        fichier_env=env,
        secret=SECRET,
        domaine=DOMAINE,
        hotes=frozenset({DOMAINE, "localhost"}),
        rp_id=DOMAINE,
        origines_webauthn=(SITE,),
    )
    return creer_application(lambda: contexte, configuration)


@pytest.fixture
def client(contexte: Contexte, env: Path) -> Iterator[TestClient]:  # noqa: F811
    with TestClient(_application(contexte, env), base_url=SITE) as client:
        yield client


@pytest.fixture
def equipe(contexte: Contexte, tmp_path: Path) -> dict[str, Path]:  # noqa: F811
    """Trois personnes, une par role, chacune avec sa cle SSH ; et une cle d'intrus."""
    if SSH_KEYGEN is None:
        pytest.skip("ssh-keygen absent")
    dossier = tmp_path / "cles"
    dossier.mkdir()
    cles = {nom: cle_ssh(dossier, nom) for nom in ("admin", "ope", "lecteur", "intrus")}
    for nom, role, cle in (
        ("baptiste", "admin", "admin"),
        ("olive", "operateur", "ope"),
        ("lea", "lecture", "lecteur"),
    ):
        texte = cles[cle].with_suffix(".pub").read_text(encoding="utf-8")
        ajouter_utilisateur(contexte, nom, role, [texte])
    return cles


def _poster(client: TestClient) -> Any:
    """Le `poster` de `se_connecter`, branche sur le client de test."""

    def poster(url: str, corps: dict[str, Any]) -> tuple[int, Any]:
        reponse = client.post(url, json=corps)
        return reponse.status_code, reponse.json()

    return poster


def _jeton(client: TestClient, nom: str, cle: Path) -> str:
    session = se_connecter(SITE, nom, cle, poster=_poster(client))
    jeton: str = session["jeton"]
    return jeton


def _entetes(jeton: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {jeton}"}


def _code(reponse: Any) -> str:
    code: str = reponse.json()["erreurs"][0]["code"]
    return code


# ---------------------------------------------------------------------------
# L'entree : HTTPS, Host, jeton
# ---------------------------------------------------------------------------


def test_sans_jeton_tout_est_ferme_sauf_la_sante_et_la_connexion(client: TestClient) -> None:
    reponse = client.get("/regles")
    assert reponse.status_code == 401 and _code(reponse) == "auth.requise"
    assert reponse.headers["www-authenticate"].startswith("Bearer")
    assert client.get("/sante").json()["donnees"] == {"sante": "ok"}
    assert client.post("/auth/defi", json={"nom": "personne"}).status_code == 200
    # Ni documentation interactive ni schema en distant.
    assert client.get("/docs").status_code == 404
    assert client.get("/openapi.json").status_code == 404


def test_les_entetes_de_securite_et_le_https(contexte: Contexte, env: Path) -> None:  # noqa: F811
    application = _application(contexte, env)
    with TestClient(application, base_url=f"http://{DOMAINE}") as clair:
        reponse = clair.get("/regles")
        assert reponse.status_code == 403 and _code(reponse) == "api.https_requis"
        assert clair.get("/sante").status_code == 200  # la sonde locale
    with TestClient(application, base_url="https://autre.exemple.fr") as autre:
        assert _code(autre.get("/sante")) == "api.hote_refuse"
    with TestClient(application, base_url=SITE) as client:
        reponse = client.get("/sante")
        assert reponse.headers["strict-transport-security"].startswith("max-age=")
        assert reponse.headers["x-frame-options"] == "DENY"


def test_un_jeton_faux_expire_ou_d_un_autre_secret_est_refuse(
    client: TestClient, equipe: dict[str, Path]
) -> None:
    jeton = _jeton(client, "baptiste", equipe["admin"])
    assert client.get("/regles", headers=_entetes(jeton)).status_code == 200
    contenu = jwt.decode(jeton, options={"verify_signature": False})
    for faux in (
        jeton[:-4] + "AAAA",
        jwt.encode(contenu, "un-autre-secret-un-autre-secret-0123456789", algorithm="HS256"),
        jwt.encode({**contenu, "exp": contenu["iat"] - 100}, SECRET, algorithm="HS256"),
        jwt.encode({**contenu, "aud": "ailleurs"}, SECRET, algorithm="HS256"),
        jwt.encode(contenu, SECRET, algorithm="HS512"),
    ):
        reponse = client.get("/regles", headers=_entetes(faux))
        assert reponse.status_code == 401 and _code(reponse) == "auth.requise"


# ---------------------------------------------------------------------------
# Connexion par cle SSH
# ---------------------------------------------------------------------------


def test_la_connexion_ssh_rend_un_jeton_et_moi_dit_qui(
    client: TestClient,
    equipe: dict[str, Path],
    contexte: Contexte,  # noqa: F811
) -> None:
    session = se_connecter(SITE, "olive", equipe["ope"], poster=_poster(client))
    assert session["role"] == "operateur" and session["type"] == "Bearer"
    assert session["methode"] == "ssh" and session["serveur"] == SITE
    moi = client.get("/moi", headers=_entetes(session["jeton"])).json()["donnees"]
    assert moi == {"nom": "olive", "role": "operateur", "mode": "distant"}
    lignes = journal_audit(contexte).lire()
    assert any(ligne["quoi"] == "connexion.ssh" and ligne["qui"] == "olive" for ligne in lignes)


def test_une_autre_cle_un_nom_inconnu_un_defi_rejoue_ou_expire_sont_refuses(
    client: TestClient,
    equipe: dict[str, Path],
    contexte: Contexte,  # noqa: F811
) -> None:
    def tenter(nom: str, cle: Path, defi: dict[str, Any] | None = None) -> Any:
        defi = defi or client.post("/auth/defi", json={"nom": nom}).json()["donnees"]
        signature = signer_avec_ssh_keygen(defi["message"], cle)
        return client.post("/auth/jeton", json={"nonce": defi["nonce"], "signature": signature})

    # La cle d'un autre, un nom inconnu : meme reponse, sans dire laquelle.
    for nom, cle in (("baptiste", equipe["intrus"]), ("inconnu", equipe["intrus"])):
        reponse = tenter(nom, cle)
        assert reponse.status_code == 401 and _code(reponse) == "auth.refusee"
        assert reponse.json()["erreurs"][0]["message"] == "connexion refusee"
    # Un defi ne sert qu'une fois.
    defi = client.post("/auth/defi", json={"nom": "lea"}).json()["donnees"]
    assert tenter("lea", equipe["lecteur"], defi).status_code == 200
    assert _code(tenter("lea", equipe["lecteur"], defi)) == "auth.refusee"
    # Un defi expire.
    services = client.app.state.services  # type: ignore[attr-defined]
    defi = client.post("/auth/defi", json={"nom": "lea"}).json()["donnees"]
    services.defis.horloge = lambda: 10.0**12
    try:
        assert _code(tenter("lea", equipe["lecteur"], defi)) == "auth.refusee"
    finally:
        services.defis.horloge = time.monotonic
    raisons = [
        ligne["detail"]["raison"]
        for ligne in journal_audit(contexte).lire()
        if ligne["quoi"] == "connexion.ssh.refusee"
    ]
    assert any("signature refusee" in r for r in raisons)
    assert any("deja servi ou expire" in r for r in raisons)


def test_le_client_refuse_un_defi_qui_nomme_un_autre_serveur(
    client: TestClient, equipe: dict[str, Path]
) -> None:
    # Un faux serveur relaie le defi du vrai pour obtenir une signature : le message
    # nomme insta.exemple.fr, le client parle a faux.exemple.fr, il ne signe pas.
    signes: list[str] = []

    def signer(message: str, _cle: Path) -> str:
        signes.append(message)
        return ""

    def relais(url: str, corps: dict[str, Any]) -> tuple[int, Any]:
        vraie = client.post(url.replace("https://faux.exemple.fr", ""), json=corps)
        return vraie.status_code, vraie.json()

    with pytest.raises(ErreurAcces, match="ne nomme pas"):
        se_connecter(
            "https://faux.exemple.fr", "olive", equipe["ope"], signer=signer, poster=relais
        )
    assert signes == []
    with pytest.raises(ErreurAcces, match="HTTP en clair"):
        se_connecter(f"http://{DOMAINE}", "olive", equipe["ope"], poster=_poster(client))


def test_la_limite_de_debit_arrete_les_essais_repetes(client: TestClient) -> None:
    codes = [client.post("/auth/defi", json={"nom": "baptiste"}).status_code for _ in range(12)]
    assert codes[:10] == [200] * 10 and codes[10:] == [429, 429]


# ---------------------------------------------------------------------------
# Roles et revocation
# ---------------------------------------------------------------------------


def test_chaque_role_a_ses_droits(client: TestClient, equipe: dict[str, Path]) -> None:
    lecteur = _entetes(_jeton(client, "lea", equipe["lecteur"]))
    operateur = _entetes(_jeton(client, "olive", equipe["ope"]))
    admin = _entetes(_jeton(client, "baptiste", equipe["admin"]))

    assert client.get("/regles", headers=lecteur).status_code == 200
    assert client.get("/parametres", headers=lecteur).status_code == 200
    for entetes, attendu in ((lecteur, 403), (operateur, 403), (admin, 200)):
        assert client.get("/utilisateurs", headers=entetes).status_code == attendu
    reponse = client.patch("/parametres", headers=operateur, json={"valeurs": {}})
    assert reponse.status_code == 403 and _code(reponse) == "api.interdit"
    corps = {"telephone": "ph_1", "pseudo": "pseudo.un"}
    assert client.put("/affectations/c1", headers=operateur, json=corps).status_code == 403
    assert client.put("/affectations/c1", headers=admin, json=corps).status_code == 200
    assert client.get("/appareils", headers=lecteur).status_code == 403
    simulation = {"jours": "0", "comptes": 1}
    assert client.post("/simulations", headers=lecteur, json=simulation).status_code == 403


def test_les_secrets_ne_sortent_jamais_des_parametres(
    client: TestClient, equipe: dict[str, Path]
) -> None:
    admin = _entetes(_jeton(client, "baptiste", equipe["admin"]))
    assert SECRET not in client.get("/parametres", headers=admin).text


def test_retirer_ou_changer_le_role_revoque_les_jetons(
    client: TestClient, equipe: dict[str, Path]
) -> None:
    admin = _entetes(_jeton(client, "baptiste", equipe["admin"]))
    lea = _entetes(_jeton(client, "lea", equipe["lecteur"]))
    olive = _entetes(_jeton(client, "olive", equipe["ope"]))
    assert client.get("/moi", headers=lea).status_code == 200

    time.sleep(1.1)  # un jeton porte son heure a la seconde
    reponse = client.put(
        "/utilisateurs/lea", headers=admin, json={"role": "operateur", "remplacer": True}
    )
    assert reponse.json()["donnees"]["role"] == "operateur"
    assert _code(client.get("/moi", headers=lea)) == "auth.requise"
    lea = _entetes(_jeton(client, "lea", equipe["lecteur"]))
    assert client.get("/moi", headers=lea).json()["donnees"]["role"] == "operateur"

    assert client.delete("/utilisateurs/olive", headers=admin).status_code == 200
    assert _code(client.get("/moi", headers=olive)) == "auth.requise"
    with pytest.raises(ErreurAcces):
        _jeton(client, "olive", equipe["ope"])
    # Le dernier admin ne se retire pas.
    reponse = client.delete("/utilisateurs/baptiste", headers=admin)
    assert reponse.status_code == 422
    assert "dernier admin" in reponse.json()["erreurs"][0]["message"]


def test_les_ecritures_et_les_refus_vont_au_journal_d_audit(
    client: TestClient, equipe: dict[str, Path]
) -> None:
    admin = _entetes(_jeton(client, "baptiste", equipe["admin"]))
    lecteur = _entetes(_jeton(client, "lea", equipe["lecteur"]))
    client.put("/affectations/c1", headers=admin, json={"telephone": "ph_1", "pseudo": "un.p"})
    client.get("/utilisateurs", headers=lecteur)
    client.get("/regles", headers=lecteur)
    lignes = client.get("/audit", headers=admin).json()["donnees"]
    quoi = [(ligne["qui"], ligne["quoi"], ligne.get("statut")) for ligne in lignes]
    assert ("baptiste", "PUT /affectations/{compte}", 200) in quoi
    assert ("lea", "GET /utilisateurs", 403) in quoi
    assert not any(q == "GET /regles" for _, q, _ in quoi)  # une lecture reussie : rien
    filtrees = client.get("/audit", headers=admin, params={"qui": "lea"}).json()["donnees"]
    assert filtrees and {ligne["qui"] for ligne in filtrees} == {"lea"}


# ---------------------------------------------------------------------------
# Tickets d'image
# ---------------------------------------------------------------------------


def test_un_ticket_n_ouvre_que_les_images(client: TestClient, equipe: dict[str, Path]) -> None:
    operateur = _entetes(_jeton(client, "olive", equipe["ope"]))
    ticket = client.post("/auth/ticket", headers=operateur).json()["donnees"]["ticket"]
    # La capture passe la porte (le telephone, lui, n'existe pas : ni 401 ni 403).
    reponse = client.get("/appareils/ph_x/capture", params={"ticket": ticket})
    assert reponse.status_code not in (401, 403)
    # Ailleurs, ni en parametre ni en en-tete.
    assert client.get("/regles", params={"ticket": ticket}).status_code == 401
    assert client.get("/regles", headers=_entetes(ticket)).status_code == 401
    # Le ticket d'un lecteur ne donne pas plus que son role.
    lecteur = _entetes(_jeton(client, "lea", equipe["lecteur"]))
    ticket = client.post("/auth/ticket", headers=lecteur).json()["donnees"]["ticket"]
    assert client.get("/appareils/ph_x/capture", params={"ticket": ticket}).status_code == 403


# ---------------------------------------------------------------------------
# Passkeys
# ---------------------------------------------------------------------------


def _inviter(contexte: Contexte, nom: str) -> str:  # noqa: F811
    invitation = inviter_utilisateur(contexte, nom)
    assert invitation["lien"].startswith("http")
    jeton: str = invitation["jeton"]
    return jeton


def _inscrire(
    client: TestClient, jeton: str, passkey: Authentificateur, origine: str | None = None
) -> Any:
    options = client.post("/auth/invitation/options", json={"jeton": jeton}).json()["donnees"]
    reponse = passkey.creer(options["options"], origine)
    return client.post(
        "/auth/invitation/inscription",
        json={
            "ceremonie": options["ceremonie"],
            "reponse": reponse,
            "nom_passkey": "telephone",
        },
    )


def _connecter(
    client: TestClient, passkey: Authentificateur, origine: str | None = None
) -> Any:
    options = client.post("/auth/passkey/options").json()["donnees"]
    reponse = passkey.signer(options["options"], origine)
    return client.post(
        "/auth/passkey/jeton", json={"ceremonie": options["ceremonie"], "reponse": reponse}
    )


def test_une_passkey_s_inscrit_par_invitation_puis_connecte(
    client: TestClient,
    contexte: Contexte,  # noqa: F811
) -> None:
    ajouter_utilisateur(contexte, "camille", "operateur")
    jeton = _inviter(contexte, "camille")
    passkey = Authentificateur(DOMAINE, SITE)

    inscription = _inscrire(client, jeton, passkey).json()
    assert inscription["ok"], inscription
    assert inscription["donnees"]["utilisateur"]["passkeys"][0]["nom"] == "telephone"
    session = inscription["donnees"]["session"]
    assert session["nom"] == "camille" and session["methode"] == "passkey"
    # L'invitation est consommee.
    reponse = client.post("/auth/invitation/options", json={"jeton": jeton})
    assert reponse.status_code == 410 and _code(reponse) == "invitation.invalide"

    connexion = _connecter(client, passkey).json()
    assert connexion["ok"] and connexion["donnees"]["role"] == "operateur"
    moi = client.get("/moi", headers=_entetes(connexion["donnees"]["jeton"])).json()
    assert moi["donnees"]["nom"] == "camille"
    assert registre_utilisateurs(contexte).exiger("camille").passkeys[0].compteur == 1


def test_une_passkey_d_une_autre_origine_ou_inconnue_est_refusee(
    client: TestClient,
    contexte: Contexte,  # noqa: F811
) -> None:
    ajouter_utilisateur(contexte, "camille", "lecture")
    passkey = Authentificateur(DOMAINE, SITE)
    jeton = _inviter(contexte, "camille")
    piege = "https://piege.exemple"
    assert _code(_inscrire(client, jeton, passkey, origine=piege)) == "auth.refusee"
    assert _inscrire(client, jeton, passkey).status_code == 200
    assert _code(_connecter(client, passkey, origine=piege)) == "auth.refusee"
    assert _code(_connecter(client, Authentificateur(DOMAINE, SITE))) == "auth.refusee"
    # Une ceremonie ne sert qu'une fois.
    options = client.post("/auth/passkey/options").json()["donnees"]
    corps = {"ceremonie": options["ceremonie"], "reponse": passkey.signer(options["options"])}
    assert client.post("/auth/passkey/jeton", json=corps).status_code == 200
    assert _code(client.post("/auth/passkey/jeton", json=corps)) == "auth.refusee"


def test_une_reinitialisation_retire_les_passkeys(
    client: TestClient,
    contexte: Contexte,  # noqa: F811
) -> None:
    ajouter_utilisateur(contexte, "camille", "lecture")
    passkey = Authentificateur(DOMAINE, SITE)
    assert _inscrire(client, _inviter(contexte, "camille"), passkey).status_code == 200
    reinitialiser_utilisateur(contexte, "camille")
    assert _code(_connecter(client, passkey)) == "auth.refusee"


# ---------------------------------------------------------------------------
# Mode local
# ---------------------------------------------------------------------------


def test_en_local_rien_n_est_exige_et_la_connexion_sans_secret_le_dit(
    contexte: Contexte,  # noqa: F811
    env: Path,  # noqa: F811
) -> None:
    configuration = ConfigurationApi(mode="local", fichier_env=env)
    application = creer_application(lambda: contexte, configuration)
    with TestClient(application, base_url="http://localhost") as local:
        assert local.get("/utilisateurs").status_code == 200
        moi = local.get("/moi").json()["donnees"]
        assert moi == {"nom": "local", "role": "admin", "mode": "local"}
        assert local.post("/auth/ticket").json()["donnees"] == {"ticket": None}
        reponse = local.post("/auth/passkey/jeton", json={"ceremonie": "x", "reponse": {}})
        assert reponse.status_code == 503 and _code(reponse) == "auth.non_configuree"
