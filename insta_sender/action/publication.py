"""Publier une story, et consulter son profil pour les stats, sur un vrai telephone.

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
- `publier_post`, `publier_carrousel`, `publier_reel` : non supportes. Leur « Next » est
  sous le bouton AssistiveTouch du 1953 (zone interdite) ; il faut deplacer ce bouton,
  ce que Baptiste n'a pas encore tranche.
- `consulter_stats` : l'onglet du profil, la duree prevue, puis retour au fil. Les
  chiffres ne sont pas lus (il faudrait lire du texte).

Aucun geste ne part sur le declencheur, LIVE, ni la rangee du bas de l'editeur (qui
publie), hors du tap voulu sur « Your story ». Bloque dans la creation, la session
s'arrete plutot que de taper a l'aveugle.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import TYPE_CHECKING

from insta_sender.action.executant import DemandeAction, IssueAction, SessionInterrompue
from insta_sender.perception.ecran_creation import (
    EcranCreation,
    ecart_vignettes,
    lire_ecran_creation,
    vignette_du_fichier,
)
from insta_sender.perception.ecran_reels import Zone
from insta_sender.perception.ecrans import Ecran, PileEcrans
from insta_sender.transport.modeles import Capture

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

    from insta_sender.perception.ecran_creation import CatalogueCreation
    from insta_sender.perception.ecran_reels import EcranReels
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

LIBELLES_STORY = frozenset({"publier_story_modele", "publier_story_lifestyle"})
LIBELLES_NON_JOUES = frozenset({"publier_post", "publier_carrousel", "publier_reel"})


def rang_du_detail(detail: str) -> int | None:
    """Le rang d'une publication, que le moteur ecrit `rang 3` dans le detail."""
    trouve = re.search(r"\brang (\d+)", detail)
    return int(trouve.group(1)) if trouve else None


class PublicationMixin:
    """Les actions de publication d'`ExecutantReel` ; voir la docstring du module."""

    _creation: CatalogueCreation
    _publier: bool
    _publication_a_blanc: bool
    medias_publication: dict[int, bytes]

    if TYPE_CHECKING:
        # Ce que l'hote, `ExecutantReel`, fournit : declare pour mypy seulement.
        _surface: Ecran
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
        actions["consulter_stats"] = self._consulter_stats
        return actions

    # -- lecture -------------------------------------------------------------

    def _creation_lue(self, capture: Capture) -> EcranCreation:
        try:
            return lire_ecran_creation(capture, self._creation)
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
