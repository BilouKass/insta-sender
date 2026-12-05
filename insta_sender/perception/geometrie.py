"""La geometrie commune a tous les ecrans : un rectangle de la capture.

Sortie de `ecran_reels.py` le 2026-12-05 : les neuf autres lecteurs d'ecran
l'importaient de la, et dependaient des Reels pour un simple rectangle.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Zone:
    """Un rectangle de la capture, bornes basses incluses et hautes exclues."""

    x0: int
    y0: int
    x1: int
    y1: int

    def decaler(self, dy: int) -> Zone:
        """La meme zone, deplacee verticalement de `dy` pixels."""
        return Zone(self.x0, self.y0 + dy, self.x1, self.y1 + dy)

    def contient(self, x: int, y: int) -> bool:
        """Vrai si le point est dans la zone."""
        return self.x0 <= x < self.x1 and self.y0 <= y < self.y1
