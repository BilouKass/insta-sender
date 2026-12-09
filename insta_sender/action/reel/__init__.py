"""L'executant reel des Reels : regarder, aimer et passer au suivant sur un vrai telephone.

Premiere tranche reelle (2026-11-11). Les actions du fichier de regles, sous le nom
meme que le moteur emet, jouees sur un `Appareil` et verifiees sur l'image par la
perception minimale de `perception/ecran_reels.py` ; toute autre action est refusee
en `ECHOUEE`. Un nom d'activite (`visionner_reel`, `defiler_reels`) n'arrive jamais
ici : le moteur n'emet que les actions de ses arbres. `tests/test_couverture_executant.py`
tient la liste de celles qui manquent encore.

- `charger_reel`, `regarder_reel`, `revisionner_reel`, `depasser_reprise_boucle` :
  laisser passer la duree prevue, sans toucher l'ecran.
- `scroller_reel_suivant` : capture, balayage du catalogue, capture ; faite si
  l'auteur a change.
- `aller_onglet_reels` : capture ; sans barre d'onglets (profil, reel plein ecran),
  echec sans geste, et le moteur coupe l'activite ; sinon tap sur l'onglet, meme
  s'il est deja actif, comme un humain ; faite si l'ecran est celui des Reels, relu
  une fois si l'onglet tarde, jamais retape.
- `aimer_contenu` : capture ; pas sur les Reels, la session s'arrete (on ne tape
  jamais a l'aveugle) ; colonne de droite introuvable (encart, feuille ouverte),
  echec sans geste ; coeur deja rouge, on ne tape pas, car un tap retirerait le
  like ; sinon tap sur le coeur, a la place ou la colonne l'a mis (une banniere le
  remonte de 96 px), capture, faite si le coeur est rouge.

- `scroller_reel_precedent` : balayage vers le bas ; faite seulement si l'on retombe
  sur le reel quitte au dernier passage au suivant, retenu par l'executant.
- `repasser_reel_deja_vu` : apres une remontee, balayage vers le haut ; faite si l'on
  retombe sur le reel d'ou l'on etait remonte.
- `ouvrir_profil_auteur` : tap sur le debut du pseudo, lu sur l'image ; pas de pseudo
  lisible (encart, reel en collaboration), echec sans geste ; faite si le profil
  s'affiche, relu une fois.
- `revenir_en_arriere` : depuis un profil seulement, tap sur le chevron ; faite si
  les Reels reviennent. Un retour rate est retente une fois ; deux echecs arretent
  la session plutot que de jouer des gestes sur un ecran ou l'on reste bloque.

Le fil d'accueil (chantier F, 2026-11-13), lu par `perception/ecran_fil.py` :

- `aller_onglet_fil` : tap sur l'accueil, meme deja actif ; faite si le fil s'affiche.
  Le fil devient la surface ou jouent aimer, ouvrir un profil et en revenir, jusqu'au
  prochain `aller_onglet_reels`.
- `afficher_photo`, `regarder_photo`, `afficher_carrousel`, `charger_video`,
  `regarder_video` et les actions d'un reel integre : laisser passer la duree. Le
  moteur tire le format sans voir l'ecran ; l'executant ne joue que ce qu'il voit.
- `regarder_slide_carrousel` : si le post courant est un carrousel, balayage de droite
  a gauche sur son image, faite si le point bleu a bouge ; sinon, regarder, faite.
- `scroller_fil_suivant` : balayage vers le haut, loin des « Follow » ; faite si le fil
  a bouge.
- `aimer_contenu` sur le fil : le coeur de la rangee la plus basse qu'on peut toucher ;
  coeur rouge, rien ; aucune rangee hors d'AssistiveTouch, echec sans geste.
- `ouvrir_profil_auteur` sur le fil : le premier pseudo d'en-tete lisible ; un en-tete
  pose sur une video ne se lit pas, echec sans geste. `revenir_en_arriere` ramene au fil.

Les messages et la note (chantier M, 2026-11-16), lus par `perception/ecran_messages.py` :

- `aller_onglet_messages` : tap sur l'avion de la barre ; faite si l'onglet s'affiche.
  `parcourir_notes` : sur les messages, laisser passer la duree. Les conversations ne
  sont jamais touchees.
- `ouvrir_creation_note` (son propre avatar), `ouvrir_selecteur_musique`,
  `ecouter_extrait_suggere` (une pochette de « For you » pas encore ecoutee, faite si le
  mini-lecteur joue une autre pochette), `choisir_musique_suggeree` (la fleche, puis
  « Done » ; faite si la note est prete).
- `partager_note` : « Share » seulement si le partage des notes est permis
  (`partager_les_notes`, faux par defaut : une note est publique) ; sinon, ou si la note
  n'est pas prete, la croix et « Discard » ramenent aux messages, et l'action echoue :
  rien n'est publie, aucun quota n'est consomme. Sans partage permis, la note ne
  s'ouvre meme pas (`ouvrir_creation_note` echoue sans geste), sauf a l'essai
  (`note_a_blanc`) : jouee jusqu'a « Share », puis abandonnee.

La pile d'ecrans (`PileEcrans`) est une croyance : elle suit les ouvertures et les
retours, et la perception la confirme ou la remplace. Aucun geste ne part dans une
zone interdite du catalogue, le bouton AssistiveTouch : l'action echoue sans rien
toucher.

Les erreurs de la plateforme se traduisent ainsi : quelqu'un a pris la main, le canal
est perdu ou le telephone hors ligne, la session s'interrompt ; une requete de geste
partie sans reponse fait relire l'ecran (post-condition vraie : faite, sinon effet
incertain, jamais un geste rejoue) ; toute autre erreur rend l'action `ECHOUEE`, avec
le code de l'erreur en raison.

La duree rendue est toujours le temps reellement ecoule, lu sur l'horloge injectee.

La publication (chantier B, 2026-11-30)

Chantier B du 2026-11-30, sur le releve de `perception/ecran_creation.py`. Un melange
(`PublicationMixin`) que `ExecutantReel` herite : il emploie ses gestes verifies
(`_geste`), ses captures et sa main.

- `publier_story_modele`, `publier_story_lifestyle` : depuis le fil, le « + », la
  vignette de la galerie, la case du media depose pour ce rang (`medias_publication`),
  cherchee parmi les cinq plus recentes (2026-12-01 : les medias du jour sont deposes
  ensemble le matin), puis l'editeur. **Publier n'est permis
  que si `publier` est vrai** : « Your story » est alors touche, et l'action est faite
  si le fil revient. Sinon rien ne s'ouvre (`PUBLICATION_DESACTIVEE`, un choix), sauf a
  l'essai (`publication_a_blanc`) : le parcours va jusqu'a l'editeur, puis les croix
  ramenent au fil, sans rien publier (`PUBLICATION_A_BLANC`, un choix aussi).
- `publier_post` : depuis le fil, le « + » (la camera repasse en POST), « New post »,
  ou le media depose est cherche parmi les sept cases les plus recentes et choisi s'il
  ne l'est pas (`perception/ecran_post.py`).
  Son « Next » est sous le bouton AssistiveTouch du 1953 : le bouton est glisse au
  milieu du bord droit (permis par Baptiste le 2026-11-30), sa zone interdite le suit,
  puis il est range dans son coin avant de publier ou de sortir, quoi qu'il arrive.
  Ensuite l'editeur, « Next », la legende (`legendes_publication`, saisie puis « OK »),
  une musique suggeree si `musique_post`, et « Share » si la publication est permise.
  A l'essai : retour, croix, « Discard » (jamais « Save draft »), croix, le fil.
- `publier_carrousel` : le meme parcours, ses medias choisis dans l'ordre en selection
  multiple (« Select »), chacun verifie a sa pastille ; « Cancel » avant de sortir.
  Releve du 2026-12-01. Les fenetres de premiere fois (« Share more », « Find your
  vibe ») se ferment par « OK ».
- `publier_reel` : non supporte (pas de video, pas de releve).
- `consulter_stats` : l'onglet du profil, la duree prevue, puis retour au fil. Les
  chiffres, eux, se lisent par l'API d'ALI (`insta stats`), pas a l'ecran.

Aucun geste ne part sur le declencheur, LIVE, la rangee du bas de l'editeur de story
ni celle de « Share », hors du tap voulu qui publie. Bloque dans la creation, la session
s'arrete plutot que de taper a l'aveugle.

Decoupage du 2026-12-05. `ExecutantReel` est une facade : elle compose un `Pilote`
(la seule porte vers l'appareil), un `Regard` (les lectures d'ecran), une
`Navigation` (surface, pile, onglets, retours), un `Suivi` (garde-fous, captures
d'echecs) et une surface par module de `surfaces/`. Chaque surface declare ses
actions ; la facade les range par nom et par surface courante.
"""

