"""Plusieurs organisateurs sur un meme registre : de vrais processus, lances ensemble.

Un organisateur tourne par telephone et tous partagent `registre_derivation.json`.
Avant le 2026-12-19 chacun gardait sa copie en memoire et reecrivait le fichier en
entier : les reservations des autres disparaissaient.
"""

from __future__ import annotations

import multiprocessing
import os
from collections.abc import Callable
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import pytest

from insta_sender.configuration.verrou import ErreurVerrou, verrouiller
from insta_sender.contenu.bibliotheque import Bibliotheque, Source, bibliotheque_fictive
from insta_sender.contenu.moulinette import ErreurMoulinette, MoulinetteSimulee
from insta_sender.contenu.publicateur import IssuePublication, ResultatPublication
from insta_sender.contenu.registre import EntreeRegistre, RegistreFichier, ReleveStats
from insta_sender.contenu.source import SourceBibliotheque
from insta_sender.interface.operations.erreurs import traduire_erreur
from insta_sender.scenario.schema import ReglesWarmup, TypePublication

MODELE = "ava"
DEBUT = date(2026, 12, 19)
PROCESSUS = 8
JOURS = 6
CHANGEMENTS = 15
ATTENTE_S = 120
"""Large : le demarrage d'un processus importe tout le paquet."""

# `spawn` partout : des processus neufs, comme de vrais organisateurs, et le seul
# mode qui existe aussi sous Windows.
_CONTEXTE = multiprocessing.get_context("spawn")


def _entree(source: str, compte: str, jour: date = DEBUT) -> EntreeRegistre:
    return EntreeRegistre(source, MODELE, compte, TypePublication.POST, jour)


def _lancer(cible: Callable[..., None], arguments: list[tuple[Any, ...]]) -> None:
    """Lance un processus par jeu d'arguments ; tous doivent finir sans erreur."""
    processus = [_CONTEXTE.Process(target=cible, args=a) for a in arguments]
    try:
        for p in processus:
            p.start()
        for p in processus:
            p.join(ATTENTE_S)
        assert [p.exitcode for p in processus] == [0] * len(processus)
    finally:
        for p in processus:
            if p.is_alive():
                p.kill()


def _ecrire_beaucoup(chemin: Path, compte: str, depart: Any) -> None:
    registre = RegistreFichier(chemin)
    depart.wait(ATTENTE_S)
    for rang in range(CHANGEMENTS):
        source = f"{MODELE}/post/{rang}"
        registre.reserver(_entree(source, compte))
        registre.conclure(source, compte, ResultatPublication(IssuePublication.REUSSIE))
        registre.noter_releve(source, compte, ReleveStats(DEBUT, vues=rang))
    registre.reserver(_entree(f"{MODELE}/post/liberee", compte))
    registre.liberer(f"{MODELE}/post/liberee", compte)


def test_aucun_changement_ne_se_perd_entre_processus(tmp_path: Path) -> None:
    chemin = tmp_path / "registre.json"
    depart = _CONTEXTE.Barrier(PROCESSUS)
    _lancer(_ecrire_beaucoup, [(chemin, f"c{n}", depart) for n in range(PROCESSUS)])

    entrees = RegistreFichier(chemin).entrees()
    assert {(e.compte, e.source) for e in entrees} == {
        (f"c{n}", f"{MODELE}/post/{rang}")
        for n in range(PROCESSUS)
        for rang in range(CHANGEMENTS)
    }
    assert len(entrees) == PROCESSUS * CHANGEMENTS
    assert all(e.issue is IssuePublication.REUSSIE and len(e.releves) == 1 for e in entrees)


def _proposer_chaque_jour(
    chemin: Path, compte: str, regles: ReglesWarmup, depart: Any, recues: Any
) -> None:
    assert regles.publication is not None
    choix = SourceBibliotheque(
        bibliotheque_fictive(MODELE, regles.publication.types, PROCESSUS),
        RegistreFichier(chemin),
        MoulinetteSimulee(),
        regles.publication.sources,
    )
    for numero in range(JOURS):
        jour = DEBUT + timedelta(days=numero)
        # Tous repartent ensemble chaque jour : c'est la que deux choix se croisent.
        depart.wait(ATTENTE_S)
        media = choix.proposer(compte, MODELE, TypePublication.POST, jour)
        recues.put((compte, jour, media.source.identifiant if media else None))


