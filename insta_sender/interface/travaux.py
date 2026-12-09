"""Les travaux longs de l'API : une file, un fil d'execution, un etat consultable.

Ecrit le 2026-11-09, phase 4 du plan de l'API web. Une simulation de cent comptes
dure des dizaines de secondes : une requete HTTP ne l'attend pas. La route la
soumet ici et repond tout de suite avec un identifiant ; le site interroge
ensuite l'etat jusqu'a `termine` ou `echoue`.

Un seul ouvrier par defaut : une simulation occupe deja tous les coeurs par ses
processus fils, deux en parallele ne finiraient pas plus tot. Les suivantes
attendent leur tour, `en_attente`.

Les travaux vivent en memoire et se perdent a l'arret du serveur. Les plus vieux
travaux finis sont oublies au-dela de `conservation`, jamais un travail en cours.
"""

from __future__ import annotations

import threading
import uuid
from collections import OrderedDict
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Literal, NotRequired, TypedDict, cast

from insta_sender.configuration.journalisation import journal
from insta_sender.interface.operations import EchecOperation, traduire_erreur
from insta_sender.interface.operations.erreurs import ErreurRendue

_journal = journal("interface.travaux")

EtatTravail = Literal["en_attente", "en_cours", "termine", "echoue"]


def _maintenant() -> datetime:
    return datetime.now(UTC)


class TravailResume(TypedDict):
    """Un travail sans son resultat : identite, demande, etat et horodatages."""

    identifiant: str
    nature: str
    etat: EtatTravail
    demande: dict[str, Any]
    soumis_le: str | None
    debut: str | None
    fin: str | None
    duree_s: float | None


class TravailDecrit(TravailResume):
    """Un travail complet : le resultat s'il est termine, les erreurs s'il a echoue."""

    resultat: NotRequired[Any]
    erreurs: NotRequired[list[ErreurRendue] | None]


@dataclass
class Travail:
    """Un travail soumis : sa demande, son etat, puis son resultat ou ses erreurs."""

    identifiant: str
    nature: str
    demande: dict[str, Any]
    etat: EtatTravail = "en_attente"
    soumis_le: datetime = field(default_factory=_maintenant)
    debut: datetime | None = None
    fin: datetime | None = None
    resultat: Any = None
    erreurs: list[ErreurRendue] | None = None

    @property
    def fini(self) -> bool:
        """Vrai une fois termine ou echoue."""
        return self.etat in ("termine", "echoue")

    def resume(self) -> TravailResume:
        """Le travail sans son resultat, pour une liste."""

        def horodatage(moment: datetime | None) -> str | None:
            return moment.isoformat() if moment else None

        duree = (self.fin - self.debut).total_seconds() if self.fin and self.debut else None
        return {
            "identifiant": self.identifiant,
            "nature": self.nature,
            "etat": self.etat,
            "demande": self.demande,
            "soumis_le": horodatage(self.soumis_le),
            "debut": horodatage(self.debut),
            "fin": horodatage(self.fin),
            "duree_s": None if duree is None else round(duree, 3),
        }

    def vers_dict(self) -> TravailDecrit:
        """Le travail complet : le resultat s'il est termine, les erreurs s'il a echoue."""
        # Le resume, plus deux cles facultatives : mypy ne sait pas l'ecrire sans cast.
        donnees = cast(TravailDecrit, self.resume())
        if self.etat == "termine":
            donnees["resultat"] = self.resultat
        if self.etat == "echoue":
            donnees["erreurs"] = self.erreurs
        return donnees


class Registre:
    """La file des travaux d'un serveur, partagee par toutes ses requetes."""

    def __init__(self, ouvriers: int = 1, conservation: int = 50) -> None:
        self._executeur = ThreadPoolExecutor(max_workers=ouvriers, thread_name_prefix="travail")
        self._conservation = conservation
        self._travaux: OrderedDict[str, Travail] = OrderedDict()
        self._futurs: dict[str, Future[None]] = {}
        self._verrou = threading.Lock()

    def soumettre(
        self, nature: str, demande: dict[str, Any], fonction: Callable[[], Any]
    ) -> TravailResume:
        """Met `fonction` en file et rend le resume du travail, `en_attente`.

        `fonction` rend des donnees JSON, ou leve `EchecOperation` avec un echec
        deja traduit ; toute autre exception devient le code `interne`.
        """
        travail = Travail(uuid.uuid4().hex[:12], nature, demande)
        with self._verrou:
            self._travaux[travail.identifiant] = travail
            self._oublier_les_vieux()
            self._futurs[travail.identifiant] = self._executeur.submit(
                self._executer, travail, fonction
            )
            resume = travail.resume()
        _journal.info("travail.soumis", identifiant=travail.identifiant, nature=nature)
        return resume

    def _executer(self, travail: Travail, fonction: Callable[[], Any]) -> None:
        with self._verrou:
            travail.etat = "en_cours"
            travail.debut = _maintenant()
        resultat: Any = None
        erreurs: list[ErreurRendue] | None = None
        try:
            resultat = fonction()
        except EchecOperation as echec:
            erreurs = echec.echec.erreurs
        except Exception as erreur:
            erreurs = traduire_erreur(erreur).erreurs
        with self._verrou:
            travail.fin = _maintenant()
            travail.etat = "echoue" if erreurs is not None else "termine"
            travail.resultat, travail.erreurs = resultat, erreurs
        _journal.info(
            "travail.fini",
            identifiant=travail.identifiant,
            etat=travail.etat,
            codes=[e["code"] for e in erreurs or []],
        )

    def _oublier_les_vieux(self) -> None:
        """Retire les plus vieux travaux finis au-dela de la conservation. Sous verrou."""
        finis = [i for i, t in self._travaux.items() if t.fini]
        while len(self._travaux) > self._conservation and finis:
            identifiant = finis.pop(0)
            del self._travaux[identifiant]
            self._futurs.pop(identifiant, None)

    def lire(self, identifiant: str) -> TravailDecrit | None:
        """Le travail complet, ou None s'il est inconnu ou oublie."""
        with self._verrou:
            travail = self._travaux.get(identifiant)
            return travail.vers_dict() if travail else None

    def lister(self) -> list[TravailResume]:
        """Les resumes des travaux connus, le plus recent d'abord."""
        with self._verrou:
            return [travail.resume() for travail in reversed(self._travaux.values())]

    def attendre(self, identifiant: str, delai_s: float | None = None) -> None:
        """Bloque jusqu'a la fin du travail ; sert aux tests et a un arret propre."""
        with self._verrou:
            futur = self._futurs.get(identifiant)
        if futur is not None:
            futur.result(timeout=delai_s)

    def fermer(self) -> None:
        """Abandonne les travaux en attente ; celui en cours finit dans son fil."""
        self._executeur.shutdown(wait=False, cancel_futures=True)
