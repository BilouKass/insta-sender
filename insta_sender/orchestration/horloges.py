"""Les horloges de l'organisateur : l'heure reelle, acceleree pour un essai, ou simulee.

Toutes trois satisfont `organisateur.Horloge`. Sorties de l'interface (horloges
reelle et acceleree) et de l'organisateur (simulee) le 2026-12-05 : la racine de
composition choisit l'horloge, elle n'a pas a la definir.
"""

from __future__ import annotations

import time
from datetime import UTC, datetime, timedelta


class HorlogeReelle:
    """L'heure du systeme, et une vraie attente."""

    def maintenant(self) -> datetime:
        """L'instant present, en UTC."""
        return datetime.now(UTC)

    def attendre(self, secondes: float) -> None:
        """Dort."""
        time.sleep(max(0.0, secondes))


class HorlogeAcceleree:
    """Pour un essai : le temps reel passe, mais les attentes entre sessions sont sautees.

    Une session reelle dure sa vraie duree (l'executant dort pour de vrai) ; l'attente
    jusqu'a la suivante, elle, avance l'heure sans dormir. Une journee d'un compte,
    une vingtaine de minutes de sessions, se joue donc en une vingtaine de minutes.
    """

    def __init__(self, depart: datetime) -> None:
        if depart.tzinfo is None:
            raise ValueError("l'heure de depart doit porter son fuseau")
        self._depart = depart
        self._origine = time.monotonic()
        self._saut_s = 0.0

    def maintenant(self) -> datetime:
        """Le depart, plus le temps reel ecoule, plus les attentes sautees."""
        ecoule = time.monotonic() - self._origine + self._saut_s
        return self._depart + timedelta(seconds=ecoule)

    def attendre(self, secondes: float) -> None:
        """Saute l'attente, sans dormir."""
        self._saut_s += max(0.0, secondes)


class HorlogeSimulee:
    """Une heure qui n'avance que quand on attend : une journee se joue en un instant."""

    def __init__(self, depart: datetime) -> None:
        if depart.tzinfo is None:
            raise ValueError("l'heure de depart doit porter son fuseau")
        self._instant = depart

    def maintenant(self) -> datetime:
        """L'instant simule."""
        return self._instant

    def attendre(self, secondes: float) -> None:
        """Avance l'heure simulee, sans dormir ; d'au moins une microseconde si l'on attend.

        `timedelta` arrondit une attente plus courte a zero : l'heure n'avancait plus, et
        une session prevue a 16 h 00 et 0,2 microseconde bouclait sans fin (2026-12-19).
        """
        if secondes > 0:
            self._instant += max(timedelta(seconds=secondes), timedelta.resolution)
