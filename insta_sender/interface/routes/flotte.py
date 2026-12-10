"""Les routes de la flotte : le rapport du matin, et la quarantaine des comptes (D7)."""

from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Response

from insta_sender.interface import operations
from insta_sender.interface.operations import quarantaines
from insta_sender.interface.routes.commun import (
    AppelantApi,
    Corps,
    ServicesApi,
    auteur,
    repondre,
)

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


class CorpsQuarantaine(Corps):
    """Pourquoi une personne gele ou leve la quarantaine d'un compte."""

    raison: str


@routeur.get("/flotte/quarantaines")
def lister_quarantaines(services: ServicesApi) -> Response:
    """Chaque compte affecte, son compteur d'incidents et sa quarantaine eventuelle."""
    return repondre(services.avec_contexte(quarantaines.lister_quarantaines), etag=False)


@routeur.put("/comptes/{compte}/quarantaine")
def mettre_en_quarantaine(
    services: ServicesApi, qui: AppelantApi, compte: str, corps: CorpsQuarantaine
) -> Response:
    """Gele le compte : plus aucune session tant qu'une personne ne l'a pas levee."""
    return repondre(
        services.avec_contexte(
            lambda contexte: quarantaines.mettre_en_quarantaine(
                contexte, compte, corps.raison, par=auteur(qui)
            )
        ),
        etag=False,
    )


@routeur.delete("/comptes/{compte}/quarantaine")
def lever_quarantaine(
    services: ServicesApi, qui: AppelantApi, compte: str, raison: str
) -> Response:
    """Leve la quarantaine du compte et remet son compteur d'incidents a zero.

    La raison passe en parametre de requete (`?raison=...`) : un DELETE n'a pas de corps.
    """
    return repondre(
        services.avec_contexte(
            lambda contexte: quarantaines.lever_quarantaine(
                contexte, compte, raison, par=auteur(qui)
            )
        ),
        etag=False,
    )
