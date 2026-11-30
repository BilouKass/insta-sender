"""Publier une story ou un post, et consulter son profil, sur un vrai telephone.

Chantier B du 2026-11-30, sur le releve de `perception/ecran_creation.py`. Un melange
(`PublicationMixin`) que `ExecutantReel` herite : il emploie ses gestes verifies
(`_geste`), ses captures et sa main.

- `publier_story_modele`, `publier_story_lifestyle` : depuis le fil, le « + », la
  vignette de la galerie, la case la plus recente, si elle ressemble bien au media
  depose pour ce rang (`medias_publication`), puis l'editeur. **Publier n'est permis
  que si `publier` est vrai** : « Your story » est alors touche, et l'action est faite
  si le fil revient. Sinon rien ne s'ouvre (`PUBLICATION_DESACTIVEE`, un choix), sauf a
  l'essai (`publication_a_blanc`) : le parcours va jusqu'a l'editeur, puis les croix
  ramenent au fil, sans rien publier (`PUBLICATION_A_BLANC`, un choix aussi).
- `publier_post` : depuis le fil, le « + » (la camera repasse en POST), « New post »
  dont la case la plus recente doit etre le media depose (`perception/ecran_post.py`).
  Son « Next » est sous le bouton AssistiveTouch du 1953 : le bouton est glisse au
  milieu du bord droit (permis par Baptiste le 2026-11-30), sa zone interdite le suit,
  puis il est range dans son coin avant de publier ou de sortir, quoi qu'il arrive.
  Ensuite l'editeur, « Next », la legende (`legendes_publication`, saisie puis « OK »),
  une musique suggeree si `musique_post`, et « Share » si la publication est permise.
  A l'essai : retour, croix, « Discard » (jamais « Save draft »), croix, le fil.
- `publier_carrousel`, `publier_reel` : non supportes (pas de releve de la selection
  multiple ; pas de video pour le reel).
- `consulter_stats` : l'onglet du profil, la duree prevue, puis retour au fil. Les
  chiffres, eux, se lisent par l'API d'ALI (`insta stats`), pas a l'ecran.

Aucun geste ne part sur le declencheur, LIVE, la rangee du bas de l'editeur de story
ni celle de « Share », hors du tap voulu qui publie. Bloque dans la creation, la session
s'arrete plutot que de taper a l'aveugle.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import replace
from typing import TYPE_CHECKING

import structlog

from insta_sender.action.executant import DemandeAction, IssueAction, SessionInterrompue
from insta_sender.perception import assistive
from insta_sender.perception.ecran_creation import (
    EcranCreation,
    ecart_vignettes,
    lire_ecran_creation,
    vignette_du_fichier,
)
from insta_sender.perception.ecran_post import (
    RESSEMBLANCE_MIN,
    EcranPost,
    decalee,
    grille_du_fichier,
    lire_ecran_post,
    ressemblance,
)
from insta_sender.perception.ecran_reels import Zone
from insta_sender.perception.ecrans import Ecran, PileEcrans
from insta_sender.transport.modeles import Balayage, Capture, Texte

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

    from insta_sender.perception.ecran_creation import CatalogueCreation
    from insta_sender.perception.ecran_post import CataloguePost
    from insta_sender.perception.ecran_reels import CatalogueReels, EcranReels
    from insta_sender.perception.ecrans import Catalogue as CatalogueNavigation
    from insta_sender.transport.appareil import Appareil
    from insta_sender.transport.modeles import Primitive, Tap

PUBLICATION_DESACTIVEE = "publication desactivee"
"""Raison d'une publication jamais commencee : publier n'est pas permis."""

PUBLICATION_A_BLANC = "publication a blanc"
"""Raison d'une publication jouee jusqu'a l'editeur, puis abandonnee : un essai."""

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
LIBELLES_NON_JOUES = frozenset({"publier_carrousel", "publier_reel"})

_journal = structlog.get_logger(sous_systeme="action.publication")


class AssistiveBloque(SessionInterrompue):
    """Le bouton AssistiveTouch n'a pas pu etre ecarte ou range : sa place est inconnue."""


def rang_du_detail(detail: str) -> int | None:
    """Le rang d'une publication, que le moteur ecrit `rang 3` dans le detail."""
    trouve = re.search(r"\brang (\d+)", detail)
    return int(trouve.group(1)) if trouve else None


