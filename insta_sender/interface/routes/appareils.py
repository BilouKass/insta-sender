"""Les telephones : liste, etat, capture, flux MJPEG, session de controle, actions.

Elles passent par le registre du serveur, qui garde les flux partages et les
sessions d'une requete a l'autre. Comme les parametres, elles n'existent qu'en
mode local, le seul que `ConfigurationApi` accepte.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Response
from fastapi.responses import StreamingResponse
from pydantic import Field

from insta_sender.interface.actions import CorpsAction
from insta_sender.interface.appareils import TYPE_FLUX
from insta_sender.interface.routes.commun import Corps, ServicesApi, repondre
from insta_sender.transport.modeles import Capture

routeur = APIRouter()


class CorpsSession(Corps):
    """Prendre la main : l'etiquette que l'equipe verra sur le telephone."""

    etiquette: str = Field("insta-sender site", min_length=1, max_length=64)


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
        lambda: services.appareils.executer(identifiant, corps.primitive()), etag=False
    )
