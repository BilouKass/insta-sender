"""Les affectations : quel compte vit sur quel telephone, sous quel pseudo.

Ajoute le 2026-11-12 (sessions reelles par compte, etape B2). Les erreurs du registre
portent deja leur code stable, `affectation.existante` par exemple ; `erreurs` les
traduit.
"""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from insta_sender.interface.operations.contexte import Contexte
from insta_sender.persistance.affectations import (
    Affectation,
    ErreurAffectation,
    RegistreAffectations,
)
from insta_sender.scenario.niches import charger_niches

FUSEAU_PAR_DEFAUT = "Europe/Paris"


def registre_affectations(contexte: Contexte) -> RegistreAffectations:
    """Le registre que les parametres designent, a cote du depot."""
    return RegistreAffectations(contexte.parametres.fichier_affectations)


def lister_affectations(contexte: Contexte) -> list[dict[str, Any]]:
    """Toutes les affectations, par telephone puis par compte."""
    return [a.vers_dict() for a in registre_affectations(contexte).lister()]


def affecter_compte(
    contexte: Contexte, affectation: Affectation, remplacer: bool = False
) -> dict[str, Any]:
    """Place le compte sur son telephone, a partir de son jour 0.

    La niche, si elle est donnee, doit etre une cle du vocabulaire des niches
    (`regles/niches.yaml`) ; le modele est le dossier du compte dans la bibliotheque
    de contenu (`INSTA_BIBLIOTHEQUE`). Une niche ou un modele vide vaut None.

    Raises:
        ErreurAffectation: champ impropre ou niche inconnue, compte ou pseudo deja
            affecte, telephone plein.
    """
    niche = affectation.niche
    if niche:
        connues = charger_niches(contexte.parametres.fichier_niches).niches
        if niche.strip() not in connues:
            raise ErreurAffectation(
                "affectation.invalide",
                f"niche inconnue : {niche!r} (connues : {', '.join(sorted(connues))})",
            )
    affectation = replace(
        affectation, niche=affectation.niche or None, modele=affectation.modele or None
    )
    return registre_affectations(contexte).affecter(affectation, remplacer).vers_dict()


def retirer_affectation(contexte: Contexte, compte: str) -> dict[str, Any]:
    """Retire le compte de son telephone ; son etat au depot reste intact.

    Raises:
        ErreurAffectation: `affectation.inconnue` si le compte n'est affecte nulle part.
    """
    return registre_affectations(contexte).retirer(compte).vers_dict()