def test_jamais_la_meme_source_le_meme_jour_entre_processus(
    tmp_path: Path, regles: ReglesWarmup
) -> None:
    """Autant de sources que de comptes : chacun en a une, et jamais celle d'un autre."""
    chemin = tmp_path / "registre.json"
    with _CONTEXTE.Manager() as gestionnaire:
        depart, recues = _CONTEXTE.Barrier(PROCESSUS), gestionnaire.Queue()
        _lancer(
            _proposer_chaque_jour,
            [(chemin, f"c{n}", regles, depart, recues) for n in range(PROCESSUS)],
        )
        tirages = [recues.get_nowait() for _ in range(PROCESSUS * JOURS)]

    assert all(source is not None for _, _, source in tirages)
    assert len({(jour, source) for _, jour, source in tirages}) == len(tirages)
    assert len({(compte, source) for compte, _, source in tirages}) == len(tirages)
    entrees = RegistreFichier(chemin).entrees()
    assert sorted((e.compte, e.date, e.source) for e in entrees) == sorted(tirages)


class _RegistreLibrePendantLaTransformation:
    """Reserve, depuis un autre registre, pendant que la moulinette travaille."""

    def __init__(self, chemin: Path) -> None:
        self.autre = RegistreFichier(chemin, attente_max_s=0)

    def transformer(self, source: Source, parametres: object) -> tuple[Path, ...]:
        self.autre.reserver(_entree(source.identifiant, "c_autre", DEBUT - timedelta(days=30)))
        if source.identifiant.endswith("casse"):
            raise ErreurMoulinette("abime")
        return source.fichiers


def test_le_verrou_est_libre_pendant_la_transformation(
    tmp_path: Path, regles: ReglesWarmup
) -> None:
    """Une video prend des minutes : les autres telephones ne doivent pas l'attendre."""
    assert regles.publication is not None
    chemin = tmp_path / "registre.json"
    sources = [
        Source(f"{MODELE}/post/{n}", MODELE, TypePublication.POST, (Path("x.jpg"),), n)
        for n in ("0", "1_casse", "2")
    ]
    registre = RegistreFichier(chemin)
    # La rotation part de la derniere recue : la source cassee vient donc en premier.
    registre.reserver(_entree(sources[0].identifiant, "c1", DEBUT - timedelta(days=60)))
    choix = SourceBibliotheque(
        Bibliotheque(sources, regles.publication.types),
        registre,
        _RegistreLibrePendantLaTransformation(chemin),
        regles.publication.sources,
    )
    media = choix.proposer("c1", MODELE, TypePublication.POST, DEBUT)
    assert media is not None and media.source.identifiant == f"{MODELE}/post/2"
    par_compte = {
        compte: [
            e.source.removeprefix(f"{MODELE}/post/")
            for e in registre.entrees()
            if e.compte == compte
        ]
        for compte in ("c1", "c_autre")
    }
    assert par_compte == {"c1": ["0", "2"], "c_autre": ["1_casse", "2"]}


def test_un_registre_ouvert_voit_les_changements_des_autres(tmp_path: Path) -> None:
    chemin = tmp_path / "registre.json"
    premier, second = RegistreFichier(chemin), RegistreFichier(chemin)
    premier.reserver(_entree("ava/post/0", "c1"))
    second.reserver(_entree("ava/post/0", "c2"))
    assert [e.compte for e in premier.entrees()] == ["c1", "c2"]
    assert premier.entrees() == second.entrees() == RegistreFichier(chemin).entrees()


def test_une_transaction_abandonnee_n_ecrit_rien(tmp_path: Path) -> None:
    chemin = tmp_path / "registre.json"
    registre = RegistreFichier(chemin)
    registre.reserver(_entree("ava/post/0", "c1"))
    avant = chemin.read_bytes()
    with pytest.raises(RuntimeError), registre.transaction():
        registre.reserver(_entree("ava/post/1", "c1"))
        raise RuntimeError("arret")
    assert chemin.read_bytes() == avant
    assert len(registre.entrees()) == 1
    registre.reserver(_entree("ava/post/2", "c1"))
    assert [e.source for e in registre.entrees()] == ["ava/post/0", "ava/post/2"]


def test_un_verrou_garde_trop_longtemps_se_dit(tmp_path: Path) -> None:
    registre = RegistreFichier(tmp_path / "registre.json", attente_max_s=0.05)
    with verrouiller(registre.chemin_verrou), pytest.raises(ErreurVerrou) as erreur:
        registre.reserver(_entree("ava/post/0", "c1"))
    echec = traduire_erreur(erreur.value)
    assert echec.erreurs[0]["code"] == "persistance.verrou"
    assert echec.statut_http == 503
    registre.reserver(_entree("ava/post/0", "c1"))
    assert len(registre.entrees()) == 1


def _mourir_avec_le_verrou(chemin: Path) -> None:
    with RegistreFichier(chemin).transaction():
        os._exit(0)


def test_un_processus_mort_rend_le_verrou(tmp_path: Path) -> None:
    chemin = tmp_path / "registre.json"
    _lancer(_mourir_avec_le_verrou, [(chemin,)])
    registre = RegistreFichier(chemin, attente_max_s=0)
    registre.reserver(_entree("ava/post/0", "c1"))
    assert len(registre.entrees()) == 1
