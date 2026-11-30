"""Ou est le bouton AssistiveTouch apres un glissement : la difference de deux captures.

Le bouton est translucide et palit au repos : sa forme ne se reconnait pas d'un ecran a
l'autre (gris clair sur la legende, presque invisible sur l'ecran d'accueil). Ce qui se
reconnait, c'est son deplacement : sur un ecran immobile, seules sa place de depart et
sa place d'arrivee changent entre la capture d'avant et celle d'apres.

Releve du 2026-11-30 sur le 1953 : glisse de (686, 100) a (686, 900), il est passe du
coin (628-745 x 5-123) au milieu du bord droit (centre vers y 504) ; il ne suit le doigt
qu'a 55 % environ. Glisse de (686, 504) a (686, 5), il est revenu dans son coin.
Difference moyenne a sa place de depart et d'arrivee : 30 a 83 ; ailleurs, 1,4 au plus.

Une fonction pure : deux captures en entree, aucun acces a l'appareil.
"""

from __future__ import annotations

import io

import numpy as np

from insta_sender.perception.ecran_reels import Zone
from insta_sender.transport.modeles import Capture

BANDE_X = (628, 745)
"""Le bord droit ou le bouton se tient, en largeur."""
HAUTEUR = 118
"""La hauteur du bouton."""
X = 686
"""L'abscisse de son centre, la ou le doigt le saisit."""
Y_COIN = 64
"""Le centre du bouton dans son coin en haut a droite."""
GLISSEMENT_ECARTER = (X, 100, X, 900)
"""Du coin vers le milieu du bord droit (y ~ 504 a l'arrivee)."""
Y_RANGER = 5
"""Ou le doigt le lache pour le ramener dans son coin."""
SEUIL = 15.0
"""La difference moyenne a sa place de depart et d'arrivee : 30 au moins relevee."""
CALME_MAX = 4.0
"""La difference moyenne du reste de l'ecran : 1,4 au plus relevee."""
RESTE = Zone(0, 150, 600, 1150)


def _gris(capture: Capture) -> np.ndarray:
    from PIL import Image

    return np.asarray(Image.open(io.BytesIO(capture.donnees)).convert("L")).astype(float)


def zone_du_bouton(y_centre: int) -> Zone:
    """La zone interdite autour du bouton centre en `y_centre`, marge comprise."""
    return Zone(610, max(0, y_centre - 75), 750, y_centre + 75)


def position_apres_glissement(avant: Capture, apres: Capture, y_depart: int) -> int | None:
    """Le centre vertical du bouton apres un glissement depuis `y_depart`, ou None.

    None si le bouton n'a pas quitte sa place, si aucune autre place n'a change de
    facon franche, ou si le reste de l'ecran a bouge (le glissement n'a pas saisi le
    bouton mais fait defiler l'ecran, ou l'ecran a change tout seul).
    """
    gris_avant, gris_apres = _gris(avant), _gris(apres)
    if gris_avant.shape != gris_apres.shape:
        return None
    difference = np.abs(gris_avant - gris_apres)
    reste = difference[RESTE.y0 : RESTE.y1, RESTE.x0 : RESTE.x1]
    if float(reste.mean()) > CALME_MAX:
        return None
    lignes = difference[:, BANDE_X[0] : BANDE_X[1]].mean(axis=1)
    demi = HAUTEUR // 2
    haut, bas = max(0, y_depart - demi), min(len(lignes), y_depart + demi)
    if float(lignes[haut:bas].mean()) < SEUIL:
        return None
    cumul = np.concatenate([[0.0], np.cumsum(lignes)])
    meilleur: tuple[float, int] | None = None
    for debut in range(0, len(lignes) - HAUTEUR + 1, 2):
        centre = debut + demi
        if abs(centre - y_depart) < HAUTEUR:
            continue
        moyenne = float(cumul[debut + HAUTEUR] - cumul[debut]) / HAUTEUR
        if meilleur is None or moyenne > meilleur[0]:
            meilleur = (moyenne, centre)
    if meilleur is None or meilleur[0] < SEUIL:
        return None
    return meilleur[1]
