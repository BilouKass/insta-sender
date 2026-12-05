"""Le port `Executant` : ce que le moteur de session demande au monde, et ce qu'il en apprend.

Le moteur decide quoi faire et combien de temps cela devrait prendre ; l'executant
le fait et dit ce qui s'est passe. Trois issues, et une interruption :

- `FAITE` : l'action a eu lieu, la post-condition l'a verifie ;
- `ECHOUEE` : l'action n'a pas eu lieu ; le moteur ne consomme ni quota ni effet ;
- `INCERTAINE` : la demande est partie mais rien ne dit si elle a agi (coupure
  reseau apres envoi, par exemple). Le moteur la compte comme faite pour les
  quotas et les effets : mieux vaut un like de moins qu'un like rejoue deux fois ;
- `SessionInterrompue` : continuer n'a plus de sens (quelqu'un a pris la main,
  le canal est perdu) ; le moteur arrete la session et rend ce qui reste a faire.

La duree rendue est celle qui s'est vraiment ecoulee : c'est elle qui fait avancer
la minute de la session. En simulation, c'est la duree prevue, au bit pres.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol


class IssueAction(StrEnum):
    """Ce qu'il est advenu d'une action demandee."""

    FAITE = "faite"
    ECHOUEE = "echouee"
    INCERTAINE = "effet incertain"


@dataclass(frozen=True)
class DemandeAction:
    """Une action a jouer, telle que le moteur l'a decidee."""

    nom: str
    """Le nom de l'action du fichier de regles, ou le libelle d'une publication."""
    duree_prevue_s: float
    """Le temps que le moteur a tire pour elle ; 0 si elle ne consomme pas de temps."""
    detail: str = ""
    """Le geste et sa categorie de vitesse, ou le rang d'une publication."""
    terme: str | None = None
    """Ce qu'une recherche tape, tel quel (`#jeeplife`) ; None hors recherche, ou sans
    niche."""
    vitesse: str | None = None
    """La categorie de vitesse du geste (`rapide`, `tres_lent`...) ; None sans geste.
    `detail` la montre aussi, mais pour le journal seulement : on ne le relit pas."""
    rang: int | None = None
    """Le rang de la publication du jour ; None hors publication."""


@dataclass(frozen=True)
class ResultatAction:
    """Ce que l'executant a constate."""

    issue: IssueAction
    duree_s: float
    """Le temps reellement passe, echec compris."""
    raison: str = ""


class SessionInterrompue(Exception):
    """Continuer la session n'a plus de sens : le moteur s'arrete et rend le reste."""


class Executant(Protocol):
    """Ce que le moteur de session appelle pour agir et pour attendre."""

    def executer(self, demande: DemandeAction) -> ResultatAction:
        """Joue l'action ; leve `SessionInterrompue` si la session doit s'arreter."""
        ...

    def attendre(self, secondes: float) -> float:
        """Laisse passer ce temps (une pause apres une action) ; rend le temps ecoule."""
        ...
