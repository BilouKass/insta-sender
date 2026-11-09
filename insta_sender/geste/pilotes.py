"""Jouer une trajectoire sur un appareil, quelle que soit sa plateforme.

Trois pilotes derriere le meme protocole, `PilotePointeur`, qui n'expose qu'une
methode consommant une trajectoire (`conception/gestes.md`, section 6).

`PiloteTempsReel` diffuse les positions sur le canal temps reel, bouton tenu du
poser a la levee, cadence tenue par une horloge locale. `PiloteRest` envoie une
primitive par l'API, apres reduction. `PiloteRejeu` n'envoie rien et retient.

`choisir_pilote` prend le plus fidele que l'appareil permet. Le nom du pilote
voyage dans chaque `GesteJoue`, pour que le journal de session le porte.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from contextlib import suppress
from dataclasses import dataclass, field
from typing import Protocol

from insta_sender.geste.reduction import Reduction, reduire_rest, reduire_temps_reel
from insta_sender.geste.trajectoire import Trajectoire
from insta_sender.transport.appareil import Appareil, CanalPointeur
from insta_sender.transport.capacites import CapacitesAppareil
from insta_sender.transport.modeles import Accuse


@dataclass(frozen=True)
class GesteJoue:
    """Ce qui a ete envoye pour une trajectoire, et par quel pilote."""

    pilote: str
    reduction: Reduction
    accuses: tuple[Accuse, ...] = ()


class PilotePointeur(Protocol):
    """Ce qui transforme une trajectoire en mouvement du pointeur."""

    @property
    def nom(self) -> str:
        """Le nom journalise avec chaque geste."""
        ...

    def jouer(self, trajectoire: Trajectoire) -> GesteJoue:
        """Joue la trajectoire entiere et rend ce qui a ete envoye."""
        ...


class PiloteRest:
    """Une primitive par geste, par l'API de la plateforme."""

    nom = "rest"

    def __init__(self, appareil: Appareil) -> None:
        self.appareil = appareil

    def jouer(self, trajectoire: Trajectoire) -> GesteJoue:
        """Reduit la trajectoire a une primitive et l'execute."""
        reduction = reduire_rest(trajectoire, self.appareil.capacites)
        accuses = tuple(self.appareil.executer(p) for p in reduction.primitives)
        return GesteJoue(self.nom, reduction, accuses)


class PiloteTempsReel:
    """Les positions diffusees une a une, a l'heure de la trajectoire."""

    nom = "temps_reel"

    def __init__(
        self,
        canal: CanalPointeur,
        capacites: CapacitesAppareil,
        horloge: Callable[[], float] = time.monotonic,
        attendre: Callable[[float], None] = time.sleep,
    ) -> None:
        self.canal = canal
        self.capacites = capacites
        self.horloge = horloge
        self.attendre = attendre

    def jouer(self, trajectoire: Trajectoire) -> GesteJoue:
        """Amene le pointeur au depart sans appuyer, appuie, suit, relache.

        Le bouton est relache meme si le canal echoue en cours de route : un
        pointeur reste appuye est un appui long sur ce qui se trouve dessous.
        """
        reduction = reduire_temps_reel(trajectoire, self.capacites)
        positions = reduction.positions
        _, x_depart, y_depart = positions[0]
        self.canal.deplacer(x_depart, y_depart, False)
        dernier = (x_depart, y_depart)
        debut = self.horloge()
        try:
            for t_ms, x, y in positions:
                delai = debut + t_ms / 1000.0 - self.horloge()
                if delai > 0:
                    self.attendre(delai)
                self.canal.deplacer(x, y, True)
                dernier = (x, y)
        except BaseException:
            with suppress(Exception):
                self.canal.deplacer(*dernier, False)
            raise
        self.canal.deplacer(*dernier, False)
        return GesteJoue(self.nom, reduction)


@dataclass
class PiloteRejeu:
    """N'envoie rien : reduit comme le ferait l'appareil, et retient."""

    capacites: CapacitesAppareil
    joues: list[GesteJoue] = field(default_factory=list)
    nom: str = "rejeu"

    def jouer(self, trajectoire: Trajectoire) -> GesteJoue:
        """Reduit selon les capacites et ajoute au journal."""
        if self.capacites.pointeur_hz > 0:
            reduction = reduire_temps_reel(trajectoire, self.capacites)
        else:
            reduction = reduire_rest(trajectoire, self.capacites)
        geste = GesteJoue(self.nom, reduction)
        self.joues.append(geste)
        return geste


def choisir_pilote(appareil: Appareil) -> PilotePointeur:
    """Le pilote le plus fidele que l'appareil permet : temps reel, sinon REST."""
    canal = appareil.pointeur_temps_reel()
    if canal is not None:
        return PiloteTempsReel(canal, appareil.capacites)
    return PiloteRest(appareil)
