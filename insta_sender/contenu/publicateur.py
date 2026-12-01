"""Le publicateur : ce qui met un media en ligne, et dit si c'est fait.

Tranche le 2026-09-21 : notre executeur publie tout, posts, stories, stories a la
une, reels et carrousels, dans nos sessions. La tache de reel de GeeLark n'est
pas retenue : elle tournerait hors de nos sessions, hors des regles de placement
et hors du budget du jour.

Deux implementations prevues. `PublicateurSimule`, ici, pour le simulateur : il
journalise et reussit toujours. `PublicateurAppareil`, en V3 bis : il poussera le
media dans la galerie du telephone, deroulera le parcours avec nos gestes,
verifiera par post-condition, puis effacera le media.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Protocol

from insta_sender.contenu.moulinette import MediaPret
from insta_sender.scenario.placement_publications import PublicationPrevue


class IssuePublication(StrEnum):
    """Ce qu'est devenue une publication tentee."""

    REUSSIE = "reussie"
    ECHEC_SILENCIEUX = "echec_silencieux"
    """Instagram a accepte le geste, mais la post-condition ne voit rien."""
    BLOQUEE = "bloquee"
    INTERROMPUE = "interrompue"


@dataclass(frozen=True)
class ResultatPublication:
    """L'issue d'une publication et ce que la post-condition a releve."""

    issue: IssuePublication
    preuve: str = ""
    adresse: str | None = None


class Publicateur(Protocol):
    """Publie un media prepare et verifie le resultat par post-condition."""

    def publier(self, media: MediaPret, prevue: PublicationPrevue) -> ResultatPublication:
        """Met le media en ligne comme le prevoit le calendrier, epinglage compris."""
        ...


@dataclass
class PublicateurSimule:
    """Pour le simulateur : ne publie rien, retient ce qui aurait ete publie."""

    publies: list[tuple[MediaPret, PublicationPrevue]] = field(default_factory=list)

    def publier(self, media: MediaPret, prevue: PublicationPrevue) -> ResultatPublication:
        """Retient la publication et la declare reussie."""
        self.publies.append((media, prevue))
        return ResultatPublication(IssuePublication.REUSSIE, preuve="simulee")


@dataclass
class PublicateurExecutant:
    """Pour les vraies journees : l'executant reel a deja publie pendant la session.

    A la cloture, une publication emise est une publication que l'executant a faite
    (« Your story » ou « Share » touche, le fil revenu) ou dont l'effet est incertain ;
    une publication ratee, jouee a blanc ou refusee n'est pas emise, et sa source est
    liberee. Le publicateur ne fait donc que constater (2026-12-01). La verification
    sur la grille ou l'anneau du profil reste a ecrire.
    """

    def publier(self, media: MediaPret, prevue: PublicationPrevue) -> ResultatPublication:
        """Constate la publication faite par l'executant pendant la session."""
        return ResultatPublication(IssuePublication.REUSSIE, preuve="executant reel")
