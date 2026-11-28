"""Le contexte d'une operation : les parametres lus et le depot ouvert."""

from __future__ import annotations

from dataclasses import dataclass

from insta_sender.configuration.journalisation import configurer_journal, journal
from insta_sender.configuration.parametres import Parametres, charger_parametres
from insta_sender.persistance.depot import DepotComptes, DepotFichiers

_journal = journal("interface.operations")


@dataclass
class Contexte:
    """Ce dont une operation dispose : les parametres et le depot des comptes."""

    parametres: Parametres
    depot: DepotComptes


def ouvrir_depot(parametres: Parametres) -> DepotComptes:
    """Le depot que les parametres designent : un JSON par compte, ou SQLite."""
    if parametres.depot == "sqlite":
        from insta_sender.persistance.sqlite import DepotSqlite

        return DepotSqlite(parametres.base_sqlite)
    return DepotFichiers(parametres.dossier_comptes)


def construire_contexte() -> Contexte:
    """Lit l'environnement, configure le journal, ouvre le depot."""
    parametres = charger_parametres()
    configurer_journal(parametres.niveau_journal)
    depot = ouvrir_depot(parametres)
    _journal.info(
        "operation.contexte", depot=parametres.depot, donnees=str(parametres.dossier_donnees)
    )
    return Contexte(parametres, depot)
