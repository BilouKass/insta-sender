"""Depot des etats de compte : une interface, une implementation par fichiers JSON.

Decision Q13 : la persistance vit derriere une interface depot, et SQLite en
sera une implementation quand l'organisateur existera. En attendant, un fichier
JSON par compte suffit au demonstrateur et aux tests, et fixe deja ce qui doit
etre enregistre.

Pourquoi enregistrer plutot que recalculer depuis la graine : le profil est
reconstructible tant que les lois de population ne changent pas. Le jour ou on
les change dans le fichier de regles, recalculer changerait la personnalite de
toute la flotte le meme jour, ce qui est exactement le motif qu'on veut eviter.
Un profil enregistre ne bouge plus.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Protocol

from insta_sender.compte.etat import EtatCompte, nouvel_etat
from insta_sender.configuration.fichiers import ErreurPersistance, ecrire_atomiquement
from insta_sender.scenario.schema import ReglesWarmup


class DepotComptes(Protocol):
    """Ce que l'organisateur attend d'un depot, quelle que soit l'implementation."""

    def charger(self, identifiant: str) -> EtatCompte | None:
        """L'etat enregistre du compte, ou None s'il n'a jamais ete enregistre."""
        ...

    def enregistrer(self, etat: EtatCompte) -> None:
        """Ecrit l'etat, en remplacant le precedent."""
        ...

    def identifiants(self) -> list[str]:
        """Les comptes enregistres, tries."""
        ...


class DepotFichiers:
    """Un fichier JSON par compte, dans un dossier.

    L'ecriture passe par un fichier temporaire puis un remplacement atomique :
    une coupure pendant l'ecriture laisse l'ancien etat intact plutot qu'un
    fichier a moitie ecrit.
    """

    def __init__(self, dossier: str | Path) -> None:
        self.dossier = Path(dossier)
        self.dossier.mkdir(parents=True, exist_ok=True)

    def _chemin(self, identifiant: str) -> Path:
        if not identifiant or any(caractere in identifiant for caractere in '/\\:*?"<>|'):
            raise ValueError(
                f"identifiant de compte impropre a un nom de fichier : {identifiant!r}"
            )
        return self.dossier / f"{identifiant}.json"

    def charger(self, identifiant: str) -> EtatCompte | None:
        """Relit le fichier du compte, ou None s'il n'existe pas."""
        chemin = self._chemin(identifiant)
        if not chemin.exists():
            return None
        try:
            return EtatCompte.depuis_dict(json.loads(chemin.read_text(encoding="utf-8")))
        except (ValueError, KeyError, TypeError, AttributeError) as erreur:
            raise ErreurPersistance(chemin, erreur) from erreur

    def enregistrer(self, etat: EtatCompte) -> None:
        """Ecrit l'etat du compte, atomiquement."""
        chemin = self._chemin(etat.identifiant)
        ecrire_atomiquement(chemin, json.dumps(etat.vers_dict(), ensure_ascii=False, indent=2))

    def identifiants(self) -> list[str]:
        """Les comptes enregistres, tries par nom."""
        return sorted(chemin.stem for chemin in self.dossier.glob("*.json"))


def charger_ou_creer(depot: DepotComptes, regles: ReglesWarmup, identifiant: str) -> EtatCompte:
    """L'etat enregistre du compte, ou un etat neuf s'il n'en a pas. Ne l'enregistre pas."""
    etat = depot.charger(identifiant)
    return etat if etat is not None else nouvel_etat(regles, identifiant)