from insta_sender.action.reel.catalogues import Catalogues
from insta_sender.action.reel.constantes import (
    ATTENTES_TRANSITION,
    COEUR_TOUJOURS_VIDE,
    DEBORDEMENT_MAX_S,
    ECART_MEDIA_MAX,
    ECART_VIGNETTE_MIN,
    ECHECS_A_VIDE_MAX,
    ECHECS_GARDES_MAX,
    ECHECS_SANS_PROGRES_MAX,
    INERTIE_FIL_S,
    INTERRUPTIONS,
    LIBELLES_NON_JOUES,
    LIBELLES_STORY,
    NON_JOUE_PLEIN_ECRAN,
    ORDRE_DU_COEUR,
    PARTAGE_DESACTIVE,
    PUBLICATION_A_BLANC,
    PUBLICATION_DESACTIVEE,
    PUBLICITE,
    PUBS_GARDEES_MAX,
    RAISONS_CHOISIES,
    RETABLISSEMENTS_MAX,
    SIGNET_TOUJOURS_VIDE,
    SORTIES_CREATION_MAX,
    SORTIES_NOTE_MAX,
    SORTIES_POST_MAX,
    Action,
    Actions,
    AssistiveBloque,
    IssueEtRaison,
)
from insta_sender.action.reel.executant import ExecutantReel
from insta_sender.action.reel.permissions import Permissions

