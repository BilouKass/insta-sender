"""Ce qu'un appareil sait jouer, declare comme des donnees.

C'est le point qui rend les plateformes interchangeables sans les rendre
equivalentes. Un socle commun (tap, balayage entre deux points, texte, touche,
capture) que tout appareil sait jouer ; au-dessus, des capacites qu'il a ou non :
un chemin libre, un pointeur temps reel, un flux d'images, un appui de duree
reglable. La couche geste lit ces capacites pour reduire une trajectoire a ce
que l'appareil sait jouer, et journalise ce que la reduction a perdu.

Ce sont des valeurs, pas des types : la sonde change des nombres, jamais une
signature. Les valeurs de reference de chaque plateforme sont dans `profils.py`.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from insta_sender.transport.erreurs import PrimitiveNonSupportee
from insta_sender.transport.modeles import (
    AppuiLong,
    Balayage,
    Chemin,
    Defilement,
    FermerApplication,
    OuvrirApplication,
    Primitive,
    Tap,
    Texte,
)


@dataclass(frozen=True)
class Artefact:
    """Un objet que la plateforme dessine dans l'image et qu'Instagram n'affiche pas.

    Le curseur iOS juste apres un geste, le bouton flottant d'AssistiveTouch. La
    perception masque ces zones avant de comparer des gabarits.
    """

    nom: str
    largeur: int
    hauteur: int
    x: int | None = None
    """Coin haut gauche ; None pour un objet centre sur le dernier point touche."""
    y: int | None = None
    permanent: bool = True
    """Faux pour ce qui n'apparait qu'apres un geste, comme le curseur."""


@dataclass(frozen=True)
class CapacitesAppareil:
    """Les capacites d'un appareil, dans l'espace de coordonnees de sa capture."""

    largeur: int
    hauteur: int

    chemin_max_points: int = 0
    """Points d'une primitive `Chemin` ; 0 si la plateforme n'en a pas."""
    duree_balayage_fixe_ms: int | None = None
    """Duree imposee de tout balayage (330 ms chez ALI) ; None si elle se regle."""
    pointeur_hz: int = 0
    """Cadence maximale du canal temps reel ; 0 s'il n'y en a pas. Descriptif seulement
    depuis le 2026-12-10 : aucun pilote ne s'en sert (`archive/temps_reel/`)."""
    flux_ips: float = 0.0
    """Images par seconde du flux ; 0 s'il n'y en a pas."""

    appui_tap_reglable: bool = False
    appui_tap_ms: tuple[int, int] = (0, 0)
    """Bornes de `Tap.appui_ms` quand l'appui se regle."""
    appui_long_ms: tuple[int, int] = (0, 10_000)
    defilement: bool = False
    texte_max: int = 0
    applications: frozenset[str] = frozenset()
    fermeture_application: bool = False
    """La plateforme sait fermer l'application au premier plan (`FermerApplication`)."""

    variation_serveur: bool = False
    """La plateforme sait varier elle-meme un balayage ; on la coupe toujours."""
    artefacts: tuple[Artefact, ...] = ()
    signaux_a_eviter: frozenset[str] = field(default_factory=frozenset)
    """Usages connus pour laisser une trace cote Instagram, par exemple
    `ouverture_par_application_tierce`."""

    def dans_l_ecran(self, x: int, y: int) -> bool:
        """Vrai si le point est dans l'espace de la capture."""
        return 0 <= x < self.largeur and 0 <= y < self.hauteur

    def verifier(self, primitive: Primitive) -> None:
        """Leve `PrimitiveNonSupportee` si l'appareil ne sait pas jouer la primitive.

        Appelee par chaque adaptateur avant tout appel reseau, et par le rejeu :
        une primitive refusee ne coute rien.
        """
        raison = self._refus(primitive)
        if raison is not None:
            raise PrimitiveNonSupportee(f"{type(primitive).__name__} : {raison}")

    def _refus(self, primitive: Primitive) -> str | None:
        """Pourquoi la primitive ne peut pas etre jouee ici ; None si elle le peut."""
        match primitive:
            case Tap(x, y, appui_ms):
                return self._refus_tap(x, y, appui_ms)
            case AppuiLong(x, y, appui_ms):
                return self._refus_appui_long(x, y, appui_ms)
            case Balayage(x1, y1, x2, y2):
                return self._refus_balayage(x1, y1, x2, y2)
            case Chemin(points, duree_ms):
                return self._refus_chemin(points, duree_ms)
            case Defilement(x, y, dy):
                return self._refus_defilement(x, y, dy)
            case Texte(texte):
                if not 0 < len(texte) <= self.texte_max:
                    return f"{len(texte)} caracteres, au plus {self.texte_max}"
            case OuvrirApplication(cible):
                if cible not in self.applications:
                    return f"application {cible!r} non ouvrable"
            case FermerApplication():
                if not self.fermeture_application:
                    return "pas de fermeture d'application sur cette plateforme"
        return None

    def _refus_tap(self, x: int, y: int, appui_ms: int | None) -> str | None:
        if not self.dans_l_ecran(x, y):
            return f"({x}, {y}) hors de l'ecran"
        if appui_ms is None:
            return None
        if not self.appui_tap_reglable:
            return "duree d'appui non reglable"
        return _hors_bornes(appui_ms, self.appui_tap_ms)

    def _refus_appui_long(self, x: int, y: int, appui_ms: int) -> str | None:
        if not self.dans_l_ecran(x, y):
            return f"({x}, {y}) hors de l'ecran"
        return _hors_bornes(appui_ms, self.appui_long_ms)

    def _refus_balayage(self, x1: int, y1: int, x2: int, y2: int) -> str | None:
        if not (self.dans_l_ecran(x1, y1) and self.dans_l_ecran(x2, y2)):
            return "extremite hors de l'ecran"
        if (x1, y1) == (x2, y2):
            return "balayage de longueur nulle"
        return None

    def _refus_chemin(self, points: tuple[tuple[int, int], ...], duree_ms: int) -> str | None:
        if self.chemin_max_points == 0:
            return "pas de chemin sur cette plateforme"
        if not 2 <= len(points) <= self.chemin_max_points:
            return f"{len(points)} points, attendu 2 a {self.chemin_max_points}"
        if any(not self.dans_l_ecran(x, y) for x, y in points):
            return "point hors de l'ecran"
        if duree_ms <= 0:
            return "duree nulle"
        return None

    def _refus_defilement(self, x: int, y: int, dy: int) -> str | None:
        if not self.defilement:
            return "pas de defilement sur cette plateforme"
        if not self.dans_l_ecran(x, y) or dy == 0:
            return "depart hors de l'ecran ou course nulle"
        return None


def _hors_bornes(appui_ms: int, bornes: tuple[int, int]) -> str | None:
    """Pourquoi la duree d'appui sort des bornes ; None si elle y est."""
    bas, haut = bornes
    if not bas <= appui_ms <= haut:
        return f"appui de {appui_ms} ms hors de [{bas}, {haut}]"
    return None
