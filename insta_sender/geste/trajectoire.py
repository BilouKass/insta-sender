"""Une trajectoire : le geste voulu, en temps et en unites normalisees.

Un geste est une serie temporelle, pas un nuage de points (`conception/gestes.md`,
section 1) : l'ordre et les intervalles portent le profil de vitesse. Les points
sont des triplets `(t_ms, x, y)`, le temps en millisecondes depuis le poser, les
coordonnees entre 0 et 1 sur la largeur et la hauteur de l'ecran. Ni pression ni
surface : aucun pointeur ne les transmet. La mise en pixels n'a lieu qu'a la
reduction, avec la taille de capture de l'appareil.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from enum import StrEnum

COURSE_MIN_BALAYAGE = 0.01
"""Un balayage plus court qu'un centieme d'ecran n'en est pas un."""


class TypeGeste(StrEnum):
    """Les trois formes de geste qu'un pointeur unique sait produire."""

    TAP = "tap"
    APPUI_LONG = "appui_long"
    BALAYAGE = "balayage"


@dataclass(frozen=True)
class Trajectoire:
    """Un geste complet, calcule avant le premier envoi.

    Pour un tap ou un appui long, le premier point donne la position et le dernier
    instant la duree d'appui ; les points intermediaires sont le tremblement.
    """

    type: TypeGeste
    points: tuple[tuple[float, float, float], ...]

    def __post_init__(self) -> None:
        self.verifier_invariants()

    def verifier_invariants(self) -> None:
        """Leve ValueError si la trajectoire est impossible a jouer."""
        if not self.points:
            raise ValueError("trajectoire vide")
        if self.points[0][0] != 0:
            raise ValueError("le premier point doit etre a t = 0")
        for (t_avant, _, _), (t_apres, _, _) in zip(self.points, self.points[1:], strict=False):
            if not t_apres > t_avant:
                raise ValueError("les instants doivent croitre strictement")
        for _, x, y in self.points:
            if not (0.0 <= x <= 1.0 and 0.0 <= y <= 1.0):
                raise ValueError(f"point ({x}, {y}) hors de l'ecran normalise")
        if self.type is TypeGeste.BALAYAGE:
            if len(self.points) < 2:
                raise ValueError("un balayage a au moins deux points")
            if self.course < COURSE_MIN_BALAYAGE:
                raise ValueError(f"balayage de course {self.course:.4f}, trop court")

    @property
    def duree_ms(self) -> float:
        """Du poser a la levee."""
        return self.points[-1][0]

    @property
    def depart(self) -> tuple[float, float]:
        """Le point de poser."""
        return self.points[0][1], self.points[0][2]

    @property
    def arrivee(self) -> tuple[float, float]:
        """Le point de levee."""
        return self.points[-1][1], self.points[-1][2]

    @property
    def course(self) -> float:
        """La distance du poser a la levee, en unites normalisees."""
        (x1, y1), (x2, y2) = self.depart, self.arrivee
        return math.hypot(x2 - x1, y2 - y1)


def vers_pixels(x: float, y: float, largeur: int, hauteur: int) -> tuple[int, int]:
    """Un point normalise dans l'espace de pixels d'une capture."""
    return round(x * (largeur - 1)), round(y * (hauteur - 1))
