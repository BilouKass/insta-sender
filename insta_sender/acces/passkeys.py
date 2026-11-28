"""Les passkeys du site : inscription par lien d'invitation, puis connexion WebAuthn.

Ecrit le 2026-11-15 (mode distant, W2 bis), avec `py_webauthn` (Duo Labs).

**Inscription.** Un admin cree une invitation (`insta utilisateur inviter alice`) et
transmet le lien a la personne. La page du site demande les options d'inscription
(`POST /auth/invitation/options`), le navigateur cree la passkey
(`navigator.credentials.create`), la page renvoie la reponse
(`POST /auth/invitation/inscription`) ; le serveur la verifie, garde la cle
publique, et l'invitation est consommee. On conseille d'inscrire deux passkeys
(telephone et ordinateur) : un admin envoie un second lien.

**Connexion.** La page demande des options (`POST /auth/passkey/options`), le
navigateur signe le defi avec une passkey du site (`navigator.credentials.get`,
sans nom a taper : les passkeys sont « decouvrables »), le serveur verifie la
signature avec la cle publique gardee, et rend le meme jeton de session que la
connexion par cle SSH.

La verification de l'utilisateur (code, empreinte, visage) est exigee aux deux
etapes. Les passkeys sont liees au domaine (`rp_id`) : celles inscrites en local
(`localhost`) ne vaudront pas sur le serveur, ou il faudra les reinscrire.
"""

from __future__ import annotations

import json
import secrets
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from webauthn import (
    generate_authentication_options,
    generate_registration_options,
    options_to_json,
    verify_authentication_response,
    verify_registration_response,
)
from webauthn.helpers.exceptions import (
    InvalidAuthenticationResponse,
    InvalidCBORData,
    InvalidJSONStructure,
    InvalidRegistrationResponse,
)
from webauthn.helpers.structs import (
    AuthenticatorSelectionCriteria,
    PublicKeyCredentialDescriptor,
    ResidentKeyRequirement,
    UserVerificationRequirement,
)

from insta_sender.acces.jetons import ConnexionRefusee, Session, emettre_jeton, verifier_secret
from insta_sender.acces.utilisateurs import (
    ErreurAcces,
    Passkey,
    RegistreUtilisateurs,
    Utilisateur,
    b64url,
    depuis_b64url,
)

NOM_DU_SITE = "insta-sender"
CEREMONIE_S = 300.0
"""Duree de vie d'un defi WebAuthn : le temps de toucher le capteur."""

_ERREURS_WEBAUTHN = (
    InvalidRegistrationResponse,
    InvalidAuthenticationResponse,
    InvalidJSONStructure,
    InvalidCBORData,
    KeyError,
    TypeError,
    ValueError,
)


@dataclass(frozen=True)
class Partie:
    """Le site aux yeux de WebAuthn : son domaine (`rp_id`) et ses origines admises."""

    rp_id: str
    origines: tuple[str, ...]


@dataclass(frozen=True)
class _Ceremonie:
    defi: bytes
    sorte: str
    invitation: str | None
    expire: float


class Ceremonies:
    """Les defis WebAuthn en cours, chacun a usage unique."""

    def __init__(
        self, duree_s: float = CEREMONIE_S, horloge: Callable[[], float] = time.monotonic
    ) -> None:
        self.duree_s = duree_s
        self.horloge = horloge
        self._en_cours: dict[str, _Ceremonie] = {}
        self._verrou = threading.Lock()

    def ouvrir(self, defi: bytes, sorte: str, invitation: str | None = None) -> str:
        """Garde le defi et rend l'identifiant de la ceremonie, a renvoyer a la fin."""
        identifiant = secrets.token_urlsafe(16)
        with self._verrou:
            maintenant = self.horloge()
            self._en_cours = {i: c for i, c in self._en_cours.items() if c.expire > maintenant}
            if len(self._en_cours) >= 10_000:
                raise ErreurAcces("auth.limite_debit", "trop de connexions en cours, reessayer")
            self._en_cours[identifiant] = _Ceremonie(
                defi, sorte, invitation, maintenant + self.duree_s
            )
        return identifiant

    def fermer(self, identifiant: str, sorte: str) -> _Ceremonie:
        """La ceremonie, retiree ; `auth.refusee` si inconnue, expiree ou d'une autre sorte."""
        with self._verrou:
            ceremonie = self._en_cours.pop(identifiant, None)
        if ceremonie is None or ceremonie.expire <= self.horloge() or ceremonie.sorte != sorte:
            raise ConnexionRefusee("ceremonie WebAuthn inconnue, deja servie ou expiree")
        return ceremonie


def _options(objet: Any) -> dict[str, Any]:
    """Les options en JSON, telles que le navigateur les attend (octets en base64url)."""
    resultat: dict[str, Any] = json.loads(options_to_json(objet))
    return resultat


