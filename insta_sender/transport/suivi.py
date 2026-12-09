"""Le suivi des comptes Instagram par la plateforme : abonnes, vues, publications.

Contrat sorti de `transport.aliremote.instagram` le 2026-12-09 : l'interface lit les
stats par `Plateforme.suivi_instagram()`, sans connaitre l'adaptateur. ALI le fournit
(page « Instagram » de son tableau de bord) ; le rejeu, non.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol


@dataclass(frozen=True)
class CompteSuivi:
    """Un compte Instagram suivi par ALI, sur un de nos telephones."""

    identifiant: str
    pseudo: str
    statut: str
    """`pending` avant la premiere lecture, `active`, ou `unavailable`."""
    suivi: bool
    abonnes: int
    variation_abonnes: int
    """Abonnes gagnes dans la fenetre, negatif pour perdus."""
    publications: int
    vues: int
    nouvelles_vues: int
    appareil: str | None
    """Le `public_id` du telephone ou le compte est connecte."""
    lu_le: str | None
    """La derniere lecture par ALI (ISO 8601)."""

    def vers_dict(self) -> dict[str, Any]:
        """Pour la ligne de commande et l'API."""
        return {
            "identifiant": self.identifiant,
            "pseudo": self.pseudo,
            "statut": self.statut,
            "suivi": self.suivi,
            "abonnes": self.abonnes,
            "variation_abonnes": self.variation_abonnes,
            "publications": self.publications,
            "vues": self.vues,
            "nouvelles_vues": self.nouvelles_vues,
            "appareil": self.appareil,
            "lu_le": self.lu_le,
        }


@dataclass(frozen=True)
class PublicationSuivie:
    """Un post ou un reel d'un compte suivi, et ses chiffres."""

    identifiant: str
    code: str
    genre: str
    """`post` ou `reel`."""
    url: str
    pseudo: str
    legende: str | None
    publiee_le: str | None
    vues: int | None
    likes: int | None
    commentaires: int | None
    nouvelles_vues: int

    def vers_dict(self) -> dict[str, Any]:
        """Pour la ligne de commande et l'API."""
        return {
            "identifiant": self.identifiant,
            "code": self.code,
            "genre": self.genre,
            "url": self.url,
            "pseudo": self.pseudo,
            "legende": self.legende,
            "publiee_le": self.publiee_le,
            "vues": self.vues,
            "likes": self.likes,
            "commentaires": self.commentaires,
            "nouvelles_vues": self.nouvelles_vues,
        }


class SuiviComptes(Protocol):
    """Les comptes suivis et leurs publications, en lecture."""

    def comptes(self, fenetre: str = "7d") -> list[CompteSuivi]:
        """Les comptes suivis, et leurs chiffres sur la fenetre.

        Raises:
            ValueError: une fenetre que la plateforme ne connait pas.
            ErreurPlateforme: la plateforme ne repond pas, ou sa reponse ne se lit pas.
        """
        ...

    def publications(
        self,
        *,
        compte: str | None = None,
        fenetre: str = "7d",
        tri: str = "newest",
        limite: int = 60,
    ) -> tuple[list[PublicationSuivie], bool]:
        """Les publications d'un compte (son identifiant) ou de tous, et si la liste est
        tronquee.

        Raises:
            ValueError: une fenetre, un tri ou une limite impropre.
            ErreurPlateforme: la plateforme ne repond pas, ou sa reponse ne se lit pas.
        """
        ...
