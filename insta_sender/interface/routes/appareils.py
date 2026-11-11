"""Les telephones : liste, etat, capture, flux MJPEG, session de controle, actions.

Elles passent par le registre du serveur, qui garde les flux partages et les
sessions d'une requete a l'autre. Comme les parametres, elles n'existent qu'en
mode local, le seul que `ConfigurationApi` accepte.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from fastapi import APIRouter, Response
from fastapi.responses import StreamingResponse
from pydantic import Field, RootModel

from insta_sender.interface.appareils import TYPE_FLUX, primitive_depuis
from insta_sender.interface.routes.commun import Corps, ServicesApi, repondre
from insta_sender.transport.modeles import Capture

routeur = APIRouter()


class CorpsSession(Corps):
    """Prendre la main : l'etiquette que l'equipe verra sur le telephone."""

    etiquette: str = Field("insta-sender site", min_length=1, max_length=64)


Coordonnee = Annotated[int, Field(ge=0, le=10_000)]


class ActionTap(Corps):
    """Une pression breve en (x, y), pixels de la capture."""

    type: Literal["tap"]
    x: Coordonnee
    y: Coordonnee


class ActionAppuiLong(Corps):
    """Une pression tenue `appui_ms` millisecondes."""

    type: Literal["appui_long"]
    x: Coordonnee
    y: Coordonnee
    appui_ms: int = Field(ge=0, le=10_000)


class ActionBalayage(Corps):
    """Un balayage de (x1, y1) a (x2, y2), au rythme de la plateforme."""

    type: Literal["balayage"]
    x1: Coordonnee
    y1: Coordonnee
    x2: Coordonnee
    y2: Coordonnee


class ActionDefilement(Corps):
    """Faire defiler la vue de `dy` pixels a partir de (x, y), positif vers le bas."""

    type: Literal["defilement"]
    x: Coordonnee
    y: Coordonnee
    dy: int = Field(ge=-10_000, le=10_000)


class ActionTexte(Corps):
    """Saisir un texte dans le champ qui a le focus."""

    type: Literal["texte"]
    texte: str = Field(min_length=1, max_length=4096)


class ActionTouche(Corps):
    """Presser un bouton systeme."""

    type: Literal["touche"]
    nom: Literal["accueil", "multitache", "verrouillage", "entree", "effacer"]


class ActionRecentrer(Corps):
    """Remettre le pointeur a une position connue."""

    type: Literal["recentrer"]


class CorpsAction(
    RootModel[
        Annotated[
            ActionTap
            | ActionAppuiLong
            | ActionBalayage
            | ActionDefilement
            | ActionTexte
            | ActionTouche
            | ActionRecentrer,
            Field(discriminator="type"),
        ]
    ]
):
    """Une action sur un telephone, distinguee par `type`."""


@routeur.get("/appareils")
def lister_appareils(services: ServicesApi) -> Response:
    """Les telephones de la plateforme configuree : en ligne, diffuse, version d'iOS."""
    return repondre(services.appareils.lister, etag=False)


@routeur.get("/appareils/{identifiant}")
def decrire_appareil(services: ServicesApi, identifiant: str) -> Response:
    """Etat, qui le tient, capacites, credits du jour, session et flux en cours."""
    return repondre(lambda: services.appareils.decrire(identifiant), etag=False)


@routeur.get("/appareils/{identifiant}/capture", response_model=None)
def capturer_appareil(services: ServicesApi, identifiant: str) -> Response:
    """Une capture JPEG a l'instant ; 10 credits chez ALI."""

    def image(capture: Capture) -> Response:
        return Response(
            capture.donnees, media_type="image/jpeg", headers={"Cache-Control": "no-store"}
        )

    return repondre(lambda: services.appareils.capturer(identifiant), rendu=image)


@routeur.get("/appareils/{identifiant}/flux", response_model=None)
def regarder_appareil(services: ServicesApi, identifiant: str) -> Response:
    """Le flux d'images en MJPEG : une balise `<img>` l'affiche telle quelle.

    Un seul flux par telephone, partage entre les spectateurs ; il se ferme
    quand le dernier part, et chaque spectateur est coupe au bout de
    `INSTA_API_FLUX_MAX_MINUTES`.
    """

    def flux(images: Any) -> Response:
        return StreamingResponse(
            images, media_type=TYPE_FLUX, headers={"Cache-Control": "no-store"}
        )

    return repondre(lambda: services.appareils.regarder(identifiant), rendu=flux)


@routeur.post("/appareils/{identifiant}/session")
def prendre_appareil(services: ServicesApi, identifiant: str, corps: CorpsSession) -> Response:
    """Prend la main sous une etiquette visible par l'equipe ; jamais a quelqu'un."""
    return repondre(
        lambda: services.appareils.prendre(identifiant, corps.etiquette), etag=False
    )


@routeur.delete("/appareils/{identifiant}/session")
def rendre_appareil(services: ServicesApi, identifiant: str) -> Response:
    """Rend la main ; sans effet si on ne la tenait pas."""
    return repondre(lambda: services.appareils.rendre(identifiant), etag=False)


@routeur.post("/appareils/{identifiant}/actions")
def agir_appareil(services: ServicesApi, identifiant: str, corps: CorpsAction) -> Response:
    """Une action en pixels de capture, dans la session prise ; rend l'accuse."""
    return repondre(
        lambda: services.appareils.executer(
            identifiant, primitive_depuis(corps.root.model_dump())
        ),
        etag=False,
    )
