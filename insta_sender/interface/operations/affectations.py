"""Les affectations : quel compte vit sur quel telephone, sous quel pseudo.

Ajoute le 2026-11-12 (sessions reelles par compte, etape B2). Les erreurs du registre
portent deja leur code stable, `affectation.existante` par exemple ; `erreurs` les
traduit.
"""

from __future__ import annotations

from datetime import date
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
    contexte: Contexte,
    compte: str,
    telephone: str,
    pseudo: str,
    fuseau: str = FUSEAU_PAR_DEFAUT,
    debut: date | None = None,
    remplacer: bool = False,
    niche: str | None = None,
    modele: str | None = None,
) -> dict[str, Any]:
    """Place le compte sur un telephone ; son jour 0 est `debut`, aujourd'hui par defaut.

    `niche` est une cle du vocabulaire des niches (`regles/niches.yaml`) ; `modele`, le
    dossier du modele dans la bibliotheque de contenu (`INSTA_BIBLIOTHEQUE`).

    Raises:
        ErreurAffectation: champ impropre ou niche inconnue, compte ou pseudo deja
            affecte, telephone plein.
    """
    if niche:
        connues = charger_niches(contexte.parametres.fichier_niches).niches
        if niche.strip() not in connues:
            raise ErreurAffectation(
                "affectation.invalide",
                f"niche inconnue : {niche!r} (connues : {', '.join(sorted(connues))})",
            )
    affectation = Affectation(
        compte, telephone, pseudo, fuseau, debut or date.today(), niche or None, modele or None
    )
    return registre_affectations(contexte).affecter(affectation, remplacer).vers_dict()


def retirer_affectation(contexte: Contexte, compte: str) -> dict[str, Any]:
    """Retire le compte de son telephone ; son etat au depot reste intact.

    Raises:
        ErreurAffectation: `affectation.inconnue` si le compte n'est affecte nulle part.
    """
    return registre_affectations(contexte).retirer(compte).vers_dict()
