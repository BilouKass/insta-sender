"""Les baux des telephones allumes : la garantie qu'aucun ne reste allume apres un plantage.

Un processus tue ne peut pas eteindre son telephone. Donc chaque allumage ecrit un
bail, identifiant du telephone, numero de processus, hote et heure, et chaque
commande commence par un balayage : tout bail dont le processus est mort designe
un telephone a eteindre. Un telephone oublie coute dix dollars par jour, c'est la
raison d'etre de ce module.

Un fichier JSON par telephone, ecrit atomiquement comme les etats de compte.

**Un numero de processus ne suffit pas.** Windows reattribue un numero des qu'il est
libre : un bail dont le processus est mort redevient « vivant » quand un autre
processus herite du numero, et le telephone n'est plus jamais balaye. Le bail
enregistre donc aussi l'heure de creation du processus, et un processus vivant
dont l'heure de creation differe est un autre processus. Quand cette heure n'est
pas lisible, sur une plateforme sans moyen simple de la lire, l'age maximal d'un
bail reste le garde-fou.
"""

from __future__ import annotations

import json
import os
import socket
import sys
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

TOLERANCE_CREATION_S = 1.0
"""Ecart admis entre deux lectures de l'heure de creation d'un meme processus."""


@dataclass(frozen=True)
class Bail:
    """Un telephone allume par un processus, a un instant donne."""

    telephone: str
    processus: int
    hote: str
    debut: datetime
    cree_processus: float | None = None
    """Heure de creation du processus, en secondes depuis l'epoque Unix, ou None."""

    def vers_dict(self) -> dict[str, object]:
        """Forme JSON, `debut` en ISO 8601 UTC."""
        return {
            "telephone": self.telephone,
            "processus": self.processus,
            "hote": self.hote,
            "debut": self.debut.astimezone(UTC).isoformat(),
            "cree_processus": self.cree_processus,
        }

    @classmethod
    def depuis_dict(cls, donnees: dict[str, object]) -> Bail:
        """Relit la forme JSON. Un bail ancien, sans heure de creation, reste lisible."""
        cree = donnees.get("cree_processus")
        return cls(
            telephone=str(donnees["telephone"]),
            processus=int(str(donnees["processus"])),
            hote=str(donnees["hote"]),
            debut=datetime.fromisoformat(str(donnees["debut"])),
            cree_processus=None if cree is None else float(str(cree)),
        )


def _kernel32() -> Any:
    """kernel32 avec des types exacts : une poignee est un pointeur, pas un int 32 bits."""
    import ctypes
    from ctypes import wintypes

    noyau = ctypes.WinDLL("kernel32", use_last_error=True)
    noyau.OpenProcess.restype = wintypes.HANDLE
    noyau.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    noyau.CloseHandle.argtypes = (wintypes.HANDLE,)
    return noyau


PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
STILL_ACTIVE = 259


def processus_vivant(pid: int) -> bool:
    """Le processus existe-t-il encore sur cette machine.

    Sur Windows, `os.kill(pid, 0)` n'est pas une interrogation : il termine le
    processus. On passe par l'API systeme, en lecture seule.
    """
    if pid <= 0:
        return False
    if sys.platform == "win32":
        import ctypes

        noyau = _kernel32()
        poignee = noyau.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if not poignee:
            return False
        try:
            code = ctypes.c_ulong()
            if not noyau.GetExitCodeProcess(poignee, ctypes.byref(code)):
                return False
            return int(code.value) == STILL_ACTIVE
        finally:
            noyau.CloseHandle(poignee)
    else:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return False
        except PermissionError:
            return True
        return True


