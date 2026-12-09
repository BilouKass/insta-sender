"""Les routes des affectations : quel compte vit sur quel telephone, sous quel pseudo.

Ajoutees le 2026-11-12 (sessions reelles par compte, etape B2), pour que l'organisateur
se pilote a distance comme en ligne de commande : `insta affectation ...`.
"""

from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Response

from insta_sender.interface import operations
from insta_sender.interface.operations.affectations import FUSEAU_PAR_DEFAUT
from insta_sender.interface.routes.commun import Corps, ServicesApi, repondre
from insta_sender.persistance.affectations import Affectation

routeur = APIRouter()


class CorpsAffectation(Corps):
    """Le telephone, le pseudo, le fuseau, le jour 0, la niche et le modele d'un compte."""

    telephone: str
    pseudo: str
    fuseau: str = FUSEAU_PAR_DEFAUT
    debut: date | None = None
    remplacer: bool = False
    niche: str | None = None
    """Une cle de `regles/niches.yaml` : le vocabulaire des recherches du compte."""
    modele: str | None = None
    """Le dossier du modele dans la bibliotheque de contenu : ce que le compte publie."""


@routeur.get("/affectations")
def lister_affectations(services: ServicesApi) -> Response:
    """Toutes les affectations, par telephone puis par compte."""
    return repondre(services.avec_contexte(operations.lister_affectations))


@routeur.put("/affectations/{compte}")
def affecter_compte(services: ServicesApi, compte: str, corps: CorpsAffectation) -> Response:
    """Place le compte sur un telephone ; cinq comptes au plus par telephone."""
    return repondre(
        services.avec_contexte(
            lambda contexte: operations.affecter_compte(
                contexte,
                Affectation(
                    compte,
                    corps.telephone,
                    corps.pseudo,
                    corps.fuseau,
                    corps.debut or date.today(),
                    corps.niche,
                    corps.modele,
                ),
                corps.remplacer,
            )
        )
    )


@routeur.delete("/affectations/{compte}")
def retirer_affectation(services: ServicesApi, compte: str) -> Response:
    """Retire le compte de son telephone ; son etat au depot reste intact."""
    return repondre(
        services.avec_contexte(
            lambda contexte: operations.retirer_affectation(contexte, compte)
        )
    )
