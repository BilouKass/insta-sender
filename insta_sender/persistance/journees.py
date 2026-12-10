"""Le plan du jour d'un compte, persiste session par session, pour survivre a un arret.

Chantier du 2026-11-12 (sessions reelles par compte, etape B3). L'organisateur joue
les sessions d'une journee a leur heure, sur plusieurs heures : il peut s'arreter
entre deux, coupure, mise a jour, plantage. Au redemarrage, il doit savoir ce qui
est fait, ce qui reste, et refaire la meme journee sans en tirer une autre.

Un fichier par compte et par jour, `journees/<compte>/<AAAA-MM-JJ>.json`, ecrit par
remplacement atomique. Chaque processus de telephone n'ecrit que les fichiers de
ses comptes : aucune contention, quel que soit le depot.

Le fichier garde `etat_avant`, l'etat du compte AVANT la preparation du jour : la
preparation ne tire rien qui ne derive de la graine et de la date, si bien que la
refaire sur cet etat rend le meme plan. Les quotas consommes, eux, vivent dans
l'etat du depot, enregistre apres chaque session.

Statuts d'une session :

    prevue ──> en_cours ──> faite
       │           └──────> manquee
       └──────────────────> manquee

Une session trouvee `en_cours` au redemarrage a ete coupee : elle passe `manquee`,
jamais rejouee, car une partie de ses actions a deja eu lieu.
"""

from __future__ import annotations

import datetime as dt
import json
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from enum import StrEnum
from pathlib import Path
from typing import Any

from insta_sender.configuration.fichiers import ErreurPersistance, ecrire_atomiquement
from insta_sender.scenario.plan_journee import SessionPlanifiee

VERSION = 1


class StatutSession(StrEnum):
    """Ce qu'il est advenu d'une session du plan.

    Les valeurs sont celles des journaux deja ecrits (chaines jusqu'au 2026-12-09) :
    ne pas les changer.
    """

    PREVUE = "prevue"
    EN_COURS = "en_cours"
    FAITE = "faite"
    MANQUEE = "manquee"


class FinSession(StrEnum):
    """Comment une session s'est terminee, en plus de son statut (D7, 2026-12-10).

    Le statut dit si ses actions ont eu lieu (`faite`) ou non (`manquee`) ; la fin dit
    pourquoi elle s'est arretee. Une session interrompue reste `faite`. C'est la fin que
    lit le registre des incidents (`orchestration/incidents.py`). Les journaux d'avant
    D7 n'en ont pas : None.
    """

    NORMALE = "normale"
    """Allee au bout de sa duree."""
    INTERROMPUE_ECRAN = "interrompue_ecran"
    """Arretee sur un ecran sans issue, apres l'echec du geste de retour : un incident."""
    INTERROMPUE_COMPTE = "interrompue_compte"
    """Arretee sur un compte en difficulte (verification, deconnexion) : un incident."""
    INTERROMPUE_CANAL = "interrompue_canal"
    INTERROMPUE_TEMPS = "interrompue_temps"
    INTERROMPUE_LIMITE = "interrompue_limite"
    PANNE = "panne"
    """Une exception de l'executant ou de la plateforme : pas un ecran, pas un incident."""
    NON_JOUEE = "non_jouee"
    """Manquee sans etre jouee : heure passee, telephone occupe, plafond de credits."""
    COUPEE = "coupee"
    """Restee `en_cours` : l'organisateur s'est arrete pendant la session."""
    QUARANTAINE = "quarantaine"
    """Manquee parce que le compte est en quarantaine."""


_SUIVANTS: dict[StatutSession, frozenset[StatutSession]] = {
    StatutSession.PREVUE: frozenset({StatutSession.EN_COURS, StatutSession.MANQUEE}),
    StatutSession.EN_COURS: frozenset({StatutSession.FAITE, StatutSession.MANQUEE}),
    StatutSession.FAITE: frozenset(),
    StatutSession.MANQUEE: frozenset(),
}


def maintenant_iso() -> str:
    """L'instant present, ISO 8601 UTC a la seconde."""
    return datetime.now(UTC).isoformat(timespec="seconds")


