"""Reduire une trajectoire a ce que l'appareil sait jouer, et dire ce qui s'est perdu.

Deux fonctions pures, une par famille de pilote.

`reduire_temps_reel` garde la trajectoire telle quelle, reechantillonnee a la
cadence du canal : c'est le seul chemin ou le profil de vitesse survit.

`reduire_rest` la ramene a une primitive : un `Chemin` a vitesse constante quand
la plateforme en a un (iRemotech), un `Balayage` entre deux points a la marche
fixe de la plateforme sinon (ALI, 8 pas en 0,33 s, la vitesse ne depend plus que
de la course), un `Tap` ou un `AppuiLong` pour une pression.

Chaque reduction porte ses `pertes`, des noms stables : `profil_vitesse`,
`forme`, `duree`, `duree_appui`, `points_fusionnes`. L'executeur les journalise
avec la session : on doit toujours savoir avec quelle fidelite un geste a ete joue.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from insta_sender.geste.trajectoire import Trajectoire, TypeGeste, vers_pixels
from insta_sender.transport.capacites import CapacitesAppareil
from insta_sender.transport.modeles import AppuiLong, Balayage, Chemin, Primitive, Tap

SEUIL_APPUI_LONG_MS = 500
"""Au-dela, iOS lit un appui long ; un tap plus long devient un `AppuiLong`."""


class Fidelite(StrEnum):
    """Comment le geste a ete joue, du plus fidele au moins fidele."""

    TEMPS_REEL = "temps_reel"
    CHEMIN = "chemin"
    MARCHE_FIXE = "marche_fixe"
    APPUI = "appui"


@dataclass(frozen=True)
class Reduction:
    """Ce qu'on enverra, et ce que cela coute en fidelite.

    `positions` pour un canal temps reel, des triplets `(t_ms, x, y)` en pixels ;
    `primitives` pour un pilote REST. Jamais les deux.
    """

    fidelite: Fidelite
    primitives: tuple[Primitive, ...] = ()
    positions: tuple[tuple[float, int, int], ...] = ()
    pertes: frozenset[str] = frozenset()
    ecart_duree_ms: float = 0.0
    """Duree jouee moins duree voulue, quand la plateforme impose la sienne."""


def _borner(valeur: float, bornes: tuple[int, int]) -> int:
    bas, haut = bornes
    return int(min(max(round(valeur), bas), haut))


def reduire_temps_reel(trajectoire: Trajectoire, capacites: CapacitesAppareil) -> Reduction:
    """Les positions a diffuser, au plus une par periode du canal.

    Le premier et le dernier point sont toujours gardes : le poser et la levee
    sont la ou le geste agit. Un point trop proche du dernier remplace le point
    garde precedent plutot que de resserrer la cadence.
    """
    if capacites.pointeur_hz <= 0:
        raise ValueError("cet appareil n'a pas de canal temps reel")
    periode = 1000.0 / capacites.pointeur_hz
    gardes: list[tuple[float, float, float]] = [trajectoire.points[0]]
    for point in trajectoire.points[1:-1]:
        if point[0] - gardes[-1][0] >= periode:
            gardes.append(point)
    if len(trajectoire.points) > 1:
        dernier = trajectoire.points[-1]
        if len(gardes) > 1 and dernier[0] - gardes[-1][0] < periode:
            gardes[-1] = dernier
        else:
            gardes.append(dernier)
    positions = tuple(
        (t, *vers_pixels(x, y, capacites.largeur, capacites.hauteur)) for t, x, y in gardes
    )
    pertes = (
        frozenset({"points_fusionnes"})
        if len(gardes) < len(trajectoire.points)
        else frozenset()
    )
    return Reduction(Fidelite.TEMPS_REEL, positions=positions, pertes=pertes)


def reduire_rest(trajectoire: Trajectoire, capacites: CapacitesAppareil) -> Reduction:
    """Une primitive REST que l'appareil accepte, et ce qu'elle a perdu."""
    if trajectoire.type is TypeGeste.BALAYAGE:
        return _balayage(trajectoire, capacites)
    return _appui(trajectoire, capacites)


def _appui(trajectoire: Trajectoire, capacites: CapacitesAppareil) -> Reduction:
    x, y = vers_pixels(*trajectoire.depart, capacites.largeur, capacites.hauteur)
    voulu = trajectoire.duree_ms
    if trajectoire.type is TypeGeste.APPUI_LONG or voulu > SEUIL_APPUI_LONG_MS:
        joue = _borner(voulu, capacites.appui_long_ms)
        pertes = {"duree_appui"} if joue != round(voulu) else set()
        return Reduction(
            Fidelite.APPUI,
            primitives=(AppuiLong(x, y, joue),),
            pertes=frozenset(pertes),
            ecart_duree_ms=joue - voulu,
        )
    if capacites.appui_tap_reglable:
        joue = _borner(voulu, capacites.appui_tap_ms)
        pertes = {"duree_appui"} if joue != round(voulu) else set()
        return Reduction(
            Fidelite.APPUI,
            primitives=(Tap(x, y, joue),),
            pertes=frozenset(pertes),
            ecart_duree_ms=joue - voulu,
        )
    return Reduction(Fidelite.APPUI, primitives=(Tap(x, y),), pertes=frozenset({"duree_appui"}))


def _balayage(trajectoire: Trajectoire, capacites: CapacitesAppareil) -> Reduction:
    pixels = [
        vers_pixels(x, y, capacites.largeur, capacites.hauteur)
        for _, x, y in trajectoire.points
    ]
    if capacites.chemin_max_points >= 2:
        retenus = _sous_echantillonner(pixels, capacites.chemin_max_points)
        pertes = {"profil_vitesse"}
        if len(retenus) < len(pixels):
            pertes.add("points_fusionnes")
        chemin = Chemin(tuple(retenus), max(1, round(trajectoire.duree_ms)))
        return Reduction(Fidelite.CHEMIN, primitives=(chemin,), pertes=frozenset(pertes))
    (x1, y1), (x2, y2) = pixels[0], pixels[-1]
    pertes = {"profil_vitesse", "forme"}
    ecart = 0.0
    if capacites.duree_balayage_fixe_ms is not None:
        ecart = capacites.duree_balayage_fixe_ms - trajectoire.duree_ms
        if ecart != 0:
            pertes.add("duree")
    return Reduction(
        Fidelite.MARCHE_FIXE,
        primitives=(Balayage(x1, y1, x2, y2),),
        pertes=frozenset(pertes),
        ecart_duree_ms=ecart,
    )


def _sous_echantillonner(points: list[tuple[int, int]], maximum: int) -> list[tuple[int, int]]:
    """Au plus `maximum` points, extremites comprises, sans doublon consecutif."""
    if len(points) > maximum:
        dernier = len(points) - 1
        indices = sorted({round(i * dernier / (maximum - 1)) for i in range(maximum)})
        points = [points[i] for i in indices]
    retenus = [points[0]]
    for point in points[1:]:
        if point != retenus[-1]:
            retenus.append(point)
    return retenus
