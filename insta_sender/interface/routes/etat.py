"""`GET /etat` : l'outil repond, et dit sa version et celle du fichier de regles."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Response

from insta_sender.interface.operations import Contexte
from insta_sender.interface.routes.commun import ServicesApi, repondre, version_outil
from insta_sender.scenario import edition

routeur = APIRouter()


@routeur.get("/etat")
def etat(services: ServicesApi) -> Response:
    """L'outil repond : sa version, le mode de l'API, le fichier de regles et sa version."""
    reglages = services.reglages

    def operation(contexte: Contexte) -> dict[str, Any]:
        regles = contexte.parametres.regles
        return {
            "outil": "insta-sender",
            "version_outil": version_outil(),
            "mode": reglages.mode,
            "bac_a_sable": reglages.bac_a_sable,
            "regles": str(regles),
            "version_regles": edition.lire_fichier(regles).version if regles.exists() else None,
        }

    return repondre(services.avec_contexte(operation))
