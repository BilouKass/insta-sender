"""Les cles SSH publiques, et la verification des signatures `ssh-keygen -Y sign`.

Ecrit le 2026-11-15 (mode distant, W1-W2). La CLI se connecte en signant un defi du
serveur avec la cle SSH de la personne, `ssh-keygen -Y sign -n insta-sender-connexion` ;
le serveur verifie la signature avec la cle publique enregistree. Aucune cle privee
ne quitte la machine de la personne.

Le format de la signature est SSHSIG (OpenSSH, `PROTOCOL.sshsig`) :

    "SSHSIG" | uint32 version=1 | string cle publique | string espace de noms
             | string reserve | string algorithme de hachage | string signature

et ce qui est signe :

    "SSHSIG" | string espace de noms | string reserve | string algorithme
             | string H(message)

L'espace de noms empeche qu'une signature faite pour autre chose (un commit git
signe, un fichier) serve de connexion, et inversement.

Cles acceptees : Ed25519 (conseillee), ECDSA NIST P-256/384/521, RSA d'au moins
2048 bits signee en SHA-2. Les cles de securite materielles (`sk-...`) ne le sont
pas encore.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import Any

from cryptography.exceptions import InvalidSignature, UnsupportedAlgorithm
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, ed25519, padding, rsa
from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature

ESPACE_DE_NOMS = "insta-sender-connexion"
"""L'espace de noms des signatures de connexion : `ssh-keygen -Y sign -n ...`."""

TYPES_ACCEPTES = (
    "ssh-ed25519",
    "ecdsa-sha2-nistp256",
    "ecdsa-sha2-nistp384",
    "ecdsa-sha2-nistp521",
    "ssh-rsa",
)
RSA_BITS_MIN = 2048

_PREAMBULE = b"SSHSIG"
_DEBUT = "-----BEGIN SSH SIGNATURE-----"
_FIN = "-----END SSH SIGNATURE-----"
_HACHAGES = {"sha256": hashlib.sha256, "sha512": hashlib.sha512}
_HACHAGE_ECDSA: dict[str, Callable[[], hashes.HashAlgorithm]] = {
    "ecdsa-sha2-nistp256": hashes.SHA256,
    "ecdsa-sha2-nistp384": hashes.SHA384,
    "ecdsa-sha2-nistp521": hashes.SHA512,
}
_HACHAGE_RSA: dict[str, Callable[[], hashes.HashAlgorithm]] = {
    "rsa-sha2-256": hashes.SHA256,
    "rsa-sha2-512": hashes.SHA512,
}


class CleInvalide(ValueError):
    """Une cle publique illisible ou refusee."""


class SignatureInvalide(ValueError):
    """Une signature illisible, d'une autre cle, d'un autre espace de noms, ou fausse."""


@dataclass(frozen=True)
class ClePublique:
    """Une cle publique OpenSSH : son type, son blob, son commentaire."""

    type: str
    blob: bytes
    commentaire: str = ""

    @property
    def texte(self) -> str:
        """La cle comme dans `id_ed25519.pub`, sans le commentaire."""
        return f"{self.type} {base64.b64encode(self.blob).decode('ascii')}"

    @property
    def empreinte(self) -> str:
        """L'empreinte que `ssh-keygen -lf` affiche : `SHA256:...`."""
        brute = base64.b64encode(hashlib.sha256(self.blob).digest()).decode("ascii")
        return "SHA256:" + brute.rstrip("=")

    def objet(self) -> Any:
        """La cle pour `cryptography`."""
        return serialization.load_ssh_public_key(self.texte.encode("ascii"))


def lire_cle_publique(texte: str) -> ClePublique:
    """Lit une ligne `type base64 [commentaire]` et refuse ce qui n'est pas sur.

    Raises:
        CleInvalide: ligne mal formee, type refuse, RSA trop courte, cle privee.
    """
    ligne = texte.strip()
    if "PRIVATE KEY" in ligne:
        raise CleInvalide("ceci est une cle PRIVEE : donner le fichier .pub, jamais l'autre")
    morceaux = ligne.split(maxsplit=2)
    if len(morceaux) < 2:
        raise CleInvalide("cle publique attendue : 'ssh-ed25519 AAAA... commentaire'")
    type_cle, base = morceaux[0], morceaux[1]
    if type_cle not in TYPES_ACCEPTES:
        raise CleInvalide(
            f"type de cle refuse : {type_cle!r} (acceptes : {', '.join(TYPES_ACCEPTES)})"
        )
    try:
        blob = base64.b64decode(base, validate=True)
        type_interne = _lire_chaines(blob, 1)[0]
    except (binascii.Error, ValueError):
        raise CleInvalide("base64 de la cle illisible") from None
    if type_interne != type_cle.encode("ascii"):
        raise CleInvalide("le type annonce ne correspond pas au contenu de la cle")
    cle = ClePublique(type_cle, blob, morceaux[2].strip() if len(morceaux) > 2 else "")
    try:
        objet = cle.objet()
    except (ValueError, UnsupportedAlgorithm) as erreur:
        raise CleInvalide(f"cle illisible : {erreur}") from None
    if isinstance(objet, rsa.RSAPublicKey) and objet.key_size < RSA_BITS_MIN:
        raise CleInvalide(f"cle RSA de {objet.key_size} bits : {RSA_BITS_MIN} au moins")
    return cle


