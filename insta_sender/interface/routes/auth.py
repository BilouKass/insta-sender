"""La connexion : defi SSH, passkeys, invitations, tickets d'image, et `GET /moi`.

Ecrit le 2026-11-15 (mode distant, W2 et W2 bis). Ces routes sont publiques (sauf
`/auth/ticket` et `/moi`) : elles sont la connexion elle-meme. Chaque essai compte
dans la limite de debit (trente par minute par adresse IP, et dix par nom pour
le defi SSH) ; chaque connexion, reussie ou refusee, laisse une ligne au journal d'audit,
avec la vraie raison d'un refus, que la reponse ne donne pas.

Elles marchent aussi en mode local si `INSTA_API_JWT_SECRET` est pose : pour les
essayer avant d'avoir un serveur.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, NotRequired, TypedDict

from fastapi import APIRouter, Request, Response
from pydantic import Field

from insta_sender.acces.jetons import (
    ConnexionRefusee,
    connexion_ssh,
    emettre_jeton,
    emettre_ticket,
)
from insta_sender.acces.passkeys import (
    Partie,
    connexion_passkey,
    finir_inscription,
    options_connexion,
    options_inscription,
)
from insta_sender.acces.ssh import ESPACE_DE_NOMS
from insta_sender.acces.utilisateurs import ErreurAcces, valider_nom
from insta_sender.interface.operations import Contexte
from insta_sender.interface.operations.utilisateurs import journal_audit, registre_utilisateurs
from insta_sender.interface.routes.commun import (
    AppelantApi,
    Corps,
    Services,
    ServicesApi,
    nom_d_hote,
    repondre,
)

routeur = APIRouter()


class CorpsDefi(Corps):
    """Le nom de la personne qui veut se connecter."""

    nom: str = Field(min_length=1, max_length=64)


class CorpsJeton(Corps):
    """Le nonce du defi et la signature `ssh-keygen -Y sign` de son message."""

    nonce: str = Field(min_length=1, max_length=200)
    signature: str = Field(min_length=1, max_length=20_000)


class CorpsInvitation(Corps):
    """Le jeton du lien d'invitation."""

    jeton: str = Field(min_length=1, max_length=200)


class CorpsCeremonie(Corps):
    """La ceremonie WebAuthn ouverte, et la reponse du navigateur."""

    ceremonie: str = Field(min_length=1, max_length=100)
    reponse: dict[str, Any]


class CorpsInscription(CorpsCeremonie):
    """Une passkey creee sur invitation, et le nom que la personne lui donne."""

    nom_passkey: str = Field("", max_length=60)


def _ip(requete: Request) -> str:
    """L'adresse du client ; derriere Caddy, uvicorn la lit dans `X-Forwarded-For`."""
    return requete.client.host if requete.client is not None else "?"


def _partie(services: Services) -> Partie:
    return Partie(services.reglages.rp_id, services.reglages.origines_webauthn)


def _connexion(
    services: Services,
    requete: Request,
    quoi: str,
    travail: Callable[[Contexte], tuple[str | None, Any]],
) -> Response:
    """Limite le debit, execute, et note la reussite ou le refus au journal d'audit."""
    ip = _ip(requete)

    def operation(contexte: Contexte) -> Any:
        journal = journal_audit(contexte)
        try:
            services.limiteur.autoriser(f"ip:{ip}")
            nom, donnees = travail(contexte)
        except ConnexionRefusee as refus:
            journal.noter(refus.nom, f"{quoi}.refusee", ip=ip, detail={"raison": refus.raison})
            raise
        except ErreurAcces as refus:
            journal.noter(None, f"{quoi}.refusee", ip=ip, detail={"raison": refus.code})
            raise
        if nom is not None:
            journal.noter(nom, quoi, ip=ip)
        return donnees

    return repondre(services.avec_contexte(operation), etag=False)


@routeur.get("/sante")
def sante() -> Response:
    """Le serveur repond ; sans jeton ni HTTPS, pour une sonde locale."""
    return repondre(lambda: {"sante": "ok"}, etag=False)


@routeur.get("/moi")
def moi(services: ServicesApi, qui: AppelantApi) -> Response:
    """Qui est connecte, avec quel role, et dans quel mode tourne le serveur."""
    return repondre(
        lambda: {
            "nom": None if qui is None else qui.nom,
            "role": None if qui is None else qui.role,
            "mode": services.reglages.mode,
        },
        etag=False,
    )


class DefiSsh(TypedDict):
    """Le defi a signer avec sa cle SSH, et quand il expire."""

    nonce: str
    message: str
    espace_de_noms: str
    expire: str