class PublicationMixin:
    """Les actions de publication d'`ExecutantReel` ; voir la docstring du module."""

    _creation: CatalogueCreation
    _post: CataloguePost
    _publier: bool
    _publication_a_blanc: bool
    _musique_post: bool
    medias_publication: dict[int, bytes]
    legendes_publication: dict[int, str]
    _coin_assistive: CatalogueReels
    """Le catalogue des Reels, bouton AssistiveTouch dans son coin, pendant qu'il est ecarte."""

    if TYPE_CHECKING:
        # Ce que l'hote, `ExecutantReel`, fournit : declare pour mypy seulement.
        _surface: Ecran
        _catalogue: CatalogueReels
        _pile: PileEcrans
        _navigation: CatalogueNavigation
        _appareil: Appareil
        _horloge: Callable[[], float]
        _attendre: Callable[[float], None]
        dernier_geste: Primitive | None

        def _capturer(self) -> Capture: ...
        def _sur_le_fil(self, capture: Capture) -> bool: ...
        def _reels(self, capture: Capture) -> EcranReels: ...
        def _aller_onglet_fil(self, demande: DemandeAction) -> tuple[IssueAction, str]: ...
        def _aller_onglet_reels(self, demande: DemandeAction) -> tuple[IssueAction, str]: ...
        def _tap_dans(self, zone: Zone) -> Tap: ...
        def _interdit(
            self, primitive: Primitive, zones: Sequence[tuple[int, int, int, int]] = ()
        ) -> bool: ...
        def _pause(self) -> float: ...
        def _attendre_le_reste(self, demande: DemandeAction, debut: float) -> None: ...
        def _geste(
            self,
            primitive: Primitive,
            verifier: Callable[[Capture], bool],
            raison_echec: str,
            relire: bool = False,
            zones: Sequence[tuple[int, int, int, int]] = (),
        ) -> tuple[IssueAction, str]: ...

    def _actions_publication(self) -> Mapping[str, object]:
        """Les actions a ajouter a la table de l'executant."""
        actions: dict[str, object] = dict.fromkeys(LIBELLES_STORY, self._publier_story)
        actions["publier_post"] = self._publier_post
        actions["consulter_stats"] = self._consulter_stats
        return actions

    # -- lecture -------------------------------------------------------------

    def _creation_lue(self, capture: Capture) -> EcranCreation:
        try:
            return lire_ecran_creation(capture, self._creation)
        except ValueError as erreur:
            raise SessionInterrompue(f"capture illisible : {erreur}") from erreur

    def _post_lu(self, capture: Capture) -> EcranPost:
        try:
            return lire_ecran_post(capture, self._post)
        except ValueError as erreur:
            raise SessionInterrompue(f"capture illisible : {erreur}") from erreur

    # -- la story ------------------------------------------------------------

    def _publier_story(self, demande: DemandeAction) -> tuple[IssueAction, str]:
        """Le parcours d'une story ; voir la docstring du module."""
        if not (self._publier or self._publication_a_blanc):
            return IssueAction.ECHOUEE, PUBLICATION_DESACTIVEE
        rang = rang_du_detail(demande.detail)
        attendu = self.medias_publication.get(rang) if rang is not None else None
        if attendu is None:
            return IssueAction.ECHOUEE, "aucun media depose pour cette publication"
        debut = self._horloge()
        surface = self._surface
        if not self._sur_le_fil(self._capturer()):
            issue, raison = self._aller_onglet_fil(demande)
            if issue is IssueAction.ECHOUEE:
                return issue, raison
        cat = self._creation
        issue, raison = self._geste(
            self._tap_dans(cat.cible_creer),
            lambda capture: (
                (ecran := self._creation_lue(capture)).est_camera or ecran.est_selecteur_post
            ),
            "la creation ne s'ouvre pas",
            relire=True,
        )
        if issue is not IssueAction.ECHOUEE and (
            self._creation_lue(self._capturer()).est_selecteur_post
        ):
            # Le « + » rouvre le dernier mode employe : POST ramene a la camera story.
            issue, raison = self._geste(
                self._tap_dans(cat.cible_mode_story),
                lambda capture: self._creation_lue(capture).est_camera,
                "le mode story ne s'ouvre pas",
                relire=True,
                zones=[_cadre(z) for z in cat.interdits_post],
            )
        if issue is IssueAction.ECHOUEE:
            self._quitter_la_creation()
            return issue, raison
        issue, raison = self._geste(
            self._tap_dans(cat.cible_galerie),
            lambda capture: self._creation_lue(capture).est_selecteur_story,
            "le selecteur de la story ne s'ouvre pas",
            relire=True,
            zones=[_cadre(z) for z in cat.interdits_camera],
        )
        if issue is IssueAction.ECHOUEE:
            self._quitter_la_creation()
            return issue, raison
        selecteur = self._creation_lue(self._capturer())
        vignette = vignette_du_fichier(attendu, cat.case_recente)
        if selecteur.vignette_recente is None or (
            ecart_vignettes(vignette, selecteur.vignette_recente) > ECART_MEDIA_MAX
        ):
            self._quitter_la_creation()
            return IssueAction.ECHOUEE, "le media le plus recent n'est pas celui depose"
        issue, raison = self._geste(
            self._tap_dans(cat.cible_recente),
            lambda capture: self._creation_lue(capture).est_editeur_story,
            "l'editeur de la story ne s'ouvre pas",
            relire=True,
        )
        if issue is IssueAction.ECHOUEE:
            self._quitter_la_creation()
            return issue, raison
        if self._publication_a_blanc or not self._publier:
            self._quitter_la_creation()
            self._revenir_a_la_surface(demande, surface)
            self._attendre_le_reste(demande, debut)
            return IssueAction.ECHOUEE, PUBLICATION_A_BLANC
        # Le seul tap qui publie : « Your story », hors des zones interdites de l'editeur
        # (elles couvrent toute la rangee du bas pour tout autre geste).
        issue, raison = self._geste(
            self._tap_dans(cat.cible_publier_story),
            self._sur_le_fil,
            "publication non confirmee : le fil ne revient pas",
            relire=True,
        )
        if issue is IssueAction.ECHOUEE:
            # Le tap est parti : la story est peut-etre en ligne. On ne rejoue rien.
            if not self._sur_le_fil(self._capturer()):
                self._quitter_la_creation()
            return IssueAction.INCERTAINE, raison
        self._pile_sur(Ecran.FIL)
        self._revenir_a_la_surface(demande, surface)
        self._attendre_le_reste(demande, debut)
        return issue, raison

    def _quitter_la_creation(self) -> None:
        """Les croix jusqu'au fil ; bloque, la session s'arrete."""
        cat = self._creation
        for _ in range(SORTIES_CREATION_MAX):
            capture = self._capturer()
            if self._sur_le_fil(capture):
                self._pile_sur(Ecran.FIL)
                return
            ecran = self._creation_lue(capture)
            if ecran.est_editeur_story:
                cible = cat.cible_fermer_editeur
            elif ecran.est_selecteur_story:
                cible = cat.cible_fermer_selecteur
            elif ecran.est_camera:
                cible = cat.cible_fermer_camera
            elif ecran.est_selecteur_post:
                cible = cat.cible_fermer_post
            else:
                break
            tap = self._tap_dans(cible)
            if self._interdit(tap):
                break
            self.dernier_geste = tap
            self._appareil.executer(tap)
            self._attendre(self._pause())
        raise SessionInterrompue("bloque dans la creation : pas de retour au fil")

    def _revenir_a_la_surface(self, demande: DemandeAction, surface: Ecran) -> None:
        """Apres une publication, l'onglet d'ou l'on venait : les Reels s'ils l'etaient."""
        if surface is Ecran.REELS_ONGLET:
            self._aller_onglet_reels(demande)

    def _pile_sur(self, ecran: Ecran) -> None:
        self._pile = PileEcrans(self._navigation, ecran)
        if ecran is Ecran.FIL:
            self._surface = Ecran.FIL

    # -- le post -------------------------------------------------------------

    def _publier_post(self, demande: DemandeAction) -> tuple[IssueAction, str]:
        """Le parcours d'un post ; voir la docstring du module."""
        if not (self._publier or self._publication_a_blanc):
            return IssueAction.ECHOUEE, PUBLICATION_DESACTIVEE
        rang = rang_du_detail(demande.detail)
        attendu = self.medias_publication.get(rang) if rang is not None else None
        if attendu is None:
            return IssueAction.ECHOUEE, "aucun media depose pour cette publication"
        legende = self.legendes_publication.get(rang) if rang is not None else None
        debut = self._horloge()
        surface = self._surface
        if not self._sur_le_fil(self._capturer()):
            issue, raison = self._aller_onglet_fil(demande)
            if issue is IssueAction.ECHOUEE:
                return issue, raison
        issue, raison = self._ouvrir_new_post(attendu)
        if issue is IssueAction.ECHOUEE:
            self._quitter_le_post()
            return issue, raison
        issue, raison, y_bouton = self._ecarter_assistive()
        if issue is IssueAction.ECHOUEE:
            self._quitter_le_post()
            return issue, raison
        publier = False
        try:
            issue, raison = self._jusqu_a_la_legende(legende)
            publier = (
                issue is not IssueAction.ECHOUEE
                and self._publier
                and not self._publication_a_blanc
            )
            if not publier:
                # Le bouton se range sur « New post », immobile : on y revient d'abord.
                self._quitter_le_post(jusqu_au_selecteur=True)
        finally:
            if y_bouton is not None:
                self._ranger_assistive(y_bouton)
        if not publier:
            self._quitter_le_post()
            if issue is IssueAction.ECHOUEE:
                return issue, raison
            self._revenir_a_la_surface(demande, surface)
            self._attendre_le_reste(demande, debut)
            return IssueAction.ECHOUEE, PUBLICATION_A_BLANC
        # Le seul tap qui publie : « Share », hors des zones interdites de la legende
        # (elles couvrent toute sa rangee pour tout autre geste).
        issue, raison = self._geste(
            self._tap_dans(self._post.cible_partager),
            self._sur_le_fil,
            "publication non confirmee : le fil ne revient pas",
            relire=True,
        )
        if issue is IssueAction.ECHOUEE:
            # Le tap est parti : le post est peut-etre en ligne. On ne rejoue rien.
            return IssueAction.INCERTAINE, raison
        self._pile_sur(Ecran.FIL)
        self._revenir_a_la_surface(demande, surface)
        self._attendre_le_reste(demande, debut)
        return issue, raison

    def _ouvrir_new_post(self, attendu: bytes) -> tuple[IssueAction, str]:
        """Le « + », POST si la camera s'ouvre, puis la case la plus recente verifiee."""
        cat = self._post
        issue, raison = self._geste(
            self._tap_dans(self._creation.cible_creer),
            lambda capture: (
                self._creation_lue(capture).est_camera or self._post_lu(capture).est_selecteur
            ),
            "la creation ne s'ouvre pas",
            relire=True,
        )
        if issue is IssueAction.ECHOUEE:
            return issue, raison
        if not self._post_lu(self._capturer()).est_selecteur:
            # Le « + » rouvre le dernier mode employe : STORY ramene a la camera.
            issue, raison = self._geste(
                self._tap_dans(cat.cible_mode_post),
                lambda capture: self._post_lu(capture).est_selecteur,
                "le mode post ne s'ouvre pas",
                relire=True,
                zones=[_cadre(z) for z in cat.interdits_camera],
            )
            if issue is IssueAction.ECHOUEE:
                return issue, raison
        selecteur = self._post_lu(self._capturer())
        if selecteur.grille_recente is None or (
            ressemblance(grille_du_fichier(attendu, cat.case_recente), selecteur.grille_recente)
            < RESSEMBLANCE_MIN
        ):
            return IssueAction.ECHOUEE, "le media le plus recent n'est pas celui depose"
        return IssueAction.FAITE, ""

    def _jusqu_a_la_legende(self, legende: str | None) -> tuple[IssueAction, str]:
        """« Next », l'editeur, « Next », puis la legende et la musique."""
        cat = self._post
        selecteur = self._post_lu(self._capturer())
        issue, raison = self._geste(
            self._tap_dans(decalee(cat.cible_suivant, selecteur.decalage or 0)),
            lambda capture: self._post_lu(capture).est_editeur,
            "l'editeur du post ne s'ouvre pas",
            relire=True,
            zones=[_cadre(z) for z in cat.interdits_selecteur],
        )
        if issue is IssueAction.ECHOUEE:
            return issue, raison
        issue, raison = self._geste(
            self._tap_dans(cat.cible_suivant_editeur),
            lambda capture: self._post_lu(capture).est_legende,
            "la legende ne s'ouvre pas",
            relire=True,
        )
        if issue is IssueAction.ECHOUEE:
            return issue, raison
        interdits = [_cadre(z) for z in cat.interdits_legende]
        if legende:
            issue, raison = self._geste(
                self._tap_dans(cat.cible_champ_legende),
                lambda capture: self._post_lu(capture).est_saisie,
                "la saisie de la legende ne s'ouvre pas",
                relire=True,
                zones=interdits,
            )
            if issue is IssueAction.ECHOUEE:
                return issue, raison
            issue, raison = self._geste(
                Texte(legende),
                lambda capture: self._post_lu(capture).est_saisie,
                "la legende ne se saisit pas",
            )
            if issue is IssueAction.ECHOUEE:
                return issue, raison
            issue, raison = self._geste(
                self._tap_dans(cat.cible_ok),
                lambda capture: self._post_lu(capture).est_legende,
                "la legende ne se valide pas",
                relire=True,
            )
            if issue is IssueAction.ECHOUEE:
                return issue, raison
        if self._musique_post and self._post_lu(self._capturer()).audio_propose:
            issue, raison = self._geste(
                self._tap_dans(cat.cible_audio_suggere),
                lambda capture: self._post_lu(capture).est_feuille_musique,
                "la musique suggeree ne s'ouvre pas",
                relire=True,
                zones=interdits,
            )
            if issue is IssueAction.ECHOUEE:
                return issue, raison
            issue, raison = self._geste(
                self._tap_dans(cat.cible_fini_musique),
                lambda capture: self._post_lu(capture).est_legende,
                "la musique ne se garde pas",
                relire=True,
            )
        return issue, raison

    def _quitter_le_post(self, jusqu_au_selecteur: bool = False) -> None:
        """Les retours jusqu'au fil, ou jusqu'a « New post » ; bloque, la session s'arrete.

        Jamais « Save draft » ni « Share » : chaque tap est refuse dans les zones
        interdites de l'ecran ou il part.
        """
        cat = self._post
        attentes = 0
        for _ in range(SORTIES_POST_MAX):
            capture = self._capturer()
            if self._sur_le_fil(capture):
                if jusqu_au_selecteur:
                    break
                self._pile_sur(Ecran.FIL)
                return
            post = self._post_lu(capture)
            zones: tuple[Zone, ...] = ()
            if post.est_selecteur:
                if jusqu_au_selecteur:
                    return
                cible = decalee(cat.cible_fermer_selecteur, post.decalage or 0)
                zones = cat.interdits_selecteur
            elif post.est_saisie:
                cible = cat.cible_ok
            elif post.est_feuille_musique:
                cible = cat.cible_annuler_musique
            elif post.est_legende:
                cible, zones = cat.cible_retour_legende, cat.interdits_legende
            elif post.est_editeur:
                cible = cat.cible_fermer_editeur
            elif post.est_abandon:
                cible, zones = cat.cible_abandonner, cat.interdits_abandon
            elif self._creation_lue(capture).est_camera:
                cible = self._creation.cible_fermer_camera
                zones = self._creation.interdits_camera
            elif attentes < ATTENTES_TRANSITION:
                attentes += 1
                self._attendre(self._pause())
                continue
            else:
                break
            attentes = 0
            tap = self._tap_dans(cible)
            if self._interdit(tap, [_cadre(z) for z in zones]):
                break
            self.dernier_geste = tap
            self._appareil.executer(tap)
            self._attendre(self._pause())
        raise SessionInterrompue("bloque dans la creation du post : pas de retour")

    # -- AssistiveTouch ------------------------------------------------------

    def _ecarter_assistive(self) -> tuple[IssueAction, str, int | None]:
        """Glisse le bouton du coin au bord droit, sur « New post » immobile.

        Rend la nouvelle place du bouton (None s'il ne cachait pas « Next ») ; sa zone
        interdite le suit. Le glissement part du bouton lui-meme, ce que la zone
        interdite refuserait a tout autre geste : il est joue a part.
        """
        avant = self._capturer()
        if self._post_lu(avant).suivant_visible:
            _journal.warning("publication.assistive_pas_dans_le_coin")
            return IssueAction.FAITE, "", None
        balayage = Balayage(*assistive.GLISSEMENT_ECARTER)
        self.dernier_geste = balayage
        self._appareil.executer(balayage)
        self._attendre(self._pause())
        apres = self._capturer()
        y = assistive.position_apres_glissement(avant, apres, assistive.Y_COIN)
        visible = self._post_lu(apres).suivant_visible
        if y is None and not visible:
            return IssueAction.ECHOUEE, "AssistiveTouch ne s'ecarte pas", None
        if y is None or not visible:
            raise AssistiveBloque("AssistiveTouch a bouge, mais sa place est inconnue")
        self._coin_assistive = self._catalogue
        self._catalogue = replace(
            self._catalogue, zones_interdites=(assistive.zone_du_bouton(y),)
        )
        _journal.info("publication.assistive_ecarte", y=y)
        return IssueAction.FAITE, "", y

    def _ranger_assistive(self, y: int) -> None:
        """Ramene le bouton dans son coin, sur un ecran immobile ; sinon, tout s'arrete.

        Le bouton est revenu si seules ses deux places ont change ; sur « New post »,
        aussi si « Next », visible avant, ne l'est plus. Une seconde capture laisse au
        bouton le temps de finir son mouvement.
        """
        avant = self._capturer()
        if not self._post_lu(avant).dans_la_creation:
            # Un ecran en transition : on attend qu'il se pose avant de comparer.
            self._attendre(self._pause())
            avant = self._capturer()
        balayage = Balayage(assistive.X, y, assistive.X, assistive.Y_RANGER)
        self.dernier_geste = balayage
        self._appareil.executer(balayage)
        arrivee: int | None = None
        for _ in range(2):
            self._attendre(self._pause())
            apres = self._capturer()
            arrivee = assistive.position_apres_glissement(avant, apres, y)
            if arrivee is None and self._next_recache(avant, apres):
                arrivee = assistive.Y_COIN
            if arrivee is not None:
                break
        if arrivee is None or arrivee > assistive.HAUTEUR + 30:
            raise AssistiveBloque(
                f"AssistiveTouch pas range dans son coin (parti de y {y}, vu a {arrivee})"
            )
        self._catalogue = self._coin_assistive
        _journal.info("publication.assistive_range", y=arrivee)

    def _next_recache(self, avant: Capture, apres: Capture) -> bool:
        """Sur « New post », « Next » se voyait et ne se voit plus : le bouton est dessus."""
        lu_avant, lu_apres = self._post_lu(avant), self._post_lu(apres)
        return (
            lu_avant.est_selecteur
            and lu_avant.suivant_visible
            and lu_apres.est_selecteur
            and not lu_apres.suivant_visible
        )

    # -- les stats -----------------------------------------------------------

    def _consulter_stats(self, demande: DemandeAction) -> tuple[IssueAction, str]:
        """L'onglet du profil, la duree prevue, puis le retour d'ou l'on venait."""
        debut = self._horloge()
        surface = self._surface
        if not self._reels(self._capturer()).barre_presente:
            return IssueAction.ECHOUEE, "pas de barre d'onglets"
        issue, raison = self._geste(
            self._tap_dans(self._creation.cible_onglet_profil),
            lambda capture: self._creation_lue(capture).est_profil,
            "le profil ne s'affiche pas",
            relire=True,
        )
        if issue is IssueAction.ECHOUEE:
            return issue, raison
        self._attendre_le_reste(demande, debut)
        if surface is Ecran.REELS_ONGLET:
            retour, pourquoi = self._aller_onglet_reels(demande)
        else:
            retour, pourquoi = self._aller_onglet_fil(demande)
        if retour is IssueAction.ECHOUEE:
            raise SessionInterrompue(f"pas de retour du profil : {pourquoi}")
        return issue, raison


def _cadre(zone: Zone) -> tuple[int, int, int, int]:
    return zone.x0, zone.y0, zone.x1, zone.y1
