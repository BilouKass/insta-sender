"""Les comptes du depot : liste et etat complet."""

from __future__ import annotations

from typing import Any

from insta_sender.interface.operations.contexte import Contexte
from insta_sender.interface.operations.erreurs import ErreurOperation


def lister_comptes(contexte: Contexte) -> list[dict[str, Any]]:
    """Les comptes du depot, avec leur dernier jour vecu."""
    lignes: list[dict[str, Any]] = []
    for identifiant in contexte.depot.identifiants():
        etat = contexte.depot.charger(identifiant)
        if etat is None:
            continue
        lignes.append(
            {
                "identifiant": identifiant,
                "dernier_jour": etat.dernier_jour,
                "derniere_date": etat.derniere_date.isoformat() if etat.derniere_date else None,
                "jour_rupture": list(etat.profil.jour_rupture),
            }
        )
    return lignes


def etat_compte(contexte: Contexte, identifiant: str) -> dict[str, Any]:
    """L'etat complet d'un compte, tel que le depot l'enregistre.

    Raises:
        ErreurOperation: `compte.inconnu` si le depot n'a pas ce compte.
    """
    etat = contexte.depot.charger(identifiant)
    if etat is None:
        raise ErreurOperation("compte.inconnu", f"aucun compte {identifiant!r} dans le depot")
    return etat.vers_dict()
