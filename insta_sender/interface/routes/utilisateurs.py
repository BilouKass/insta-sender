"""Les utilisateurs du mode distant et le journal d'audit : reserves aux admins.

Ecrit le 2026-11-15 (mode distant, W1), le pendant de `insta utilisateur ...` et
`insta audit`. Chaque changement est note au journal au nom de l'admin connecte.
"""

from __future__ import annotations

from fastapi import APIRouter, Query, Response
from pydantic import Field

from insta_sender.acces.utilisateurs import Role
from insta_sender.interface.operations import utilisateurs as operations
from insta_sender.interface.routes.commun import (
    AppelantApi,
    Corps,
    ServicesApi,
    auteur,
    repondre,
)

routeur = APIRouter()


class CorpsUtilisateur(Corps):
    """Le role, et des cles SSH publiques (le contenu des `.pub`)."""

    role: Role
    cles: list[str] = Field(default_factory=list, max_length=10)
    remplacer: bool = False


class CorpsCle(Corps):
    """Une cle SSH publique : `ssh-ed25519 AAAA... commentaire`."""

    cle: str = Field(min_length=1, max_length=20_000)


@routeur.get("/utilisateurs")
def lister_utilisateurs(services: ServicesApi) -> Response:
    """Tous les utilisateurs : role, empreintes des cles SSH, passkeys, invitation en cours."""
    return repondre(services.avec_contexte(operations.lister_utilisateurs), etag=False)


@routeur.put("/utilisateurs/{nom}")
def ajouter_utilisateur(
    services: ServicesApi, qui: AppelantApi, nom: str, corps: CorpsUtilisateur
) -> Response:
    """Cree un utilisateur ; avec `remplacer`, change son role et ajoute des cles."""
    return repondre(
        services.avec_contexte(
            lambda contexte: operations.ajouter_utilisateur(
                contexte, nom, corps.role, corps.cles, corps.remplacer, par=auteur(qui)
            )
        ),
        etag=False,
    )


@routeur.delete("/utilisateurs/{nom}")
def retirer_utilisateur(services: ServicesApi, qui: AppelantApi, nom: str) -> Response:
    """Supprime l'utilisateur ; ses jetons tombent aussitot."""
    return repondre(
        services.avec_contexte(
            lambda contexte: operations.retirer_utilisateur(contexte, nom, par=auteur(qui))
        ),
        etag=False,
    )


@routeur.post("/utilisateurs/{nom}/cles")
def ajouter_cle(services: ServicesApi, qui: AppelantApi, nom: str, corps: CorpsCle) -> Response:
    """Ajoute une cle SSH publique, pour `insta connexion`."""
    return repondre(
        services.avec_contexte(
            lambda contexte: operations.ajouter_cle_utilisateur(
                contexte, nom, corps.cle, par=auteur(qui)
            )
        ),
        etag=False,
    )


@routeur.post("/utilisateurs/{nom}/invitation")
def inviter(services: ServicesApi, qui: AppelantApi, nom: str) -> Response:
    """Un lien a usage unique, valable 24 h, qui inscrit une passkey ; rendu une seule fois."""
    return repondre(
        services.avec_contexte(
            lambda contexte: operations.inviter_utilisateur(contexte, nom, par=auteur(qui))
        ),
        etag=False,
    )


@routeur.post("/utilisateurs/{nom}/reinitialisation")
def reinitialiser(services: ServicesApi, qui: AppelantApi, nom: str) -> Response:
    """Retire cles SSH, passkeys et invitation, et revoque les jetons de l'utilisateur."""
    return repondre(
        services.avec_contexte(
            lambda contexte: operations.reinitialiser_utilisateur(
                contexte, nom, par=auteur(qui)
            )
        ),
        etag=False,
    )


@routeur.get("/audit")
def lire_audit(
    services: ServicesApi,
    limite: int = Query(100, ge=1, le=10_000, description="nombre de lignes"),
    qui: str | None = Query(None, description="seulement les actions de cette personne"),
) -> Response:
    """Les dernieres lignes du journal d'audit, les plus recentes en dernier."""
    return repondre(
        services.avec_contexte(lambda contexte: operations.lire_audit(contexte, limite, qui)),
        etag=False,
    )
