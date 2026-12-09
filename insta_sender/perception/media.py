"""Un media tel que la galerie ou le selecteur le montre : rogne au centre, a la taille voulue.

Sorti le 2026-12-09 de trois copies du meme calcul (`ecran_creation.vignette_du_fichier`,
`ecran_post.grille_du_fichier` et `ecran_post._image_dans_case`) : on compare un fichier
depose a ce qu'Instagram en montre, il faut le recadrer exactement comme lui.
"""

from __future__ import annotations

import io

import numpy as np


def media_recadre(donnees: bytes, largeur: int, hauteur: int, mode: str = "RGB") -> np.ndarray:
    """Le media rogne au centre a la forme `largeur` x `hauteur`, puis mis a cette taille.

    Rend les pixels en flottants, une couche par canal du `mode` PIL.
    """
    from PIL import Image

    image = Image.open(io.BytesIO(donnees)).convert(mode)
    largeur_image, hauteur_image = image.size
    cible = largeur / hauteur
    if largeur_image / hauteur_image > cible:
        garde = round(hauteur_image * cible)
        image = image.crop(
            ((largeur_image - garde) // 2, 0, (largeur_image + garde) // 2, hauteur_image)
        )
    else:
        garde = round(largeur_image / cible)
        image = image.crop(
            (0, (hauteur_image - garde) // 2, largeur_image, (hauteur_image + garde) // 2)
        )
    image = image.resize((largeur, hauteur))
    return np.asarray(image).astype(float)
