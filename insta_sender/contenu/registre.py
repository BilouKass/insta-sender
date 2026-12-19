"""Le registre de derivation : quelle source est partie sur quel compte, quel jour.

Il reste a nous meme avec une librairie fournie, parce qu'il depend de l'etat du
parc et qu'aucune librairie ne le connait. Il garantit deux regles :

- un compte ne recoit jamais deux variantes de la meme source ;
- deux comptes du meme modele ne publient pas la meme source a moins de
  `ecart_min_jours_entre_comptes_du_modele` jours d'ecart.

Une entree est ecrite des que la source est PROPOSEE, avant la publication : un
autre compte du meme modele qui publie le meme jour la voit deja reservee. Elle
est conclue ensuite avec le resultat. Une source proposee reste consommee pour
ce compte si la publication echoue ; elle est liberee si la publication n'a
jamais eu lieu, faute de place dans la session.

Le registre porte aussi la remontee d'information : chaque fois que le compte va
voir les chiffres d'une publication, dans la session suivante, un `ReleveStats`
s'ajoute a son entree. En simulation, les chiffres restent vides.

Pour l'instant le registre vit en JSON, un fichier pour tout le parc. Un organisateur
tourne par telephone et tous y ecrivent : chaque changement se fait dans une
`transaction`, sous un verrou entre processus, sur le fichier relu (2026-12-19). Le
fichier entier est reecrit a chaque fois ; vers 20 000 entrees, le schema SQL de la
section 3 des specifications prendra le relais derriere la meme interface.
"""

from __future__ import annotations

import json
import threading
from collections.abc import Iterator
from contextlib import AbstractContextManager, contextmanager
from dataclasses import dataclass, field, replace
from datetime import date
from pathlib import Path
from typing import Any, Protocol

from insta_sender.configuration.fichiers import ErreurPersistance, ecrire_atomiquement
from insta_sender.configuration.verrou import ATTENTE_MAX_S, verrouiller
from insta_sender.contenu.publicateur import IssuePublication, ResultatPublication
from insta_sender.scenario.schema import TypePublication


@dataclass(frozen=True)
class ReleveStats:
    """Ce que le compte a lu des chiffres d'une publication, a une date donnee.

    None signifie non mesure : c'est le cas de tous les relevés simules. La
    perception les remplira sur telephone, en V3 bis.
    """

    date: date
    vues: int | None = None
    likes: int | None = None
    commentaires: int | None = None
    partages: int | None = None
    enregistrements: int | None = None

    def vers_dict(self) -> dict[str, Any]:
        """Forme JSON, relue par `depuis_dict`."""
        return {
            "date": self.date.isoformat(),
            "vues": self.vues,
            "likes": self.likes,
            "commentaires": self.commentaires,
            "partages": self.partages,
            "enregistrements": self.enregistrements,
        }

    @classmethod
    def depuis_dict(cls, donnees: dict[str, Any]) -> ReleveStats:
        """Relit la forme JSON."""
        return cls(
            date=date.fromisoformat(donnees["date"]),
            vues=donnees.get("vues"),
            likes=donnees.get("likes"),
            commentaires=donnees.get("commentaires"),
            partages=donnees.get("partages"),
            enregistrements=donnees.get("enregistrements"),
        )


