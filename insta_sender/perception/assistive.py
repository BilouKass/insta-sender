"""Ou est le bouton AssistiveTouch : par sa forme, ou par ce qu'un glissement a change.

**Par sa forme** (`reperer`, 2026-12-11). Le 2026-12-10, le bouton n'etait plus dans son
coin mais vers (686, 1060), et la zone interdite, ecrite en dur, gardait l'ancienne place.
Le bouton est translucide, ses gris changent avec le fond, mais pas leur ordre : trois
disques concentriques, du plus clair au centre au plus sombre au bord. La correlation avec
ce profil, aveugle a la luminosite et au contraste, vaut 0,79 a 0,99 sur un fond calme.
Sur les 320 vraies captures du Mac, rien d'autre ne depasse 0,76 au bord droit et 0,79 au bord
gauche. Sur un fond charge (le coeur du fil sous le bouton, l'ecran d'accueil), elle
tombe a 0,5 ou 0,7 : `reperer` rend alors None, et l'appelant garde la place qu'il connait.

**Par un glissement** (`position_apres_glissement`), quand on deplace soi-meme le bouton :
sur un ecran immobile, seules sa place de depart et sa place d'arrivee changent entre la
capture d'avant et celle d'apres.

Releve du 2026-11-30 sur le 1953 : glisse de (686, 100) a (686, 900), il est passe du
coin (628-745 x 5-123) au milieu du bord droit (centre vers y 504) ; il ne suit le doigt
qu'a 55 % environ. Glisse de (686, 504) a (686, 5), il est revenu dans son coin.
Difference moyenne a sa place de depart et d'arrivee : 30 a 83 ; ailleurs, 1,4 au plus.

Une fonction pure : deux captures en entree, aucun acces a l'appareil.
"""

from __future__ import annotations

import io
from functools import lru_cache

import numpy as np

from insta_sender.perception.geometrie import Zone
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

TAILLE = (750, 1334)
X_GAUCHE = TAILLE[0] - X
"""L'abscisse de son centre quand il est au bord gauche (releve le 2026-11-11 : 8-122)."""
PROFIL = (254, 254, 254, 254, 254, 253, 249, 206, 208, 183, 180, 164, 163)
"""Le gris moyen du bouton du centre vers le bord, par anneaux de `PAS_PROFIL` px : releve
du 2026-12-11 sur une page blanche. Seules ses proportions comptent."""
PAS_PROFIL = 4
RAYON = PAS_PROFIL * len(PROFIL) - 2
Y_RECHERCHE = (60, 1275)
CONTRASTE_MIN = 60.0
"""L'ecart au gris moyen (norme) sous lequel un carre est uni : aucune forme a comparer."""
RESSEMBLANCE_MIN = 0.8
RESSEMBLANCE_MIN_GAUCHE = 0.9
"""Plus exigeant a gauche, ou la camera et les reglages ont des boutons ronds (0,79)."""


def _gris(capture: Capture) -> np.ndarray:
    from PIL import Image

    return np.asarray(Image.open(io.BytesIO(capture.donnees)).convert("L")).astype(float)


def zone_du_bouton(y_centre: int, a_gauche: bool = False) -> Zone:
    """La zone interdite autour du bouton centre en `y_centre`, marge comprise."""
    x0, x1 = (0, 140) if a_gauche else (610, 750)
    return Zone(x0, max(0, y_centre - 75), x1, y_centre + 75)


@lru_cache(maxsize=1)
def _modele() -> tuple[np.ndarray, np.ndarray]:
    """Le disque ou l'on compare, et le profil du bouton dessus, centre et norme."""
    ordonnees, abscisses = np.mgrid[-RAYON:RAYON, -RAYON:RAYON] + 0.5
    rayons = np.hypot(ordonnees, abscisses)
    disque = rayons < RAYON
    valeurs = np.array(PROFIL, dtype=float)[(rayons[disque] // PAS_PROFIL).astype(int)]
    valeurs -= valeurs.mean()
    return disque, valeurs / np.linalg.norm(valeurs)


def _meilleure_place(gris: np.ndarray, x: int) -> tuple[float, int]:
    """La meilleure ressemblance le long du bord dont `x` est l'axe, et son ordonnee."""
    disque, modele = _modele()
    meilleure = (0.0, 0)
    for y in range(*Y_RECHERCHE, 2):
        carre = gris[y - RAYON : y + RAYON, x - RAYON : x + RAYON][disque]
        carre = carre - carre.mean()
        norme = float(np.linalg.norm(carre))
        if norme > CONTRASTE_MIN:
            meilleure = max(meilleure, (float(carre @ modele) / norme, y))
    return meilleure


def reperer(capture: Capture) -> Zone | None:
    """La zone interdite autour du bouton s'il se reconnait a sa forme, sinon None.

    None ne dit pas que le bouton est absent : un fond charge le cache. Une capture
    illisible ou d'une autre taille rend None aussi : ce n'est pas a elle de le dire.
    """
    try:
        gris = _gris(capture)
    except (OSError, ValueError):
        return None
    if gris.shape != (TAILLE[1], TAILLE[0]):
        return None
    droite, y_droite = _meilleure_place(gris, X)
    gauche, y_gauche = _meilleure_place(gris, X_GAUCHE)
    if droite >= RESSEMBLANCE_MIN and droite >= gauche:
        return zone_du_bouton(y_droite)
    if gauche >= RESSEMBLANCE_MIN_GAUCHE:
        return zone_du_bouton(y_gauche, a_gauche=True)
    return None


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
