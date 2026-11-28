"""Ecrire un fichier d'un coup, et dire clairement quand un fichier relu est illisible.

Quatre endroits ecrivent un fichier qui ne doit jamais rester a moitie ecrit :
l'etat des comptes, le registre des publications, le fichier de regles edite et
le `.env`. Ils passent tous par `ecrire_atomiquement` : un fichier temporaire au
nom unique dans le meme dossier, pousse sur le disque (`fsync`), puis remplace
d'un seul `os.replace`. Une coupure de courant laisse l'ancien fichier ou le
nouveau, jamais un fichier vide ; deux ecritures simultanees ne partagent jamais
le meme temporaire.
"""

from __future__ import annotations

import os
import tempfile
from contextlib import suppress
from pathlib import Path


class ErreurPersistance(Exception):
    """Un fichier d'etat existe mais ne se relit pas : il est corrompu, pas l'appelant."""

    code = "persistance.corrompue"

    def __init__(self, chemin: Path, cause: BaseException) -> None:
        super().__init__(f"{chemin.name} illisible : {type(cause).__name__} : {cause}")
        self.chemin = chemin
        self.message = str(self)


def ecrire_atomiquement(chemin: Path, contenu: str | bytes) -> None:
    """Remplace `chemin` par `contenu` d'un coup ; une chaine est ecrite en UTF-8.

    Les fins de ligne ne sont pas touchees : l'appelant les choisit.
    """
    donnees = contenu.encode("utf-8") if isinstance(contenu, str) else contenu
    descripteur, nom = tempfile.mkstemp(
        dir=chemin.parent, prefix=f".{chemin.name}.", suffix=".tmp"
    )
    try:
        with os.fdopen(descripteur, "wb") as fichier:
            fichier.write(donnees)
            fichier.flush()
            os.fsync(fichier.fileno())
        Path(nom).replace(chemin)
    except BaseException:
        with suppress(OSError):
            Path(nom).unlink()
        raise
