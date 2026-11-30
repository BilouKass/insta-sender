"""Mesure : chaque compte se distingue-t-il des autres, et ses journees se suivent-elles ?

    uv run python outils/mesure_variabilite.py
    uv run python outils/mesure_variabilite.py --comptes 100 --jours 12-60
    uv run python outils/mesure_variabilite.py --profil prudent

Simule une flotte sur des jours consecutifs, par defaut en maintien ou le regime
est stable, puis imprime pour chaque metrique journaliere :

    ICC    part de la variance due au compte. Proche de 0 : comptes interchangeables.
    r1     correlation d'une journee avec la veille, dans un compte. Negative : alternance.
    r7     correlation avec le meme jour de la semaine precedente, dans un compte.
    sync   correlation moyenne entre deux comptes, leur rythme de semaine retire.
           Haute : la flotte bouge en bloc pour une autre raison que la semaine.
    brute  la meme sans retirer le rythme de semaine : un repos partage le
           week-end la fait monter, et c'est normal.

puis la part des journees qu'on rattache au bon compte, face au hasard, et la
part des comptes dont le jour de rupture tombe le week-end.

Chaque compte tient sa personnalite de son identifiant : rien d'autre a passer.
Les definitions sont dans insta_sender/simulation/variabilite.py, les cibles
dans tests/test_variabilite.py. Les comptes sont simules en parallele, un
processus par compte au plus.
"""

from __future__ import annotations

import argparse
import os
from concurrent.futures import ProcessPoolExecutor
from datetime import date
from pathlib import Path

import numpy as np

from insta_sender.compte.etat import nouvel_etat
from insta_sender.interface.operations.simulation import DemandeSimulation
from insta_sender.scenario.chargeur import charger_regles
from insta_sender.scenario.schema import ReglesWarmup
from insta_sender.simulation.variabilite import (
    METRIQUES,
    METRIQUES_HORAIRES,
    Flotte,
    Tableau,
    bilan,
    identification,
    jours_semaine,
    mesurer_partage_telephone,
    metriques_compte,
)

FICHIER_REGLES = Path(__file__).resolve().parent.parent / "regles" / "warmup_client.yaml"

# Regles chargees une seule fois par processus, et par profil.
_REGLES: dict[str | None, ReglesWarmup] = {}

Tache = tuple[str | None, str, int, int, str]


def _regles(profil: str | None) -> ReglesWarmup:
    if profil not in _REGLES:
        _REGLES[profil] = charger_regles(FICHIER_REGLES, profil=profil)
    return _REGLES[profil]


def _mesurer_compte(tache: Tache) -> Tableau:
    """Execute dans un processus fils : ne recoit que des valeurs simples."""
    profil, identifiant, premier, dernier, debut = tache
    return metriques_compte(
        _regles(profil), identifiant, range(premier, dernier + 1), date.fromisoformat(debut)
    )


def lire_jours(texte: str) -> range:
    """Lit une plage 'premier-dernier' d'au moins huit jours consecutifs, pour avoir r7."""
    premier, _, dernier = texte.partition("-")
    plage = range(int(premier), int(dernier) + 1)
    if len(plage) < 8:
        raise argparse.ArgumentTypeError("au moins 8 jours consecutifs, ex : 12-41")
    return plage


def afficher(flotte: Flotte, entete: str, part_week_end: float) -> None:
    """Imprime le tableau des mesures, puis l'identification et le jour de rupture."""
    print(entete)
    print()
    print(f"{'metrique':<26}{'moyenne':>9}{'ICC':>8}{'r1':>8}{'r7':>8}{'sync':>8}{'brute':>8}")
    for ligne in bilan(flotte):
        print(
            f"{ligne.metrique:<26}{ligne.moyenne:>9.2f}{ligne.icc:>8.3f}"
            f"{ligne.autocorrelation_jour:>8.3f}{ligne.autocorrelation_semaine:>8.3f}"
            f"{ligne.synchronie:>8.3f}{ligne.synchronie_brute:>8.3f}"
        )

    sans_horaires = [nom for nom in METRIQUES if nom not in METRIQUES_HORAIRES]
    print()
    print("Identification : profil appris sur la 1re moitie des jours, reconnu sur la 2de")
    print(
        f"  toutes les metriques   {100 * identification(flotte):5.1f} %"
        f"   (hasard {100 / len(flotte.comptes):.1f} %)"
    )
    print(f"  sans les horaires      {100 * identification(flotte, sans_horaires):5.1f} %")
    print()
    print(f"Jour de rupture le week-end : {100 * part_week_end:.0f} % des comptes")
    print(
        f"Repere : sans aucune memoire, r1 et r7 valent environ {-1 / len(flotte.jours):.2f},"
        " biais du centrage sur chaque compte."
    )


