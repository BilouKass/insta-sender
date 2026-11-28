"""Les migrations du depot SQLite : des scripts SQL numerotes, appliques une fois chacun.

Decision Q13 et `stack.md` : des fichiers SQL numerotes et une table
`version_schema`, zero dependance. Les scripts vivent ici plutot que dans des
fichiers a part pour que le paquet installe les embarque sans configuration de
construction. Une migration ne se modifie jamais apres avoir ete appliquee
quelque part : on en ajoute une nouvelle.

Le schema reprend celui de `conception/specifications.md` section 3, avec les
trois retouches que l'etat de compte impose : le profil et l'humeur dans la ligne
du compte, une ligne par consommation de quota avec les plafonds tires et les
reprises, et l'historique des tirages a part, une ligne par jour et par cle.
"""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime

MIGRATIONS: list[tuple[int, str]] = [
    (
        1,
        """
        CREATE TABLE version_schema (
            version     INTEGER NOT NULL,
            applique_le TEXT    NOT NULL
        );

        CREATE TABLE compte (
            identifiant            TEXT PRIMARY KEY,
            graine                 TEXT NOT NULL,   -- entier decimal, trop large pour INTEGER
            profil                 TEXT NOT NULL,   -- JSON : facteurs, bruits, jour_rupture
            humeur                 TEXT NOT NULL,   -- JSON : facteur -> valeur
            dernier_jour           INTEGER,
            derniere_date          TEXT,            -- AAAA-MM-JJ, heure locale du compte
            signature_publications TEXT,
            stats_a_consulter      TEXT NOT NULL,   -- JSON : liste de publications a consulter
            historiques_vecteurs   TEXT NOT NULL,   -- JSON : repartition_follows -> [[parts]]
            enregistre_le          TEXT NOT NULL    -- ISO 8601 UTC
        );

        -- Projection de EtatCompte.historique_minutes et des historiques a venir :
        -- une ligne par jour et par cle, rang croissant du plus ancien au plus recent.
        CREATE TABLE tirage_historique (
            compte TEXT    NOT NULL REFERENCES compte(identifiant) ON DELETE CASCADE,
            cle    TEXT    NOT NULL,
            rang   INTEGER NOT NULL,
            valeur REAL    NOT NULL,
            PRIMARY KEY (compte, cle, rang)
        );

        -- Une ligne par consommation, comme HistoriqueQuotas.horodatages.
        CREATE TABLE quota_consomme (
            compte     TEXT    NOT NULL REFERENCES compte(identifiant) ON DELETE CASCADE,
            quota      TEXT    NOT NULL,
            rang       INTEGER NOT NULL,
            horodatage REAL    NOT NULL,            -- minutes depuis le jour 0
            PRIMARY KEY (compte, quota, rang)
        );

        -- Plafond tire par quota et par tranche de fenetre, HistoriqueQuotas.plafonds.
        CREATE TABLE quota_plafond (
            compte  TEXT    NOT NULL REFERENCES compte(identifiant) ON DELETE CASCADE,
            quota   TEXT    NOT NULL,
            tranche INTEGER NOT NULL,
            plafond INTEGER NOT NULL,
            PRIMARY KEY (compte, quota, tranche)
        );

        -- Instant de reprise d'une action a delai, HistoriqueQuotas.reprises.
        CREATE TABLE quota_reprise (
            compte     TEXT NOT NULL REFERENCES compte(identifiant) ON DELETE CASCADE,
            action     TEXT NOT NULL,
            horodatage REAL NOT NULL,
            PRIMARY KEY (compte, action)
        );
        """,
    ),
    (
        2,
        """
        -- 2026-11-12 : le style de la main du compte, persiste comme le profil.
        ALTER TABLE compte ADD COLUMN style_geste TEXT;  -- JSON, NULL avant la 1re session
        """,
    ),
]


def version_courante(connexion: sqlite3.Connection) -> int:
    """La derniere migration appliquee, 0 sur une base vierge."""
    existe = connexion.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'version_schema'"
    ).fetchone()
    if existe is None:
        return 0
    ligne = connexion.execute("SELECT MAX(version) FROM version_schema").fetchone()
    return int(ligne[0] or 0)


def appliquer(connexion: sqlite3.Connection) -> int:
    """Applique les migrations manquantes, chacune dans sa transaction. Rend la version."""
    version = version_courante(connexion)
    for numero, script in MIGRATIONS:
        if numero <= version:
            continue
        with connexion:
            connexion.executescript(script)
            connexion.execute(
                "INSERT INTO version_schema (version, applique_le) VALUES (?, ?)",
                (numero, datetime.now(UTC).isoformat(timespec="seconds")),
            )
        version = numero
    return version