def options_inscription(
    registre: RegistreUtilisateurs, ceremonies: Ceremonies, partie: Partie, jeton: str
) -> dict[str, Any]:
    """Les options de `navigator.credentials.create` pour la personne invitee.

    Raises:
        ErreurAcces: `invitation.invalide`.
    """
    invite = registre.par_invitation(jeton)
    options = generate_registration_options(
        rp_id=partie.rp_id,
        rp_name=NOM_DU_SITE,
        user_name=invite.nom,
        user_display_name=invite.nom,
        user_id=depuis_b64url(invite.identifiant_webauthn),
        authenticator_selection=AuthenticatorSelectionCriteria(
            resident_key=ResidentKeyRequirement.REQUIRED,
            user_verification=UserVerificationRequirement.REQUIRED,
        ),
        exclude_credentials=[
            PublicKeyCredentialDescriptor(id=depuis_b64url(p.identifiant))
            for p in invite.passkeys
        ],
    )
    ceremonie = ceremonies.ouvrir(options.challenge, "inscription", jeton)
    return {"ceremonie": ceremonie, "nom": invite.nom, "options": _options(options)}


def finir_inscription(
    registre: RegistreUtilisateurs,
    ceremonies: Ceremonies,
    partie: Partie,
    ceremonie: str,
    reponse: dict[str, Any],
    nom_passkey: str = "",
) -> Utilisateur:
    """Verifie la passkey creee et l'inscrit ; l'invitation est consommee.

    Raises:
        ConnexionRefusee: ceremonie inconnue ou reponse refusee.
        ErreurAcces: `invitation.invalide` si le lien a expire entre-temps.
    """
    ouverte = ceremonies.fermer(ceremonie, "inscription")
    assert ouverte.invitation is not None
    invite = registre.par_invitation(ouverte.invitation)
    try:
        verifiee = verify_registration_response(
            credential=reponse,
            expected_challenge=ouverte.defi,
            expected_rp_id=partie.rp_id,
            expected_origin=list(partie.origines),
            require_user_verification=True,
        )
    except _ERREURS_WEBAUTHN as erreur:
        raise ConnexionRefusee(f"inscription refusee : {erreur}", invite.nom) from None
    passkey = Passkey(
        identifiant=b64url(verifiee.credential_id),
        cle_publique=b64url(verifiee.credential_public_key),
        compteur=verifiee.sign_count,
        nom=(nom_passkey.strip() or f"passkey {len(invite.passkeys) + 1}")[:60],
        ajoutee_le=datetime.now(UTC).replace(microsecond=0),
    )
    return registre.inscrire_passkey(ouverte.invitation, passkey)


def options_connexion(ceremonies: Ceremonies, partie: Partie) -> dict[str, Any]:
    """Les options de `navigator.credentials.get`, sans nom : passkeys decouvrables."""
    options = generate_authentication_options(
        rp_id=partie.rp_id, user_verification=UserVerificationRequirement.REQUIRED
    )
    ceremonie = ceremonies.ouvrir(options.challenge, "connexion")
    return {"ceremonie": ceremonie, "options": _options(options)}


def connexion_passkey(
    registre: RegistreUtilisateurs,
    ceremonies: Ceremonies,
    partie: Partie,
    ceremonie: str,
    reponse: dict[str, Any],
    secret: str,
) -> Session:
    """Verifie la signature de la passkey et rend un jeton de session.

    Raises:
        ConnexionRefusee: ceremonie, passkey ou signature refusee.
        ErreurAcces: `auth.non_configuree` sans secret.
    """
    verifier_secret(secret)
    ouverte = ceremonies.fermer(ceremonie, "connexion")
    identifiant = str(reponse.get("id", ""))
    trouve = registre.par_passkey(identifiant) if identifiant else None
    if trouve is None:
        raise ConnexionRefusee("passkey inconnue")
    utilisateur, passkey = trouve
    corps = reponse.get("response")
    poignee = corps.get("userHandle") if isinstance(corps, dict) else None
    if poignee and poignee != utilisateur.identifiant_webauthn:
        raise ConnexionRefusee("passkey d'un autre utilisateur", utilisateur.nom)
    try:
        verifiee = verify_authentication_response(
            credential=reponse,
            expected_challenge=ouverte.defi,
            expected_rp_id=partie.rp_id,
            expected_origin=list(partie.origines),
            credential_public_key=depuis_b64url(passkey.cle_publique),
            credential_current_sign_count=passkey.compteur,
            require_user_verification=True,
        )
    except _ERREURS_WEBAUTHN as erreur:
        raise ConnexionRefusee(
            f"signature de passkey refusee : {erreur}", utilisateur.nom
        ) from None
    registre.noter_usage_passkey(utilisateur.nom, passkey.identifiant, verifiee.new_sign_count)
    return emettre_jeton(utilisateur, secret, "passkey")
