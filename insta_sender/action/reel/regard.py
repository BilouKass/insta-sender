"""Lire une capture avec les catalogues : sur quel ecran sommes-nous.

Des lectures pures, sans geste. Une capture que le catalogue ne lit pas arrete la
session (`SessionInterrompue`), ecrit ici une seule fois.
"""

from __future__ import annotations

from collections.abc import Callable

from insta_sender.action.executant import (
    SessionInterrompue,
)
from insta_sender.action.reel.catalogues import Catalogues
from insta_sender.configuration.journalisation import journal
from insta_sender.perception.ecran_creation import (
    EcranCreation,
    lire_ecran_creation,
)
from insta_sender.perception.ecran_fil import (
    EcranFil,
    lire_ecran_fil,
)
from insta_sender.perception.ecran_messages import (
    EcranMessages,
    lire_ecran_messages,
)
from insta_sender.perception.ecran_post import (
    EcranPost,
    lire_ecran_post,
)
from insta_sender.perception.ecran_profil import (
    EcranProfil,
    lire_ecran_profil,
)
from insta_sender.perception.ecran_recherche import (
    CATALOGUE_REEL_PLEIN_ECRAN_750X1334,
    CATALOGUE_VISIONNEUSE_750X1334,
    EcranRecherche,
    lire_ecran_recherche,
)
from insta_sender.perception.ecran_reels import (
    CatalogueReels,
    EcranReels,
    lire_ecran_reels,
)
from insta_sender.transport.modeles import (
    Capture,
)

_journal = journal("action.reel")


class Regard:
    """Les lectures d'ecran partagees par toutes les surfaces."""

    def __init__(self, catalogues: Catalogues) -> None:
        self._c = catalogues

    def creation(self, capture: Capture) -> EcranCreation:
        """L'ecran de creation (camera, selecteurs, editeur de story) lu sur la capture."""
        try:
            return lire_ecran_creation(capture, self._c.creation)
        except ValueError as erreur:
            raise SessionInterrompue.canal(f"capture illisible : {erreur}") from erreur

    def post(self, capture: Capture) -> EcranPost:
        """L'ecran « New post » et ses suivants lus sur la capture."""
        try:
            return lire_ecran_post(capture, self._c.post)
        except ValueError as erreur:
            raise SessionInterrompue.canal(f"capture illisible : {erreur}") from erreur

    def profil(self, capture: Capture) -> EcranProfil:
        """Le profil, la visionneuse ou la liste d'abonnements lus sur la capture."""
        try:
            return lire_ecran_profil(capture, self._c.profil, self._c.reels)
        except ValueError as erreur:
            raise SessionInterrompue.canal(f"capture illisible : {erreur}") from erreur

    def sur_reels(self, verifier: Callable[[EcranReels], bool]) -> Callable[[Capture], bool]:
        """Une post-condition sur l'ecran des Reels, appliquee a une capture brute."""

        def sur_capture(capture: Capture) -> bool:
            return verifier(self.reels(capture))

        return sur_capture

    def sur_profil(self, capture: Capture) -> bool:
        """Vrai si la capture montre le profil d'un autre compte."""
        try:
            return lire_ecran_profil(capture, self._c.profil, self._c.reels).est_profil
        except ValueError as erreur:
            raise SessionInterrompue.canal(f"capture illisible : {erreur}") from erreur

    def reels(self, capture: Capture) -> EcranReels:
        """Lit une capture ; une capture que le catalogue ne lit pas arrete tout."""
        try:
            return lire_ecran_reels(capture, self._c.reels)
        except ValueError as erreur:
            raise SessionInterrompue.canal(f"capture illisible : {erreur}") from erreur

    def recherche(self, capture: Capture) -> EcranRecherche:
        """L'ecran de recherche lu sur la capture."""
        try:
            return lire_ecran_recherche(capture, self._c.recherche, self._c.reels)
        except ValueError as erreur:
            raise SessionInterrompue.canal(f"capture illisible : {erreur}") from erreur

    def plein_ecran(
        self,
        capture: Capture,
        ordre: tuple[CatalogueReels, ...] = (
            CATALOGUE_VISIONNEUSE_750X1334,
            CATALOGUE_REEL_PLEIN_ECRAN_750X1334,
        ),
    ) -> tuple[EcranReels, CatalogueReels] | None:
        """Un resultat ouvert : la visionneuse, ou un reel plein ecran ; None sinon.

        Il faut la colonne de droite et pas de barre d'onglets : un ecran sombre sans
        colonne (le centre de notifications) n'en est pas un. `ordre` dit quel catalogue
        essayer d'abord.
        """
        for catalogue in ordre:
            try:
                ecran = lire_ecran_reels(capture, catalogue)
            except ValueError as erreur:
                raise SessionInterrompue.canal(f"capture illisible : {erreur}") from erreur
            if not ecran.barre_presente and ecran.decalage_colonne is not None:
                return ecran, catalogue
        return None

    def fil(self, capture: Capture) -> EcranFil:
        """Lit une capture comme le fil ; une capture illisible arrete tout."""
        try:
            return lire_ecran_fil(capture, self._c.fil, self._c.reels)
        except ValueError as erreur:
            raise SessionInterrompue.canal(f"capture illisible : {erreur}") from erreur

    def sur_le_fil(self, capture: Capture) -> bool:
        """Vrai si la capture montre le fil d'accueil."""
        return self.fil(capture).est_fil

    def messages(self, capture: Capture) -> EcranMessages:
        """L'ecran des messages ou de la note lu sur la capture."""
        try:
            return lire_ecran_messages(capture, self._c.messages)
        except ValueError as erreur:
            raise SessionInterrompue.canal(f"capture illisible : {erreur}") from erreur

    def sur_les_messages(self, capture: Capture) -> bool:
        """Vrai si la capture montre l'onglet Messages."""
        return self.messages(capture).est_messages
