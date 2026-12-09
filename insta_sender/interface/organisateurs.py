"""Lancer et arreter l'organisateur d'un telephone depuis l'API (W4, 2026-11-15).

L'organisateur (`insta organiser`) vit toute la journee d'un telephone ; le serveur ne
le fait pas tourner dans son propre processus, il le confie a un pilote :

- `PiloteProcessus` (par defaut, en local) : un processus fils
  `insta organiser --telephone T --jours 0`, dont la sortie va dans
  `donnees/rapports/organisateur_<T>.log` ; il meurt avec le serveur ;
- `PiloteSystemd` (sur le serveur, `INSTA_API_PILOTE_ORGANISATEUR=systemd`) : le
  service utilisateur `insta-organisateur@<T>.service` (modele dans
  `deploiement/systemd/`), qui survit aux redemarrages de l'API et repart apres une
  panne. Le plafond de credits du jour passe par `donnees/organisateurs/<T>.env`.

Dans les deux cas l'arret envoie un SIGINT, comme un Ctrl+C : l'organisateur ferme
Instagram et reprend sa journee au lancement suivant sans rejouer une session.
"""

from __future__ import annotations

import re
import signal
import subprocess
import sys
import threading
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import IO, Any, Protocol, TypedDict

from insta_sender.interface.operations.erreurs import ErreurOperation

_TELEPHONE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
ARRET_S = 90.0
"""Delai laisse a l'organisateur pour fermer Instagram apres le SIGINT."""


def valider_telephone(telephone: str) -> str:
    """L'identifiant du telephone : rien qui puisse sortir d'un nom d'unite ou d'argument."""
    if not _TELEPHONE.match(telephone):
        raise ErreurOperation("argument", f"identifiant de telephone impropre : {telephone!r}")
    return telephone


class OrganisateurDecrit(TypedDict):
    """La forme JSON de l'etat d'un organisateur."""

    telephone: str
    actif: bool
    depuis: str | None
    pid: int | None
    pilote: str
    journal: str | None
    en_relance: bool
    relances: int | None


@dataclass(frozen=True)
class EtatOrganisateur:
    """Ce qu'un pilote sait d'un organisateur."""

    telephone: str
    actif: bool
    depuis: str | None = None
    pid: int | None = None
    pilote: str = ""
    journal: str | None = None
    en_relance: bool = False
    """Demarre mais entre deux echecs : systemd attend RestartSec avant de relancer."""
    relances: int | None = None
    """Relances automatiques depuis le dernier lancement (systemd seulement)."""

    def vers_dict(self) -> OrganisateurDecrit:
        """La forme JSON, pour la ligne de commande et l'API."""
        decrit: OrganisateurDecrit = {
            "telephone": self.telephone,
            "actif": self.actif,
            "depuis": self.depuis,
            "pid": self.pid,
            "pilote": self.pilote,
            "journal": self.journal,
            "en_relance": self.en_relance,
            "relances": self.relances,
        }
        return decrit


class PiloteOrganisateurs(Protocol):
    """Lance, arrete et decrit les organisateurs, un par telephone."""

    nom: str

    def lancer(self, telephone: str, plafond_credits: float) -> EtatOrganisateur: ...

    def arreter(self, telephone: str) -> EtatOrganisateur: ...

    def etat(self, telephone: str) -> EtatOrganisateur: ...

    def fermer(self) -> None: ...


# ---------------------------------------------------------------------------
# Processus fils
# ---------------------------------------------------------------------------


@dataclass
class _Lance:
    processus: subprocess.Popen[bytes]
    depuis: str
    journal: Path
    sortie: IO[bytes]