def instant_creation_processus(pid: int) -> float | None:
    """L'heure de creation du processus, en secondes Unix, ou None si illisible.

    Windows : `GetProcessTimes`, en centaines de nanosecondes depuis 1601. Linux :
    le champ 22 de `/proc/<pid>/stat`, en tops d'horloge depuis le demarrage, plus
    l'heure de demarrage lue dans `/proc/stat`. Ailleurs : None.
    """
    if pid <= 0:
        return None
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes

        noyau = _kernel32()
        poignee = noyau.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if not poignee:
            return None
        try:
            creation, sortie, systeme, utilisateur = (wintypes.FILETIME() for _ in range(4))
            if not noyau.GetProcessTimes(
                poignee,
                ctypes.byref(creation),
                ctypes.byref(sortie),
                ctypes.byref(systeme),
                ctypes.byref(utilisateur),
            ):
                return None
            centaines_ns = (creation.dwHighDateTime << 32) | creation.dwLowDateTime
            return float(centaines_ns / 1e7 - 11_644_473_600)
        finally:
            noyau.CloseHandle(poignee)
    else:
        try:
            stat = Path(f"/proc/{pid}/stat").read_text(encoding="utf-8")
            tops = int(stat.rsplit(")", 1)[1].split()[19])
            demarrage = next(
                int(ligne.split()[1])
                for ligne in Path("/proc/stat").read_text(encoding="utf-8").splitlines()
                if ligne.startswith("btime ")
            )
            return demarrage + tops / os.sysconf("SC_CLK_TCK")
        except (OSError, ValueError, IndexError, StopIteration):
            return None


def bail_vivant(bail: Bail) -> bool:
    """Le processus du bail vit-il encore, et est-ce bien le meme processus.

    Un processus vivant dont l'heure de creation differe de celle du bail a herite du
    numero : celui du bail est mort.
    """
    if not processus_vivant(bail.processus):
        return False
    if bail.cree_processus is None:
        return True
    actuelle = instant_creation_processus(bail.processus)
    if actuelle is None:
        return True
    return abs(actuelle - bail.cree_processus) <= TOLERANCE_CREATION_S


class DepotBaux:
    """Les baux d'une machine, un fichier par telephone."""

    def __init__(self, dossier: str | Path) -> None:
        self.dossier = Path(dossier)
        self.dossier.mkdir(parents=True, exist_ok=True)

    def _chemin(self, telephone: str) -> Path:
        if not telephone or any(c in telephone for c in '/\\:*?"<>|'):
            raise ValueError(
                f"identifiant de telephone impropre a un nom de fichier : {telephone!r}"
            )
        return self.dossier / f"{telephone}.json"

    def prendre(self, telephone: str, maintenant: datetime | None = None) -> Bail:
        """Ecrit le bail de ce processus pour ce telephone, en remplacant un bail precedent."""
        bail = Bail(
            telephone=telephone,
            processus=os.getpid(),
            hote=socket.gethostname(),
            debut=maintenant or datetime.now(UTC),
            cree_processus=instant_creation_processus(os.getpid()),
        )
        chemin = self._chemin(telephone)
        temporaire = chemin.with_suffix(".json.tmp")
        temporaire.write_text(
            json.dumps(bail.vers_dict(), ensure_ascii=False, indent=2), encoding="utf-8"
        )
        temporaire.replace(chemin)
        return bail

    def rendre(self, telephone: str) -> None:
        """Efface le bail. Sans erreur s'il n'existe plus."""
        self._chemin(telephone).unlink(missing_ok=True)

    def actifs(self) -> list[Bail]:
        """Tous les baux presents, tries par telephone."""
        baux = []
        for chemin in sorted(self.dossier.glob("*.json")):
            baux.append(Bail.depuis_dict(json.loads(chemin.read_text(encoding="utf-8"))))
        return baux

    def orphelins(
        self,
        vivant: Callable[[Bail], bool] = bail_vivant,
        age_max: timedelta | None = None,
        maintenant: datetime | None = None,
    ) -> list[Bail]:
        """Les baux de cet hote a eteindre : processus mort, ou bail plus vieux que `age_max`.

        Un bail pris sur une autre machine n'est pas juge : on ne sait pas si son
        processus vit. Il est rendu tel quel par `actifs`, et c'est a l'operateur de
        trancher avec `eteindre-tout`.
        """
        hote = socket.gethostname()
        instant = maintenant or datetime.now(UTC)
        return [
            b
            for b in self.actifs()
            if b.hote == hote
            and ((age_max is not None and instant - b.debut > age_max) or not vivant(b))
        ]