@dataclass(frozen=True)
class EntreeRegistre:
    """Une variante : de quelle source, pour quel compte, quel jour, avec quels parametres."""

    source: str
    modele: str
    compte: str
    type: TypePublication
    date: date
    """Date de calendrier du compte, en heure locale : elle porte la regle du meme jour."""
    parametres: dict[str, Any] = field(default_factory=dict)
    issue: IssuePublication | None = None
    """None tant que la publication n'est pas conclue."""
    preuve: str = ""
    releves: tuple[ReleveStats, ...] = ()
    """Les chiffres lus a chaque consultation, dans l'ordre : une courbe par publication."""

    def vers_dict(self) -> dict[str, Any]:
        """Forme JSON, relue par `depuis_dict`."""
        return {
            "source": self.source,
            "modele": self.modele,
            "compte": self.compte,
            "type": self.type.value,
            "date": self.date.isoformat(),
            "parametres": dict(self.parametres),
            "issue": self.issue.value if self.issue else None,
            "preuve": self.preuve,
            "releves": [r.vers_dict() for r in self.releves],
        }

    @classmethod
    def depuis_dict(cls, donnees: dict[str, Any]) -> EntreeRegistre:
        """Relit la forme JSON."""
        issue = donnees.get("issue")
        return cls(
            source=str(donnees["source"]),
            modele=str(donnees["modele"]),
            compte=str(donnees["compte"]),
            type=TypePublication(donnees["type"]),
            date=date.fromisoformat(donnees["date"]),
            parametres=dict(donnees.get("parametres", {})),
            issue=IssuePublication(issue) if issue else None,
            preuve=str(donnees.get("preuve", "")),
            # Absents des registres ecrits avant le 2026-09-22.
            releves=tuple(ReleveStats.depuis_dict(r) for r in donnees.get("releves", [])),
        )


class RegistreDerivation(Protocol):
    """Ce que le choix de la source attend du registre."""

    def transaction(self) -> AbstractContextManager[None]:
        """Lire puis ecrire sans qu'un autre organisateur change le registre entre les deux.

        A tenir le temps d'un choix, jamais pendant une transformation de media.
        """
        ...

    def entrees(self) -> tuple[EntreeRegistre, ...]:
        """Toutes les entrees, dans l'ordre d'ecriture."""
        ...

    def reserver(self, entree: EntreeRegistre) -> None:
        """Ecrit une variante proposee.

        Raises:
            ValueError: si ce compte a deja recu cette source.
        """
        ...

    def conclure(self, source: str, compte: str, resultat: ResultatPublication) -> None:
        """Ajoute le resultat de la publication a la variante reservee.

        Raises:
            KeyError: si aucune variante de cette source n'a ete reservee pour ce compte.
        """
        ...

    def liberer(self, source: str, compte: str) -> None:
        """Retire une variante reservee pour une publication qui n'a jamais eu lieu.

        Raises:
            KeyError: si aucune variante de cette source n'a ete reservee pour ce compte.
        """
        ...

    def noter_releve(self, source: str, compte: str, releve: ReleveStats) -> None:
        """Ajoute un releve de chiffres a la variante publiee.

        Raises:
            KeyError: si aucune variante de cette source n'a ete reservee pour ce compte.
        """
        ...

    def releves(self, compte: str) -> dict[str, tuple[ReleveStats, ...]]:
        """Les releves d'un compte, par source : le point d'entree de la remontee."""
        ...


