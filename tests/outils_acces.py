"""Outils des tests du mode distant : cles SSH jetables, et un authentificateur WebAuthn.

Les cles sont faites par le vrai `ssh-keygen`, qui signe aussi les defis : c'est le
chemin de `insta connexion`. L'authentificateur logiciel joue le role du telephone ou
de l'ordinateur qui garde une passkey : une cle ECDSA P-256, une attestation `none`,
les octets que `navigator.credentials.create` et `.get` rendraient.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import shutil
import struct
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import cbor2
import pytest
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec

SSH_KEYGEN = shutil.which("ssh-keygen")
exige_ssh_keygen = pytest.mark.skipif(SSH_KEYGEN is None, reason="ssh-keygen absent")


def cle_ssh(dossier: Path, nom: str, type_cle: str = "ed25519") -> Path:
    """Une paire de cles sans phrase de passe ; rend le chemin de la cle privee."""
    assert SSH_KEYGEN is not None
    chemin = dossier / nom
    subprocess.run(
        [SSH_KEYGEN, "-q", "-t", type_cle, "-N", "", "-C", f"{nom}@test", "-f", str(chemin)],
        check=True,
        capture_output=True,
    )
    return chemin


def b64url(octets: bytes) -> str:
    return base64.urlsafe_b64encode(octets).decode("ascii").rstrip("=")


def depuis_b64url(texte: str) -> bytes:
    return base64.urlsafe_b64decode(texte + "=" * (-len(texte) % 4))


@dataclass
class Authentificateur:
    """Une passkey logicielle, ES256, qui verifie toujours l'utilisateur."""

    rp_id: str
    origine: str
    cle: ec.EllipticCurvePrivateKey = field(
        default_factory=lambda: ec.generate_private_key(ec.SECP256R1())
    )
    identifiant: bytes = field(default_factory=lambda: os.urandom(16))
    compteur: int = 0
    poignee: str | None = None

    def _cose(self) -> bytes:
        nombres = self.cle.public_key().public_numbers()
        return cbor2.dumps(
            {
                1: 2,
                3: -7,
                -1: 1,
                -2: nombres.x.to_bytes(32, "big"),
                -3: nombres.y.to_bytes(32, "big"),
            }
        )

    def _client(self, sorte: str, defi: str, origine: str | None = None) -> bytes:
        return json.dumps(
            {
                "type": sorte,
                "challenge": defi,
                "origin": origine or self.origine,
                "crossOrigin": False,
            }
        ).encode()

    def creer(self, options: dict[str, Any], origine: str | None = None) -> dict[str, Any]:
        """Ce que `navigator.credentials.create(options)` rendrait, en JSON."""
        assert options["rp"]["id"] == self.rp_id
        self.poignee = options["user"]["id"]
        donnees = (
            hashlib.sha256(self.rp_id.encode()).digest()
            + bytes([0x45])  # presence, verification, donnees attestees
            + struct.pack(">I", self.compteur)
            + bytes(16)
            + struct.pack(">H", len(self.identifiant))
            + self.identifiant
            + self._cose()
        )
        attestation = cbor2.dumps({"fmt": "none", "attStmt": {}, "authData": donnees})
        return {
            "id": b64url(self.identifiant),
            "rawId": b64url(self.identifiant),
            "type": "public-key",
            "response": {
                "clientDataJSON": b64url(
                    self._client("webauthn.create", options["challenge"], origine)
                ),
                "attestationObject": b64url(attestation),
                "transports": ["internal"],
            },
            "clientExtensionResults": {},
        }

    def signer(self, options: dict[str, Any], origine: str | None = None) -> dict[str, Any]:
        """Ce que `navigator.credentials.get(options)` rendrait, en JSON."""
        self.compteur += 1
        donnees = (
            hashlib.sha256(self.rp_id.encode()).digest()
            + bytes([0x05])
            + struct.pack(">I", self.compteur)
        )
        client = self._client("webauthn.get", options["challenge"], origine)
        signature = self.cle.sign(
            donnees + hashlib.sha256(client).digest(), ec.ECDSA(hashes.SHA256())
        )
        return {
            "id": b64url(self.identifiant),
            "rawId": b64url(self.identifiant),
            "type": "public-key",
            "response": {
                "clientDataJSON": b64url(client),
                "authenticatorData": b64url(donnees),
                "signature": b64url(signature),
                "userHandle": self.poignee,
            },
            "clientExtensionResults": {},
        }
