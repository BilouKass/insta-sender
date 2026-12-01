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
"""

from __future__ import annotations

import time
from collections.abc import Callable, Sequence
from pathlib import Path

import structlog

from insta_sender.action.executant import (
    DemandeAction,
    IssueAction,
    ResultatAction,
    SessionInterrompue,
)
from insta_sender.action.publication import (
    PUBLICATION_A_BLANC,
    PUBLICATION_DESACTIVEE,
    PublicationMixin,
)
from insta_sender.geste.humain import Cadre, GesteImpossible, MainHumaine
from insta_sender.perception.ecran_accueil_ios import (
    CATALOGUE_ACCUEIL_IOS_750X1334,
    CatalogueAccueilIos,
    lire_accueil_ios,
)
from insta_sender.perception.ecran_creation import (
    CATALOGUE_CREATION_750X1334,
    CatalogueCreation,
)
from insta_sender.perception.ecran_feuille import (
    CATALOGUE_FEUILLE_750X1334,
    CatalogueFeuille,
    lire_ecran_feuille,
)
from insta_sender.perception.ecran_fil import (
    CATALOGUE_FIL_750X1334,
    CatalogueFil,
    EcranFil,
    a_defile,
    lire_ecran_fil,
    rangee_courante,
)
from insta_sender.perception.ecran_messages import (
    CATALOGUE_MESSAGES_750X1334,
    CatalogueMessages,
    EcranMessages,
    ecart_vignettes,
    lire_ecran_messages,
)
from insta_sender.perception.ecran_post import CATALOGUE_POST_750X1334, CataloguePost
from insta_sender.perception.ecran_profil import (
    CATALOGUE_PROFIL_750X1334,
    CatalogueProfil,
    EcranProfil,
    lire_ecran_profil,
)
from insta_sender.perception.ecran_recherche import (
    CATALOGUE_RECHERCHE_750X1334,
    CATALOGUE_REEL_PLEIN_ECRAN_750X1334,
    CATALOGUE_VISIONNEUSE_750X1334,
    CatalogueRecherche,
    EcranRecherche,
    lire_ecran_recherche,
)
from insta_sender.perception.ecran_reels import (
    CATALOGUE_REELS_750X1334,
    CatalogueReels,
    EcranReels,
    Zone,
    a_change_de_reel,
    lire_ecran_reels,
)
from insta_sender.perception.ecrans import Ecran, PileEcrans, charger_catalogue
from insta_sender.transport.appareil import Appareil
from insta_sender.transport.erreurs import (
    AppareilHorsLigne,
    CanalPerdu,
    ControleRepris,
    ErreurPlateforme,
    PlateformeInjoignable,
)
from insta_sender.transport.modeles import (
    Balayage,
    Capture,
    FermerApplication,
    NomTouche,
    Primitive,
    Tap,
    Texte,
    Touche,
)

_journal = structlog.get_logger(sous_systeme="action.reel")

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

RAISONS_CHOISIES = frozenset(
    {"non supportee", PARTAGE_DESACTIVE, PUBLICITE, PUBLICATION_DESACTIVEE, PUBLICATION_A_BLANC}
)
"""Des echecs voulus, pas des blocages : ni capture gardee, ni compte d'echecs."""

ECART_VIGNETTE_MIN = 10.0
"""Ecart moyen de gris au-dela duquel le mini-lecteur montre une autre pochette."""

SORTIES_NOTE_MAX = 5
"""Les taps (croix, « Discard ») pour revenir d'un ecran de la note aux messages."""

IssueEtRaison = tuple[IssueAction, str]
"""Ce qu'une action rend, avant que la duree mesuree s'y ajoute."""


def vitesse_du_detail(detail: str) -> str | None:
    """La categorie de vitesse que le moteur a mise dans le detail d'une demande.

    Le moteur ecrit `type_geste / categorie`, eventuellement precede de
    `passe i/n, ` : `swipe_vertical_haut / rapide` donne `rapide`.
    """
    dernier = detail.split(", ")[-1]
    if " / " not in dernier:
        return None
    return dernier.rsplit(" / ", 1)[1].strip() or None


def _cadre(zone: Zone) -> Cadre:
    return zone.x0, zone.y0, zone.x1, zone.y1