@routeur.post("/auth/defi")
def demander_defi(services: ServicesApi, requete: Request, corps: CorpsDefi) -> Response:
    """Un message a signer avec sa cle SSH : `ssh-keygen -Y sign -n insta-sender-connexion`.

    Un nom inconnu recoit un defi comme un autre ; la signature, elle, sera refusee.
    """
    serveur = services.reglages.domaine or nom_d_hote(requete.headers.get("host", ""))

    def travail() -> DefiSsh:
        nom = valider_nom(corps.nom)
        services.limiteur.autoriser(f"ip:{_ip(requete)}", f"nom:{nom}")
        defi = services.defis.creer(nom, serveur)
        return {
            "nonce": defi.nonce,
            "message": defi.message,
            "espace_de_noms": ESPACE_DE_NOMS,
            "expire": defi.expire_le.isoformat(),
        }

    return repondre(travail, etag=False)


@routeur.post("/auth/jeton")
def echanger_signature(services: ServicesApi, requete: Request, corps: CorpsJeton) -> Response:
    """Le defi signe contre un jeton de session de 30 minutes."""

    def travail(contexte: Contexte) -> tuple[str | None, Any]:
        session = connexion_ssh(
            registre_utilisateurs(contexte),
            services.defis,
            corps.nonce,
            corps.signature,
            services.reglages.secret or "",
        )
        return session.nom, session.vers_dict()

    return _connexion(services, requete, "connexion.ssh", travail)


@routeur.post("/auth/passkey/options")
def options_passkey(services: ServicesApi, requete: Request) -> Response:
    """Les options de `navigator.credentials.get` : un defi WebAuthn, sans nom."""

    def travail(_contexte: Contexte) -> tuple[str | None, Any]:
        return None, options_connexion(services.ceremonies, _partie(services))

    return _connexion(services, requete, "connexion.passkey.options", travail)


@routeur.post("/auth/passkey/jeton")
def connexion_par_passkey(
    services: ServicesApi, requete: Request, corps: CorpsCeremonie
) -> Response:
    """La signature de la passkey contre un jeton de session de 30 minutes."""

    def travail(contexte: Contexte) -> tuple[str | None, Any]:
        session = connexion_passkey(
            registre_utilisateurs(contexte),
            services.ceremonies,
            _partie(services),
            corps.ceremonie,
            corps.reponse,
            services.reglages.secret or "",
        )
        return session.nom, session.vers_dict()

    return _connexion(services, requete, "connexion.passkey", travail)


@routeur.post("/auth/invitation/options")
def options_invitation(
    services: ServicesApi, requete: Request, corps: CorpsInvitation
) -> Response:
    """Les options de `navigator.credentials.create` pour la personne invitee."""

    def travail(contexte: Contexte) -> tuple[str | None, Any]:
        return None, options_inscription(
            registre_utilisateurs(contexte), services.ceremonies, _partie(services), corps.jeton
        )

    return _connexion(services, requete, "invitation.options", travail)


@routeur.post("/auth/invitation/inscription")
def inscrire_passkey(
    services: ServicesApi, requete: Request, corps: CorpsInscription
) -> Response:
    """Inscrit la passkey creee, consomme l'invitation, et connecte la personne."""

    def travail(contexte: Contexte) -> tuple[str | None, Any]:
        utilisateur = finir_inscription(
            registre_utilisateurs(contexte),
            services.ceremonies,
            _partie(services),
            corps.ceremonie,
            corps.reponse,
            corps.nom_passkey,
        )
        session = None
        if services.reglages.secret:
            session = emettre_jeton(
                utilisateur, services.reglages.secret, "passkey"
            ).vers_dict()
        return utilisateur.nom, {"utilisateur": utilisateur.resume(), "session": session}

    return _connexion(services, requete, "invitation.inscription", travail)


class TicketImage(TypedDict):
    """Le ticket d'image ; None en mode local, et sans expiration alors."""

    ticket: str | None
    expire: NotRequired[str]


@routeur.post("/auth/ticket")
def ticket_image(services: ServicesApi, qui: AppelantApi) -> Response:
    """Un ticket de deux minutes pour `?ticket=` sur la capture et le flux (balise `<img>`).

    Inutile en mode local, ou les images s'ouvrent sans jeton : `ticket` vaut alors None.
    """

    def operation(contexte: Contexte) -> TicketImage:
        if services.reglages.mode == "local" or qui is None:
            return {"ticket": None}
        utilisateur = registre_utilisateurs(contexte).exiger(qui.nom)
        ticket = emettre_ticket(utilisateur, services.reglages.secret or "")
        return {"ticket": ticket.jeton, "expire": ticket.expire.isoformat(timespec="seconds")}

    return repondre(services.avec_contexte(operation), etag=False)
