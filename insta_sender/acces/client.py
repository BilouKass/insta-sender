"""Le client de connexion de la ligne de commande : `insta connexion`.

Ecrit le 2026-11-15 (mode distant, W2). Il demande un defi au serveur, le signe sur
la machine de la personne avec `ssh-keygen -Y sign` (la cle privee ne quitte jamais
la machine ; `ssh-keygen` demande la phrase de passe s'il le faut, ou passe par
l'agent SSH), et echange la signature contre un jeton de session.

Avant de signer, le client verifie que le message nomme bien le serveur contacte et
la personne : un serveur malveillant ne peut pas lui faire signer une connexion a un
autre serveur. Il refuse le HTTP en clair, sauf vers la machine elle-meme.
"""

from __future__ import annotations

import shutil
import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx

from insta_sender.acces.ssh import ESPACE_DE_NOMS
from insta_sender.acces.utilisateurs import ErreurAcces

Signataire = Callable[[str, Path], str]
"""Signe un message avec la cle donnee, et rend la signature armee."""

_LOCAUX = {"localhost", "127.0.0.1", "::1"}


def signer_avec_ssh_keygen(message: str, cle: Path) -> str:
    """La signature SSHSIG du message, par `ssh-keygen -Y sign` (cle privee, ou .pub + agent).

    Raises:
        ErreurAcces: `auth.refusee` si `ssh-keygen` manque ou echoue.
    """
    programme = shutil.which("ssh-keygen")
    if programme is None:
        raise ErreurAcces("auth.refusee", "ssh-keygen introuvable : installer OpenSSH")
    resultat = subprocess.run(
        [programme, "-Y", "sign", "-f", str(cle), "-n", ESPACE_DE_NOMS],
        input=message.encode("utf-8"),
        capture_output=True,
        check=False,
        timeout=120,
    )
    if resultat.returncode != 0:
        erreur = resultat.stderr.decode("utf-8", "replace").strip()
        raise ErreurAcces("auth.refusee", f"ssh-keygen n'a pas signe : {erreur[:300]}")
    return resultat.stdout.decode("ascii")


def _base(serveur: str) -> tuple[str, str]:
    """L'URL de base du serveur et son nom d'hote ; refuse le HTTP en clair au-dehors."""
    url = urlparse(serveur if "://" in serveur else f"https://{serveur}")
    hote = (url.hostname or "").lower()
    if url.scheme not in ("http", "https") or not hote:
        raise ErreurAcces("auth.refusee", f"adresse de serveur impropre : {serveur!r}")
    if url.scheme == "http" and hote not in _LOCAUX:
        raise ErreurAcces(
            "auth.refusee", "HTTP en clair refuse hors de la machine : https://<domaine>"
        )
    port = f":{url.port}" if url.port else ""
    nom = f"[{hote}]" if ":" in hote else hote
    return f"{url.scheme}://{nom}{port}", hote


def _donnees(reponse: httpx.Response) -> Any:
    """Les donnees d'une enveloppe reussie ; l'erreur du serveur, telle quelle, sinon."""
    try:
        enveloppe = reponse.json()
    except ValueError:
        raise ErreurAcces(
            "auth.refusee", f"reponse illisible du serveur (HTTP {reponse.status_code})"
        ) from None
    if not enveloppe.get("ok"):
        erreur = (enveloppe.get("erreurs") or [{}])[0]
        raise ErreurAcces(
            str(erreur.get("code", "auth.refusee")), str(erreur.get("message", "refus"))
        )
    return enveloppe["donnees"]


def se_connecter(
    serveur: str,
    nom: str,
    cle: Path,
    signer: Signataire = signer_avec_ssh_keygen,
    client: httpx.Client | None = None,
) -> dict[str, Any]:
    """Defi, signature locale, jeton : rend la session (`jeton`, `role`, `expire`...).

    Raises:
        ErreurAcces: le refus du serveur, avec son code ; `auth.refusee` si le defi
            ne nomme pas ce serveur ou cette personne.
    """
    base, hote = _base(serveur)
    http = client or httpx.Client(timeout=30.0)
    try:
        defi = _donnees(http.post(f"{base}/auth/defi", json={"nom": nom}))
        lignes = dict(
            ligne.split(": ", 1) for ligne in str(defi["message"]).splitlines() if ": " in ligne
        )
        if lignes.get("serveur") != hote or lignes.get("nom") != nom.strip().lower():
            raise ErreurAcces(
                "auth.refusee",
                f"le defi ne nomme pas {hote} et {nom} : refus de le signer",
            )
        if defi.get("espace_de_noms") != ESPACE_DE_NOMS:
            raise ErreurAcces("auth.refusee", "espace de noms inattendu : refus de signer")
        signature = signer(str(defi["message"]), cle)
        session: dict[str, Any] = _donnees(
            http.post(
                f"{base}/auth/jeton", json={"nonce": defi["nonce"], "signature": signature}
            )
        )
    finally:
        if client is None:
            http.close()
    session["serveur"] = base
    return session
