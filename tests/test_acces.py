"""Le paquet `acces` sans serveur : registre, cles SSH, defis, limite, jetons, CLI.

Ecrit le 2026-11-15 (mode distant, W1-W2). Les cles sont faites par le vrai
`ssh-keygen` quand il est la ; sinon ces tests-la sont sautes.
"""

from __future__ import annotations

import json
import subprocess
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ed25519, rsa
from typer.testing import CliRunner

from insta_sender.acces.audit import JournalAudit
from insta_sender.acces.client import signer_avec_ssh_keygen
from insta_sender.acces.jetons import (
    AUDIENCE_IMAGE,
    Defis,
    Limiteur,
    emettre_jeton,
    emettre_ticket,
    verifier_jeton,
)
from insta_sender.acces.ssh import (
    CleInvalide,
    SignatureInvalide,
    lire_cle_publique,
    verifier_signature,
)
from insta_sender.acces.utilisateurs import ErreurAcces, Passkey, RegistreUtilisateurs
from insta_sender.configuration.fichiers import ErreurPersistance
from insta_sender.interface import cli
from insta_sender.interface.operations import Contexte
from tests.outils_acces import SSH_KEYGEN, cle_ssh
from tests.test_api import contexte  # noqa: F401 : fixture

SECRET = "un-secret-de-test-assez-long-pour-hs256-0123456789"


@pytest.fixture
def registre(tmp_path: Path) -> RegistreUtilisateurs:
    return RegistreUtilisateurs(tmp_path / "utilisateurs.json")


@pytest.fixture
def cles(tmp_path: Path) -> dict[str, Path]:
    if SSH_KEYGEN is None:
        pytest.skip("ssh-keygen absent")
    dossier = tmp_path / "cles"
    dossier.mkdir()
    return {
        "ed25519": cle_ssh(dossier, "ed", "ed25519"),
        "ecdsa": cle_ssh(dossier, "ec", "ecdsa"),
        "rsa": cle_ssh(dossier, "rs", "rsa"),
        "autre": cle_ssh(dossier, "autre", "ed25519"),
    }


def _pub(cle: Path) -> str:
    return cle.with_suffix(".pub").read_text(encoding="utf-8")


def _openssh(publique: Any) -> str:
    texte: bytes = publique.public_bytes(
        serialization.Encoding.OpenSSH, serialization.PublicFormat.OpenSSH
    )
    return texte.decode("ascii")


# ---------------------------------------------------------------------------
# Cles et signatures SSH
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("sorte", ["ed25519", "ecdsa", "rsa"])
def test_une_signature_ssh_keygen_se_verifie(cles: dict[str, Path], sorte: str) -> None:
    cle = lire_cle_publique(_pub(cles[sorte]))
    autre = lire_cle_publique(_pub(cles["autre"]))
    signature = signer_avec_ssh_keygen("message\n", cles[sorte])
    assert verifier_signature(signature, b"message\n", [autre, cle]) == cle
    with pytest.raises(SignatureInvalide, match="fausse"):
        verifier_signature(signature, b"autre message\n", [cle])
    with pytest.raises(SignatureInvalide, match="cle inconnue"):
        verifier_signature(signature, b"message\n", [autre])
    with pytest.raises(SignatureInvalide, match="espace de noms"):
        verifier_signature(signature, b"message\n", [cle], espace_de_noms="git")
    with pytest.raises(SignatureInvalide):
        verifier_signature("pas une signature", b"message\n", [cle])


