"""Les simulations, travaux longs : mise en file, liste, lecture.

`POST /simulations` controle la demande, la met en file et repond 202 avec un
identifiant et l'en-tete `Location` ; le site lit ensuite
`GET /simulations/{id}` jusqu'a `termine` ou `echoue`.
"""

from __future__ import annotations

from fastapi import APIRouter, Response
from fastapi.responses import JSONResponse

from insta_sender.interface import operations
from insta_sender.interface.operations import DemandeSimulation, ErreurOperation
from insta_sender.interface.routes.commun import ServicesApi, repondre
from insta_sender.interface.travaux import TravailDecrit, TravailResume

routeur = APIRouter()


class CorpsSimulation(DemandeSimulation):
    """Une simulation de flotte hors ligne, sur le fichier de regles courant."""


@routeur.post("/simulations", status_code=202)
def lancer_simulation(services: ServicesApi, corps: CorpsSimulation) -> Response:
    """Controle la demande, la met en file, repond 202 avec l'identifiant du travail."""

    def travail() -> TravailResume:
        operations.executer(
            services.fabrique,
            lambda contexte: operations.verifier_simulation(contexte, corps),
        )
        return services.travaux.soumettre(
            "simulation",
            corps.model_dump(),
            lambda: operations.executer(
                services.fabrique, lambda contexte: operations.simuler(contexte, corps)
            ),
        )

    def accepte(resume: TravailResume) -> Response:
        return JSONResponse(
            operations.reussite(resume),
            status_code=202,
            headers={"Location": f"/simulations/{resume['identifiant']}"},
        )

    return repondre(travail, rendu=accepte)


@routeur.get("/simulations")
def lister_simulations(services: ServicesApi) -> Response:
    """Les travaux connus, le plus recent d'abord, sans leurs resultats."""
    return repondre(services.travaux.lister, etag=False)


@routeur.get("/simulations/{identifiant}")
def lire_simulation(services: ServicesApi, identifiant: str) -> Response:
    """L'etat d'un travail ; une fois termine, le rapport de simulation complet."""

    def travail() -> TravailDecrit:
        trouve = services.travaux.lire(identifiant)
        if trouve is None:
            raise ErreurOperation(
                "travail.inconnu",
                f"aucun travail {identifiant!r} : inconnu, oublie, ou serveur redemarre",
            )
        return trouve

    return repondre(travail, etag=False)
