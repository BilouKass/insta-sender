"""Le jeu de catalogues d'un modele de telephone : ou sont les choses sur chaque ecran.

Un seul objet, partage par le pilote, le regard, la navigation et les surfaces. Il est
modifiable : quand la publication ecarte le bouton AssistiveTouch, elle remplace le
catalogue des Reels, qui porte les zones interdites, et tous le voient.
"""

from __future__ import annotations

from dataclasses import dataclass

from insta_sender.perception.ecran_accueil_ios import (
    CATALOGUE_ACCUEIL_IOS_750X1334,
    CatalogueAccueilIos,
)
from insta_sender.perception.ecran_creation import (
    CATALOGUE_CREATION_750X1334,
    CatalogueCreation,
)
from insta_sender.perception.ecran_feuille import CATALOGUE_FEUILLE_750X1334, CatalogueFeuille
from insta_sender.perception.ecran_fil import CATALOGUE_FIL_750X1334, CatalogueFil
from insta_sender.perception.ecran_messages import (
    CATALOGUE_MESSAGES_750X1334,
    CatalogueMessages,
)
from insta_sender.perception.ecran_post import CATALOGUE_POST_750X1334, CataloguePost
from insta_sender.perception.ecran_profil import CATALOGUE_PROFIL_750X1334, CatalogueProfil
from insta_sender.perception.ecran_recherche import (
    CATALOGUE_RECHERCHE_750X1334,
    CatalogueRecherche,
)
from insta_sender.perception.ecran_reels import CATALOGUE_REELS_750X1334, CatalogueReels


@dataclass
class Catalogues:
    """Les catalogues de tous les ecrans, pour un format de capture ; 750 x 1334 par defaut."""

    reels: CatalogueReels = CATALOGUE_REELS_750X1334
    """Les Reels, et les zones interdites a tout geste (le bouton AssistiveTouch)."""
    profil: CatalogueProfil = CATALOGUE_PROFIL_750X1334
    feuille: CatalogueFeuille = CATALOGUE_FEUILLE_750X1334
    fil: CatalogueFil = CATALOGUE_FIL_750X1334
    accueil: CatalogueAccueilIos = CATALOGUE_ACCUEIL_IOS_750X1334
    recherche: CatalogueRecherche = CATALOGUE_RECHERCHE_750X1334
    messages: CatalogueMessages = CATALOGUE_MESSAGES_750X1334
    creation: CatalogueCreation = CATALOGUE_CREATION_750X1334
    post: CataloguePost = CATALOGUE_POST_750X1334
