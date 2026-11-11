"""Les routes des comptes du depot : liste et etat complet."""

from __future__ import annotations

from fastapi import APIRouter, Response

from insta_sender.interface import operations
from insta_sender.interface.routes.commun import ServicesApi, repondre

routeur = APIRouter()


@routeur.get("/comptes")
def lister_comptes(services: ServicesApi) -> Response:
    """Les comptes du depot, avec leur dernier jour vecu."""
    return repondre(services.avec_contexte(operations.lister_comptes))


@routeur.get("/comptes/{identifiant}")
def etat_compte(services: ServicesApi, identifiant: str) -> Response:
    """L'etat complet d'un compte, tel que le depot l'enregistre."""
    return repondre(
        services.avec_contexte(lambda contexte: operations.etat_compte(contexte, identifiant))
    )
