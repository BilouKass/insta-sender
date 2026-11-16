"""Les regles reduites aux activites qu'un executant sait jouer.

Chantier du 2026-11-12 (sessions reelles par compte, etape B4). L'executant reel ne
joue pas encore toutes les activites du fichier : les messages lui manquent (le fil
est joue depuis le 2026-11-13, la recherche depuis le 2026-11-14). Une session reelle qui
les tirerait passerait son temps a echouer. On reduit donc l'enchainement de chaque
plan de journee aux activites jouables, sans toucher au reste : budget, sessions,
quotas, publications, lois. Le plan d'une journee ne lit pas l'enchainement : il
reste celui du fichier complet.

Dans chaque enchainement, l'etat initial et chaque ligne de transitions gardent les
activites jouables, renormalisees ; une ligne qui n'en garde aucune boucle sur sa
propre activite. Les sensibilites des activites retirees disparaissent.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping
from pathlib import Path
from typing import Any

from ruamel.yaml import YAML

from insta_sender.scenario.chargeur import regles_depuis_donnees
from insta_sender.scenario.schema import ErreurRegles, ReglesWarmup

ACTIVITES_REELLES = frozenset(
    {"parcourir_reels", "parcourir_fil", "recherche_thematique", "consulter_messages"}
)
"""Ce que l'executant reel joue de bout en bout : les Reels (2026-11-12) et le fil
d'accueil (chantier F, 2026-11-13), d'ou partent la visite d'un profil, ses stories
a la une, ses posts et ses abonnements, la recherche thematique (2026-11-14), et les
messages avec la note musicale (chantier M, 2026-11-16 ; la note n'est partagee que si
INSTA_PARTAGER_LES_NOTES le permet)."""


def _garder(poids: Mapping[str, Any], activites: Collection[str]) -> dict[str, float]:
    """Les poids des activites gardees, renormalises ; vide s'il n'en reste aucune."""
    gardes = {nom: float(p) for nom, p in poids.items() if nom in activites}
    total = sum(gardes.values())
    if total <= 0:
        return {}
    return {nom: p / total for nom, p in gardes.items()}


def restreindre_enchainements(donnees: dict[str, Any], activites: Collection[str]) -> None:
    """Reduit, en place, l'enchainement de chaque plan de journee aux `activites`.

    Raises:
        ErreurRegles: si un plan n'a plus aucune activite jouable au depart.
    """
    for nom_plan, plan in (donnees.get("plans_journee") or {}).items():
        enchainement = plan.get("enchainement")
        if not enchainement:
            continue
        initial = _garder(enchainement.get("etat_initial") or {}, activites)
        if not initial:
            raise ErreurRegles(
                f"plans_journee.{nom_plan} : aucune activite jouable au depart"
                f" parmi {sorted(activites)}"
            )
        enchainement["etat_initial"] = initial
        transitions: dict[str, dict[str, float]] = {}
        for source, ligne in (enchainement.get("transitions") or {}).items():
            if source in activites:
                transitions[source] = _garder(ligne, activites) or {source: 1.0}
        for source in initial:
            transitions.setdefault(source, {source: 1.0})
        enchainement["transitions"] = transitions
        sensibilites = enchainement.get("sensibilites")
        if sensibilites:
            enchainement["sensibilites"] = {
                nom: valeur for nom, valeur in sensibilites.items() if nom in activites
            }


def charger_regles_restreintes(
    chemin: str | Path, activites: Collection[str] = ACTIVITES_REELLES
) -> ReglesWarmup:
    """Les regles du fichier, enchainements reduits aux `activites`, revalidees.

    Raises:
        ErreurRegles: si un plan n'a plus d'activite jouable, ou si les regles
            reduites ne se valident plus.
    """
    donnees = YAML(typ="rt").load(Path(chemin).read_text(encoding="utf-8"))
    restreindre_enchainements(donnees, activites)
    return regles_depuis_donnees(donnees)
