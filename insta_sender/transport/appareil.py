"""Les contrats qu'une plateforme d'appareils doit remplir.

`Appareil` est le socle : tout adaptateur l'implemente en entier. `flux()` et
`pointeur_temps_reel()` sont les deux capacites facultatives ; elles rendent None
quand l'appareil ne les a pas, et leur presence doit concorder avec
`capacites.flux_ips` et `capacites.pointeur_hz` (la suite de contrat le verifie).

Une session sur un appareil s'ouvre et se ferme toujours par `session_appareil`,
meme en echec : chez ALI elle declare et relache le bail de controle, chez
iRemotech elle ferme les deux WebSockets, qui consomment le forfait tant qu'ils
restent ouverts.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Protocol

from insta_sender.transport.capacites import CapacitesAppareil
from insta_sender.transport.consommation import Consommation, ConsommationAgence, ModeleCout
from insta_sender.transport.modeles import (
    Accuse,
    Capture,
    DescriptionAppareil,
    EtatAppareil,
    MediaEnvoye,
    MediaSurAppareil,
    Primitive,
)
from insta_sender.transport.suivi import SuiviComptes


class SourceTrames(Protocol):
    """Un flux d'images poussees par la plateforme ; la derniere est toujours la."""

    def ouvrir(self) -> None:
        """Ouvre le flux ; les trames recues se decomptent du forfait a partir d'ici."""
        ...

    def fermer(self) -> None:
        """Ferme le flux. Sans effet s'il l'est deja."""
        ...

    def derniere_trame(self) -> Capture | None:
        """La trame la plus recente, ou None si aucune n'est encore arrivee.

        Leve `DiffusionCoupee` quand le flux est tombe sans retour : l'appelant
        retombe sur une capture ou rouvre le flux, il ne sert jamais une image
        perimee comme si elle etait fraiche.
        """
        ...

    @property
    def trames_recues(self) -> int:
        """Le nombre de trames recues depuis l'ouverture."""
        ...


class CanalPointeur(Protocol):
    """Un canal ou l'on diffuse soi-meme les positions du pointeur."""

    @property
    def cadence_max_hz(self) -> int:
        """Messages par seconde a ne pas depasser."""
        ...

    def deplacer(self, x: int, y: int, appuye: bool) -> None:
        """Place le pointeur en (x, y), bouton tenu ou relache."""
        ...


class Appareil(Protocol):
    """Un telephone pilote a distance, quelle que soit la plateforme."""

    @property
    def identifiant(self) -> str:
        """L'identifiant de l'appareil chez sa plateforme."""
        ...

    @property
    def capacites(self) -> CapacitesAppareil:
        """Ce que l'appareil sait jouer, dans l'espace de sa capture."""
        ...

    def etat(self) -> EtatAppareil:
        """En ligne, diffuse, qui le tient."""
        ...

    def ouvrir(self, etiquette: str) -> None:
        """Prend l'appareil pour une session, sous un nom lisible par une personne."""
        ...

    def fermer(self) -> None:
        """Rend l'appareil et ferme tout canal ouvert. Sans effet si deja fait."""
        ...

    def capture(self) -> Capture:
        """Une image de l'ecran a l'instant de l'appel."""
        ...

    def executer(self, primitive: Primitive) -> Accuse:
        """Joue une primitive. Leve `PrimitiveNonSupportee` avant tout appel reseau."""
        ...

    def envoyer_media(self, chemin: Path) -> MediaEnvoye:
        """Depose un fichier dans la galerie de l'appareil."""
        ...

    def retirer_media(self, reference: str) -> None:
        """Retire de la galerie un fichier que l'on y a depose ; sans effet s'il n'y est plus.

        Leve si le retrait ne peut pas etre confirme : le fichier est alors tenu pour
        encore present, jamais pour efface.
        """
        ...

    def lister_medias(self) -> list[MediaSurAppareil]:
        """Les fichiers que l'on a deposes sur l'appareil, du plus recent au plus ancien."""
        ...

    def flux(self) -> SourceTrames | None:
        """Le flux d'images, ou None si l'appareil n'en a pas."""
        ...

    def pointeur_temps_reel(self) -> CanalPointeur | None:
        """Le canal temps reel du pointeur, ou None si l'appareil n'en a pas."""
        ...

    def consommation(self) -> Consommation:
        """Ce que l'appareil a consomme du forfait du jour.

        Raises:
            ErreurPlateforme: la plateforme ne repond pas, ou sa reponse ne se lit pas.
        """
        ...

    def consommation_agence(self) -> ConsommationAgence | None:
        """Les credits de l'agence aujourd'hui ; None si la plateforme ne le dit pas.

        Raises:
            ErreurPlateforme: la plateforme ne repond pas, ou sa reponse ne se lit pas.
        """
        ...


class Plateforme(Protocol):
    """Un fournisseur d'appareils : inventaire, acces a un appareil, couts."""

    @property
    def nom(self) -> str:
        """Le nom court de la plateforme, celui des parametres et du journal."""
        ...

    @property
    def modele_cout(self) -> ModeleCout:
        """La facon dont la plateforme decompte et ce qu'elle inclut."""
        ...

    def lister_appareils(self) -> list[DescriptionAppareil]:
        """Les appareils que la cle atteint."""
        ...

    def appareil(self, identifiant: str) -> Appareil:
        """L'appareil designe ; leve une `ErreurPlateforme` s'il est inconnu."""
        ...

    def suivi_instagram(self) -> SuiviComptes | None:
        """Le suivi des comptes Instagram par la plateforme ; None si elle n'en a pas."""
        ...

    def fermer(self) -> None:
        """Rend les ressources de la plateforme (connexions). Sans effet si deja fait."""
        ...


@contextmanager
def session_appareil(appareil: Appareil, etiquette: str) -> Iterator[Appareil]:
    """Ouvre l'appareil, le rend, et le ferme dans tous les cas."""
    appareil.ouvrir(etiquette)
    try:
        yield appareil
    finally:
        appareil.fermer()