__all__ = [
    "ATTENTES_TRANSITION",
    "COEUR_TOUJOURS_VIDE",
    "DEBORDEMENT_MAX_S",
    "ECART_MEDIA_MAX",
    "ECART_VIGNETTE_MIN",
    "ECHECS_A_VIDE_MAX",
    "ECHECS_GARDES_MAX",
    "ECHECS_SANS_PROGRES_MAX",
    "INERTIE_FIL_S",
    "INTERRUPTIONS",
    "LIBELLES_NON_JOUES",
    "LIBELLES_STORY",
    "NON_JOUE_PLEIN_ECRAN",
    "ORDRE_DU_COEUR",
    "PARTAGE_DESACTIVE",
    "PUBLICATION_A_BLANC",
    "PUBLICATION_DESACTIVEE",
    "PUBLICITE",
    "PUBS_GARDEES_MAX",
    "RAISONS_CHOISIES",
    "RETABLISSEMENTS_MAX",
    "SIGNET_TOUJOURS_VIDE",
    "SORTIES_CREATION_MAX",
    "SORTIES_NOTE_MAX",
    "SORTIES_POST_MAX",
    "Action",
    "Actions",
    "AssistiveBloque",
    "Catalogues",
    "ExecutantReel",
    "IssueEtRaison",
    "Permissions",
]
