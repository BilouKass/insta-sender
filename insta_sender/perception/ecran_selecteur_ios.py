"""Lire le selecteur d'apps d'iOS : ou est la carte d'Instagram, pour la lancer vers le haut.

Ajoute le 2026-12-11. `app_close` d'ALI n'a pas ferme Instagram sur le 1953 alors que
c'etait la seule application ouverte : sa carte est alors centree (x de 100 a 650), et
non au bord droit comme quand plusieurs cartes s'empilent.

Releve du 2026-12-11 (`captures/releve_statut_compte/20261211/14_selecteur.jpg`, hors
depot) : l'icone de l'application est au-dessus de sa carte, centree en (156, 121), a
56 px du bord gauche de la carte. Celle d'Instagram mele orange (0,32) et magenta (0,35) ;
sur les 320 vraies captures du Mac, aucune position de cette rangee ne mele les deux. La
position de l'icone quand plusieurs cartes s'empilent n'est pas relevee : le geste part
de l'icone trouvee, pas d'une place fixe.

Une fonction pure : une capture en entree, aucun acces a l'appareil.
"""

from __future__ import annotations

import io

import numpy as np

from insta_sender.perception.ecran_accueil_ios import parts_orange_magenta
from insta_sender.transport.modeles import Capture

TAILLE = (750, 1334)
Y_ICONE = 121
"""Le centre de la rangee des icones, au-dessus des cartes."""
DEMI_COTE = 24
PART_MIN = 0.15
"""Part d'orange et part de magenta : 0,32 et 0,35 relevees, jamais les deux ailleurs."""


def icone_instagram_au_selecteur(capture: Capture) -> int | None:
    """L'abscisse de l'icone d'Instagram au-dessus de sa carte, ou None si elle n'y est pas.

    Raises:
        ValueError: si la capture n'est pas de 750 x 1334.
    """
    from PIL import Image

    image = Image.open(io.BytesIO(capture.donnees)).convert("RGB")
    if image.size != TAILLE:
        raise ValueError(f"capture de {image.size[0]} x {image.size[1]}, attendu 750 x 1334")
    bande = np.asarray(image)[Y_ICONE - DEMI_COTE : Y_ICONE + DEMI_COTE]
    meilleure: tuple[float, int] | None = None
    for x in range(DEMI_COTE, TAILLE[0] - DEMI_COTE, 4):
        part = min(parts_orange_magenta(bande[:, x - DEMI_COTE : x + DEMI_COTE]))
        if part >= PART_MIN and (meilleure is None or part > meilleure[0]):
            meilleure = (part, x)
    return None if meilleure is None else meilleure[1]