def _lire_chaines(donnees: bytes, nombre: int, depart: int = 0) -> list[bytes]:
    """Lit `nombre` chaines SSH (uint32 de longueur, puis les octets)."""
    chaines = []
    position = depart
    for _ in range(nombre):
        if position + 4 > len(donnees):
            raise SignatureInvalide("donnees tronquees")
        longueur = int.from_bytes(donnees[position : position + 4], "big")
        position += 4
        if position + longueur > len(donnees):
            raise SignatureInvalide("donnees tronquees")
        chaines.append(donnees[position : position + longueur])
        position += longueur
    return chaines


def _chaine(octets: bytes) -> bytes:
    return len(octets).to_bytes(4, "big") + octets


def _desarmer(signature: str) -> bytes:
    """Le blob d'une signature `-----BEGIN SSH SIGNATURE-----`."""
    texte = signature.strip()
    if not texte.startswith(_DEBUT) or not texte.endswith(_FIN):
        raise SignatureInvalide("signature SSH armee attendue (ssh-keygen -Y sign)")
    corps = "".join(texte[len(_DEBUT) : -len(_FIN)].split())
    try:
        return base64.b64decode(corps, validate=True)
    except (binascii.Error, ValueError):
        raise SignatureInvalide("base64 de la signature illisible") from None


def verifier_signature(
    signature: str,
    message: bytes,
    cles: Iterable[ClePublique],
    espace_de_noms: str = ESPACE_DE_NOMS,
) -> ClePublique:
    """La cle qui a signe `message`, parmi `cles` ; sinon une `SignatureInvalide`.

    Raises:
        SignatureInvalide: format, version, espace de noms, cle inconnue ou
            signature fausse.
    """
    blob = _desarmer(signature)
    if not blob.startswith(_PREAMBULE) or len(blob) < len(_PREAMBULE) + 4:
        raise SignatureInvalide("ce n'est pas une signature SSHSIG")
    version = int.from_bytes(blob[6:10], "big")
    if version != 1:
        raise SignatureInvalide(f"version SSHSIG {version} inconnue")
    cle_blob, espace, reserve, hachage, sig = _lire_chaines(blob, 5, depart=10)
    if espace.decode("utf-8", "replace") != espace_de_noms:
        raise SignatureInvalide("signature faite pour un autre usage (espace de noms)")
    nom_hachage = hachage.decode("ascii", "replace")
    if nom_hachage not in _HACHAGES:
        raise SignatureInvalide(f"hachage refuse : {nom_hachage!r}")
    cle = next((c for c in cles if c.blob == cle_blob), None)
    if cle is None:
        raise SignatureInvalide("cle inconnue pour cet utilisateur")
    signe = (
        _PREAMBULE
        + _chaine(espace)
        + _chaine(reserve)
        + _chaine(hachage)
        + _chaine(_HACHAGES[nom_hachage](message).digest())
    )
    _verifier_brut(cle, sig, signe)
    return cle


def _verifier_brut(cle: ClePublique, sig: bytes, signe: bytes) -> None:
    """Verifie la signature SSH (`string algorithme | string octets`) de `signe`."""
    algorithme_b, octets = _lire_chaines(sig, 2)
    algorithme = algorithme_b.decode("ascii", "replace")
    objet = cle.objet()
    try:
        if isinstance(objet, ed25519.Ed25519PublicKey) and algorithme == "ssh-ed25519":
            objet.verify(octets, signe)
        elif isinstance(objet, ec.EllipticCurvePublicKey) and algorithme == cle.type:
            r, s = (int.from_bytes(x, "big") for x in _lire_chaines(octets, 2))
            objet.verify(
                encode_dss_signature(r, s), signe, ec.ECDSA(_HACHAGE_ECDSA[cle.type]())
            )
        elif isinstance(objet, rsa.RSAPublicKey) and algorithme in _HACHAGE_RSA:
            objet.verify(octets, signe, padding.PKCS1v15(), _HACHAGE_RSA[algorithme]())
        else:
            raise SignatureInvalide(f"algorithme de signature refuse : {algorithme!r}")
    except InvalidSignature:
        raise SignatureInvalide("signature fausse") from None