@dataclass
class SessionDuJour:
    """Une session du plan et ce qu'il en est advenu."""

    index: int
    creneau: str
    debut_minutes: float
    """Minute de debut tiree par le compte, depuis minuit, heure locale du compte."""
    duree_minutes: float
    statut: StatutSession = StatutSession.PREVUE
    debut_sur_telephone: float | None = None
    """Minute de debut une fois le telephone partage, si elle a ete decalee."""
    commencee_le: str | None = None
    finie_le: str | None = None
    detail: str = ""
    fin: FinSession | None = None
    """Comment elle s'est terminee ; None tant qu'elle ne l'est pas, ou avant D7."""
    duree_jouee_minutes: float | None = None
    """Duree reellement donnee a la session : le placement des publications en retire
    ou en ajoute a la duree du plan. None tant qu'elle n'a pas ete jouee."""
    emises: list[int] = field(default_factory=list)
    """Rangs des publications emises dans la session : une session suivante en lit
    les stats, et la cloture les publie."""
    consultations: list[dict[str, Any]] = field(default_factory=list)
    """Visites du profil faites dans la session : `rangs_du_jour` et `reportees`, ces
    dernieres sous la forme de `PublicationAConsulter.vers_dict`."""

    @property
    def planifiee(self) -> SessionPlanifiee:
        """La session telle que le moteur la connait."""
        return SessionPlanifiee(
            self.index, self.creneau, self.debut_minutes, self.duree_minutes
        )

    @property
    def debut_effectif(self) -> float:
        """La minute ou elle doit commencer sur le telephone."""
        return (
            self.debut_sur_telephone
            if self.debut_sur_telephone is not None
            else self.debut_minutes
        )

    def vers_dict(self) -> dict[str, Any]:
        """Forme JSON, relue par `depuis_dict`."""
        return {
            "index": self.index,
            "creneau": self.creneau,
            "debut_minutes": self.debut_minutes,
            "duree_minutes": self.duree_minutes,
            "statut": self.statut.value,
            "debut_sur_telephone": self.debut_sur_telephone,
            "commencee_le": self.commencee_le,
            "finie_le": self.finie_le,
            "detail": self.detail,
            "fin": None if self.fin is None else self.fin.value,
            "duree_jouee_minutes": self.duree_jouee_minutes,
            "emises": list(self.emises),
            "consultations": [dict(c) for c in self.consultations],
        }

    @classmethod
    def depuis_dict(cls, donnees: dict[str, Any]) -> SessionDuJour:
        """Relit la forme JSON."""
        try:
            statut = StatutSession(str(donnees["statut"]))
        except ValueError:
            raise ValueError(f"statut de session inconnu : {donnees['statut']!r}") from None
        debut_tel = donnees.get("debut_sur_telephone")
        fin = donnees.get("fin")
        return cls(
            index=int(donnees["index"]),
            creneau=str(donnees["creneau"]),
            debut_minutes=float(donnees["debut_minutes"]),
            duree_minutes=float(donnees["duree_minutes"]),
            statut=statut,
            debut_sur_telephone=None if debut_tel is None else float(debut_tel),
            commencee_le=donnees.get("commencee_le"),
            finie_le=donnees.get("finie_le"),
            detail=str(donnees.get("detail", "")),
            fin=FinSession(str(fin)) if fin else None,
            duree_jouee_minutes=(
                None
                if donnees.get("duree_jouee_minutes") is None
                else float(donnees["duree_jouee_minutes"])
            ),
            emises=[int(r) for r in donnees.get("emises", [])],
            consultations=[dict(c) for c in donnees.get("consultations", [])],
        )


