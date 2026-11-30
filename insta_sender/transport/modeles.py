"""Le vocabulaire commun a toutes les plateformes : primitives, capture, accuse.

Une **primitive** est la plus petite chose qu'on demande a un appareil : un tap,
un balayage, un texte. Chaque adaptateur la traduit dans son API ; le reste du
projet ne connait que ces classes. Les coordonnees sont toujours en pixels de la
capture, l'espace dans lequel les deux plateformes etudiees attendent leurs
actions (`snapshot.width` et `height` chez iRemotech, `screen` chez ALI).

Un **accuse** dit ce que la plateforme a repondu, jamais si l'action a eu lieu.
Il n'a volontairement aucun champ « reussi » : ALI repond `effect_observed: false`
a tout geste, iRemotech ne dit rien de l'ecran. Seule une post-condition lue sur
l'image prouve qu'une action a eu lieu (`conception/boucle_perception.md`, 3).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any


class NomTouche(StrEnum):
    """Les boutons et touches systeme, nommes une fois pour toutes les plateformes."""

    ACCUEIL = "accueil"
    MULTITACHE = "multitache"
    VERROUILLAGE = "verrouillage"
    ENTREE = "entree"
    EFFACER = "effacer"


@dataclass(frozen=True)
class Tap:
    """Une pression breve. `appui_ms` vaut None quand on laisse la plateforme choisir."""

    x: int
    y: int
    appui_ms: int | None = None


@dataclass(frozen=True)
class AppuiLong:
    """Une pression tenue `appui_ms` millisecondes au meme point."""

    x: int
    y: int
    appui_ms: int


@dataclass(frozen=True)
class Balayage:
    """Un balayage trace exactement d'un point a l'autre, au rythme de la plateforme."""

    x1: int
    y1: int
    x2: int
    y2: int


@dataclass(frozen=True)
class Chemin:
    """Une ligne brisee parcourue en `duree_ms`, vitesse constante par trait."""

    points: tuple[tuple[int, int], ...]
    duree_ms: int


@dataclass(frozen=True)
class Defilement:
    """Faire defiler la vue de `dy` pixels a partir de (x, y), positif vers le bas."""

    x: int
    y: int
    dy: int


@dataclass(frozen=True)
class Texte:
    """Saisir un texte dans le champ qui a le focus."""

    texte: str


@dataclass(frozen=True)
class Touche:
    """Presser un bouton ou une touche systeme."""

    nom: NomTouche


@dataclass(frozen=True)
class OuvrirApplication:
    """Ouvrir une application par son nom commun : `instagram`, `reglages`, `photos`."""

    cible: str


@dataclass(frozen=True)
class FermerApplication:
    """Fermer l'application au premier plan, par le selecteur d'apps, comme a la main.

    Elle ne choisit pas l'application : c'est celle qui est devant. Ajoutee le
    2026-11-14 : Instagram se ferme a la fin de chaque session.
    """


@dataclass(frozen=True)
class Recentrer:
    """Remettre le pointeur a une position connue (`recalibrate`, `calibrate`)."""


Primitive = (
    Tap
    | AppuiLong
    | Balayage
    | Chemin
    | Defilement
    | Texte
    | Touche
    | OuvrirApplication
    | FermerApplication
    | Recentrer
)
"""Tout ce qu'on peut demander a un appareil par `Appareil.executer`."""


@dataclass(frozen=True)
class Capture:
    """Une image de l'ecran, en JPEG, avec la taille de son espace de coordonnees.

    `prise_le` est l'instant de reception, en secondes d'une horloge monotone
    locale : c'est ce qui permet de savoir si une image est posterieure a un geste.
    """

    donnees: bytes
    largeur: int
    hauteur: int
    prise_le: float


@dataclass(frozen=True)
class Accuse:
    """Ce que la plateforme a repondu a une primitive.

    `confirme` : l'appareil dit avoir pris la commande (`device_ack` chez ALI).
    `effet_observe` : la plateforme a-t-elle vu l'ecran changer ; None quand elle
    ne pretend pas le savoir. Ni l'un ni l'autre ne remplace une post-condition.
    """

    primitive: Primitive
    confirme: bool
    effet_observe: bool | None = None
    donnees: dict[str, Any] = field(default_factory=dict)


class Controle(StrEnum):
    """Qui tient l'appareil en ce moment."""

    LIBRE = "libre"
    NOUS = "nous"
    PERSONNE = "personne"
    """Une personne de l'equipe a pris la main, au tableau de bord."""
    AUTOMATE = "automate"
    """Un autre script, ou une automatisation de la plateforme."""


@dataclass(frozen=True)
class EtatAppareil:
    """L'appareil peut-il etre pilote maintenant, et sinon pourquoi."""

    en_ligne: bool
    diffuse: bool
    """L'ecran est recopie vers la plateforme ; sans cela, ni capture ni geste."""
    controle: Controle = Controle.LIBRE


@dataclass(frozen=True)
class DescriptionAppareil:
    """Une ligne de l'inventaire d'une plateforme."""

    identifiant: str
    nom: str
    plateforme: str
    etat: EtatAppareil
    version_ios: str | None = None


@dataclass(frozen=True)
class MediaEnvoye:
    """Un fichier remis a l'appareil, avec ce qu'il faut pour le retrouver ou l'effacer."""

    reference: str
    nom_fichier: str
    octets: int


@dataclass(frozen=True)
class MediaSurAppareil:
    """Un fichier que la plateforme a envoye a l'appareil, et ou en est sa livraison.

    `statut` reprend celui de la plateforme : `queued`, `sending`, `delivered`,
    `failed`, `removing` ou `removed`. Seul ce que nous avons envoye y figure, pas le
    reste de la galerie du telephone.
    """

    reference: str
    statut: str
    erreur: str | None = None

    @property
    def present(self) -> bool:
        """Vrai tant que le fichier peut encore etre dans la galerie du telephone."""
        return self.statut not in ("removed", "queued")