class RegistreMemoire:
    """Registre en memoire, pour le simulateur et les tests."""

    def __init__(self, entrees: list[EntreeRegistre] | None = None) -> None:
        self._entrees: list[EntreeRegistre] = list(entrees or [])

    @contextmanager
    def transaction(self) -> Iterator[None]:
        """Rien a proteger en memoire : le registre n'a qu'un processus."""
        yield

    def entrees(self) -> tuple[EntreeRegistre, ...]:
        """Toutes les entrees, dans l'ordre d'ecriture."""
        return tuple(self._entrees)

    def reserver(self, entree: EntreeRegistre) -> None:
        """Ecrit une variante proposee, en refusant une source deja recue par le compte."""
        with self.transaction():
            if any(
                e.source == entree.source and e.compte == entree.compte for e in self._entrees
            ):
                raise ValueError(f"{entree.compte} a deja recu la source {entree.source}")
            self._entrees.append(entree)
            self._apres_changement()

    def conclure(self, source: str, compte: str, resultat: ResultatPublication) -> None:
        """Ajoute le resultat de la publication a la variante reservee."""
        with self.transaction():
            rang = self._rang(source, compte)
            self._entrees[rang] = replace(
                self._entrees[rang], issue=resultat.issue, preuve=resultat.preuve
            )
            self._apres_changement()

    def liberer(self, source: str, compte: str) -> None:
        """Retire la variante : la source redevient disponible, pour tous les comptes."""
        with self.transaction():
            del self._entrees[self._rang(source, compte)]
            self._apres_changement()

    def noter_releve(self, source: str, compte: str, releve: ReleveStats) -> None:
        """Ajoute un releve a la suite de ceux de la variante."""
        with self.transaction():
            rang = self._rang(source, compte)
            entree = self._entrees[rang]
            self._entrees[rang] = replace(entree, releves=(*entree.releves, releve))
            self._apres_changement()

    def releves(self, compte: str) -> dict[str, tuple[ReleveStats, ...]]:
        """Les releves d'un compte, par source, pour les sources deja consultees."""
        return {e.source: e.releves for e in self.entrees() if e.compte == compte and e.releves}

    def _rang(self, source: str, compte: str) -> int:
        for rang, entree in enumerate(self._entrees):
            if entree.source == source and entree.compte == compte:
                return rang
        raise KeyError(f"aucune variante de {source} reservee pour {compte}")

    def _apres_changement(self) -> None:
        """Rien en memoire. `RegistreFichier` y note qu'il faut ecrire son fichier."""


class RegistreFichier(RegistreMemoire):
    """Registre dans un fichier JSON que plusieurs organisateurs modifient a la fois.

    Le fichier fait foi, pas la memoire : il est relu a chaque lecture et au debut de
    chaque transaction. Une lecture seule ne prend pas le verrou, le remplacement
    atomique lui donne toujours un registre entier. L'ecriture passe par un fichier
    temporaire, comme `DepotFichiers` : une coupure laisse l'ancien registre intact.
    """

    def __init__(self, chemin: str | Path, attente_max_s: float = ATTENTE_MAX_S) -> None:
        self.chemin = Path(chemin)
        self.chemin_verrou = self.chemin.with_name(f"{self.chemin.name}.verrou")
        self.attente_max_s = attente_max_s
        self._fils = threading.RLock()
        self._ouverte = False
        self._modifiee = False
        # Lu des l'ouverture : un registre illisible se dit avant de commencer la journee.
        super().__init__(self._lire())

    def entrees(self) -> tuple[EntreeRegistre, ...]:
        """Toutes les entrees du fichier, ou celles de la transaction en cours."""
        with self._fils:
            return tuple(self._entrees if self._ouverte else self._lire())

    @contextmanager
    def transaction(self) -> Iterator[None]:
        """Verrouille, relit, laisse modifier, puis ecrit une fois si quelque chose a change.

        Une transaction dans une autre la rejoint. Une exception abandonne tout.

        Raises:
            ErreurVerrou: si un autre processus garde le verrou trop longtemps.
            ErreurPersistance: si le fichier ne se relit pas ; il n'est pas touche.
        """
        with self._fils:
            if self._ouverte:
                yield
                return
            with verrouiller(self.chemin_verrou, self.attente_max_s):
                self._entrees = self._lire()
                self._ouverte, self._modifiee = True, False
                try:
                    yield
                    if self._modifiee:
                        self._ecrire()
                finally:
                    self._ouverte = False

    def _apres_changement(self) -> None:
        self._modifiee = True

    def _lire(self) -> list[EntreeRegistre]:
        try:
            donnees = json.loads(self.chemin.read_text(encoding="utf-8"))
            return [EntreeRegistre.depuis_dict(e) for e in donnees["entrees"]]
        except FileNotFoundError:
            return []
        except (ValueError, KeyError, TypeError, AttributeError) as erreur:
            raise ErreurPersistance(self.chemin, erreur) from erreur

    def _ecrire(self) -> None:
        contenu = {"entrees": [e.vers_dict() for e in self._entrees]}
        ecrire_atomiquement(self.chemin, json.dumps(contenu, ensure_ascii=False, indent=2))
