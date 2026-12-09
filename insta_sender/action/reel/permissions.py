"""Ce que l'executant reel a le droit de faire au-dela de regarder et d'aimer.

Regroupe le 2026-12-09 : cinq booleens passaient un par un dans le constructeur
d'`ExecutantReel`. Tout est faux par defaut : rien n'est publie ni partage sans que
Baptiste l'ait permis (`INSTA_PUBLIER`, `INSTA_PARTAGER_LES_NOTES`).
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Permissions:
    """Les gestes qui engagent le compte, et leurs essais a blanc."""

    publier: bool = False
    """Toucher « Your story » ou « Share » : publier pour de vrai."""
    publication_a_blanc: bool = False
    """Jouer chaque publication jusqu'au bouton qui publie, sans le toucher."""
    musique_post: bool = False
    """Ajouter une musique au post."""
    partager_les_notes: bool = False
    """Taper « Share » sur une note prete."""
    note_a_blanc: bool = False
    """Jouer la note jusqu'a « Share », puis l'abandonner."""