DEBUT_DEFAUT: str = DemandeSimulation.model_fields["debut"].default
"""La date du jour 0 par defaut, celle de `insta simuler` : une seule source."""


def principal() -> None:
    """Point d'entree en ligne de commande."""
    analyseur = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    analyseur.add_argument(
        "--comptes", type=int, default=60, help="taille de la flotte simulee"
    )
    analyseur.add_argument(
        "--jours",
        type=lire_jours,
        default="12-41",
        help="intervalle de jours, au moins 8 consecutifs, ex : 12-41",
    )
    analyseur.add_argument("--debut", default=DEBUT_DEFAUT, help="date du jour 0")
    analyseur.add_argument("--profil", default=None, help="profil de surcharge des regles")
    analyseur.add_argument(
        "--processus",
        type=int,
        default=min(8, os.cpu_count() or 1),
        help="comptes simules en parallele ; par defaut, 8 au plus selon les coeurs",
    )
    analyseur.add_argument(
        "--comptes-par-telephone",
        type=int,
        default=0,
        help="repartit la flotte sur des iPhones de K comptes et mesure ce que le partage"
        " change aux horaires (synchronie, ICC, decalages, abandons) ; 0 : rien",
    )
    arguments = analyseur.parse_args()

    jours: range = arguments.jours
    debut = date.fromisoformat(arguments.debut)
    identifiants = [f"compte_us_{rang:04d}" for rang in range(arguments.comptes)]
    taches: list[Tache] = [
        (arguments.profil, identifiant, jours.start, jours.stop - 1, arguments.debut)
        for identifiant in identifiants
    ]
    with ProcessPoolExecutor(max_workers=arguments.processus) as executeur:
        matrices = list(executeur.map(_mesurer_compte, taches))

    regles = _regles(arguments.profil)
    au_week_end = sum(
        set(nouvel_etat(regles, identifiant).profil.jour_rupture) <= {5, 6}
        for identifiant in identifiants
    )
    flotte = Flotte(
        tuple(identifiants), tuple(jours), np.stack(matrices), jours_semaine(jours, debut)
    )
    afficher(
        flotte,
        f"Flotte : {len(identifiants)} comptes, jours {jours.start} a {jours.stop - 1},"
        f" profil {arguments.profil or 'aucun'}",
        au_week_end / len(identifiants),
    )
    if arguments.comptes_par_telephone > 0:
        afficher_partage(regles, identifiants, jours, debut, arguments.comptes_par_telephone)


def afficher_partage(
    regles: ReglesWarmup,
    identifiants: list[str],
    jours: range,
    debut: date,
    par_telephone: int,
) -> None:
    """Repartit les comptes sur des iPhones et imprime ce que le partage change."""
    telephones = [
        identifiants[rang : rang + par_telephone]
        for rang in range(0, len(identifiants), par_telephone)
    ]
    telephones = [comptes for comptes in telephones if len(comptes) >= 2]
    print(
        f"\nPartage d'un iPhone : {len(telephones)} telephones de {par_telephone} comptes"
        " (heure de la 1re session, tiree puis jouee)"
    )
    print(
        f"{'':<4}{'sync tiree':>11}{'jouee':>8}{'ICC tiree':>11}{'jouee':>8}"
        f"{'decalees':>10}{'decalage':>10}{'abandons':>10}"
    )
    bilans = [
        mesurer_partage_telephone(regles, comptes, jours, debut) for comptes in telephones
    ]
    for rang, b in enumerate(bilans):
        print(
            f"{rang:<4}{b.synchronie_tiree:>11.3f}{b.synchronie_jouee:>8.3f}"
            f"{b.icc_tiree:>11.3f}{b.icc_jouee:>8.3f}{b.part_decalees:>10.1%}"
            f"{b.decalage_moyen_min:>8.1f} m{b.part_abandonnees:>10.1%}"
        )
    print(
        f"{'moy':<4}"
        f"{np.mean([b.synchronie_tiree for b in bilans]):>11.3f}"
        f"{np.mean([b.synchronie_jouee for b in bilans]):>8.3f}"
        f"{np.mean([b.icc_tiree for b in bilans]):>11.3f}"
        f"{np.mean([b.icc_jouee for b in bilans]):>8.3f}"
        f"{np.mean([b.part_decalees for b in bilans]):>10.1%}"
        f"{np.mean([b.decalage_moyen_min for b in bilans]):>8.1f} m"
        f"{np.mean([b.part_abandonnees for b in bilans]):>10.1%}"
    )
    print(
        "Repere : la synchronie et l'ICC joues doivent rester ceux tires ; l'ICC d'un"
        " seul telephone est bruite (peu de comptes), leur moyenne rejoint celui de la"
        " flotte."
    )


if __name__ == "__main__":
    principal()
