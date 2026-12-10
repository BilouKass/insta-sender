"""Les seuils, les raisons d'echec et les garde-fous de l'executant reel."""

from __future__ import annotations

from collections.abc import Callable

from insta_sender.action.executant import (
    DemandeAction,
    IssueAction,
    NatureInterruption,
    SessionInterrompue,
)
from insta_sender.perception.ecran_recherche import (
    CATALOGUE_REEL_PLEIN_ECRAN_750X1334,
    CATALOGUE_VISIONNEUSE_750X1334,
)
from insta_sender.perception.ecrans import Ecran
from insta_sender.transport.erreurs import (
    AppareilHorsLigne,
    CanalPerdu,
    ControleRepris,
)

INTERRUPTIONS = (ControleRepris, CanalPerdu, AppareilHorsLigne)

NON_JOUE_PLEIN_ECRAN = "non joue en plein ecran"
"""Ouvrir un profil, remonter ou repasser depuis un resultat de recherche ouvert : pas
encore joue (2026-11-14). Echec sans geste ; le moteur coupe l'activite."""

SIGNET_TOUJOURS_VIDE = "signet toujours vide"
"""Le signet tape ne s'est pas rempli, meme a une seconde lecture : enregistrement incertain."""

INERTIE_FIL_S = 1.5
"""Le temps que le fil s'arrete apres un balayage, avant toute autre action."""

ECHECS_GARDES_MAX = 300
"""Au plus autant de captures d'echecs gardees par executant, c'est-a-dire par session."""

ORDRE_DU_COEUR = (CATALOGUE_REEL_PLEIN_ECRAN_750X1334, CATALOGUE_VISIONNEUSE_750X1334)
"""En plein ecran, le coeur se lit d'abord avec le catalogue a variantes (2026-11-19)."""

PUBS_GARDEES_MAX = 5
"""Au plus autant de captures de pubs refusees gardees par executant."""

ECHECS_SANS_PROGRES_MAX = 5
"""Autant de fois le meme echec sans geste, sans aucun geste reussi entre deux, et la
session s'arrete, meme si des attentes reussies les separent. Essai du 2026-11-14 : douze
« pas en plein ecran » sur un ecran non reconnu, chacun suivi d'un « regarder »."""

COEUR_TOUJOURS_VIDE = "coeur toujours vide"
"""Le coeur tape ne s'est pas rempli, meme a une seconde lecture : like incertain."""

ECHECS_A_VIDE_MAX = 3
"""Autant d'echecs d'affilee de la meme action, pour la meme raison, et la session
s'arrete : rien ne change a l'ecran (essai du 2026-11-12 : 28 « pas de barre
d'onglets » de suite, sans geste). Avec geste aussi depuis le chantier F (2026-11-13) :
un onglet tape qui n'arrive pas serait retape a chaque activite, jusqu'au plafond."""
RETABLISSEMENTS_MAX = 3
"""Autant d'ecrans inattendus refermes par session (une feuille, un autre onglet) ;
au-dela, la session s'arrete : quelque chose ouvre ces ecrans, une personne regarde."""
ECHAPPEMENTS_MAX = 3
"""Autant d'ecrans sans issue dont une session peut sortir par le geste de retour (D7,
2026-12-10) ; au-dela, l'ecran sans issue arrete la session et compte comme incident."""
RETOURS_PAR_ECHAPPEMENT = 3
"""Les gestes de retour tentes pour un ecran sans issue, chacun relu a l'image."""
RETOUR_DEPART = 0.02
RETOUR_ARRIVEE = 0.75
"""Le geste de retour d'iOS : un balayage horizontal parti du bord gauche (2 % de la
largeur), jusqu'aux trois quarts, a mi-hauteur. Aucun tap : rien a toucher a l'aveugle."""
SORTI_PAR_RETOUR = "ecran sans issue, sorti par retour"
"""La raison d'une action dont l'ecran n'avait pas d'issue, mais que le retour a sauvee."""
DEBORDEMENT_MAX_S = 120.0
"""Une action qui dure plus que sa duree prevue plus ceci arrete la session : le temps
a saute, l'ordinateur s'est sans doute endormi (essai du 2026-11-12 : un reel
« regarde » 4 821 s, le reseau absent au reveil)."""
"""Les erreurs apres lesquelles continuer la session n'a plus de sens."""

PARTAGE_DESACTIVE = "partage des notes desactive"
"""Raison d'une note jamais commencee, ou abandonnee : le partage n'est pas permis."""

PUBLICITE = "publicite"
"""Raison d'un like, d'un enregistrement ou d'un profil refuse sur une pub : jamais les
pubs, consigne de Baptiste du 2026-11-17."""

PUBLICATION_DESACTIVEE = "publication desactivee"
"""Raison d'une publication jamais commencee : publier n'est pas permis."""

PUBLICATION_A_BLANC = "publication a blanc"
"""Raison d'une publication jouee jusqu'a l'editeur, puis abandonnee : un essai."""

RAISONS_CHOISIES: frozenset[str] = frozenset(
    {"non supportee", PARTAGE_DESACTIVE, PUBLICITE, PUBLICATION_DESACTIVEE, PUBLICATION_A_BLANC}
)
"""Des echecs voulus, pas des blocages : ni capture gardee, ni compte d'echecs."""

ECART_VIGNETTE_MIN = 10.0
"""Ecart moyen de gris au-dela duquel le mini-lecteur montre une autre pochette."""

SORTIES_NOTE_MAX = 5
"""Les taps (croix, « Discard ») pour revenir d'un ecran de la note aux messages."""

IssueEtRaison = tuple[IssueAction, str]
"""Ce qu'une action rend, avant que la duree mesuree s'y ajoute."""


ECART_MEDIA_MAX = 12.0
"""Ecart moyen de gris au-dela duquel la case la plus recente n'est pas notre media
(1,5 releve sur l'image neutre ; la case suivante, une autre photo, bien au-dela)."""

SORTIES_CREATION_MAX = 5
"""Les croix pour revenir de la creation au fil ; au-dela, la session s'arrete."""

SORTIES_POST_MAX = 10
"""Les retours pour revenir du post au fil (legende, editeur, abandon, selecteur...)."""

ATTENTES_TRANSITION = 2
"""Les relectures, sans geste, d'un ecran du post qui ne se reconnait pas : apres
« Discard », l'editeur et « New post » se fondent l'un dans l'autre pendant deux
captures (essai du 2026-11-30)."""

LIBELLES_STORY = frozenset({"publier_story_modele", "publier_story_lifestyle"})
LIBELLES_NON_JOUES = frozenset({"publier_reel"})


class AssistiveBloque(SessionInterrompue):
    """Le bouton AssistiveTouch n'a pas pu etre ecarte ou range : sa place est inconnue.

    Un reglage du telephone, pas un ecran d'Instagram : jamais un incident du compte.
    """

    def __init__(self, raison: str) -> None:
        super().__init__(raison, nature=NatureInterruption.CANAL)


Action = Callable[[DemandeAction], IssueEtRaison]
"""Une action de la table : une demande en entree, une issue et sa raison en sortie."""

Actions = dict[tuple[str, Ecran | None], Action]
"""La table des actions, par nom et par surface ; None : quelle que soit la surface."""
