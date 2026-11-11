"""Les routes du fichier de regles : lecture, schema, historique, validation, ecriture.

Toute reponse qui porte la version du fichier la donne aussi en `ETag` ; toute
ecriture exige `If-Match` avec cette version, sauf a blanc.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Header, Query, Response

from insta_sender.interface import operations
from insta_sender.interface.routes.commun import Corps, ServicesApi, repondre, version_exigee

routeur = APIRouter()


class CorpsOperations(Corps):
    """Un lot d'operations : `definir`, `ajouter`, `supprimer`, valide d'un bloc."""

    operations: list[dict[str, Any]]


class CorpsTexte(Corps):
    """Le fichier de regles complet, en YAML, commentaires compris."""

    texte: str


class CorpsValider(Corps):
    """Un texte a valider sans l'ecrire ; sans texte, le fichier courant."""

    texte: str | None = None
    profil: str | None = None
    variante: str | None = None


class CorpsRestaurer(Corps):
    """La version de l'historique a remettre."""

    version: str


# --- lecture -------------------------------------------------------------------


@routeur.get("/regles")
def lire_regles(
    services: ServicesApi,
    chemin: str | None = Query(None, description="un element : creneaux_horaires.soir"),
    morceau: list[str] | None = Query(
        None, description="le chemin en morceaux, pour une cle qui contient un point"
    ),
    texte: bool = Query(False, description="le YAML brut, commentaires compris"),
) -> Response:
    """Le fichier de regles et sa version, aussi en `ETag` : JSON, element ou texte."""
    cible: str | list[str] | None = morceau or chemin
    return repondre(
        services.avec_contexte(
            lambda contexte: operations.lire_regles(contexte, chemin=cible, texte=texte)
        )
    )


@routeur.get("/regles/schema")
def schema_regles(services: ServicesApi) -> Response:
    """Le schema JSON du fichier de regles, pour generer les formulaires."""
    return repondre(services.avec_contexte(lambda _contexte: operations.schema_regles()))


@routeur.get("/regles/historique")
def historique_regles(services: ServicesApi) -> Response:
    """Les ecritures du fichier, la plus recente d'abord, avec les versions restaurables."""
    return repondre(services.avec_contexte(operations.historique_regles))


@routeur.post("/regles/valider")
def valider_regles(services: ServicesApi, corps: CorpsValider | None = None) -> Response:
    """Valide un texte sans l'ecrire, ou le fichier courant, avec un profil au besoin."""
    demande = corps or CorpsValider()
    # La version rendue est celle du texte valide, pas celle du fichier : pas d'ETag.
    return repondre(
        services.avec_contexte(
            lambda contexte: operations.valider_texte_regles(
                contexte, texte=demande.texte, profil=demande.profil, variante=demande.variante
            )
        ),
        etag=False,
    )


# --- ecriture ------------------------------------------------------------------


@routeur.patch("/regles")
def modifier_regles(
    services: ServicesApi,
    corps: CorpsOperations,
    a_blanc: bool = Query(False, description="valide et rend le diff sans ecrire"),
    if_match: str | None = Header(None, description="la version lue, ETag de GET /regles"),
) -> Response:
    """Applique un lot d'operations valide d'un bloc ; rend la version et le diff."""
    return repondre(
        services.avec_contexte(
            lambda contexte: operations.modifier_regles(
                contexte,
                operations=corps.operations,
                si_version=version_exigee(if_match, a_blanc),
                a_blanc=a_blanc,
            )
        )
    )


@routeur.put("/regles/texte")
def remplacer_texte(
    services: ServicesApi,
    corps: CorpsTexte,
    a_blanc: bool = Query(False, description="valide et rend le diff sans ecrire"),
    if_match: str | None = Header(None, description="la version lue, ETag de GET /regles"),
) -> Response:
    """Remplace tout le fichier par un texte YAML, apres la meme validation."""
    return repondre(
        services.avec_contexte(
            lambda contexte: operations.remplacer_texte_regles(
                contexte,
                texte=corps.texte,
                si_version=version_exigee(if_match, a_blanc),
                a_blanc=a_blanc,
            )
        )
    )


@routeur.post("/regles/restaurer")
def restaurer_regles(
    services: ServicesApi,
    corps: CorpsRestaurer,
    a_blanc: bool = Query(False, description="valide et rend le diff sans ecrire"),
    if_match: str | None = Header(None, description="la version lue, ETag de GET /regles"),
) -> Response:
    """Remet le fichier dans une version de l'historique."""
    return repondre(
        services.avec_contexte(
            lambda contexte: operations.restaurer_regles(
                contexte,
                version=corps.version,
                si_version=version_exigee(if_match, a_blanc),
                a_blanc=a_blanc,
            )
        )
    )
