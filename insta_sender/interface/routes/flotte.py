"""Les routes de la flotte : rapport du matin, quarantaine (D7) et statut des comptes."""

from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Response

from insta_sender.interface import operations
from insta_sender.interface.operations import quarantaines, statuts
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


@routeur.get("/flotte/statuts")
def lister_statuts(services: ServicesApi) -> Response:
    """Le statut de chaque compte affecte : warmup, daily, flagge ou deconnecte."""
    return repondre(services.avec_contexte(statuts.lister_statuts), etag=False)


@routeur.get("/comptes/{compte}/statut")
def statut_compte(services: ServicesApi, compte: str) -> Response:
    """Le statut d'un compte : sa phase, sa sante, sa quarantaine, ses derniers chiffres."""
    return repondre(
        services.avec_contexte(lambda contexte: statuts.statut_compte(contexte, compte)),
        etag=False,
    )


class CorpsVerification(Corps):
    """Quel compte verifier ; tous les comptes affectes sans `compte`."""

    compte: str | None = None


@routeur.post("/flotte/statuts/verification")
def verifier_statuts(
    services: ServicesApi, qui: AppelantApi, corps: CorpsVerification
) -> Response:
    """Lit le suivi d'ALI (gratuit) et met a jour la sante d'un compte, ou de tous."""
    return repondre(
        services.avec_contexte(
            lambda contexte: statuts.verifier_statuts(contexte, corps.compte, par=auteur(qui))
        ),
        etag=False,
    )