@dataclass
class JournalJournee:
    """Le plan du jour d'un compte, ses sessions et leur statut."""

    compte: str
    telephone: str
    date: date
    numero: int
    etat_avant: dict[str, Any]
    """`EtatCompte.vers_dict` avant la preparation du jour."""
    sessions: list[SessionDuJour] = field(default_factory=list)
    close: bool = False
    medias: dict[str, dict[str, Any]] = field(default_factory=dict)
    """Les medias du jour, par rang de publication (2026-12-01) : `source`, `fichiers`,
    `references` deposees sur le telephone, `retire` et `echec`. Ecrit avant chaque
    depot : un arret laisse de quoi tout retirer."""

    @classmethod
    def depuis_plan(
        cls,
        compte: str,
        telephone: str,
        jour: dt.date,
        numero: int,
        etat_avant: dict[str, Any],
        sessions: Sequence[SessionPlanifiee],
    ) -> JournalJournee:
        """Un journal neuf : toutes les sessions du plan sont prevues."""
        return cls(
            compte,
            telephone,
            jour,
            numero,
            etat_avant,
            [
                SessionDuJour(s.index, s.creneau, s.debut_minutes, s.duree_minutes)
                for s in sessions
            ],
        )

    def session(self, index: int) -> SessionDuJour:
        """La session de ce rang.

        Raises:
            KeyError: si le plan n'a pas de session de ce rang.
        """
        for session in self.sessions:
            if session.index == index:
                return session
        raise KeyError(f"{self.compte} {self.date} : pas de session {index}")

    def marquer(
        self,
        index: int,
        statut: StatutSession,
        detail: str = "",
        fin: FinSession | None = None,
    ) -> SessionDuJour:
        """Fait passer la session a `statut`, et date le passage.

        Raises:
            ValueError: si le passage n'est pas permis, de `faite` a `en_cours` par
                exemple, ou si la journee est close.
        """
        if self.close:
            raise ValueError(f"{self.compte} {self.date} : journee close")
        session = self.session(index)
        if statut not in _SUIVANTS[session.statut]:
            raise ValueError(
                f"{self.compte} {self.date} session {index} :"
                f" {session.statut} ne peut pas devenir {statut}"
            )
        session.statut = statut
        if statut is StatutSession.EN_COURS:
            session.commencee_le = maintenant_iso()
        else:
            session.finie_le = maintenant_iso()
        if detail:
            session.detail = detail
        if fin is not None:
            session.fin = fin
        return session

    def a_statut(self, *statuts: StatutSession) -> list[SessionDuJour]:
        """Les sessions qui ont l'un de ces statuts, dans l'ordre du plan."""
        return [s for s in self.sessions if s.statut in statuts]

    def vers_dict(self) -> dict[str, Any]:
        """Forme JSON, relue par `depuis_dict`."""
        return {
            "version": VERSION,
            "compte": self.compte,
            "telephone": self.telephone,
            "date": self.date.isoformat(),
            "numero": self.numero,
            "etat_avant": self.etat_avant,
            "sessions": [s.vers_dict() for s in self.sessions],
            "close": self.close,
            "medias": self.medias,
        }

    @classmethod
    def depuis_dict(cls, donnees: dict[str, Any]) -> JournalJournee:
        """Relit la forme JSON."""
        return cls(
            compte=str(donnees["compte"]),
            telephone=str(donnees["telephone"]),
            date=date.fromisoformat(str(donnees["date"])),
            numero=int(donnees["numero"]),
            etat_avant=dict(donnees["etat_avant"]),
            sessions=[SessionDuJour.depuis_dict(s) for s in donnees["sessions"]],
            close=bool(donnees.get("close", False)),
            # Absents des journaux ecrits avant le 2026-12-01.
            medias={str(r): dict(m) for r, m in (donnees.get("medias") or {}).items()},
        )


class RegistreJournees:
    """Les journaux de journee, un fichier par compte et par jour, sous un dossier."""

    def __init__(self, dossier: str | Path) -> None:
        self.dossier = Path(dossier)

    def chemin(self, compte: str, jour: date) -> Path:
        """Le fichier du journal de ce compte, ce jour-la."""
        return self.dossier / compte / f"{jour.isoformat()}.json"

    def jours(self, compte: str) -> list[date]:
        """Les jours dont ce compte a un journal, du plus ancien au plus recent."""
        dossier = self.dossier / compte
        if not dossier.is_dir():
            return []
        jours = []
        for chemin in dossier.glob("*.json"):
            try:
                jours.append(date.fromisoformat(chemin.stem))
            except ValueError:
                continue
        return sorted(jours)

    def charger(self, compte: str, jour: date) -> JournalJournee | None:
        """Le journal de ce compte ce jour-la, ou None s'il n'a pas ete prepare."""
        chemin = self.chemin(compte, jour)
        if not chemin.exists():
            return None
        try:
            return JournalJournee.depuis_dict(json.loads(chemin.read_text(encoding="utf-8")))
        except (OSError, ValueError, KeyError, TypeError) as erreur:
            raise ErreurPersistance(chemin, erreur) from erreur

    def enregistrer(self, journal: JournalJournee) -> None:
        """Ecrit le journal, en remplacant le precedent d'un coup."""
        chemin = self.chemin(journal.compte, journal.date)
        chemin.parent.mkdir(parents=True, exist_ok=True)
        texte = json.dumps(journal.vers_dict(), ensure_ascii=False, indent=2)
        ecrire_atomiquement(chemin, texte + "\n")
