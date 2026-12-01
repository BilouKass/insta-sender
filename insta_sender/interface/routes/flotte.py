"""La route du rapport de flotte : le rapport du matin, pour le tableau de bord du site."""

from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Response

from insta_sender.interface import operations
from insta_sender.interface.routes.commun import ServicesApi, repondre

routeur = APIRouter()


@routeur.get("/flotte/rapport")
def rapport_flotte(
    services: ServicesApi, jour: date | None = None, sans_reseau: bool = False
) -> Response:
    """Sessions, publications, echecs, credits et abonnes d'une journee ; hier par defaut."""
    return repondre(
        services.avec_contexte(
            lambda contexte: operations.rapport_flotte(contexte, jour, reseau=not sans_reseau)
        ),
        etag=False,
    )
