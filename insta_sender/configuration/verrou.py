"""Un verrou entre processus, pour un fichier que plusieurs organisateurs modifient.

Un organisateur tourne par telephone, et tous partagent le registre de derivation.
Remplacer ce fichier d'un coup (`ecrire_atomiquement`) ne suffit pas : deux
processus qui lisent, modifient puis ecrivent chacun de leur cote effacent leurs
changements. Celui qui tient le verrou est seul a faire les trois.

Le verrou porte sur un fichier a part, jamais supprime. Le fichier de donnees ne
convient pas : chaque ecriture le remplace par un autre, et deux processus
verrouilleraient deux fichiers differents sous le meme nom. Le systeme libere le
verrou a la mort du processus : un arret brutal ne bloque personne.

Il vaut pour une seule machine : un dossier partage sur le reseau ne le garantit pas.
"""

from __future__ import annotations

import os
import sys
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

ATTENTE_MAX_S = 30.0
"""Le verrou se tient moins d'une seconde : au-dela, un processus est fige."""
PAUSE_S = 0.01
"""Entre deux essais."""


class ErreurVerrou(Exception):
    """Le verrou n'a pas ete obtenu a temps : un autre processus le garde."""

    code = "persistance.verrou"

    def __init__(self, chemin: Path, attente_s: float) -> None:
        super().__init__(
            f"{chemin.name} tenu par un autre processus depuis plus de {attente_s:g} s"
        )
        self.chemin = chemin
        self.message = str(self)


@contextmanager
def verrouiller(chemin: Path, attente_max_s: float = ATTENTE_MAX_S) -> Iterator[None]:
    """Tient seul le verrou `chemin` le temps du bloc ; le fichier est cree au besoin.

    Non reentrant : le reprendre dans le bloc attendrait jusqu'a l'echec.

    Raises:
        ErreurVerrou: si un autre le tient encore apres `attente_max_s`.
    """
    chemin.parent.mkdir(parents=True, exist_ok=True)
    descripteur = os.open(chemin, os.O_RDWR | os.O_CREAT, 0o644)
    try:
        limite = time.monotonic() + attente_max_s
        while not _prendre(descripteur):
            if time.monotonic() >= limite:
                raise ErreurVerrou(chemin, attente_max_s)
            time.sleep(PAUSE_S)
        try:
            yield
        finally:
            _rendre(descripteur)
    finally:
        os.close(descripteur)


# mypy ne restreint une plateforme que par `sys.platform`, pas par `os.name`.
if sys.platform == "win32":
    import msvcrt

    def _prendre(descripteur: int) -> bool:
        os.lseek(descripteur, 0, os.SEEK_SET)
        try:
            msvcrt.locking(descripteur, msvcrt.LK_NBLCK, 1)
        except PermissionError:
            return False
        return True

    def _rendre(descripteur: int) -> None:
        os.lseek(descripteur, 0, os.SEEK_SET)
        msvcrt.locking(descripteur, msvcrt.LK_UNLCK, 1)

else:
    import fcntl

    def _prendre(descripteur: int) -> bool:
        try:
            fcntl.flock(descripteur, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return False
        return True

    def _rendre(descripteur: int) -> None:
        fcntl.flock(descripteur, fcntl.LOCK_UN)
