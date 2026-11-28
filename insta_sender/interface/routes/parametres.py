"""Les routes des parametres : lecture, et ecriture dans `.env`.

Elles n'existent qu'en mode local : `ConfigurationApi` refuse de se construire
en mode distant tant que le JWT n'est pas ecrit, si bien qu'aucune route n'a
a le verifier.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Query, Response

from insta_sender.interface import operations
from insta_sender.interface.routes.commun import Corps, ServicesApi, repondre

routeur = APIRouter()


class CorpsParametres(Corps):
    """Les parametres a ecrire dans `.env` ; `null` retire la ligne."""

    valeurs: dict[str, Any]


@routeur.get("/parametres")
def lire_parametres(services: ServicesApi) -> Response:
    """Les parametres en vigueur et leur variable ; un secret ne dit que s'il est defini."""
    fichier = services.reglages.fichier_env
    return repondre(
        services.avec_contexte(
            lambda contexte: operations.lire_parametres(contexte, fichier=fichier)
        )
    )


@routeur.patch("/parametres")
def modifier_parametres(
    services: ServicesApi,
    corps: CorpsParametres,
    a_blanc: bool = Query(False, description="valide sans ecrire"),
) -> Response:
    """Ecrit des parametres dans `.env`, en mode local seulement."""
    fichier = services.reglages.fichier_env
    return repondre(
        services.avec_contexte(
            lambda contexte: operations.modifier_parametres(
                contexte, valeurs=corps.valeurs, a_blanc=a_blanc, fichier=fichier
            )
        )
    )
