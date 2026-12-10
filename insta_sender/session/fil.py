"""Le fil d'une session : son heure, l'activite en cours et son journal.

Sorti de `session.moteur` le 2026-12-09, avec le vocabulaire du journal (`Issue`,
`Evenement`...). Le moteur, qui parcourt l'arbre de comportement, et les
intercalaires, qui emettent publications, consultations et actions uniques entre
deux activites, avancent le meme fil et ecrivent dans le meme journal.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from enum import StrEnum

from insta_sender.action.executant import IssueAction, NatureInterruption, SessionInterrompue
from insta_sender.scenario.actions_uniques import ActionUniquePrevue
from insta_sender.scenario.placement_publications import (
    ConsultationPrevue,
    ElementPlace,
    PublicationAConsulter,
    PublicationPrevue,
)


class Issue(StrEnum):
    """Pourquoi une action a eu lieu, ou n'a pas eu lieu."""

    FAITE = "faite"
    SANS_CAPACITE = "capacite non debloquee"
    GARDE_FAUSSE = "garde fausse"
    QUOTA_SATURE = "quota sature"
    DELAI_NON_ECOULE = "delai non ecoule"
    TIRAGE_DEFAVORABLE = "tirage defavorable"
    SANS_SOURCE = "aucune source disponible"
    NON_EMISE = "prevue mais non emise"
    RIEN_A_CONSULTER = "rien a consulter"
    ECHOUEE = "echouee"
    """L'executant a tente l'action, elle n'a pas eu lieu : ni quota ni effet."""
    INCERTAINE = "effet incertain"
    """Partie sans preuve d'effet : comptee comme faite pour les quotas et les effets."""
    INTERROMPUE = "session interrompue"
    """L'executant a arrete la session ; ce qui restait est journalise non emis."""
    ACTIVITE_COUPEE = "activite coupee"
    """Une action de l'entree a echoue : on n'est pas sur l'ecran de l'activite, son
    corps et sa sortie ne sont pas joues. Le detail nomme l'action echouee."""


ISSUES_ENVOYEES = frozenset({Issue.FAITE, Issue.ECHOUEE, Issue.INCERTAINE})
"""Les issues d'une action envoyee au telephone : elle prend du temps et se paie."""

ISSUE_DE: dict[IssueAction, Issue] = {
    IssueAction.FAITE: Issue.FAITE,
    IssueAction.ECHOUEE: Issue.ECHOUEE,
    IssueAction.INCERTAINE: Issue.INCERTAINE,
}


ACTIVITE_PUBLICATION = "publication"
"""Nom d'activite porte par les evenements de publication dans le journal."""

ACTIVITE_STATS = "stats"
"""Nom d'activite porte par la visite du profil qui consulte les stats."""

ACTIVITE_ACTION_UNIQUE = "action_unique"
"""Nom d'activite porte par une action unique du programme : pseudo, bio..."""

ElementSession = ElementPlace | ActionUniquePrevue
"""Ce qui s'intercale entre deux activites : publication, consultation, action unique."""

LIBELLE_CONSULTATION = "consulter_stats"

ACTIVITES_INTERCALEES = frozenset(
    {ACTIVITE_PUBLICATION, ACTIVITE_STATS, ACTIVITE_ACTION_UNIQUE}
)
"""Ce qui n'est pas de la consommation : rien de tout cela ne compte comme tel."""


def libelle_publication(prevue: PublicationPrevue) -> str:
    """Libelle d'une publication dans le journal, par exemple `publier_post`."""
    return f"publier_{prevue.type.value}"


@dataclass(frozen=True)
class ConsultationEmise:
    """Une visite du profil faite, et ce qu'elle a vraiment consulte."""

    prevue: ConsultationPrevue
    rangs_du_jour: tuple[int, ...]
    """Publications du jour consultees : celles de la liste qui ont bien ete emises."""
    reportees: tuple[PublicationAConsulter, ...]


@dataclass(frozen=True)
class Evenement:
    """Une ligne du journal de session."""

    minute: float
    profondeur: int
    activite: str
    libelle: str
    issue: Issue
    duree_s: float = 0.0
    detail: str = ""
    temps_consomme: bool = True
    """Faux quand la valeur tiree decrit le CONTENU et non le comportement,
    par exemple la longueur d'un reel qui se charge."""


class FilSession:
    """L'heure de la session, l'activite en cours et le journal, partages."""

    def __init__(self) -> None:
        self.minute = 0.0
        """L'heure de la session, en minutes depuis minuit."""
        self.fin = 0.0
        """L'heure de fin prevue ; un element en retard la repousse."""
        self.activite = ""
        self.a_consomme = False
        """Vrai des qu'une action de consommation a pris du temps depuis le dernier
        element intercale : un element n'est jamais emis deux fois de suite."""
        self.interruption: NatureInterruption | None = None
        """Pourquoi l'executant a arrete la session ; None tant qu'il ne l'a pas fait."""
        self._evenements: list[Evenement] = []

    @contextmanager
    def dans(self, activite: str) -> Iterator[None]:
        """L'activite en cours le temps du bloc ; la precedente revient a la sortie.

        Une interruption (`SessionInterrompue`) laisse l'activite ou elle a eu lieu :
        le journal le dit.
        """
        precedente, self.activite = self.activite, activite
        yield
        self.activite = precedente

    def avancer(self, secondes: float) -> None:
        """Le temps passe."""
        self.minute += secondes / 60.0

    def noter(
        self,
        libelle: str,
        issue: Issue,
        profondeur: int,
        detail: str = "",
        duree: float = 0.0,
        temps_consomme: bool = True,
    ) -> None:
        """Une ligne du journal, a l'heure et dans l'activite en cours."""
        if issue in ISSUES_ENVOYEES and temps_consomme and duree > 0:
            self.a_consomme = self.activite not in ACTIVITES_INTERCALEES
        self._evenements.append(
            Evenement(
                minute=self.minute,
                profondeur=profondeur,
                activite=self.activite,
                libelle=libelle,
                issue=issue,
                duree_s=duree,
                detail=detail,
                temps_consomme=temps_consomme,
            )
        )

    def interrompre(self, arret: SessionInterrompue) -> None:
        """L'executant arrete la session : la ligne au journal, et sa nature retenue (D7)."""
        self.noter("session", Issue.INTERROMPUE, 0, str(arret))
        self.interruption = arret.nature

    def journal(self) -> tuple[Evenement, ...]:
        """Le journal de la session, dans l'ordre."""
        return tuple(self._evenements)
