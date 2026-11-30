"""Depot des etats de compte dans SQLite, derriere la meme interface que le depot JSON.

Decision Q13 : l'organisateur lira et ecrira les comptes autour de chaque
journee, et plusieurs processus pourront le faire ; SQLite en mode WAL tient ce
role sans serveur. Chaque enregistrement est une transaction : une coupure
laisse l'etat precedent intact, comme le remplacement atomique du depot JSON.

La forme enregistree est celle de `EtatCompte.vers_dict`, eclatee dans les
tables de `migrations.py` : la ligne du compte porte le profil, l'humeur et les
publications a consulter en JSON ; les historiques et les quotas sont des lignes.
Le depot ne connait pas les regles : un compte se relit tel qu'il a ete ecrit.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from insta_sender.compte.etat import EtatCompte
from insta_sender.persistance import migrations

CLE_MINUTES = "minutes_par_jour"
"""La cle de `tirage_historique` qui porte `EtatCompte.historique_minutes`."""
CLE_SESSIONS = "nb_sessions_jour"
"""La cle de `tirage_historique` qui porte `EtatCompte.historique_sessions`."""


class DepotSqlite:
    """Un fichier SQLite pour tous les comptes. Satisfait `DepotComptes`."""

    def __init__(self, chemin: str | Path) -> None:
        self.chemin = Path(chemin)
        self.chemin.parent.mkdir(parents=True, exist_ok=True)
        self._connexion = sqlite3.connect(self.chemin)
        self._connexion.row_factory = sqlite3.Row
        self._connexion.execute("PRAGMA journal_mode = WAL")
        self._connexion.execute("PRAGMA synchronous = NORMAL")
        self._connexion.execute("PRAGMA foreign_keys = ON")
        self.version = migrations.appliquer(self._connexion)

    def fermer(self) -> None:
        """Ferme la connexion. Le depot n'est plus utilisable ensuite."""
        self._connexion.close()

    def __enter__(self) -> DepotSqlite:
        return self

    def __exit__(self, *_: object) -> None:
        self.fermer()

    @contextmanager
    def _transaction(self) -> Iterator[sqlite3.Connection]:
        with self._connexion:
            yield self._connexion

    # -- lecture ------------------------------------------------------------

    def charger(self, identifiant: str) -> EtatCompte | None:
        """L'etat enregistre du compte, ou None s'il n'a jamais ete enregistre."""
        c = self._connexion
        ligne = c.execute(
            "SELECT * FROM compte WHERE identifiant = ?", (identifiant,)
        ).fetchone()
        if ligne is None:
            return None
        horodatages: dict[str, list[float]] = {}
        for quota, instant in c.execute(
            "SELECT quota, horodatage FROM quota_consomme WHERE compte = ? "
            "ORDER BY quota, rang",
            (identifiant,),
        ):
            horodatages.setdefault(quota, []).append(float(instant))
        donnees: dict[str, Any] = {
            "identifiant": ligne["identifiant"],
            "graine": int(ligne["graine"]),
            "profil": json.loads(ligne["profil"]),
            "humeur": json.loads(ligne["humeur"]),
            "historique_minutes": [
                float(valeur)
                for (valeur,) in c.execute(
                    "SELECT valeur FROM tirage_historique WHERE compte = ? AND cle = ? "
                    "ORDER BY rang",
                    (identifiant, CLE_MINUTES),
                )
            ],
            "quotas": {
                "horodatages": horodatages,
                "plafonds": {
                    f"{quota}:{tranche}": int(plafond)
                    for quota, tranche, plafond in c.execute(
                        "SELECT quota, tranche, plafond FROM quota_plafond WHERE compte = ?",
                        (identifiant,),
                    )
                },
                "reprises": {
                    action: float(instant)
                    for action, instant in c.execute(
                        "SELECT action, horodatage FROM quota_reprise WHERE compte = ?",
                        (identifiant,),
                    )
                },
            },
            "historique_sessions": [
                int(valeur)
                for (valeur,) in c.execute(
                    "SELECT valeur FROM tirage_historique WHERE compte = ? AND cle = ? "
                    "ORDER BY rang",
                    (identifiant, CLE_SESSIONS),
                )
            ],
            "dernier_jour": ligne["dernier_jour"],
            "derniere_date": ligne["derniere_date"],
            "signature_publications": ligne["signature_publications"],
            "stats_a_consulter": json.loads(ligne["stats_a_consulter"]),
            "style_geste": json.loads(ligne["style_geste"]) if ligne["style_geste"] else None,
        }
        donnees.update(json.loads(ligne["historiques_vecteurs"]))
        return EtatCompte.depuis_dict(donnees)

    def identifiants(self) -> list[str]:
        """Les comptes enregistres, tries."""
        return [
            str(identifiant)
            for (identifiant,) in self._connexion.execute(
                "SELECT identifiant FROM compte ORDER BY identifiant"
            )
        ]

    # -- ecriture -----------------------------------------------------------

    def enregistrer(self, etat: EtatCompte) -> None:
        """Ecrit l'etat, en remplacant le precedent, dans une seule transaction."""
        donnees = etat.vers_dict()
        identifiant = donnees["identifiant"]
        quotas = donnees["quotas"]
        with self._transaction() as c:
            c.execute("DELETE FROM compte WHERE identifiant = ?", (identifiant,))
            c.execute(
                "INSERT INTO compte (identifiant, graine, profil, humeur, dernier_jour, "
                "derniere_date, signature_publications, stats_a_consulter, "
                "historiques_vecteurs, enregistre_le, style_geste) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    identifiant,
                    str(donnees["graine"]),
                    json.dumps(donnees["profil"], ensure_ascii=False),
                    json.dumps(donnees["humeur"], ensure_ascii=False),
                    donnees["dernier_jour"],
                    donnees["derniere_date"],
                    donnees["signature_publications"],
                    json.dumps(donnees["stats_a_consulter"], ensure_ascii=False),
                    json.dumps(
                        {
                            "historique_repartition_follows": donnees[
                                "historique_repartition_follows"
                            ],
                            # Depuis le 2026-11-14 : relu avec le reste, sans migration.
                            "recherches_recentes": donnees["recherches_recentes"],
                            # Depuis le 2026-11-30, de meme.
                            "actions_uniques_faites": donnees["actions_uniques_faites"],
                        },
                        ensure_ascii=False,
                    ),
                    datetime.now(UTC).isoformat(timespec="seconds"),
                    None
                    if donnees["style_geste"] is None
                    else json.dumps(donnees["style_geste"], ensure_ascii=False),
                ),
            )
            c.executemany(
                "INSERT INTO tirage_historique (compte, cle, rang, valeur) VALUES (?, ?, ?, ?)",
                [
                    (identifiant, CLE_MINUTES, rang, valeur)
                    for rang, valeur in enumerate(donnees["historique_minutes"])
                ]
                + [
                    (identifiant, CLE_SESSIONS, rang, float(valeur))
                    for rang, valeur in enumerate(donnees["historique_sessions"])
                ],
            )
            c.executemany(
                "INSERT INTO quota_consomme (compte, quota, rang, horodatage) "
                "VALUES (?, ?, ?, ?)",
                [
                    (identifiant, quota, rang, instant)
                    for quota, instants in quotas["horodatages"].items()
                    for rang, instant in enumerate(instants)
                ],
            )
            c.executemany(
                "INSERT INTO quota_plafond (compte, quota, tranche, plafond) "
                "VALUES (?, ?, ?, ?)",
                [
                    (identifiant, *_quota_tranche(cle), plafond)
                    for cle, plafond in quotas["plafonds"].items()
                ],
            )
            c.executemany(
                "INSERT INTO quota_reprise (compte, action, horodatage) VALUES (?, ?, ?)",
                [
                    (identifiant, action, instant)
                    for action, instant in quotas["reprises"].items()
                ],
            )


def _quota_tranche(cle: str) -> tuple[str, int]:
    """Decoupe la cle `quota:tranche` de la forme JSON des plafonds."""
    quota, _, tranche = cle.rpartition(":")
    return quota, int(tranche)