class ExecutantReel(PublicationMixin):
    """Un `Executant` qui joue les Reels sur un appareil et verifie chaque geste a l'image."""

    def __init__(
        self,
        appareil: Appareil,
        catalogue: CatalogueReels = CATALOGUE_REELS_750X1334,
        attendre: Callable[[float], None] = time.sleep,
        horloge: Callable[[], float] = time.monotonic,
        stabilisation_s: float = 0.5,
        main: MainHumaine | None = None,
        profil: CatalogueProfil = CATALOGUE_PROFIL_750X1334,
        feuille: CatalogueFeuille = CATALOGUE_FEUILLE_750X1334,
        fil: CatalogueFil = CATALOGUE_FIL_750X1334,
        accueil: CatalogueAccueilIos = CATALOGUE_ACCUEIL_IOS_750X1334,
        recherche: CatalogueRecherche = CATALOGUE_RECHERCHE_750X1334,
        dossier_echecs: Path | None = None,
        messages: CatalogueMessages = CATALOGUE_MESSAGES_750X1334,
        partager_les_notes: bool = False,
        note_a_blanc: bool = False,
        creation: CatalogueCreation = CATALOGUE_CREATION_750X1334,
        publier: bool = False,
        publication_a_blanc: bool = False,
        post: CataloguePost = CATALOGUE_POST_750X1334,
        musique_post: bool = False,
    ) -> None:
        self._creation = creation
        self._post = post
        self._musique_post = musique_post
        """Ajouter au post la premiere musique suggeree sous « Add audio »."""
        self._publier = publier
        """Toucher « Your story » ou « Share » : une publication, permise par Baptiste
        seulement (INSTA_PUBLIER, faux par defaut) ; faux, la creation ne s'ouvre meme pas."""
        self._publication_a_blanc = publication_a_blanc
        """Pour un essai : story et post se jouent jusqu'au bouton qui publie, puis
        s'abandonnent."""
        self.medias_publication: dict[int, tuple[bytes, ...]] = {}
        """Les fichiers deposes pour chaque rang de publication du jour, dans l'ordre (un
        seul pour une story ou un post, plusieurs pour un carrousel), pour reconnaitre
        les bonnes cases de la galerie ; rempli par l'appelant."""
        self.legendes_publication: dict[int, str] = {}
        """La legende de chaque rang de publication du jour, s'il en a une."""
        self._messages = messages
        self._partager_les_notes = partager_les_notes
        """Taper « Share » sur une note prete : une publication, permise par Baptiste
        seulement (2026-11-16) ; faux, la note ne s'ouvre meme pas : l'ouvrir pour
        l'abandonner coute ~250 credits, et sans partage le quota ne la rarefie plus."""
        self._note_a_blanc = note_a_blanc
        """Pour un essai : la note se joue jusqu'a « Share », puis s'abandonne."""
        self._extraits_ecoutes: list[int] = []
        """Les lignes de musique deja ecoutees dans cette note, par leur centre."""
        self._recherche = recherche
        self._dossier_echecs = dossier_echecs
        """Ou garder la capture de chaque echec et de chaque effet incertain, pour les
        comprendre apres coup (2026-11-15) ; None : rien n'est garde."""
        self._derniere_capture: Capture | None = None
        self._echecs_gardes = 0
        self._pubs_gardees = 0
        self._capture_avant_geste: Capture | None = None
        self._appareil = appareil
        self._catalogue = catalogue
        self._profil = profil
        self._feuille = feuille
        self._fil = fil
        self._accueil = accueil
        self._surface = Ecran.REELS_ONGLET
        """L'onglet de contenu ou jouent aimer, ouvrir un profil et en revenir : les
        Reels, ou le fil depuis que l'activite du fil l'a ouvert."""
        self._retablissements_restants = RETABLISSEMENTS_MAX
        """Les ecrans inattendus que cette session peut encore refermer."""
        self._navigation = charger_catalogue()
        self._pile = PileEcrans(self._navigation, Ecran.REELS_ONGLET)
        """Ou l'executant croit etre : une croyance, que la perception confirme."""
        self._reel_quitte: EcranReels | None = None
        """Le reel d'avant le dernier passage au suivant : celui d'une remontee."""
        self._reel_a_repasser: EcranReels | None = None
        """Le reel d'ou l'on est remonte : celui d'un repassage."""
        self._reel_du_profil: EcranReels | None = None
        """Le reel d'ou l'on a ouvert un profil : celui ou le retour doit ramener."""
        self._attendre = attendre
        self._horloge = horloge
        self._stabilisation_s = stabilisation_s
        """Pause entre un geste et la capture qui le verifie : l'animation se termine."""
        self._main = main
        """La main du compte : ou tombent ses taps, comment partent ses balayages, et ses
        pauses. Sans elle, chaque geste vise le point exact du catalogue."""
        self.dernier_geste: Primitive | None = None
        """La primitive jouee par la derniere action, pour le journal de l'appelant."""
        self._echec_a_vide: tuple[str, str] | None = None
        """La derniere action echouee sans geste, et sa raison."""
        self._echecs_a_vide = 0
        """Combien de fois de suite elle a echoue ainsi."""
        self._sans_progres: dict[tuple[str, str], int] = {}
        """Les echecs sans geste depuis le dernier geste reussi, par action et raison."""
        self._actions: dict[str, Callable[[DemandeAction], IssueEtRaison]] = {
            "charger_reel": self._regarder,
            "regarder_reel": self._regarder,
            "revisionner_reel": self._regarder,
            "depasser_reprise_boucle": self._regarder,
            "scroller_reel_suivant": self._defiler,
            "aimer_contenu": self._aimer,
            "aller_onglet_reels": self._aller_onglet_reels,
            "scroller_reel_precedent": self._remonter,
            "repasser_reel_deja_vu": self._repasser,
            "ouvrir_profil_auteur": self._ouvrir_profil,
            "revenir_en_arriere": self._revenir,
            "regarder_stories_a_la_une": self._regarder_a_la_une,
            "parcourir_posts_recents": self._parcourir_posts,
            "consulter_abonnements": self._consulter_abonnements,
            # Le fil (chantier F) : le format affiche est celui de l'ecran, pas celui
            # que le moteur a tire. Regarder attend, quel que soit le format.
            "aller_onglet_fil": self._aller_onglet_fil,
            "scroller_fil_suivant": self._defiler_fil,
            "afficher_photo": self._regarder,
            "regarder_photo": self._regarder,
            "afficher_carrousel": self._regarder,
            "charger_video": self._regarder,
            "regarder_video": self._regarder,
            "regarder_slide_carrousel": self._balayer_carrousel,
            # La recherche (2026-11-14) : un terme de la niche, des resultats, un resultat
            # ouvert en plein ecran, puis des retours jusqu'a la barre d'onglets.
            "aller_onglet_recherche": self._aller_onglet_recherche,
            "saisir_terme_recherche": self._saisir_terme,
            "parcourir_resultats": self._parcourir_resultats,
            "ouvrir_reel_depuis_resultats": self._ouvrir_resultat,
            "quitter_recherche": self._quitter_recherche,
            # Enregistrer, prive (2026-11-15) : le signet du contenu courant.
            "sauvegarder_contenu": self._sauvegarder,
            # Les messages et la note (2026-11-16).
            "aller_onglet_messages": self._aller_onglet_messages,
            "parcourir_notes": self._parcourir_notes,
            "ouvrir_creation_note": self._ouvrir_creation_note,
            "ouvrir_selecteur_musique": self._ouvrir_selecteur_musique,
            "ecouter_extrait_suggere": self._ecouter_extrait,
            "choisir_musique_suggeree": self._choisir_musique,
            "partager_note": self._partager_note,
        }
        # La publication et les stats (2026-11-30), dans `action/publication.py`.
        self._actions.update(self._actions_publication())  # type: ignore[arg-type]

    @property
    def actions_supportees(self) -> frozenset[str]:
        """Les actions du moteur que cet executant joue ; les autres rendent `ECHOUEE`."""
        return frozenset(self._actions)

    @property
    def ecran_cru(self) -> Ecran:
        """L'ecran ou la pile croit etre, confirme par la perception a chaque retour."""
        return self._pile.courant

    def executer(self, demande: DemandeAction) -> ResultatAction:
        """Joue l'action ; leve `SessionInterrompue` si la session doit s'arreter."""
        debut = self._horloge()
        action = self._actions.get(demande.nom)
        self.dernier_geste = None
        try:
            if action is None:
                issue, raison = IssueAction.ECHOUEE, "non supportee"
            else:
                issue, raison = action(demande)
        except SessionInterrompue as interruption:
            _journal.warning(
                "reel.action",
                nom=demande.nom,
                issue="interrompue",
                raison=str(interruption),
                duree_s=round(self._horloge() - debut, 3),
            )
            raise
        except INTERRUPTIONS as erreur:
            raison = f"{erreur.code} : {erreur.message}"
            _journal.warning(
                "reel.action",
                nom=demande.nom,
                issue="interrompue",
                raison=raison,
                duree_s=round(self._horloge() - debut, 3),
            )
            raise SessionInterrompue(raison) from erreur
        except ErreurPlateforme as erreur:
            issue, raison = IssueAction.ECHOUEE, erreur.code
        except GesteImpossible:
            # La main n'a trouve aucun geste sur : rien n'est parti, l'action echoue.
            issue, raison = IssueAction.ECHOUEE, "aucun geste sur"
        resultat = ResultatAction(issue, self._horloge() - debut, raison)
        _journal.info(
            "reel.action",
            nom=demande.nom,
            issue=resultat.issue.value,
            raison=resultat.raison,
            duree_s=round(resultat.duree_s, 3),
            geste=repr(self.dernier_geste) if self.dernier_geste is not None else None,
        )
        if resultat.duree_s > demande.duree_prevue_s + DEBORDEMENT_MAX_S:
            raise SessionInterrompue(
                f"{demande.nom} a dure {resultat.duree_s:.0f} s pour "
                f"{demande.duree_prevue_s:.0f} prevues : le temps a saute (veille ?)"
            )
        self._garder_l_echec(demande, resultat)
        self._compter_les_echecs_a_vide(demande, resultat)
        return resultat

    def _capturer(self) -> Capture:
        """Une capture de l'appareil, retenue pour garder celle d'un echec."""
        capture = self._appareil.capture()
        self._derniere_capture = capture
        return capture

    def _garder_l_echec(self, demande: DemandeAction, resultat: ResultatAction) -> None:
        """Ecrit la derniere capture d'un echec ou d'un effet incertain, s'il y a un dossier.

        Rien de plus a payer : la capture a deja ete prise. Au plus `ECHECS_GARDES_MAX`
        par executant ; une erreur d'ecriture n'arrete jamais une session.

        Une pub refusee est un choix, mais sa capture est gardee, au plus
        `PUBS_GARDEES_MAX` fois : la regle du fil n'est calee que sur une seule pub, ces
        captures diront si elle se trompe (2026-11-18).
        """
        pub = resultat.issue is IssueAction.ECHOUEE and resultat.raison == PUBLICITE
        if pub:
            if self._pubs_gardees >= PUBS_GARDEES_MAX:
                return
            self._pubs_gardees += 1
        utile = (
            pub
            or resultat.issue is IssueAction.INCERTAINE
            or (
                resultat.issue is IssueAction.ECHOUEE
                and resultat.raison not in RAISONS_CHOISIES
            )
        )
        capture = self._derniere_capture
        if self._dossier_echecs is None or capture is None or not utile:
            return
        if self._echecs_gardes >= ECHECS_GARDES_MAX:
            return
        self._echecs_gardes += 1
        raison = "".join(c if c.isalnum() else "_" for c in resultat.raison)[:40]
        nom = f"{self._echecs_gardes:03d}_{demande.nom}_{raison}.jpg"
        # Un effet incertain : la capture d'apres montre ce que le geste a ouvert, celle
        # d'avant ou il visait (2026-11-18 : un like tombe sur un compteur, sans l'ecran
        # d'avant on ne sait pas pourquoi).
        avant = self._capture_avant_geste
        if resultat.issue is not IssueAction.INCERTAINE or avant is capture:
            avant = None
        try:
            self._dossier_echecs.mkdir(parents=True, exist_ok=True)
            (self._dossier_echecs / nom).write_bytes(capture.donnees)
            if avant is not None:
                (self._dossier_echecs / nom.replace(".jpg", "_avant.jpg")).write_bytes(
                    avant.donnees
                )
        except OSError as erreur:
            _journal.warning("reel.echec_non_garde", fichier=nom, erreur=str(erreur))

    def _compter_les_echecs_a_vide(
        self, demande: DemandeAction, resultat: ResultatAction
    ) -> None:
        """Arrete la session apres `ECHECS_A_VIDE_MAX` echecs identiques d'affilee.

        Une action non supportee n'en est pas un : c'est un choix, pas un blocage. Toute
        autre issue entre deux echecs remet le compte a zero.

        Et apres `ECHECS_SANS_PROGRES_MAX` fois le meme echec sans geste, sans aucun geste
        reussi entre deux : les attentes, qui reussissent sans rien toucher, ne remettent
        pas ce second compte a zero (un ecran non reconnu entre des « regarder »).
        """
        echec = (
            resultat.issue is IssueAction.ECHOUEE and resultat.raison not in RAISONS_CHOISIES
        )
        if resultat.issue is not IssueAction.ECHOUEE and self.dernier_geste is not None:
            self._sans_progres.clear()
        elif echec and self.dernier_geste is None:
            cle_sans_progres = (demande.nom, resultat.raison)
            fois = self._sans_progres.get(cle_sans_progres, 0) + 1
            self._sans_progres[cle_sans_progres] = fois
            if fois >= ECHECS_SANS_PROGRES_MAX:
                raise SessionInterrompue(
                    f"{demande.nom} : {resultat.raison}, {fois} fois sans geste reussi"
                    " entre deux"
                )
        if not echec:
            self._echec_a_vide, self._echecs_a_vide = None, 0
            return
        cle = (demande.nom, resultat.raison)
        self._echecs_a_vide = self._echecs_a_vide + 1 if cle == self._echec_a_vide else 1
        self._echec_a_vide = cle
        if self._echecs_a_vide >= ECHECS_A_VIDE_MAX:
            sans_geste = " sans geste" if self.dernier_geste is None else ""
            raise SessionInterrompue(
                f"{demande.nom} : {resultat.raison}, {self._echecs_a_vide} fois de suite"
                + sans_geste
            )

    def attendre(self, secondes: float) -> float:
        """Laisse passer ce temps ; rend le temps mesure, pas le temps demande."""
        debut = self._horloge()
        self._attendre(secondes)
        return self._horloge() - debut

    # -- les actions -------------------------------------------------------------

    def _regarder(self, demande: DemandeAction) -> IssueEtRaison:
        self._attendre(demande.duree_prevue_s)
        return IssueAction.FAITE, ""

    def _defiler(self, demande: DemandeAction) -> IssueEtRaison:
        if self._surface is Ecran.REELS_PLEIN_ECRAN:
            return self._defiler_plein_ecran(demande)
        avant = self._lire_sur_les_reels()
        if self._main is None:
            x, y_depart, y_arrivee = self._catalogue.balayage
            balayage = Balayage(x, y_depart, x, y_arrivee)
        else:
            balayage = self._main.balayer_vers_le_haut(
                vitesse_du_detail(demande.detail),
                _cadre(self._catalogue.zone_balayage),
                self._interdites(),
            )

        def suivant(ecran: EcranReels) -> bool:
            # Toujours sur les Reels, mais la colonne a disparu : le flux est passe a autre
            # chose qu'un reel, une carte « Lately you've been into » (vraie journee du
            # 2026-11-16, lue « meme reel ») ou un encart. Se tromper vers « change » est
            # sans danger.
            hors_reel = (
                avant.decalage_colonne is not None
                and ecran.barre_presente
                and ecran.decalage_colonne is None
            )
            return hors_reel or a_change_de_reel(avant, ecran, self._catalogue)

        issue, raison = self._geste(balayage, self._sur_reels(suivant), "meme reel")
        if issue is not IssueAction.ECHOUEE:
            self._reel_quitte, self._reel_a_repasser = avant, None
        return issue, raison

    def _remonter(self, demande: DemandeAction) -> IssueEtRaison:
        """Le reel qu'on vient de quitter : balayage vers le bas, et on doit y retomber."""
        if self._surface is Ecran.REELS_PLEIN_ECRAN:
            return IssueAction.ECHOUEE, NON_JOUE_PLEIN_ECRAN
        avant = self._lire_sur_les_reels()
        quitte = self._reel_quitte
        if quitte is None:
            return IssueAction.ECHOUEE, "aucun reel quitte"
        if self._main is None:
            x, y_depart, y_arrivee = self._catalogue.balayage
            balayage = Balayage(x, y_arrivee, x, y_depart)
        else:
            balayage = self._main.balayer_vers_le_bas(
                vitesse_du_detail(demande.detail),
                _cadre(self._catalogue.zone_balayage),
                self._interdites(),
            )

        def revenu(ecran: EcranReels) -> bool:
            return ecran.est_reels and not a_change_de_reel(quitte, ecran, self._catalogue)

        issue, raison = self._geste(balayage, self._sur_reels(revenu), "pas sur le reel quitte")
        if issue is not IssueAction.ECHOUEE:
            self._reel_a_repasser, self._reel_quitte = avant, None
        return issue, raison

    def _repasser(self, demande: DemandeAction) -> IssueEtRaison:
        """Apres une remontee, le reel d'ou l'on venait : balayage vers le haut."""
        if self._surface is Ecran.REELS_PLEIN_ECRAN:
            return IssueAction.ECHOUEE, NON_JOUE_PLEIN_ECRAN
        avant = self._lire_sur_les_reels()
        cible = self._reel_a_repasser
        if cible is None:
            return IssueAction.ECHOUEE, "aucun reel a repasser"
        if self._main is None:
            x, y_depart, y_arrivee = self._catalogue.balayage
            balayage = Balayage(x, y_depart, x, y_arrivee)
        else:
            balayage = self._main.balayer_vers_le_haut(
                vitesse_du_detail(demande.detail),
                _cadre(self._catalogue.zone_balayage),
                self._interdites(),
            )

        def repasse(ecran: EcranReels) -> bool:
            return ecran.est_reels and not a_change_de_reel(cible, ecran, self._catalogue)

        issue, raison = self._geste(
            balayage, self._sur_reels(repasse), "pas sur le reel repasse"
        )
        if issue is not IssueAction.ECHOUEE:
            self._reel_quitte, self._reel_a_repasser = avant, None
        return issue, raison

    def _ouvrir_profil(self, demande: DemandeAction) -> IssueEtRaison:
        """Le profil de l'auteur : un tap sur le debut de son pseudo, lu sur l'image."""
        if self._surface is Ecran.FIL:
            return self._ouvrir_profil_depuis_le_fil()
        if self._surface is Ecran.REELS_PLEIN_ECRAN:
            return IssueAction.ECHOUEE, NON_JOUE_PLEIN_ECRAN
        avant = self._lire_sur_les_reels()
        if avant.est_pub:
            return IssueAction.ECHOUEE, PUBLICITE
        if avant.pseudo is None:
            # Encart, feuille, reel en collaboration : le pseudo ouvrirait autre chose.
            return IssueAction.ECHOUEE, "pseudo introuvable"
        if self._main is None:
            zone = avant.pseudo
            tap = Tap((zone.x0 + zone.x1) // 2, (zone.y0 + zone.y1) // 2)
        else:
            tap = self._main.taper(_cadre(avant.pseudo), self._interdites())
        issue, raison = self._geste(
            tap, self._sur_profil, "pas arrive sur le profil", relire=True
        )
        if issue is not IssueAction.ECHOUEE:
            self._reel_du_profil = avant
            self._empiler("ouvrir_profil_auteur", Ecran.PROFIL_AUTRE)
        return issue, raison

    def _revenir(self, demande: DemandeAction) -> IssueEtRaison:
        """Du profil au reel d'ou on l'a ouvert : un tap sur le chevron, deux fois au plus.

        Hors d'un profil, rien n'est touche. Un retour qui ne prend pas est retente
        une fois, parce qu'un profil se quitte toujours par le meme chevron ; apres
        deux echecs, la session s'arrete plutot que de jouer des gestes sur un ecran
        ou l'on reste bloque.
        """
        lus: list[EcranReels] = []

        def revenu(ecran: EcranReels) -> bool:
            lus.append(ecran)
            return ecran.est_reels

        depuis_le_fil = self._surface is Ecran.FIL
        verifier = self._sur_le_fil if depuis_le_fil else self._sur_reels(revenu)
        for tentative in range(2):
            if not self._sur_profil(self._capturer()):
                if tentative == 0:
                    return IssueAction.ECHOUEE, "pas sur un profil"
                break
            if self._main is None:
                cible = self._profil.cible_chevron
                tap = Tap((cible.x0 + cible.x1) // 2, (cible.y0 + cible.y1) // 2)
            else:
                tap = self._main.taper(_cadre(self._profil.cible_chevron), self._interdites())
            issue, raison = self._geste(tap, verifier, "toujours sur le profil", relire=True)
            if issue is IssueAction.ECHOUEE:
                continue
            self._depiler(self._surface)
            quitte = self._reel_du_profil
            self._reel_du_profil = None
            if (
                quitte is not None
                and lus
                and a_change_de_reel(quitte, lus[-1], self._catalogue)
            ):
                raison = raison or "revenu sur un autre reel"
            return issue, raison
        raise SessionInterrompue("bloque sur un profil : deux retours n'ont rien donne")

    # -- remise en ordre ---------------------------------------------------------

    def ramener_aux_reels(self, essais: int = 4) -> bool:
        """Ramene le telephone sur les Reels apres une session : vrai s'il y est.

        Ecran par ecran, ce que la perception reconnait : une story se ferme par un
        balayage vers le bas, une liste d'abonnements ou un profil se quitte par le
        chevron. Devant un ecran inconnu (feuille, menu), rien n'est touche : c'est
        faux, et une personne regarde. Une erreur de la plateforme rend faux aussi.
        """
        try:
            for _ in range(essais):
                capture = self._capturer()
                reels = self._reels(capture)
                if reels.est_reels and reels.barre_presente:
                    self._pile = PileEcrans(self._navigation, Ecran.REELS_ONGLET)
                    self._surface = Ecran.REELS_ONGLET
                    return True
                profil = self._profil_lu(capture)
                geste: Primitive | None
                if profil.est_visionneuse:
                    geste = Balayage(375, 450, 375, 1000)
                elif profil.est_profil or profil.est_abonnements:
                    cible = self._profil.cible_chevron
                    geste = Tap((cible.x0 + cible.x1) // 2, (cible.y0 + cible.y1) // 2)
                else:
                    geste = self._geste_de_retablissement(capture)
                if geste is None:
                    return False
                self.dernier_geste = geste
                self._appareil.executer(geste)
                self._attendre(self._pause())
        except (ErreurPlateforme, SessionInterrompue):
            return False
        return False

    # -- ouvrir et fermer Instagram (2026-11-14) ------------------------------------

    def ouvrir_instagram(self, pages: int = 2, lectures: int = 4) -> bool:
        """Ouvre Instagram comme une personne ; vrai s'il montre sa barre d'onglets.

        Deja ouvert sur un onglet : rien n'est touche. Sinon l'icone, lue sur l'ecran
        d'accueil d'iOS et tapee par la main ; jamais `app_launch` ni `open_url`, qui
        passent par l'application d'aide d'ALI. Icone absente : la touche Accueil (une
        autre application etait devant), puis jusqu'a `pages` balayages vers la page
        suivante. Instagram met quelques secondes a s'ouvrir : `lectures` captures.
        Une erreur de la plateforme rend faux.
        """
        try:
            capture = self._capturer()
            if self._reels(capture).barre_presente:
                return True
            icone = lire_accueil_ios(capture, self._accueil).icone_instagram
            essais: list[Primitive] = [Touche(NomTouche.ACCUEIL)]
            essais += [Balayage(600, 560, 150, 560)] * pages
            for geste in essais:
                if icone is not None:
                    break
                self.dernier_geste = geste
                self._appareil.executer(geste)
                self._attendre(self._pause())
                accueil = lire_accueil_ios(self._capturer(), self._accueil)
                icone = accueil.icone_instagram
            if icone is None:
                _journal.warning("reel.ouverture", raison="icone d'Instagram introuvable")
                return False
            if self._main is None:
                tap = Tap((icone.x0 + icone.x1) // 2, (icone.y0 + icone.y1) // 2)
            else:
                tap = self._main.taper(_cadre(icone), self._interdites())
            self.dernier_geste = tap
            self._appareil.executer(tap)
            for _ in range(lectures):
                self._attendre(self._pause() + 1.0)
                if self._reels(self._capturer()).barre_presente:
                    self._pile = PileEcrans(self._navigation, Ecran.FIL)
                    self._surface = Ecran.REELS_ONGLET
                    return True
            _journal.warning("reel.ouverture", raison="pas de barre d'onglets apres le tap")
            return False
        except (ErreurPlateforme, SessionInterrompue, GesteImpossible):
            return False

    def fermer_instagram(self) -> bool:
        """Ferme Instagram par le selecteur d'apps ; vrai si l'ecran d'accueil revient.

        `FermerApplication` ferme l'application au premier plan : sur l'ecran d'accueil,
        Instagram est deja ferme, et rien n'est touche (un lancer de carte y fermerait
        une autre application). Une erreur de la plateforme rend faux.
        """
        try:
            if lire_accueil_ios(self._capturer(), self._accueil).icone_instagram:
                return True
            geste = FermerApplication()
            self.dernier_geste = geste
            self._appareil.executer(geste)
            self._attendre(self._pause())
            capture = self._capturer()
            if lire_accueil_ios(capture, self._accueil).icone_instagram is not None:
                return True
            # Une autre page de l'ecran d'accueil : pas d'icone, mais plus de barre non plus.
            return not self._reels(capture).barre_presente
        except (ErreurPlateforme, SessionInterrompue, ValueError):
            return False

    # -- T3 : le profil en lecture -------------------------------------------------

    def _regarder_a_la_une(self, demande: DemandeAction) -> IssueEtRaison:
        """Une story a la une : tap sur une pastille, regarder, fermer par un balayage.

        Jamais la croix : si la story s'est fermee seule, la croix tombe sur le « ... »
        du profil et ouvre Report, Restrict, Block (releve du 2026-11-11). Jamais le bas
        ni le centre de la visionneuse : coeur, reponse, autocollants de lien.
        """
        debut = self._horloge()
        profil = self._lire_profil()
        if not profil.est_profil:
            return IssueAction.ECHOUEE, "pas sur un profil"
        if not profil.pastilles:
            return IssueAction.ECHOUEE, "pas de story a la une"
        pastille = profil.pastilles[0]
        if self._main is None:
            tap = Tap((pastille.x0 + pastille.x1) // 2, (pastille.y0 + pastille.y1) // 2)
        else:
            tap = self._main.taper(_cadre(pastille), self._interdites_profil())
        issue, raison = self._geste(
            tap,
            lambda capture: self._profil_lu(capture).est_visionneuse,
            "visionneuse fermee",
            relire=True,
        )
        if issue is IssueAction.ECHOUEE:
            return issue, raison
        self._empiler("regarder_stories_a_la_une", Ecran.VISIONNEUSE_STORY)
        self._attendre_le_reste(demande, debut)
        return self._fermer_visionneuse()

    def _fermer_visionneuse(self) -> IssueEtRaison:
        """Balayage vers le bas tant que la visionneuse est la, deux fois au plus."""
        for _ in range(2):
            ecran = self._lire_profil()
            if ecran.est_profil:
                self._depiler(Ecran.PROFIL_AUTRE)
                return IssueAction.FAITE, ""
            if not ecran.est_visionneuse:
                raise SessionInterrompue("ecran inattendu en quittant une story")
            if self._main is None:
                balayage = Balayage(375, 450, 375, 1000)
            else:
                balayage = self._main.balayer_vers_le_bas(
                    None, _cadre(self._profil.zone_visionneuse), self._interdites()
                )
            issue, _ = self._geste(
                balayage,
                lambda capture: self._profil_lu(capture).est_profil,
                "visionneuse toujours ouverte",
                relire=True,
            )
            if issue is not IssueAction.ECHOUEE:
                self._depiler(Ecran.PROFIL_AUTRE)
                return issue, ""
        raise SessionInterrompue("visionneuse de story qui ne se ferme pas")

    def _parcourir_posts(self, demande: DemandeAction) -> IssueEtRaison:
        """La grille du profil : monter, regarder, redescendre ; toujours sur le profil."""
        debut = self._horloge()
        if not self._lire_profil().est_profil:
            return IssueAction.ECHOUEE, "pas sur un profil"
        zone = _cadre(self._profil.zone_grille)

        def sur_le_profil(capture: Capture) -> bool:
            return self._profil_lu(capture).est_profil

        interdites = self._interdites_profil()
        montee = (
            Balayage(375, 1050, 375, 750)
            if self._main is None
            else self._main.balayer_vers_le_haut(None, zone, interdites)
        )
        issue, raison = self._geste(
            montee, sur_le_profil, "plus sur le profil", relire=True, zones=interdites
        )
        if issue is IssueAction.ECHOUEE:
            return issue, raison
        self._attendre_le_reste(demande, debut)
        descente = (
            Balayage(375, 750, 375, 1050)
            if self._main is None
            else self._main.balayer_vers_le_bas(None, zone, interdites)
        )
        return self._geste(
            descente, sur_le_profil, "plus sur le profil", relire=True, zones=interdites
        )

    def _consulter_abonnements(self, demande: DemandeAction) -> IssueEtRaison:
        """La liste des abonnements : l'ouvrir, la faire defiler cote gauche, revenir."""
        debut = self._horloge()
        if not self._lire_profil().est_profil:
            return IssueAction.ECHOUEE, "pas sur un profil"
        cible = self._profil.cible_abonnements
        if self._main is None:
            tap = Tap((cible.x0 + cible.x1) // 2, (cible.y0 + cible.y1) // 2)
        else:
            tap = self._main.taper(_cadre(cible), self._interdites_profil())
        issue, raison = self._geste(
            tap,
            lambda capture: self._profil_lu(capture).est_abonnements,
            "liste des abonnements fermee",
            relire=True,
            zones=self._interdites_profil(),
        )
        if issue is IssueAction.ECHOUEE:
            return issue, raison
        self._empiler("consulter_abonnements", Ecran.ABONNEMENTS)
        # Defiler du cote gauche : la colonne des boutons « Follow » est a droite.
        zone = _cadre(self._profil.zone_liste)
        interdites = self._interdites_liste()
        try:
            defilement = (
                Balayage(300, 1050, 300, 750)
                if self._main is None
                else self._main.balayer_vers_le_haut(None, zone, interdites)
            )
        except GesteImpossible:
            # Aucun trait sur dans la liste : on la lit sans la faire defiler.
            defilement = None
        if defilement is not None:
            self._geste(
                defilement,
                lambda capture: self._profil_lu(capture).est_abonnements,
                "liste des abonnements fermee",
                zones=interdites,
            )
        self._attendre_le_reste(demande, debut)
        for _ in range(2):
            if not self._lire_profil().est_abonnements:
                break
            chevron = self._profil.cible_chevron
            if self._main is None:
                retour = Tap((chevron.x0 + chevron.x1) // 2, (chevron.y0 + chevron.y1) // 2)
            else:
                retour = self._main.taper(_cadre(chevron), self._interdites())
            issue, _ = self._geste(
                retour,
                lambda capture: self._profil_lu(capture).est_profil,
                "toujours sur la liste",
                relire=True,
            )
            if issue is not IssueAction.ECHOUEE:
                self._depiler(Ecran.PROFIL_AUTRE)
                return issue, ""
        raise SessionInterrompue("bloque sur la liste des abonnements")

    def _attendre_le_reste(self, demande: DemandeAction, debut: float) -> None:
        """Laisse passer ce qui reste de la duree prevue de l'action."""
        reste = demande.duree_prevue_s - (self._horloge() - debut)
        if reste > 0:
            self._attendre(reste)

    def _lire_profil(self) -> EcranProfil:
        """Capture et lit l'ecran comme un profil, une liste ou une visionneuse."""
        return self._profil_lu(self._capturer())

    def _profil_lu(self, capture: Capture) -> EcranProfil:
        try:
            return lire_ecran_profil(capture, self._profil, self._catalogue)
        except ValueError as erreur:
            raise SessionInterrompue(f"capture illisible : {erreur}") from erreur

    def _interdites_profil(self) -> tuple[Cadre, ...]:
        """Sur un profil : AssistiveTouch, et les deux boutons « Follow »."""
        boutons = (self._profil.bouton_suivre, self._profil.suivre_entete)
        return self._interdites() + tuple(_cadre(zone) for zone in boutons)

    def _interdites_liste(self) -> tuple[Cadre, ...]:
        """Sur la liste des abonnements : AssistiveTouch et la colonne des « Follow »."""
        return (*self._interdites(), _cadre(self._profil.colonne_boutons))

    def _aimer(self, demande: DemandeAction) -> IssueEtRaison:
        if self._surface is Ecran.FIL:
            return self._aimer_dans_le_fil()
        if self._surface is Ecran.REELS_PLEIN_ECRAN:
            return self._aimer_plein_ecran()
        avant = self._lire_sur_les_reels()
        if avant.est_pub:
            return IssueAction.ECHOUEE, PUBLICITE
        if avant.decalage is None:
            # Pas de colonne (encart, feuille ouverte) : on ne sait pas ou est le coeur.
            return IssueAction.ECHOUEE, "coeur introuvable"
        if avant.coeur_aime:
            # Taper sur un coeur rouge retirerait le like : on ne touche a rien.
            return IssueAction.ECHOUEE, "deja aime"

        def aime(ecran: EcranReels) -> bool:
            return ecran.coeur_aime

        if self._main is None:
            tap = Tap(*self._catalogue.point_coeur_a(avant.decalage))
        else:
            cible = self._catalogue.cible_coeur.decaler(avant.decalage)
            tap = self._main.taper(_cadre(cible), self._interdites())
        # Le coeur s'anime en se remplissant : une seconde lecture, jamais un second tap.
        issue, raison = self._geste(
            tap, self._sur_reels(aime), COEUR_TOUJOURS_VIDE, relire=True
        )
        if issue is IssueAction.ECHOUEE and raison == COEUR_TOUJOURS_VIDE:
            # Le tap est parti : le like a peut-etre eu lieu sans qu'on le voie. Incertain,
            # il compte dans les quotas : mieux vaut un like compte pour rien qu'un vrai
            # like hors quota (essai E du 2026-11-13).
            return IssueAction.INCERTAINE, raison
        return issue, raison

    def _aller_onglet_reels(self, demande: DemandeAction) -> IssueEtRaison:
        if not self._lire().barre_presente and not self._revenir_vers(
            lambda capture: self._reels(capture).barre_presente
        ):
            # Depuis un resultat ouvert, des retours par le chevron ; ailleurs, taper
            # toucherait une vignette ou la video : on ne touche a rien.
            return IssueAction.ECHOUEE, "pas de barre d'onglets"

        def sur_les_reels(ecran: EcranReels) -> bool:
            return ecran.est_reels and ecran.barre_presente

        if self._main is None:
            tap = Tap(*self._catalogue.point_onglet_reels)
        else:
            cible = _cadre(self._catalogue.cible_onglet_reels)
            tap = self._main.taper(cible, self._interdites())
        issue, raison = self._geste(
            tap, self._sur_reels(sur_les_reels), "pas arrive sur les Reels", relire=True
        )
        if issue is not IssueAction.ECHOUEE:
            # Taper l'onglet repart de lui : la pile se vide, les reels memorises aussi,
            # car l'onglet retape peut avoir recharge la file.
            self._pile = PileEcrans(self._navigation, Ecran.REELS_ONGLET)
            self._surface = Ecran.REELS_ONGLET
            self._reel_quitte = self._reel_a_repasser = self._reel_du_profil = None
        return issue, raison

    # -- outils ------------------------------------------------------------------

    def _sur_reels(self, verifier: Callable[[EcranReels], bool]) -> Callable[[Capture], bool]:
        """Une post-condition sur l'ecran des Reels, appliquee a une capture brute."""

        def sur_capture(capture: Capture) -> bool:
            return verifier(self._reels(capture))

        return sur_capture

    def _sur_profil(self, capture: Capture) -> bool:
        """Vrai si la capture montre le profil d'un autre compte."""
        try:
            return lire_ecran_profil(capture, self._profil, self._catalogue).est_profil
        except ValueError as erreur:
            raise SessionInterrompue(f"capture illisible : {erreur}") from erreur

    def _empiler(self, action: str, vers: Ecran) -> None:
        """La pile croit avoir suivi l'arete ; si elle est perdue, elle repart de l'ecran vu."""
        arete = next(
            (t for t in self._navigation.aretes(self._pile.courant) if t.action == action),
            None,
        )
        if arete is None or arete.vers is not vers:
            self._pile.confirmer(vers)
        else:
            self._pile.appliquer(arete)

    def _depiler(self, observe: Ecran) -> None:
        """Un retour : la pile depile, puis la perception confirme ou la remplace."""
        if self._pile.profondeur > 0:
            self._pile.retour()
        self._pile.confirmer(observe)

    def _geste(
        self,
        primitive: Primitive,
        verifier: Callable[[Capture], bool],
        raison_echec: str,
        relire: bool = False,
        zones: Sequence[Cadre] = (),
    ) -> IssueEtRaison:
        """Joue la primitive puis verifie la post-condition sur une nouvelle capture.

        `relire` laisse une seconde chance a un ecran lent a s'afficher : une autre
        pause, une autre capture, jamais un autre geste. Un geste qui toucherait une
        zone interdite ne part pas : celles du catalogue (le bouton AssistiveTouch), et
        `zones`, celles de l'ecran (les « Follow » d'un profil ou d'une liste).
        """
        if self._interdit(primitive, zones):
            return IssueAction.ECHOUEE, "geste dans une zone interdite"
        self.dernier_geste = primitive
        self._capture_avant_geste = self._derniere_capture
        try:
            self._appareil.executer(primitive)
        except PlateformeInjoignable as erreur:
            if not erreur.effet_incertain:
                raise
            return self._trancher_le_doute(verifier)
        self._attendre(self._pause())
        if verifier(self._capturer()):
            return IssueAction.FAITE, ""
        if relire:
            self._attendre(self._pause())
            if verifier(self._capturer()):
                return IssueAction.FAITE, ""
        return IssueAction.ECHOUEE, raison_echec

    def _pause(self) -> float:
        """La pause avant de relire l'ecran : tiree par la main, sinon fixe."""
        if self._main is None:
            return self._stabilisation_s
        return self._main.pause_stabilisation()

    def _interdites(self) -> tuple[Cadre, ...]:
        return tuple(_cadre(zone) for zone in self._catalogue.zones_interdites)

    def _interdit(self, primitive: Primitive, zones: Sequence[Cadre] = ()) -> bool:
        """Vrai si la primitive toucherait une zone interdite du catalogue ou de `zones`."""
        if isinstance(primitive, Tap):
            points = [(primitive.x, primitive.y)]
        elif isinstance(primitive, Balayage):
            points = [(primitive.x1, primitive.y1), (primitive.x2, primitive.y2)]
        else:
            points = []
        return any(self._catalogue.interdit(x, y) for x, y in points) or any(
            x0 <= x < x1 and y0 <= y < y1 for x0, y0, x1, y1 in zones for x, y in points
        )

    def _trancher_le_doute(self, verifier: Callable[[Capture], bool]) -> IssueEtRaison:
        """Le geste est parti sans reponse : l'ecran dit s'il a agi, sinon c'est incertain."""
        try:
            self._attendre(self._pause())
            constate = verifier(self._capturer())
        except (ErreurPlateforme, SessionInterrompue):
            return IssueAction.INCERTAINE, "geste sans reponse, ecran illisible"
        if constate:
            return IssueAction.FAITE, "geste sans reponse, effet constate"
        return IssueAction.INCERTAINE, "geste sans reponse, effet non constate"

    def _reels(self, capture: Capture) -> EcranReels:
        """Lit une capture ; une capture que le catalogue ne lit pas arrete tout."""
        try:
            return lire_ecran_reels(capture, self._catalogue)
        except ValueError as erreur:
            raise SessionInterrompue(f"capture illisible : {erreur}") from erreur

    def _lire(self) -> EcranReels:
        """Capture et lit l'ecran des Reels."""
        return self._reels(self._capturer())

    def _lire_sur_les_reels(self) -> EcranReels:
        """L'ecran avant un geste ; s'il n'est pas celui des Reels, la session s'arrete.

        Sauf devant un ecran inattendu que l'on sait refermer (une feuille, un autre
        onglet), dans la limite de `RETABLISSEMENTS_MAX` par session.
        """
        capture = self._capturer()
        ecran = self._reels(capture)
        if not ecran.est_reels and self._retablir(capture):
            ecran = self._lire()
        if not ecran.est_reels:
            raise SessionInterrompue("ecran inattendu : pas sur les Reels, aucun geste joue")
        return ecran

    def _geste_de_retablissement(
        self, capture: Capture, vers: Ecran = Ecran.REELS_ONGLET
    ) -> Primitive | None:
        """Le geste qui referme l'ecran inattendu de la capture, ou None s'il est inconnu.

        Releve du 2026-11-12 : une demi-feuille se ferme par un tap sur la video au-dessus
        d'elle, une feuille pleine par un long balayage parti de son contenu, un autre
        onglet (Messages, l'accueil) par l'onglet Reels. Jamais de geste dans une
        feuille : contacts, emojis et options y enverraient quelque chose.
        """
        feuille = lire_ecran_feuille(capture, self._feuille, self._catalogue)
        zone = feuille.zone_au_dessus
        if zone is not None:
            if self._main is None:
                return Tap((zone.x0 + zone.x1) // 2, (zone.y0 + zone.y1) // 2)
            return self._main.taper(_cadre(zone), self._interdites())
        if feuille.est_pleine:
            return Balayage(*self._feuille.balayage_pleine)
        if feuille.est_feuille:
            return None  # une demi-feuille sans place au-dessus : on ne sait pas
        if self._reels(capture).barre_presente:
            cible = (
                self._fil.cible_onglet_accueil
                if vers is Ecran.FIL
                else self._catalogue.cible_onglet_reels
            )
            if self._main is None:
                return Tap((cible.x0 + cible.x1) // 2, (cible.y0 + cible.y1) // 2)
            return self._main.taper(_cadre(cible), self._interdites())
        return None

    def _retablir(self, capture: Capture, vers: Ecran = Ecran.REELS_ONGLET) -> bool:
        """Referme l'ecran inattendu de la capture ; vrai si l'on est revenu sur `vers`,
        les Reels ou le fil."""
        if self._retablissements_restants <= 0:
            return False
        geste = self._geste_de_retablissement(capture, vers)
        if geste is None:
            return False
        self._retablissements_restants -= 1
        arrivee = (
            self._sur_le_fil
            if vers is Ecran.FIL
            else self._sur_reels(lambda ecran: ecran.est_reels)
        )
        issue, _ = self._geste(geste, arrivee, f"toujours hors de {vers.value}", relire=True)
        if issue is IssueAction.ECHOUEE:
            return False
        _journal.info("reel.retablissement", geste=repr(geste), vers=vers.value)
        self._pile = PileEcrans(self._navigation, vers)
        return True

    # -- T4 : enregistrer (2026-11-15) ------------------------------------------------

    def _sauvegarder(self, demande: DemandeAction) -> IssueEtRaison:
        """Un tap sur le signet du contenu courant ; jamais sur un signet deja plein.

        Comme le like : un tap sur un signet plein retirerait l'enregistrement, on n'y
        touche pas ; un signet reste vide apres le tap est incertain, et compte.
        """
        if self._surface is Ecran.FIL:
            avant_fil = self._lire_sur_le_fil()
            rangee = rangee_courante(
                avant_fil, self._catalogue.zones_interdites, self._fil, cible="signet"
            )
            if rangee is None:
                return IssueAction.ECHOUEE, "signet introuvable"
            if rangee.est_pub:
                return IssueAction.ECHOUEE, PUBLICITE
            if rangee.signet_enregistre:
                return IssueAction.ECHOUEE, "deja enregistre"

            def enregistre_fil(capture: Capture) -> bool:
                return any(
                    abs(r.y - rangee.y) <= 20 and r.signet_enregistre
                    for r in self._fil_lu(capture).rangees
                )

            return self._taper_le_signet(rangee.signet, enregistre_fil)
        if self._surface is Ecran.REELS_PLEIN_ECRAN:
            lu = self._lire_plein_ecran()
            if lu is None:
                return IssueAction.ECHOUEE, "signet introuvable"
            avant, catalogue = lu

            def enregistre_plein(capture: Capture) -> bool:
                apres = self._plein_ecran_lu(capture)
                return apres is not None and apres[0].signet_enregistre

            enregistre: Callable[[Capture], bool] = enregistre_plein
        else:
            avant, catalogue = self._lire_sur_les_reels(), self._catalogue
            enregistre = self._sur_reels(lambda ecran: ecran.signet_enregistre)
        if avant.est_pub:
            return IssueAction.ECHOUEE, PUBLICITE
        if avant.decalage_signet is None:
            return IssueAction.ECHOUEE, "signet introuvable"
        if avant.signet_enregistre:
            return IssueAction.ECHOUEE, "deja enregistre"
        return self._taper_le_signet(
            catalogue.cible_signet.decaler(avant.decalage_signet), enregistre
        )

    def _taper_le_signet(
        self, cible: Zone, enregistre: Callable[[Capture], bool]
    ) -> IssueEtRaison:
        """Le tap, puis le signet plein ; ou la feuille « Add to collection ».

        Sonde du 2026-11-15 : sur les Reels, enregistrer ouvre aussitot une feuille de
        collections (« Saved » cochee). Elle dit que c'est enregistre, et cache la
        colonne : on la referme d'un tap au-dessus d'elle, jamais dans la feuille.
        """

        def enregistre_ou_feuille(capture: Capture) -> bool:
            if enregistre(capture):
                return True
            return lire_ecran_feuille(capture, self._feuille, self._catalogue).est_feuille

        issue, raison = self._geste(
            self._tap_dans(cible), enregistre_ou_feuille, SIGNET_TOUJOURS_VIDE, relire=True
        )
        if issue is not IssueAction.ECHOUEE:
            self._refermer_la_feuille()
        elif raison == SIGNET_TOUJOURS_VIDE:
            return IssueAction.INCERTAINE, raison
        return issue, raison

    def _lire_plein_ecran(self) -> tuple[EcranReels, CatalogueReels] | None:
        """Le resultat ouvert ; devant une feuille, on la referme d'abord, une fois.

        Journee du 2026-11-18 : un tap de like tombe sur le compteur d'une photo ouverte
        depuis la recherche ouvre la feuille « Likes », et cinq « pas en plein ecran »
        arretaient la session. Comme sur les Reels : un tap au-dessus de la feuille,
        dans la limite des retablissements de la session.
        """
        capture = self._capturer()
        lu = self._plein_ecran_lu(capture)
        if lu is not None or self._retablissements_restants <= 0:
            return lu
        feuille = lire_ecran_feuille(capture, self._feuille, self._catalogue)
        if not feuille.est_feuille or feuille.zone_au_dessus is None:
            return None
        self._retablissements_restants -= 1
        issue, _ = self._geste(
            self._tap_dans(feuille.zone_au_dessus),
            lambda apres: self._plein_ecran_lu(apres) is not None,
            "feuille toujours ouverte",
            relire=True,
        )
        if issue is IssueAction.ECHOUEE:
            return None
        _journal.info("reel.retablissement", geste="feuille refermee", vers="plein ecran")
        return self._plein_ecran_lu(self._capturer())

    def _refermer_la_feuille(self) -> None:
        """Referme la feuille ouverte par un enregistrement, d'un tap au-dessus d'elle.

        Sans place au-dessus, rien n'est touche : la remise en ordre de l'action suivante
        s'en chargera, ou la session s'arretera devant un ecran inconnu.
        """
        feuille = lire_ecran_feuille(self._capturer(), self._feuille, self._catalogue)
        if not feuille.est_feuille or feuille.zone_au_dessus is None:
            return
        self._geste(
            self._tap_dans(feuille.zone_au_dessus),
            lambda capture: (
                not lire_ecran_feuille(capture, self._feuille, self._catalogue).est_feuille
            ),
            "feuille toujours ouverte",
            relire=True,
        )

    # -- R : la recherche (2026-11-14) -----------------------------------------------

    def _recherche_lue(self, capture: Capture) -> EcranRecherche:
        try:
            return lire_ecran_recherche(capture, self._recherche, self._catalogue)
        except ValueError as erreur:
            raise SessionInterrompue(f"capture illisible : {erreur}") from erreur

    def _plein_ecran_lu(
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
                raise SessionInterrompue(f"capture illisible : {erreur}") from erreur
            if not ecran.barre_presente and ecran.decalage_colonne is not None:
                return ecran, catalogue
        return None

    def _tap_dans(self, zone: Zone) -> Tap:
        """Un tap dans la zone : tire par la main, sinon en son centre."""
        if self._main is None:
            return Tap((zone.x0 + zone.x1) // 2, (zone.y0 + zone.y1) // 2)
        return self._main.taper(_cadre(zone), self._interdites())

    def _revenir_vers(self, but: Callable[[Capture], bool], retours: int = 3) -> bool:
        """Des retours par le chevron jusqu'a ce que `but` soit vrai ; vrai s'il l'est.

        Le chevron n'est tape que la ou il est : le champ actif, les resultats, ou un
        resultat ouvert. Ailleurs, rien n'est touche.
        """
        for rang in range(retours + 1):
            capture = self._capturer()
            if but(capture):
                return True
            if rang == retours:
                break
            ecran = self._recherche_lue(capture)
            # Une pub ouverte n'a pas de colonne lisible, mais son chevron blanc, si
            # (journee du 2026-11-18 : bloque sans barre d'onglets). Une colonne sans
            # chevron ne suffit que si l'on a soi-meme ouvert un resultat : sur l'onglet
            # Reels, une barre mal lue ferait taper en haut a gauche, le « + » de creation.
            ouvert = ecran.resultat_ouvert or (
                self._surface is Ecran.REELS_PLEIN_ECRAN
                and self._plein_ecran_lu(capture) is not None
            )
            if not (ecran.est_champ_actif or ecran.est_resultats or ouvert):
                return False
            tap = self._tap_dans(self._recherche.cible_chevron)
            self.dernier_geste = tap
            self._appareil.executer(tap)
            self._attendre(self._pause())
        return False

    def _aller_onglet_recherche(self, demande: DemandeAction) -> IssueEtRaison:
        """Un tap sur la loupe ; depuis un resultat ouvert, d'abord des retours."""
        if not self._reels(self._capturer()).barre_presente and not (
            self._revenir_vers(lambda capture: self._reels(capture).barre_presente)
        ):
            return IssueAction.ECHOUEE, "pas de barre d'onglets"
        tap = self._tap_dans(self._recherche.cible_onglet)
        issue, raison = self._geste(
            tap,
            lambda capture: self._recherche_lue(capture).est_explorer,
            "pas arrive sur la recherche",
            relire=True,
        )
        if issue is not IssueAction.ECHOUEE:
            self._pile = PileEcrans(self._navigation, Ecran.RECHERCHE)
            self._surface = Ecran.RECHERCHE
        return issue, raison

    def _saisir_terme(self, demande: DemandeAction) -> IssueEtRaison:
        """Le terme de la niche : le champ, le texte, Entree ; faite si les resultats viennent.

        Sans terme (compte sans niche), rien n'est touche. Depuis des resultats ou un
        resultat ouvert, d'abord des retours jusqu'a Explorer : un humain qui affine sa
        recherche repart du champ.
        """
        debut = self._horloge()
        if not demande.terme:
            return IssueAction.ECHOUEE, "aucun terme"
        if not self._revenir_vers(lambda capture: self._recherche_lue(capture).est_explorer):
            return IssueAction.ECHOUEE, "pas sur la recherche"
        issue, raison = self._geste(
            self._tap_dans(self._recherche.cible_champ),
            lambda capture: self._recherche_lue(capture).est_champ_actif,
            "champ ferme",
            relire=True,
        )
        if issue is IssueAction.ECHOUEE:
            return issue, raison
        issue, raison = self._geste(
            Texte(demande.terme),
            lambda capture: self._recherche_lue(capture).est_champ_actif,
            "champ ferme",
        )
        if issue is IssueAction.ECHOUEE:
            return issue, raison
        issue, raison = self._geste(
            Touche(NomTouche.ENTREE),
            lambda capture: self._recherche_lue(capture).est_resultats,
            "pas de resultats",
            relire=True,
        )
        if issue is not IssueAction.ECHOUEE:
            self._pile = PileEcrans(self._navigation, Ecran.RECHERCHE)
            self._attendre_le_reste(demande, debut)
        return issue, raison

    def _parcourir_resultats(self, demande: DemandeAction) -> IssueEtRaison:
        """Un balayage doux dans la grille, puis regarder ; jamais pres de Meta AI."""
        debut = self._horloge()
        ecran = self._recherche_lue(self._capturer())
        if not (ecran.est_resultats or ecran.est_explorer):
            return IssueAction.ECHOUEE, "pas sur des resultats"
        zone = self._recherche.zone_grille
        if self._main is None:
            x = (zone.x0 + zone.x1) // 2
            balayage = Balayage(x, 1000, x, 720)
        else:
            balayage = self._main.balayer_vers_le_haut(
                vitesse_du_detail(demande.detail), _cadre(zone), self._interdites()
            )

        def encore(capture: Capture) -> bool:
            apres = self._recherche_lue(capture)
            return apres.est_resultats or apres.est_explorer

        issue, raison = self._geste(balayage, encore, "plus sur les resultats")
        if issue is not IssueAction.ECHOUEE:
            self._attendre_le_reste(demande, debut)
        return issue, raison

    def _ouvrir_resultat(self, demande: DemandeAction) -> IssueEtRaison:
        """Un tap sur une vignette, colonne de droite ; faite si elle s'ouvre en plein ecran."""
        ecran = self._recherche_lue(self._capturer())
        if not (ecran.est_resultats or ecran.est_explorer):
            return IssueAction.ECHOUEE, "pas sur des resultats"
        issue, raison = self._geste(
            self._tap_dans(self._recherche.cible_vignette),
            lambda capture: self._plein_ecran_lu(capture) is not None,
            "pas ouvert en plein ecran",
            relire=True,
        )
        if issue is not IssueAction.ECHOUEE:
            self._empiler("ouvrir_reel_depuis_resultats", Ecran.REELS_PLEIN_ECRAN)
            self._surface = Ecran.REELS_PLEIN_ECRAN
            self._reel_quitte = self._reel_a_repasser = self._reel_du_profil = None
        return issue, raison

    def _quitter_recherche(self, demande: DemandeAction) -> IssueEtRaison:
        """Des retours jusqu'a la barre d'onglets ; deja la, rien n'est touche."""
        if not self._revenir_vers(
            lambda capture: self._reels(capture).barre_presente, retours=4
        ):
            raise SessionInterrompue("bloque dans la recherche : pas de retour a la barre")
        self._surface = Ecran.REELS_ONGLET
        self._pile = PileEcrans(self._navigation, Ecran.RECHERCHE)
        return IssueAction.FAITE, ""

    def _defiler_plein_ecran(self, demande: DemandeAction) -> IssueEtRaison:
        """Le resultat suivant : un balayage vers le haut ; faite si l'auteur a change."""
        lu = self._lire_plein_ecran()
        if lu is None:
            return IssueAction.ECHOUEE, "pas en plein ecran"
        avant, catalogue = lu
        zone = catalogue.zone_balayage
        if self._main is None:
            x = (zone.x0 + zone.x1) // 2
            balayage = Balayage(x, 900, x, 620)
        else:
            balayage = self._main.balayer_vers_le_haut(
                vitesse_du_detail(demande.detail), _cadre(zone), self._interdites()
            )

        def suivant(capture: Capture) -> bool:
            apres = self._plein_ecran_lu(capture)
            return apres is not None and a_change_de_reel(avant, apres[0], apres[1])

        return self._geste(balayage, suivant, "meme contenu")

    def _aimer_plein_ecran(self) -> IssueEtRaison:
        """Le coeur de la colonne du resultat ouvert ; jamais un coeur deja rouge.

        Le coeur se lit d'abord avec le catalogue a variantes, puis avec celui de la
        visionneuse, rigide. Journee du 2026-11-18 : sur une photo en carrousel, le
        repartage a un compteur que la visionneuse n'attend pas, tout le haut de la
        colonne remonte de 51 px, et le tap tombe sur le compteur des likes (feuille
        « Likes »). Sur les 32 captures de visionneuse, le catalogue a variantes a raison
        partout ou les deux different ; il echoue devant un fond blanc, ou la visionneuse
        reste juste.
        """
        if self._lire_plein_ecran() is None:
            return IssueAction.ECHOUEE, "coeur introuvable"
        capture = self._derniere_capture
        lu = None if capture is None else self._plein_ecran_lu(capture, ORDRE_DU_COEUR)
        if lu is None or lu[0].decalage is None:
            return IssueAction.ECHOUEE, "coeur introuvable"
        avant, catalogue = lu
        if avant.est_pub:
            return IssueAction.ECHOUEE, PUBLICITE
        if avant.coeur_aime:
            return IssueAction.ECHOUEE, "deja aime"
        decalage = avant.decalage or 0
        if self._main is None:
            tap = Tap(*catalogue.point_coeur_a(decalage))
        else:
            tap = self._main.taper(
                _cadre(catalogue.cible_coeur.decaler(decalage)), self._interdites()
            )

        def aime(capture: Capture) -> bool:
            apres = self._plein_ecran_lu(capture, ORDRE_DU_COEUR)
            return apres is not None and apres[0].coeur_aime

        issue, raison = self._geste(tap, aime, COEUR_TOUJOURS_VIDE, relire=True)
        if issue is IssueAction.ECHOUEE and raison == COEUR_TOUJOURS_VIDE:
            return IssueAction.INCERTAINE, raison
        return issue, raison

    # -- F : le fil d'accueil ------------------------------------------------------

    def _fil_lu(self, capture: Capture) -> EcranFil:
        """Lit une capture comme le fil ; une capture illisible arrete tout."""
        try:
            return lire_ecran_fil(capture, self._fil, self._catalogue)
        except ValueError as erreur:
            raise SessionInterrompue(f"capture illisible : {erreur}") from erreur

    def _sur_le_fil(self, capture: Capture) -> bool:
        """Vrai si la capture montre le fil d'accueil."""
        return self._fil_lu(capture).est_fil

    def _lire_sur_le_fil(self) -> EcranFil:
        """L'ecran avant un geste ; s'il n'est pas le fil, la session s'arrete.

        Sauf devant un ecran inattendu que l'on sait refermer (une feuille, un autre
        onglet, quitte par l'accueil), dans la limite de `RETABLISSEMENTS_MAX`.
        """
        capture = self._capturer()
        ecran = self._fil_lu(capture)
        if not ecran.est_fil and self._retablir(capture, Ecran.FIL):
            ecran = self._fil_lu(self._capturer())
        if not ecran.est_fil:
            raise SessionInterrompue("ecran inattendu : pas sur le fil, aucun geste joue")
        return ecran

    def _aller_onglet_fil(self, demande: DemandeAction) -> IssueEtRaison:
        """Un tap sur l'accueil, meme s'il est deja actif : le fil remonte en haut."""
        if not self._reels(self._capturer()).barre_presente and not self._revenir_vers(
            lambda capture: self._reels(capture).barre_presente
        ):
            return IssueAction.ECHOUEE, "pas de barre d'onglets"
        cible = self._fil.cible_onglet_accueil
        if self._main is None:
            tap = Tap((cible.x0 + cible.x1) // 2, (cible.y0 + cible.y1) // 2)
        else:
            tap = self._main.taper(_cadre(cible), self._interdites())
        issue, raison = self._geste(tap, self._sur_le_fil, "pas arrive sur le fil", relire=True)
        if issue is not IssueAction.ECHOUEE:
            self._pile = PileEcrans(self._navigation, Ecran.FIL)
            self._surface = Ecran.FIL
            self._reel_quitte = self._reel_a_repasser = self._reel_du_profil = None
        return issue, raison

    def _defiler_fil(self, demande: DemandeAction) -> IssueEtRaison:
        """Le post suivant : un balayage vers le haut, loin des Follow et des menus.

        L'inertie fait le reste (300 px de trait, 900 px de fil le 2026-11-13) : on
        arrive ou l'on arrive, comme un pouce qui lance le fil. Faite si le fil a bouge.
        """
        avant = self._lire_sur_le_fil()
        zone = self._fil.zone_balayage
        if self._main is None:
            x = (zone.x0 + zone.x1) // 2
            balayage = Balayage(x, 950, x, 650)
        else:
            balayage = self._main.balayer_vers_le_haut(
                vitesse_du_detail(demande.detail), _cadre(zone), self._interdites()
            )

        def suivant(capture: Capture) -> bool:
            apres = self._fil_lu(capture)
            return apres.est_fil and a_defile(avant, apres, self._fil)

        issue, raison = self._geste(balayage, suivant, "le fil n'a pas bouge")
        if issue is not IssueAction.ECHOUEE:
            # L'inertie court encore apres la capture qui a vu le fil bouger : sans cette
            # attente, l'action suivante visait une rangee qui glissait (sonde du
            # 2026-11-15 : rangee lue en y 562, arretee en y 414, tap a cote).
            self._attendre(INERTIE_FIL_S)
        return issue, raison

    def _aimer_dans_le_fil(self) -> IssueEtRaison:
        """Le coeur du post courant : la rangee la plus basse qu'on peut toucher."""
        avant = self._lire_sur_le_fil()
        rangee = rangee_courante(avant, self._catalogue.zones_interdites, self._fil)
        if rangee is None:
            # Aucune rangee, ou seulement sous AssistiveTouch : on ne tape pas.
            raison = "coeur hors d'atteinte" if avant.rangees else "coeur introuvable"
            return IssueAction.ECHOUEE, raison
        if rangee.est_pub:
            return IssueAction.ECHOUEE, PUBLICITE
        if rangee.coeur_aime:
            return IssueAction.ECHOUEE, "deja aime"
        if self._main is None:
            coeur = rangee.coeur
            tap = Tap((coeur.x0 + coeur.x1) // 2, (coeur.y0 + coeur.y1) // 2)
        else:
            tap = self._main.taper(_cadre(rangee.coeur), self._interdites())

        def aime(capture: Capture) -> bool:
            apres = self._fil_lu(capture)
            return any(abs(r.y - rangee.y) <= 20 and r.coeur_aime for r in apres.rangees)

        issue, raison = self._geste(tap, aime, COEUR_TOUJOURS_VIDE, relire=True)
        if issue is IssueAction.ECHOUEE and raison == COEUR_TOUJOURS_VIDE:
            # Comme sur les Reels : le tap est parti, le like compte dans les quotas.
            return IssueAction.INCERTAINE, raison
        return issue, raison

    def _ouvrir_profil_depuis_le_fil(self) -> IssueEtRaison:
        """Le premier pseudo d'en-tete lisible ; jamais un en-tete pose sur une video."""
        avant = self._lire_sur_le_fil()
        interdites = self._interdites()

        def d_une_pub(zone: Zone) -> bool:
            # L'en-tete d'une pub : le libelle « Ad » sous le pseudo, ou la premiere
            # rangee sous lui est celle d'une pub.
            if zone in avant.entetes_pub:
                return True
            dessous = [r for r in avant.rangees if r.y > zone.y1]
            return bool(dessous) and min(dessous, key=lambda r: r.y).est_pub

        pseudo = next(
            (
                zone
                for zone in avant.pseudos
                if not any(
                    zone.x0 < x1 and x0 < zone.x1 and zone.y0 < y1 and y0 < zone.y1
                    for x0, y0, x1, y1 in interdites
                )
                and not d_une_pub(zone)
            ),
            None,
        )
        if pseudo is None:
            return IssueAction.ECHOUEE, "pseudo introuvable"
        if self._main is None:
            tap = Tap((pseudo.x0 + pseudo.x1) // 2, (pseudo.y0 + pseudo.y1) // 2)
        else:
            tap = self._main.taper(_cadre(pseudo), interdites)
        issue, raison = self._geste(
            tap, self._sur_profil, "pas arrive sur le profil", relire=True
        )
        if issue is not IssueAction.ECHOUEE:
            self._empiler("ouvrir_profil_auteur", Ecran.PROFIL_AUTRE)
        return issue, raison

    def _balayer_carrousel(self, demande: DemandeAction) -> IssueEtRaison:
        """La diapositive suivante, si le post courant est un carrousel ; sinon, regarder.

        Le moteur tire le format sans voir l'ecran : devant une photo ou une video, la
        diapositive se regarde sans geste, le temps prevu. Faite si le point bleu a
        bouge ; un carrousel deja a sa derniere diapositive ne bouge plus : echec, et
        le moteur arrete ses repetitions.
        """
        debut = self._horloge()
        avant = self._lire_sur_le_fil()
        courante = avant.rangees[-1] if avant.rangees else None
        if courante is None or courante.image is None or courante.point_carrousel is None:
            self._attendre_le_reste(demande, debut)
            return IssueAction.FAITE, "pas de carrousel a l'ecran"
        point = courante.point_carrousel
        if self._main is None:
            image = courante.image
            milieu = (image.y0 + image.y1) // 2
            balayage = Balayage(image.x1 - 60, milieu, image.x0 + 60, milieu)
        else:
            balayage = self._main.balayer_vers_la_gauche(
                _cadre(courante.image), self._interdites()
            )

        def suivante(capture: Capture) -> bool:
            apres = self._fil_lu(capture)
            return any(
                abs(r.y - courante.y) <= 20
                and r.point_carrousel is not None
                and abs(r.point_carrousel - point) >= 8
                for r in apres.rangees
            )

        issue, raison = self._geste(balayage, suivante, "diapositive inchangee", relire=True)
        if issue is not IssueAction.ECHOUEE:
            self._attendre_le_reste(demande, debut)
        return issue, raison

    # -- M : les messages et la note (2026-11-16) --------------------------------------

    def _messages_lu(self, capture: Capture) -> EcranMessages:
        try:
            return lire_ecran_messages(capture, self._messages)
        except ValueError as erreur:
            raise SessionInterrompue(f"capture illisible : {erreur}") from erreur

    def _sur_les_messages(self, capture: Capture) -> bool:
        return self._messages_lu(capture).est_messages

    def _aller_onglet_messages(self, demande: DemandeAction) -> IssueEtRaison:
        """Un tap sur l'avion de la barre ; depuis un resultat ouvert, d'abord des retours."""
        if not self._reels(self._capturer()).barre_presente and not (
            self._revenir_vers(lambda capture: self._reels(capture).barre_presente)
        ):
            return IssueAction.ECHOUEE, "pas de barre d'onglets"
        issue, raison = self._geste(
            self._tap_dans(self._messages.cible_onglet),
            self._sur_les_messages,
            "pas arrive sur les messages",
            relire=True,
        )
        if issue is not IssueAction.ECHOUEE:
            self._pile = PileEcrans(self._navigation, Ecran.MESSAGES)
            self._surface = Ecran.MESSAGES
            self._reel_quitte = self._reel_a_repasser = self._reel_du_profil = None
        return issue, raison

    def _parcourir_notes(self, demande: DemandeAction) -> IssueEtRaison:
        """Un coup d'oeil sur la rangee des notes : la duree passe, rien n'est touche."""
        debut = self._horloge()
        if not self._sur_les_messages(self._capturer()):
            return IssueAction.ECHOUEE, "pas sur les messages"
        self._attendre_le_reste(demande, debut)
        return IssueAction.FAITE, ""

    def _ouvrir_creation_note(self, demande: DemandeAction) -> IssueEtRaison:
        """Un tap sur son propre avatar, dans les notes ; faite si l'editeur s'ouvre.

        Sans partage permis (ni essai a blanc), rien n'est touche : la note n'aurait
        aucune issue, et le moteur coupe l'activite.
        """
        if not (self._partager_les_notes or self._note_a_blanc):
            return IssueAction.ECHOUEE, PARTAGE_DESACTIVE
        if not self._sur_les_messages(self._capturer()):
            return IssueAction.ECHOUEE, "pas sur les messages"
        issue, raison = self._geste(
            self._tap_dans(self._messages.cible_ma_note),
            lambda capture: self._messages_lu(capture).est_editeur_note,
            "editeur de note ferme",
            relire=True,
        )
        if issue is not IssueAction.ECHOUEE:
            self._extraits_ecoutes = []
            self._empiler("ouvrir_creation_note", Ecran.CREATION_NOTE)
        return issue, raison

    def _ouvrir_selecteur_musique(self, demande: DemandeAction) -> IssueEtRaison:
        """L'icone de la musique, jamais celle du lieu ; faite si « For you » s'ouvre."""
        if not self._messages_lu(self._capturer()).est_editeur_note:
            return IssueAction.ECHOUEE, "pas dans l'editeur de note"
        return self._geste(
            self._tap_dans(self._messages.cible_musique),
            lambda capture: self._messages_lu(capture).est_selecteur_musique,
            "selecteur de musique ferme",
            relire=True,
        )

    def _ecouter_extrait(self, demande: DemandeAction) -> IssueEtRaison:
        """La pochette d'une ligne pas encore ecoutee, de haut en bas ; puis la duree passe.

        Faite si le mini-lecteur joue une autre pochette qu'avant le tap. La pochette
        d'un extrait deja en lecture le mettrait en pause : on ne la retape jamais.
        """
        debut = self._horloge()
        avant = self._messages_lu(self._capturer())
        if not avant.est_selecteur_musique:
            return IssueAction.ECHOUEE, "pas dans le selecteur de musique"
        lignes = [
            y
            for y in avant.lignes_musique
            if all(abs(y - deja) > 20 for deja in self._extraits_ecoutes)
        ]
        if not lignes:
            return IssueAction.ECHOUEE, "aucun extrait a ecouter"
        ligne = lignes[0]
        precedente = avant.vignette_lecteur

        def joue(capture: Capture) -> bool:
            apres = self._messages_lu(capture)
            if not apres.est_selecteur_musique or apres.vignette_lecteur is None:
                return False
            return (
                precedente is None
                or ecart_vignettes(precedente, apres.vignette_lecteur) >= ECART_VIGNETTE_MIN
            )

        issue, raison = self._geste(
            self._tap_dans(self._messages.cible_pochette(ligne)),
            joue,
            "extrait muet",
            relire=True,
        )
        if issue is not IssueAction.ECHOUEE:
            self._extraits_ecoutes.append(ligne)
            self._attendre_le_reste(demande, debut)
        return issue, raison

    def _choisir_musique(self, demande: DemandeAction) -> IssueEtRaison:
        """L'extrait en lecture : la fleche, puis « Done » ; faite si la note est prete."""
        avant = self._messages_lu(self._capturer())
        if not (avant.est_selecteur_musique and avant.lecteur_present):
            return IssueAction.ECHOUEE, "aucun extrait en lecture"
        issue, raison = self._geste(
            self._tap_dans(self._messages.cible_fleche),
            lambda capture: self._messages_lu(capture).est_choix_extrait,
            "pas de choix de l'extrait",
            relire=True,
        )
        if issue is IssueAction.ECHOUEE:
            return issue, raison
        return self._geste(
            self._tap_dans(self._messages.cible_termine),
            lambda capture: self._messages_lu(capture).partage_actif,
            "musique non retenue",
            relire=True,
        )

    def _partager_note(self, demande: DemandeAction) -> IssueEtRaison:
        """« Share » si c'est permis et la note prete ; sinon la note est abandonnee.

        Dans tous les cas, on finit sur les messages : une note commencee qu'on ne
        partage pas se quitte par la croix et « Discard », comme un humain qui renonce.
        """
        ecran = self._messages_lu(self._capturer())
        if not ecran.dans_la_note:
            return IssueAction.ECHOUEE, "pas dans la note"
        if self._partager_les_notes and ecran.partage_actif:
            issue, raison = self._geste(
                self._tap_dans(self._messages.cible_partager),
                self._sur_les_messages,
                "note non partagee",
                relire=True,
            )
            if issue is not IssueAction.ECHOUEE:
                self._pile = PileEcrans(self._navigation, Ecran.MESSAGES)
                return issue, raison
        elif not self._partager_les_notes:
            raison = PARTAGE_DESACTIVE
        elif not ecran.est_editeur_note:
            raison = "pas dans l'editeur de note"
        else:
            raison = "note sans musique"
        self._quitter_la_note()
        return IssueAction.ECHOUEE, raison

    def _quitter_la_note(self) -> None:
        """La croix et « Discard » jusqu'aux messages ; bloque, la session s'arrete."""
        for _ in range(SORTIES_NOTE_MAX):
            ecran = self._messages_lu(self._capturer())
            if ecran.est_messages:
                self._pile = PileEcrans(self._navigation, Ecran.MESSAGES)
                return
            if ecran.est_abandon:
                cible = self._messages.cible_abandon
            elif ecran.dans_la_note:
                cible = self._messages.cible_croix
            else:
                break
            tap = self._tap_dans(cible)
            if self._interdit(tap):
                break
            self.dernier_geste = tap
            self._appareil.executer(tap)
            self._attendre(self._pause())
        raise SessionInterrompue("bloque dans la note : pas de retour aux messages")
