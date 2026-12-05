"""Les contrats de la perception, cote moteur et cote appareil.

`Perception` est ce que `MoteurSession` consomme : les caracteristiques
observables du contenu affiche. `session.perception_simulee.PerceptionSimulee` la
remplit par tirage ; la perception reelle de C2 la remplira par lecture de l'image.
Le moteur ne sait pas laquelle il a.

`Capteur` est ce que les actions consomment : une image, au prix que le besoin
declare (`conception/boucle_perception.md`, section 2). `CapteurAppareil` en est
l'implementation sur n'importe quel `Appareil` : la derniere trame du flux quand
il y en a un, sinon une capture.

`zones_masquees` dit quelles zones de l'image la plateforme salit : le curseur iOS
juste apres un geste, le bouton d'AssistiveTouch. Le classificateur les ignore.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from contextlib import suppress
from dataclasses import asdict, dataclass
from enum import StrEnum
from typing import Protocol

from insta_sender.transport.appareil import Appareil
from insta_sender.transport.capacites import CapacitesAppareil
from insta_sender.transport.erreurs import DiffusionCoupee
from insta_sender.transport.modeles import Capture


class BesoinPerception(StrEnum):
    """Le regard minimal dont une action a besoin, du moins cher au plus cher."""

    AUCUN = "aucun"
    TRAME = "trame"
    """La derniere image disponible ; gratuite si un flux est ouvert."""
    CAPTURE = "capture"
    """Une image prise apres l'appel, pour verifier ce qu'on vient de faire."""
    TEXTE = "texte"
    """Une capture, puis une lecture de texte sur une zone."""


@dataclass(frozen=True)
class Observation:
    """Une image et le besoin qui l'a demandee."""

    besoin: BesoinPerception
    image: Capture | None
    horodatage: float


@dataclass(frozen=True)
class CaracteristiquesContenu:
    """Ce que l'ecran dit du contenu qui vient de s'afficher.

    Chaque champ est une variable des gardes du fichier de regles
    (`scenario/expressions.py`, `VARIABLES_CONNUES`) : un test y veille.
    """

    contenu_dans_niche: bool
    engagement_visible_eleve: bool
    story_de_femme: bool
    deja_abonne: bool

    def vers_contexte(self) -> dict[str, bool]:
        """Les variables a poser dans le contexte du moteur, dans l'ordre des champs."""
        return asdict(self)


class Perception(Protocol):
    """Ce que le moteur de session lit de l'ecran.

    Une perception reelle lit l'image ; elle n'a aucun hasard a tirer. La
    perception simulee recoit son flux aleatoire a sa construction.
    """

    def nouveau_contenu(self, orientation: str | None) -> CaracteristiquesContenu:
        """Les caracteristiques observables du contenu qui vient de s'afficher."""
        ...


class Capteur(Protocol):
    """Ce qu'une action demande pour voir l'ecran."""

    def observer(self, besoin: BesoinPerception) -> Observation:
        """Une observation au moins aussi fraiche que le besoin l'exige."""
        ...


class CapteurAppareil:
    """Le capteur sur un appareil quelconque.

    Le flux n'est ni ouvert ni ferme ici : c'est l'executeur de session qui le
    tient, parce qu'il se decompte du forfait tant qu'il est ouvert.
    """

    def __init__(
        self, appareil: Appareil, horloge: Callable[[], float] = time.monotonic
    ) -> None:
        self.appareil = appareil
        self.horloge = horloge

    def observer(self, besoin: BesoinPerception) -> Observation:
        """La trame du flux pour `TRAME` quand il y en a une, une capture sinon."""
        if besoin is BesoinPerception.AUCUN:
            return Observation(besoin, None, self.horloge())
        image: Capture | None = None
        if besoin is BesoinPerception.TRAME:
            flux = self.appareil.flux()
            if flux is not None:
                with suppress(DiffusionCoupee):
                    image = flux.derniere_trame()
        if image is None:
            image = self.appareil.capture()
        return Observation(besoin, image, self.horloge())


def zones_masquees(
    capacites: CapacitesAppareil, dernier_point: tuple[int, int] | None = None
) -> list[tuple[int, int, int, int]]:
    """Les rectangles `(x, y, largeur, hauteur)` a ignorer dans l'image.

    Les artefacts permanents toujours ; les autres seulement si un geste vient
    d'avoir lieu, centres sur son dernier point et rognes au bord de l'ecran.
    """
    zones: list[tuple[int, int, int, int]] = []
    for artefact in capacites.artefacts:
        if not artefact.permanent and dernier_point is None:
            continue
        if artefact.x is not None and artefact.y is not None:
            x, y = artefact.x, artefact.y
        elif dernier_point is not None:
            x = dernier_point[0] - artefact.largeur // 2
            y = dernier_point[1] - artefact.hauteur // 2
        else:
            continue
        x0, y0 = max(0, x), max(0, y)
        x1 = min(capacites.largeur, x + artefact.largeur)
        y1 = min(capacites.hauteur, y + artefact.hauteur)
        if x1 > x0 and y1 > y0:
            zones.append((x0, y0, x1 - x0, y1 - y0))
    return zones
