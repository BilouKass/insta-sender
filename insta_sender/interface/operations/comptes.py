"""Les comptes du depot : liste et etat complet."""

from __future__ import annotations

from typing import Any, TypedDict

from insta_sender.interface.operations.contexte import Contexte
from insta_sender.interface.operations.erreurs import ErreurOperation


class LigneCompte(TypedDict):
    """Un compte du depot dans une liste : ou il en est du protocole."""

    identifiant: str
    dernier_jour: int | None
    derniere_date: str | None
    jour_rupture: list[int]


def lister_comptes(contexte: Contexte) -> list[LigneCompte]:
    """Les comptes du depot, avec leur dernier jour vecu."""
    lignes: list[LigneCompte] = []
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

    Reste un `dict` : sa forme est celle de `EtatCompte.vers_dict`, dans le
    paquet `compte`, et la recopier ici en `TypedDict` la ferait deriver.

    Raises:
        ErreurOperation: `compte.inconnu` si le depot n'a pas ce compte.
    """
    etat = contexte.depot.charger(identifiant)
    if etat is None:
        raise ErreurOperation("compte.inconnu", f"aucun compte {identifiant!r} dans le depot")
    return etat.vers_dict()