class PiloteProcessus:
    """Un processus fils par telephone ; tous arretes a la fermeture du serveur."""

    nom = "processus"

    def __init__(
        self,
        dossier_rapports: Callable[[], Path],
        commande: list[str] | None = None,
        arret_s: float = ARRET_S,
    ) -> None:
        self.dossier_rapports = dossier_rapports
        self.commande = commande or [sys.executable, "-m", "insta_sender.interface.cli"]
        self.arret_s = arret_s
        self._lances: dict[str, _Lance] = {}
        self._verrou = threading.Lock()

    def lancer(self, telephone: str, plafond_credits: float) -> EtatOrganisateur:
        """Demarre `insta organiser --jours 0` pour le telephone.

        Raises:
            ErreurOperation: `organisateur.deja_lance`.
        """
        valider_telephone(telephone)
        with self._verrou:
            if self._actif(telephone):
                raise ErreurOperation(
                    "organisateur.deja_lance", f"un organisateur tourne deja pour {telephone}"
                )
            dossier = self.dossier_rapports()
            dossier.mkdir(parents=True, exist_ok=True)
            journal = dossier / f"organisateur_{telephone}.log"
            sortie = journal.open("ab")
            options: dict[str, Any] = {}
            # `sys.platform`, et non `os.name` : mypy ne restreint que lui, et la
            # constante n'existe que sous Windows.
            if sys.platform == "win32":
                options["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
            else:
                options["start_new_session"] = True
            processus = subprocess.Popen(
                [
                    *self.commande,
                    "organiser",
                    "--telephone",
                    telephone,
                    "--jours",
                    "0",
                    "--plafond-credits",
                    f"{plafond_credits:g}",
                ],
                stdin=subprocess.DEVNULL,
                stdout=sortie,
                stderr=subprocess.STDOUT,
                **options,
            )
            depuis = datetime.now(UTC).isoformat(timespec="seconds")
            self._lances[telephone] = _Lance(processus, depuis, journal, sortie)
            return self._etat(telephone)

    def arreter(self, telephone: str) -> EtatOrganisateur:
        """SIGINT (Ctrl+C), puis l'arret force si l'organisateur ne rend pas la main.

        Raises:
            ErreurOperation: `organisateur.non_lance`.
        """
        valider_telephone(telephone)
        with self._verrou:
            if not self._actif(telephone):
                raise ErreurOperation(
                    "organisateur.non_lance", f"aucun organisateur ne tourne pour {telephone}"
                )
            self._arreter(self._lances[telephone])
            return self._etat(telephone)

    def etat(self, telephone: str) -> EtatOrganisateur:
        """Actif ou non, depuis quand, son PID et son journal."""
        with self._verrou:
            return self._etat(telephone)

    def fermer(self) -> None:
        """Arrete tous les organisateurs lances : ils meurent avec le serveur."""
        with self._verrou:
            for lance in self._lances.values():
                if lance.processus.poll() is None:
                    self._arreter(lance)

    def _actif(self, telephone: str) -> bool:
        lance = self._lances.get(telephone)
        return lance is not None and lance.processus.poll() is None

    def _arreter(self, lance: _Lance) -> None:
        processus = lance.processus
        interruption = getattr(signal, "CTRL_BREAK_EVENT", signal.SIGINT)
        try:
            processus.send_signal(interruption)
            processus.wait(timeout=self.arret_s)
        except (subprocess.TimeoutExpired, OSError, ValueError):
            processus.kill()
            processus.wait(timeout=10)
        finally:
            lance.sortie.close()

    def _etat(self, telephone: str) -> EtatOrganisateur:
        lance = self._lances.get(telephone)
        if lance is None:
            return EtatOrganisateur(telephone, False, pilote=self.nom)
        actif = lance.processus.poll() is None
        return EtatOrganisateur(
            telephone,
            actif,
            depuis=lance.depuis,
            pid=lance.processus.pid if actif else None,
            pilote=self.nom,
            journal=str(lance.journal),
        )


# ---------------------------------------------------------------------------
# systemd
# ---------------------------------------------------------------------------

Executeur = Callable[[list[str]], "subprocess.CompletedProcess[str]"]


def _systemctl(arguments: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["systemctl", "--user", *arguments],
        capture_output=True,
        text=True,
        check=False,
        timeout=180,
    )


class PiloteSystemd:
    """Le service utilisateur `insta-organisateur@<telephone>`, par `systemctl --user`."""

    nom = "systemd"

    def __init__(
        self, dossier_env: Callable[[], Path], executer: Executeur = _systemctl
    ) -> None:
        self.dossier_env = dossier_env
        self.executer = executer

    @staticmethod
    def unite(telephone: str) -> str:
        """Le nom de l'unite du telephone."""
        return f"insta-organisateur@{valider_telephone(telephone)}.service"

    def lancer(self, telephone: str, plafond_credits: float) -> EtatOrganisateur:
        """Ecrit le plafond du jour et demarre le service.

        Raises:
            ErreurOperation: `organisateur.deja_lance`, ou `interne` si systemctl echoue.
        """
        if self.etat(telephone).actif:
            raise ErreurOperation(
                "organisateur.deja_lance", f"un organisateur tourne deja pour {telephone}"
            )
        dossier = self.dossier_env()
        dossier.mkdir(parents=True, exist_ok=True)
        (dossier / f"{telephone}.env").write_text(
            f"PLAFOND={plafond_credits:g}\n", encoding="utf-8"
        )
        self._systemctl(["start", self.unite(telephone)])
        return self.etat(telephone)

    def arreter(self, telephone: str) -> EtatOrganisateur:
        """Arrete le service ; l'unite envoie SIGINT et attend que Instagram soit ferme.

        Raises:
            ErreurOperation: `organisateur.non_lance`.
        """
        if not self.etat(telephone).actif:
            raise ErreurOperation(
                "organisateur.non_lance", f"aucun organisateur ne tourne pour {telephone}"
            )
        self._systemctl(["stop", self.unite(telephone)])
        return self.etat(telephone)

    def etat(self, telephone: str) -> EtatOrganisateur:
        """`systemctl show` : etat actif, depuis quand, PID principal, relances.

        Une unite qui echoue reste `activating` / `auto-restart` pendant RestartSec :
        elle compte comme active (on peut l'arreter), et `en_relance` le dit.
        """
        resultat = self.executer(
            [
                "show",
                self.unite(telephone),
                "--property=ActiveState,SubState,NRestarts,ActiveEnterTimestamp,MainPID",
            ]
        )
        valeurs = dict(
            ligne.split("=", 1) for ligne in resultat.stdout.splitlines() if "=" in ligne
        )
        actif = valeurs.get("ActiveState") in ("active", "activating", "reloading")
        pid = int(valeurs.get("MainPID") or 0) or None
        relances = valeurs.get("NRestarts", "")
        return EtatOrganisateur(
            telephone,
            actif,
            depuis=(valeurs.get("ActiveEnterTimestamp") or None) if actif else None,
            pid=pid if actif else None,
            pilote=self.nom,
            journal=f"journalctl --user -u {self.unite(telephone)}",
            en_relance=actif and valeurs.get("SubState") == "auto-restart",
            relances=int(relances) if relances.isdigit() else None,
        )

    def fermer(self) -> None:
        """Rien : les services survivent au serveur, c'est leur raison d'etre."""

    def _systemctl(self, arguments: list[str]) -> None:
        resultat = self.executer(arguments)
        if resultat.returncode != 0:
            raise ErreurOperation(
                "interne", f"systemctl --user {' '.join(arguments)} : {resultat.stderr[:300]}"
            )
