"""Le client de connexion de la ligne de commande : `insta connexion`.

Ecrit le 2026-11-15 (mode distant, W2). Il demande un defi au serveur, le signe sur
la machine de la personne avec `ssh-keygen -Y sign` (la cle privee ne quitte jamais
la machine ; `ssh-keygen` demande la phrase de passe s'il le faut, ou passe par
l'agent SSH), et echange la signature contre un jeton de session.

Avant de signer, le client verifie que le message nomme bien le serveur contacte et
la personne : un serveur malveillant ne peut pas lui faire signer une connexion a un
autre serveur. Il refuse le HTTP en clair, sauf vers la machine elle-meme.

Les deux requetes passent par `urllib` de la bibliotheque standard : seuls les
adaptateurs de plateforme ont droit a `httpx` (`tests/test_architecture.py`). Les
tests injectent leur propre `poster`.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import urllib.error
import urllib.request
from collections.abc import Callable
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from insta_sender.acces.ssh import ESPACE_DE_NOMS
from insta_sender.acces.utilisateurs import ErreurAcces

Signataire = Callable[[str, Path], str]
"""Signe un message avec la cle donnee, et rend la signature armee."""
Poster = Callable[[str, dict[str, Any]], tuple[int, Any]]
"""Envoie un corps JSON en POST a une URL ; rend le statut et le JSON de la reponse."""


def poster_json(url: str, corps: dict[str, Any]) -> tuple[int, Any]:
    """POST JSON par `urllib` ; une erreur HTTP rend son statut et son enveloppe.

    Raises:
        ErreurAcces: `auth.refusee` si le serveur est injoignable.
    """
    requete = urllib.request.Request(
        url,
        data=json.dumps(corps).encode("utf-8"),
        headers={"Content-Type": "application/json", "User-Agent": "insta-sender"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(requete, timeout=30) as reponse:
            statut, brut = reponse.status, reponse.read()
    except urllib.error.HTTPError as erreur:
        statut, brut = erreur.code, erreur.read()
    except urllib.error.URLError as erreur:
        raise ErreurAcces("auth.refusee", f"serveur injoignable : {erreur.reason}") from None
    try:
        return statut, json.loads(brut or b"null")
    except ValueError:
        return statut, None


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


def _donnees(reponse: tuple[int, Any]) -> Any:
    """Les donnees d'une enveloppe reussie ; l'erreur du serveur, telle quelle, sinon."""
    statut, enveloppe = reponse
    if not isinstance(enveloppe, dict):
        raise ErreurAcces("auth.refusee", f"reponse illisible du serveur (HTTP {statut})")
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
    poster: Poster = poster_json,
) -> dict[str, Any]:
    """Defi, signature locale, jeton : rend la session (`jeton`, `role`, `expire`...).

    Raises:
        ErreurAcces: le refus du serveur, avec son code ; `auth.refusee` si le defi
            ne nomme pas ce serveur ou cette personne.
    """
    base, hote = _base(serveur)
    defi = _donnees(poster(f"{base}/auth/defi", {"nom": nom}))
    lignes = dict(
        ligne.split(": ", 1) for ligne in str(defi["message"]).splitlines() if ": " in ligne
    )
    if lignes.get("serveur") != hote or lignes.get("nom") != nom.strip().lower():
        raise ErreurAcces(
            "auth.refusee", f"le defi ne nomme pas {hote} et {nom} : refus de le signer"
        )
    if defi.get("espace_de_noms") != ESPACE_DE_NOMS:
        raise ErreurAcces("auth.refusee", "espace de noms inattendu : refus de signer")
    signature = signer(str(defi["message"]), cle)
    session: dict[str, Any] = _donnees(
        poster(f"{base}/auth/jeton", {"nonce": defi["nonce"], "signature": signature})
    )
    session["serveur"] = base
    return session
