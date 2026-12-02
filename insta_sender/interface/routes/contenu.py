"""Le contenu : la bibliotheque et son stock, ses vignettes, les stats du suivi d'ALI.

Ajoutees le 2026-12-02 (T1), pour l'onglet « Contenu » du site : `insta bibliotheque
lister`, `insta stats comptes` et `insta stats publications` en HTTP.
"""

from __future__ import annotations

from fastapi import APIRouter, Query, Response

from insta_sender.interface import appareils, operations
from insta_sender.interface.routes.commun import ServicesApi, repondre

routeur = APIRouter()


@routeur.get("/bibliotheque")
def lister_bibliotheque(services: ServicesApi) -> Response:
    """Les sources par modele et par type, leurs publications, le stock de chaque compte."""
    return repondre(services.avec_contexte(operations.lister_bibliotheque), etag=False)


@routeur.get("/bibliotheque/vignette", response_model=None)
def vignette(
    services: ServicesApi,
    source: str,
    rang: int = Query(0, ge=0),
    taille: int = Query(240, ge=32, le=640),
) -> Response:
    """Une vignette JPEG d'un fichier image de la source ; une balise `<img>` l'affiche."""

    def image(donnees: bytes) -> Response:
        return Response(
            donnees, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=3600"}
        )

    return repondre(
        services.avec_contexte(
            lambda contexte: operations.vignette_source(contexte, source, rang, taille)
        ),
        rendu=image,
    )


@routeur.get("/stats/comptes")
def stats_comptes(services: ServicesApi, fenetre: str = "7d") -> Response:
    """Les comptes suivis par ALI : abonnes et leur variation, vues, posts."""
    return repondre(
        services.avec_contexte(lambda contexte: appareils.stats_comptes(contexte, fenetre)),
        etag=False,
    )


@routeur.get("/stats/publications")
def stats_publications(
    services: ServicesApi,
    pseudo: str | None = None,
    fenetre: str = "7d",
    tri: str = "newest",
    limite: int = Query(20, ge=1, le=200),
) -> Response:
    """Les posts et reels suivis par ALI, avec leurs vues, likes et commentaires."""
    return repondre(
        services.avec_contexte(
            lambda contexte: appareils.stats_publications(
                contexte, pseudo, fenetre, tri, limite
            )
        ),
        etag=False,
    )