def test_l_empreinte_est_celle_de_ssh_keygen(cles: dict[str, Path]) -> None:
    assert SSH_KEYGEN is not None
    sortie = subprocess.run(
        [SSH_KEYGEN, "-lf", str(cles["ed25519"].with_suffix(".pub"))],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    assert lire_cle_publique(_pub(cles["ed25519"])).empreinte == sortie.split()[1]


def test_les_cles_refusees() -> None:
    courte = _openssh(
        rsa.generate_private_key(public_exponent=65537, key_size=1024).public_key()
    )
    with pytest.raises(CleInvalide, match="2048"):
        lire_cle_publique(courte)
    with pytest.raises(CleInvalide, match="PRIVEE"):
        lire_cle_publique("-----BEGIN OPENSSH PRIVATE KEY-----\nabc\n")
    with pytest.raises(CleInvalide, match="type de cle refuse"):
        lire_cle_publique("ssh-dss AAAAB3NzaC1kc3M= vieux")
    ed = _openssh(ed25519.Ed25519PrivateKey.generate().public_key())
    with pytest.raises(CleInvalide, match="ne correspond pas"):
        lire_cle_publique("ssh-rsa " + ed.split()[1])
    with pytest.raises(CleInvalide):
        lire_cle_publique("ssh-ed25519 !!!")
    assert lire_cle_publique(ed + " moi@pc").commentaire == "moi@pc"


# ---------------------------------------------------------------------------
# Registre des utilisateurs
# ---------------------------------------------------------------------------


def test_le_registre_ajoute_refuse_les_doublons_et_garde_un_admin(
    registre: RegistreUtilisateurs,
) -> None:
    cle = _openssh(ed25519.Ed25519PrivateKey.generate().public_key()) + " alice@pc"
    alice = registre.ajouter("Alice", "admin", [cle])
    assert alice.nom == "alice" and alice.cles_ssh[0].commentaire == "alice@pc"
    with pytest.raises(ErreurAcces) as refus:
        registre.ajouter("alice", "lecture")
    assert refus.value.code == "utilisateur.existant"
    with pytest.raises(ErreurAcces) as refus:
        registre.ajouter("bob", "lecture", [cle])
    assert refus.value.code == "utilisateur.existant"  # la cle est deja a alice
    for nom, role in (("1abc", "admin"), ("a", "admin"), ("bob", "chef")):
        with pytest.raises(ErreurAcces) as refus:
            registre.ajouter(nom, role)
        assert refus.value.code == "utilisateur.invalide"
    with pytest.raises(ErreurAcces, match="dernier admin"):
        registre.retirer("alice")
    with pytest.raises(ErreurAcces, match="dernier admin"):
        registre.ajouter("alice", "lecture", remplacer=True)
    registre.ajouter("bob", "admin")
    assert registre.ajouter("alice", "lecture", remplacer=True).role == "lecture"
    assert [u.nom for u in registre.lister()] == ["alice", "bob"]
    assert json.loads(registre.chemin.read_text(encoding="utf-8"))["version"] == 1


def test_un_changement_de_role_et_une_reinitialisation_revoquent(tmp_path: Path) -> None:
    instants = iter(datetime(2026, 11, 15, 10, minute, tzinfo=UTC) for minute in range(60))
    registre = RegistreUtilisateurs(tmp_path / "u.json", horloge=lambda: next(instants))
    avant = registre.ajouter("alice", "operateur")
    apres = registre.ajouter("alice", "lecture", remplacer=True)
    assert apres.jetons_valides_depuis > avant.jetons_valides_depuis
    meme = registre.ajouter("alice", "lecture", remplacer=True)
    assert meme.jetons_valides_depuis == apres.jetons_valides_depuis  # rien n'a change
    assert registre.reinitialiser("alice").jetons_valides_depuis > apres.jetons_valides_depuis


def test_une_invitation_sert_une_fois_et_expire(tmp_path: Path) -> None:
    maintenant = [datetime(2026, 11, 15, 10, tzinfo=UTC)]
    registre = RegistreUtilisateurs(tmp_path / "u.json", horloge=lambda: maintenant[0])
    registre.ajouter("alice", "lecture")
    jeton, alice = registre.inviter("alice")
    assert alice.invitation is not None
    assert jeton not in registre.chemin.read_text(encoding="utf-8")
    assert registre.par_invitation(jeton).nom == "alice"
    passkey = Passkey("id1", "cle", 0, "telephone", maintenant[0])
    assert registre.inscrire_passkey(jeton, passkey).passkeys == (passkey,)
    with pytest.raises(ErreurAcces) as refus:
        registre.par_invitation(jeton)
    assert refus.value.code == "invitation.invalide"
    jeton, _ = registre.inviter("alice")
    maintenant[0] += timedelta(hours=25)
    with pytest.raises(ErreurAcces):
        registre.par_invitation(jeton)
    assert registre.lister()[0].resume()["passkeys"] == [
        {"nom": "telephone", "ajoutee_le": "2026-11-15T10:00:00+00:00"}
    ]


def test_un_registre_illisible_est_une_erreur_de_persistance(tmp_path: Path) -> None:
    chemin = tmp_path / "u.json"
    chemin.write_text("{pas du json", encoding="utf-8")
    with pytest.raises(ErreurPersistance):
        RegistreUtilisateurs(chemin).lister()


# ---------------------------------------------------------------------------
# Defis, limite, jetons, audit
# ---------------------------------------------------------------------------


def test_un_defi_sert_une_fois_et_expire() -> None:
    temps = [0.0]
    defis = Defis(duree_s=60, horloge=lambda: temps[0])
    defi = defis.creer("alice", "insta.exemple.fr")
    assert "serveur: insta.exemple.fr\nnom: alice\n" in defi.message
    assert defis.consommer(defi.nonce) == defi
    assert defis.consommer(defi.nonce) is None
    defi = defis.creer("alice", "insta.exemple.fr")
    temps[0] = 61.0
    assert defis.consommer(defi.nonce) is None


def test_la_limite_glisse_par_cle() -> None:
    temps = [0.0]
    limiteur = Limiteur({"ip": 3, "nom": 2}, fenetre_s=60, horloge=lambda: temps[0])
    limiteur.autoriser("ip:1", "nom:a")
    limiteur.autoriser("ip:1", "nom:a")
    with pytest.raises(ErreurAcces) as refus:
        limiteur.autoriser("ip:1", "nom:a")
    assert refus.value.code == "auth.limite_debit"
    limiteur.autoriser("ip:1", "nom:b")  # l'IP avait encore un essai
    with pytest.raises(ErreurAcces):
        limiteur.autoriser("ip:1", "nom:c")
    temps[0] = 61.0
    limiteur.autoriser("ip:1", "nom:a")


def test_un_jeton_suit_le_registre(registre: RegistreUtilisateurs) -> None:
    alice = registre.ajouter("alice", "operateur")
    session = emettre_jeton(alice, SECRET, "ssh")
    assert verifier_jeton(session.jeton, SECRET, registre).role == "operateur"
    ticket = emettre_ticket(alice, SECRET)
    with pytest.raises(ErreurAcces):
        verifier_jeton(ticket.jeton, SECRET, registre)  # un ticket n'est pas un jeton
    assert verifier_jeton(ticket.jeton, SECRET, registre, AUDIENCE_IMAGE).nom == "alice"
    with pytest.raises(ErreurAcces) as refus:
        emettre_jeton(alice, "court", "ssh")
    assert refus.value.code == "auth.non_configuree"
    registre.ajouter("bob", "admin")
    registre.retirer("alice")
    with pytest.raises(ErreurAcces, match="retire"):
        verifier_jeton(session.jeton, SECRET, registre)


def test_le_journal_d_audit_garde_les_dernieres_lignes(tmp_path: Path) -> None:
    journal = JournalAudit(tmp_path / "audit.jsonl")
    for rang in range(5):
        journal.noter("alice" if rang % 2 else "bob", f"action.{rang}", statut=200)
    with journal.chemin.open("a", encoding="utf-8") as fichier:
        fichier.write('{"coupee": ')
    assert [ligne["quoi"] for ligne in journal.lire(2)] == ["action.3", "action.4"]
    assert {ligne["qui"] for ligne in journal.lire(qui="alice")} == {"alice"}


# ---------------------------------------------------------------------------
# Ligne de commande
# ---------------------------------------------------------------------------


def _commande(contexte: Contexte, *arguments: str) -> tuple[int, dict[str, Any]]:  # noqa: F811
    resultat = CliRunner().invoke(cli.application, list(arguments), obj=lambda: contexte)
    return resultat.exit_code, json.loads(resultat.stdout.strip().splitlines()[-1])


def test_la_cli_gere_les_utilisateurs_et_lit_l_audit(
    contexte: Contexte,  # noqa: F811
    cles: dict[str, Path],
) -> None:
    publique = str(cles["ed25519"].with_suffix(".pub"))
    code, sortie = _commande(contexte, "utilisateur", "ajouter", "alice", "--role", "admin",
                             "--cle", publique)  # fmt: skip
    assert code == 0 and sortie["donnees"]["cles_ssh"][0]["type"] == "ssh-ed25519"
    # La cle privee n'est jamais lue.
    code, sortie = _commande(contexte, "utilisateur", "cle", "alice", str(cles["autre"]))
    assert code == 1 and sortie["erreurs"][0]["code"] == "utilisateur.invalide"
    code, sortie = _commande(contexte, "utilisateur", "cle", "alice", _pub(cles["autre"]))
    assert code == 0 and len(sortie["donnees"]["cles_ssh"]) == 2
    code, sortie = _commande(contexte, "utilisateur", "inviter", "alice")
    assert code == 0 and "#invitation=" in sortie["donnees"]["lien"]
    code, sortie = _commande(contexte, "utilisateur", "lister")
    assert sortie["donnees"][0]["invitation_expire"] is not None
    assert "invitation" not in {
        cle for cle in sortie["donnees"][0] if cle != "invitation_expire"
    }
    code, sortie = _commande(contexte, "utilisateur", "reinitialiser", "alice")
    assert code == 0 and sortie["donnees"]["cles_ssh"] == []
    code, sortie = _commande(contexte, "audit", "--limite", "10")
    assert [ligne["quoi"] for ligne in sortie["donnees"]] == [
        "utilisateur.ajouter",
        "utilisateur.cle",
        "utilisateur.inviter",
        "utilisateur.reinitialiser",
    ]
    assert {ligne["qui"] for ligne in sortie["donnees"]} == {"local"}
    code, sortie = _commande(contexte, "utilisateur", "retirer", "alice")
    assert code == 1 and "dernier admin" in sortie["erreurs"][0]["message"]
