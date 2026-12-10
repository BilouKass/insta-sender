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


class NatureInterruption(StrEnum):
    """Pourquoi une session s'arrete ; ce qui decide si c'est un incident du compte.

    La definition d'un incident est dans `orchestration/incidents.py` (D7, 2026-12-10) :
    seuls `ECRAN` (apres l'echappement par retour) et `COMPTE` en sont.
    """

    ECRAN = "ecran"
    """Un ecran inconnu, ou un blocage dans un ecran connu : Instagram ne laisse pas
    continuer (une mise a jour, typiquement)."""
    COMPTE = "compte"
    """Le compte est en difficulte : verification demandee, deconnexion, « Try again
    later ». Rien ne la leve encore : ces ecrans sont a relever."""
    CANAL = "canal"
    """Le telephone ou le lien avec lui : main reprise, canal perdu, capture illisible,
    AssistiveTouch qui ne se range pas."""
    TEMPS = "temps"
    """Le temps a saute : une veille, une action sans fin."""
    LIMITE = "limite"
    """Un garde-fou de l'appelant (plafond d'un essai) : ni le compte ni l'ecran."""


class SessionInterrompue(Exception):
    """Continuer la session n'a plus de sens : le moteur s'arrete et rend le reste.

    Chaque levee dit sa `nature` : c'est elle, jamais le texte, qui classe l'arret.
    """

    def __init__(self, raison: str, *, nature: NatureInterruption) -> None:
        super().__init__(raison)
        self.nature = nature

    @classmethod
    def ecran(cls, raison: str) -> SessionInterrompue:
        """Un ecran sans issue : inconnu, ou bloque dans un ecran connu."""
        return cls(raison, nature=NatureInterruption.ECRAN)

    @classmethod
    def canal(cls, raison: str) -> SessionInterrompue:
        """Le telephone ou le lien avec lui : main reprise, capture illisible..."""
        return cls(raison, nature=NatureInterruption.CANAL)


class Executant(Protocol):
    """Ce que le moteur de session appelle pour agir et pour attendre."""

    def executer(self, demande: DemandeAction) -> ResultatAction:
        """Joue l'action ; leve `SessionInterrompue` si la session doit s'arreter."""
        ...

    def attendre(self, secondes: float) -> float:
        """Laisse passer ce temps (une pause apres une action) ; rend le temps ecoule."""
        ...
