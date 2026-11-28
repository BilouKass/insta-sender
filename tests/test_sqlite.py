"""Le depot SQLite : meme contrat que le depot JSON, migrations, transactions.

La propriete centrale est celle de `test_persistance.py` : un compte repris depuis
le depot deroule la meme suite qu'un compte simule d'une traite.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

from insta_sender.compte.etat import nouvel_etat
from insta_sender.configuration.parametres import Parametres
from insta_sender.interface.cli import ouvrir_depot
from insta_sender.persistance import migrations
from insta_sender.persistance.sqlite import DepotSqlite
from insta_sender.scenario.schema import ReglesWarmup
from tests.test_persistance import COMPTE, STYLE, _derouler


def test_un_compte_repris_depuis_sqlite_deroule_la_meme_suite(
    regles: ReglesWarmup, tmp_path: Path
) -> None:
    continu = _derouler(regles, nouvel_etat(regles, COMPTE), range(1, 21))

    with DepotSqlite(tmp_path / "insta.sqlite3") as depot:
        etat = nouvel_etat(regles, COMPTE)
        premiere_moitie = _derouler(regles, etat, range(1, 11))
        depot.enregistrer(etat)
    with DepotSqlite(tmp_path / "insta.sqlite3") as depot:
        repris = depot.charger(COMPTE)
    assert repris is not None and repris is not etat
    seconde_moitie = _derouler(regles, repris, range(11, 21))

    assert premiere_moitie + seconde_moitie == continu


def test_l_etat_fait_l_aller_retour_sans_perte(regles: ReglesWarmup, tmp_path: Path) -> None:
    etat = nouvel_etat(regles, COMPTE)
    _derouler(regles, etat, range(1, 8))
    assert etat.quotas.horodatages and etat.quotas.plafonds, "le test doit porter des quotas"
    with DepotSqlite(tmp_path / "b.sqlite3") as depot:
        depot.enregistrer(etat)
        relu = depot.charger(COMPTE)
    assert relu is not None
    assert relu.vers_dict() == etat.vers_dict()


def test_le_style_de_la_main_passe_par_sqlite(regles: ReglesWarmup, tmp_path: Path) -> None:
    etat = nouvel_etat(regles, COMPTE)
    with DepotSqlite(tmp_path / "s.sqlite3") as depot:
        depot.enregistrer(etat)
        relu_sans = depot.charger(COMPTE)
        etat.style_geste = dict(STYLE)
        depot.enregistrer(etat)
        relu = depot.charger(COMPTE)
    assert relu_sans is not None and relu_sans.style_geste is None
    assert relu is not None and relu.style_geste == STYLE
    assert relu.vers_dict() == etat.vers_dict()


def test_les_migrations_s_appliquent_une_fois(tmp_path: Path) -> None:
    chemin = tmp_path / "m.sqlite3"
    with DepotSqlite(chemin) as depot:
        assert depot.version == migrations.MIGRATIONS[-1][0]
    with DepotSqlite(chemin) as depot:
        assert depot.version == migrations.MIGRATIONS[-1][0]
    with sqlite3.connect(chemin) as brut:
        versions = [v for (v,) in brut.execute("SELECT version FROM version_schema")]
        assert versions == [numero for numero, _ in migrations.MIGRATIONS]
        assert brut.execute("PRAGMA journal_mode").fetchone()[0] == "wal"


def test_enregistrer_deux_fois_remplace_sans_orphelin(
    regles: ReglesWarmup, tmp_path: Path
) -> None:
    etat = nouvel_etat(regles, COMPTE)
    _derouler(regles, etat, range(1, 4))
    with DepotSqlite(tmp_path / "d.sqlite3") as depot:
        depot.enregistrer(etat)
        _derouler(regles, etat, range(4, 6))
        depot.enregistrer(etat)
        assert depot.identifiants() == [COMPTE]
        assert depot.charger("inconnu") is None
        relu = depot.charger(COMPTE)
    assert relu is not None and relu.dernier_jour == 5
    with sqlite3.connect(tmp_path / "d.sqlite3") as brut:
        (lignes,) = brut.execute("SELECT COUNT(*) FROM tirage_historique").fetchone()
        assert lignes == len(etat.historique_minutes) + len(etat.historique_sessions)
        (consommations,) = brut.execute("SELECT COUNT(*) FROM quota_consomme").fetchone()
        assert consommations == sum(len(i) for i in etat.quotas.horodatages.values())


def test_plusieurs_comptes_tries(regles: ReglesWarmup, tmp_path: Path) -> None:
    with DepotSqlite(tmp_path / "t.sqlite3") as depot:
        for nom in ("zoe", "anna", "max"):
            depot.enregistrer(nouvel_etat(regles, nom))
        assert depot.identifiants() == ["anna", "max", "zoe"]


def test_les_parametres_choisissent_le_depot(tmp_path: Path) -> None:
    parametres = Parametres(_env_file=None, dossier_donnees=tmp_path, depot="sqlite")  # type: ignore[call-arg]
    depot = ouvrir_depot(parametres)
    assert isinstance(depot, DepotSqlite)
    assert depot.chemin == tmp_path / "insta.sqlite3"
    depot.fermer()
