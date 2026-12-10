"""Publier une story, un post ou un carrousel, et consulter son profil.

Surface d'`ExecutantReel` ; voir `action/reel/__init__.py`.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace

from insta_sender.action.executant import (
    DemandeAction,
    IssueAction,
    SessionInterrompue,
)
from insta_sender.action.reel.catalogues import Catalogues
from insta_sender.action.reel.constantes import (
    ATTENTES_TRANSITION,
    ECART_MEDIA_MAX,
    PUBLICATION_A_BLANC,
    PUBLICATION_DESACTIVEE,
    SORTIES_CREATION_MAX,
    SORTIES_POST_MAX,
    Actions,
    AssistiveBloque,
)
from insta_sender.action.reel.navigation import Navigation
from insta_sender.action.reel.pilote import Pilote, cadre
from insta_sender.action.reel.regard import Regard
from insta_sender.action.reel.surfaces.base import Surface
from insta_sender.configuration.journalisation import journal
from insta_sender.perception import assistive
from insta_sender.perception.ecran_creation import (
    case_du_media_story,
)
from insta_sender.perception.ecran_post import (
    EcranPost,
    case_du_media,
    decalee,
    est_voilee,
)
from insta_sender.perception.ecran_reels import (
    CatalogueReels,
)
from insta_sender.perception.ecrans import Ecran
from insta_sender.perception.geometrie import Zone
from insta_sender.transport.modeles import (
    Balayage,
    Capture,
    Texte,
)

_journal = journal("action.publication")


def _pastilles_ok(ecran: EcranPost, rang: int, nombre: int) -> bool:
    """En selection multiple, la case `rang` est choisie et `nombre` le sont en tout."""
    return (
        ecran.multiple
        and rang < len(ecran.pastilles)
        and ecran.pastilles[rang]
        and sum(ecran.pastilles) == nombre
    )


class Publication(Surface):
    """Les actions de publication et la visite de son propre profil."""

    def __init__(
        self,
        pilote: Pilote,
        navigation: Navigation,
        regard: Regard,
        catalogues: Catalogues,
        publier: bool = False,
        publication_a_blanc: bool = False,
        musique_post: bool = False,
    ) -> None:
        super().__init__(pilote, navigation, regard, catalogues)
        self._publier = publier
        """Toucher « Your story » ou « Share » : une publication, permise par Baptiste
        seulement (INSTA_PUBLIER, faux par defaut) ; faux, la creation ne s'ouvre meme pas."""
        self._publication_a_blanc = publication_a_blanc
        """Pour un essai : story et post se jouent jusqu'au bouton qui publie, puis
        s'abandonnent."""
        self._musique_post = musique_post
        """Ajouter au post la premiere musique suggeree sous « Add audio »."""
        self.medias_publication: dict[int, tuple[bytes, ...]] = {}
        """Les fichiers du media depose pour chaque rang de publication du jour, pour
        reconnaitre les bonnes cases du selecteur ; rempli par l'appelant."""
        self.legendes_publication: dict[int, str] = {}
        """La legende de chaque rang de publication du jour, s'il en a une."""
        self._coin_assistive: CatalogueReels = catalogues.reels
        """Le catalogue des Reels d'avant, bouton AssistiveTouch dans son coin."""

    def _publier_story(self, demande: DemandeAction) -> tuple[IssueAction, str]:
        """Le parcours d'une story ; voir la docstring du module."""
        if not (self._publier or self._publication_a_blanc):
            return IssueAction.ECHOUEE, PUBLICATION_DESACTIVEE
        rang = demande.rang
        fichiers = self.medias_publication.get(rang, ()) if rang is not None else ()
        if not fichiers:
            return IssueAction.ECHOUEE, "aucun media depose pour cette publication"
        attendu = fichiers[0]
        debut = self._p.horloge()
        surface = self._n.surface
        if not self._r.sur_le_fil(self._p.capturer()):
            issue, raison = self._n.aller_onglet_fil(demande)
            if issue is IssueAction.ECHOUEE:
                return issue, raison
        cat = self._c.creation
        issue, raison = self._p.jouer(
            self._p.taper(cat.cible_creer),
            lambda capture: (
                (ecran := self._r.creation(capture)).est_camera or ecran.est_selecteur_post
            ),
            "la creation ne s'ouvre pas",
            relire=True,
        )
        if issue is not IssueAction.ECHOUEE and (
            self._r.creation(self._p.capturer()).est_selecteur_post
        ):
            # Le « + » rouvre le dernier mode employe : POST ramene a la camera story.
            issue, raison = self._p.jouer(
                self._p.taper(cat.cible_mode_story),
                lambda capture: self._r.creation(capture).est_camera,
                "le mode story ne s'ouvre pas",
                relire=True,
                zones=[cadre(z) for z in cat.interdits_post],
            )
        if issue is IssueAction.ECHOUEE:
            self._quitter_la_creation()
            return issue, raison
        issue, raison = self._p.jouer(
            self._p.taper(cat.cible_galerie),
            lambda capture: self._r.creation(capture).est_selecteur_story,
            "le selecteur de la story ne s'ouvre pas",
            relire=True,
            zones=[cadre(z) for z in cat.interdits_camera],
        )
        if issue is IssueAction.ECHOUEE:
            self._quitter_la_creation()
            return issue, raison
        selecteur = self._r.creation(self._p.capturer())
        rang_case = case_du_media_story(selecteur, attendu, ECART_MEDIA_MAX, cat)
        if rang_case is None:
            self._quitter_la_creation()
            return IssueAction.ECHOUEE, "un media depose n'est pas dans la galerie"
        issue, raison = self._p.jouer(
            self._p.taper(cat.cibles_selecteur[rang_case]),
            lambda capture: self._r.creation(capture).est_editeur_story,
            "l'editeur de la story ne s'ouvre pas",
            relire=True,
        )
        if issue is IssueAction.ECHOUEE:
            self._quitter_la_creation()
            return issue, raison
        if self._publication_a_blanc or not self._publier:
            self._quitter_la_creation()
            self._n.revenir_a_la_surface(demande, surface)
            self._p.attendre_le_reste(demande, debut)
            return IssueAction.ECHOUEE, PUBLICATION_A_BLANC
        # Le seul tap qui publie : « Your story », hors des zones interdites de l'editeur
        # (elles couvrent toute la rangee du bas pour tout autre geste).
        issue, raison = self._p.jouer(
            self._p.taper(cat.cible_publier_story),
            self._r.sur_le_fil,
            "publication non confirmee : le fil ne revient pas",
            relire=True,
        )
        if issue is IssueAction.ECHOUEE:
            # Le tap est parti : la story est peut-etre en ligne. On ne rejoue rien.
            if not self._r.sur_le_fil(self._p.capturer()):
                self._quitter_la_creation()
            return IssueAction.INCERTAINE, raison
        self._n.pile_sur(Ecran.FIL)
        self._n.revenir_a_la_surface(demande, surface)
        self._p.attendre_le_reste(demande, debut)
        return issue, raison

    def _quitter_la_creation(self) -> None:
        """Les croix jusqu'au fil ; bloque, la session s'arrete."""
        cat = self._c.creation
        for _ in range(SORTIES_CREATION_MAX):
            capture = self._p.capturer()
            if self._r.sur_le_fil(capture):
                self._n.pile_sur(Ecran.FIL)
                return
            ecran = self._r.creation(capture)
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
            tap = self._p.taper(cible)
            if self._p.interdit(tap):
                break
            self._p.jouer_sans_verifier(tap)
        raise SessionInterrompue.ecran("bloque dans la creation : pas de retour au fil")

    def _publier_post(self, demande: DemandeAction) -> tuple[IssueAction, str]:
        """Un post : un media."""
        return self._publier_depuis_new_post(demande, carrousel=False)

    def _publier_carrousel(self, demande: DemandeAction) -> tuple[IssueAction, str]:
        """Un carrousel : plusieurs medias, choisis dans l'ordre en selection multiple."""
        return self._publier_depuis_new_post(demande, carrousel=True)

    def _publier_depuis_new_post(
        self, demande: DemandeAction, *, carrousel: bool
    ) -> tuple[IssueAction, str]:
        """Le parcours d'un post ou d'un carrousel ; voir la docstring du module."""
        if not (self._publier or self._publication_a_blanc):
            return IssueAction.ECHOUEE, PUBLICATION_DESACTIVEE
        rang = demande.rang
        medias = self.medias_publication.get(rang, ()) if rang is not None else ()
        if not medias:
            return IssueAction.ECHOUEE, "aucun media depose pour cette publication"
        if carrousel and len(medias) < 2:
            return IssueAction.ECHOUEE, "un carrousel demande au moins deux medias"
        if not carrousel:
            medias = medias[:1]
        legende = self.legendes_publication.get(rang) if rang is not None else None
        debut = self._p.horloge()
        surface = self._n.surface
        if not self._r.sur_le_fil(self._p.capturer()):
            issue, raison = self._n.aller_onglet_fil(demande)
            if issue is IssueAction.ECHOUEE:
                return issue, raison
        issue, raison = self._ouvrir_new_post()
        if issue is not IssueAction.ECHOUEE:
            issue, raison = self._choisir_medias(medias)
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
            self._n.revenir_a_la_surface(demande, surface)
            self._p.attendre_le_reste(demande, debut)
            return IssueAction.ECHOUEE, PUBLICATION_A_BLANC
        # Le seul tap qui publie : « Share », hors des zones interdites de la legende
        # (elles couvrent toute sa rangee pour tout autre geste).
        issue, raison = self._p.jouer(
            self._p.taper(self._c.post.cible_partager),
            self._r.sur_le_fil,
            "publication non confirmee : le fil ne revient pas",
            relire=True,
        )
        if issue is IssueAction.ECHOUEE:
            # Le tap est parti : le post est peut-etre en ligne. On ne rejoue rien.
            return IssueAction.INCERTAINE, raison
        self._n.pile_sur(Ecran.FIL)
        self._n.revenir_a_la_surface(demande, surface)
        self._p.attendre_le_reste(demande, debut)
        return issue, raison

    def _ouvrir_new_post(self) -> tuple[IssueAction, str]:
        """Le « + », puis POST si la camera s'ouvre : « New post »."""
        cat = self._c.post
        issue, raison = self._p.jouer(
            self._p.taper(self._c.creation.cible_creer),
            lambda capture: (
                self._r.creation(capture).est_camera or self._r.post(capture).est_selecteur
            ),
            "la creation ne s'ouvre pas",
            relire=True,
        )
        if issue is IssueAction.ECHOUEE:
            return issue, raison
        if not self._r.post(self._p.capturer()).est_selecteur:
            # Le « + » rouvre le dernier mode employe : STORY ramene a la camera.
            issue, raison = self._p.jouer(
                self._p.taper(cat.cible_mode_post),
                lambda capture: self._r.post(capture).est_selecteur,
                "le mode post ne s'ouvre pas",
                relire=True,
                zones=[cadre(z) for z in cat.interdits_camera],
            )
        return issue, raison

    def _choisir_medias(self, medias: Sequence[bytes]) -> tuple[IssueAction, str]:
        """Choisit les medias dans « New post », dans l'ordre, chacun verifie a l'image.

        Chaque media est cherche parmi les cases les plus recentes, par correlation :
        l'ordre de la galerie n'est pas suppose. Le premier est choisi en selection
        simple (la case se voile) ; s'il y en a d'autres, « Select » passe en selection
        multiple, qui reprend le premier sous la pastille 1, puis chaque suivant est
        touche et doit prendre sa pastille. Releve du 2026-12-01 (captures 62 a 74).
        """
        cat = self._c.post
        interdits = [cadre(z) for z in cat.interdits_selecteur]
        ecran = self._r.post(self._p.capturer())
        if ecran.multiple:
            # Laisse ainsi par une session d'avant : on repart en selection simple.
            issue, raison = self._p.jouer(
                self._p.taper(cat.cible_select),
                lambda capture: not self._r.post(capture).multiple,
                "la selection multiple ne se referme pas",
                relire=True,
                zones=interdits,
            )
            if issue is IssueAction.ECHOUEE:
                return issue, raison
            ecran = self._r.post(self._p.capturer())
        premier = case_du_media(ecran, medias[0], cat)
        if premier is None:
            return IssueAction.ECHOUEE, "un media depose n'est pas dans la galerie"
        if not est_voilee(ecran, premier, medias[0], cat):
            issue, raison = self._p.jouer(
                self._p.taper(cat.cases[premier].cible),
                lambda capture: est_voilee(self._r.post(capture), premier, medias[0], cat),
                "le media ne se choisit pas",
                relire=True,
                zones=interdits,
            )
            if issue is IssueAction.ECHOUEE:
                return issue, raison
        if len(medias) == 1:
            return IssueAction.FAITE, ""
        issue, raison = self._passer_en_selection_multiple(premier)
        if issue is IssueAction.ECHOUEE:
            return issue, raison
        choisies = [premier]
        for media in medias[1:]:
            ecran = self._r.post(self._p.capturer())
            rang = case_du_media(ecran, media, cat, exclues=frozenset(choisies))
            if rang is None:
                return IssueAction.ECHOUEE, "un media depose n'est pas dans la galerie"
            attendues = len(choisies) + 1

            def pastille_prise(
                capture: Capture, rang: int = rang, attendues: int = attendues
            ) -> bool:
                return _pastilles_ok(self._r.post(capture), rang, attendues)

            issue, raison = self._p.jouer(
                self._p.taper(cat.cases[rang].cible),
                pastille_prise,
                "le media ne prend pas sa pastille",
                relire=True,
                zones=interdits,
            )
            if issue is IssueAction.ECHOUEE:
                return issue, raison
            choisies.append(rang)
        return IssueAction.FAITE, ""

    def _passer_en_selection_multiple(self, premier: int) -> tuple[IssueAction, str]:
        """« Select », et la fenetre « Share more » de la premiere fois s'il le faut."""
        cat = self._c.post
        issue, raison = self._p.jouer(
            self._p.taper(cat.cible_select),
            lambda capture: (ecran := self._r.post(capture)).multiple or ecran.est_dialogue_ok,
            "la selection multiple ne s'ouvre pas",
            relire=True,
            zones=[cadre(z) for z in cat.interdits_selecteur],
        )
        if issue is IssueAction.ECHOUEE:
            return issue, raison
        if self._r.post(self._p.capturer()).est_dialogue_ok:
            issue, raison = self._p.jouer(
                self._p.taper(cat.cible_ok_dialogue),
                lambda capture: self._r.post(capture).multiple,
                "la fenetre « Share more » ne se ferme pas",
                relire=True,
            )
            if issue is IssueAction.ECHOUEE:
                return issue, raison
        if not _pastilles_ok(self._r.post(self._p.capturer()), premier, 1):
            return IssueAction.ECHOUEE, "le premier media n'a pas la pastille 1"
        return IssueAction.FAITE, ""

    def _jusqu_a_la_legende(self, legende: str | None) -> tuple[IssueAction, str]:
        """« Next », l'editeur, « Next », puis la legende et la musique."""
        cat = self._c.post
        selecteur = self._r.post(self._p.capturer())
        issue, raison = self._p.jouer(
            self._p.taper(decalee(cat.cible_suivant, selecteur.decalage or 0)),
            lambda capture: self._r.post(capture).est_editeur,
            "l'editeur du post ne s'ouvre pas",
            relire=True,
            zones=[cadre(z) for z in cat.interdits_selecteur],
        )
        if issue is IssueAction.ECHOUEE:
            return issue, raison
        if self._r.post(self._p.capturer()).est_dialogue_ok:
            # « Find your vibe », par-dessus l'editeur la premiere fois (2026-12-01).
            issue, raison = self._p.jouer(
                self._p.taper(cat.cible_ok_dialogue),
                lambda capture: (
                    (ecran := self._r.post(capture)).est_editeur and not ecran.est_dialogue_ok
                ),
                "la fenetre de l'editeur ne se ferme pas",
                relire=True,
            )
            if issue is IssueAction.ECHOUEE:
                return issue, raison
        issue, raison = self._p.jouer(
            self._p.taper(cat.cible_suivant_editeur),
            lambda capture: self._r.post(capture).est_legende,
            "la legende ne s'ouvre pas",
            relire=True,
        )
        if issue is IssueAction.ECHOUEE:
            return issue, raison
        interdits = [cadre(z) for z in cat.interdits_legende]
        if legende:
            issue, raison = self._p.jouer(
                self._p.taper(cat.cible_champ_legende),
                lambda capture: self._r.post(capture).est_saisie,
                "la saisie de la legende ne s'ouvre pas",
                relire=True,
                zones=interdits,
            )
            if issue is IssueAction.ECHOUEE:
                return issue, raison
            issue, raison = self._p.jouer(
                Texte(legende),
                lambda capture: self._r.post(capture).est_saisie,
                "la legende ne se saisit pas",
            )
            if issue is IssueAction.ECHOUEE:
                return issue, raison
            saisie = self._r.post(self._p.capturer())
            issue, raison = self._p.jouer(
                self._p.taper(decalee(cat.cible_ok, saisie.decalage_saisie or 0)),
                lambda capture: self._r.post(capture).est_legende,
                "la legende ne se valide pas",
                relire=True,
            )
            if issue is IssueAction.ECHOUEE:
                return issue, raison
        if self._musique_post and self._r.post(self._p.capturer()).audio_propose:
            issue, raison = self._p.jouer(
                self._p.taper(cat.cible_audio_suggere),
                lambda capture: self._r.post(capture).est_feuille_musique,
                "la musique suggeree ne s'ouvre pas",
                relire=True,
                zones=interdits,
            )
            if issue is IssueAction.ECHOUEE:
                return issue, raison
            issue, raison = self._p.jouer(
                self._p.taper(cat.cible_fini_musique),
                lambda capture: self._r.post(capture).est_legende,
                "la musique ne se garde pas",
                relire=True,
            )
        return issue, raison

    def _quitter_le_post(self, jusqu_au_selecteur: bool = False) -> None:
        """Les retours jusqu'au fil, ou jusqu'a « New post » ; bloque, la session s'arrete.

        Jamais « Save draft » ni « Share » : chaque tap est refuse dans les zones
        interdites de l'ecran ou il part.
        """
        cat = self._c.post
        attentes = 0
        for _ in range(SORTIES_POST_MAX):
            capture = self._p.capturer()
            if self._r.sur_le_fil(capture):
                if jusqu_au_selecteur:
                    break
                self._n.pile_sur(Ecran.FIL)
                return
            post = self._r.post(capture)
            zones: tuple[Zone, ...] = ()
            if post.est_selecteur:
                if jusqu_au_selecteur:
                    return
                # En selection multiple, « Cancel » d'abord : la prochaine creation
                # repart en selection simple.
                cible = (
                    cat.cible_select
                    if post.multiple
                    else decalee(cat.cible_fermer_selecteur, post.decalage or 0)
                )
                zones = cat.interdits_selecteur
            elif post.est_saisie:
                cible = decalee(cat.cible_ok, post.decalage_saisie or 0)
            elif post.est_feuille_musique:
                cible = cat.cible_annuler_musique
            elif post.est_dialogue_ok:
                cible = cat.cible_ok_dialogue
            elif post.est_legende:
                cible = decalee(cat.cible_retour_legende, post.decalage_legende or 0)
                zones = cat.interdits_legende
            elif post.est_editeur:
                cible = cat.cible_fermer_editeur
            elif post.est_abandon:
                cible, zones = cat.cible_abandonner, cat.interdits_abandon
            elif self._r.creation(capture).est_camera:
                cible = self._c.creation.cible_fermer_camera
                zones = self._c.creation.interdits_camera
            elif attentes < ATTENTES_TRANSITION:
                attentes += 1
                self._p.dormir(self._p.pause())
                continue
            else:
                break
            attentes = 0
            tap = self._p.taper(cible)
            if self._p.interdit(tap, [cadre(z) for z in zones]):
                break
            self._p.jouer_sans_verifier(tap)
        raise SessionInterrompue.ecran("bloque dans la creation du post : pas de retour")

    def _ecarter_assistive(self) -> tuple[IssueAction, str, int | None]:
        """Glisse le bouton du coin au bord droit, sur « New post » immobile.

        Rend la nouvelle place du bouton (None s'il ne cachait pas « Next ») ; sa zone
        interdite le suit. Le glissement part du bouton lui-meme, ce que la zone
        interdite refuserait a tout autre geste : il est joue a part.
        """
        avant = self._p.capturer()
        if self._r.post(avant).suivant_visible:
            _journal.warning("publication.assistive_pas_dans_le_coin")
            return IssueAction.FAITE, "", None
        balayage = Balayage(*assistive.GLISSEMENT_ECARTER)
        self._p.jouer_sans_verifier(balayage, controle=False)
        apres = self._p.capturer()
        y = assistive.position_apres_glissement(avant, apres, assistive.Y_COIN)
        visible = self._r.post(apres).suivant_visible
        if y is None and not visible:
            return IssueAction.ECHOUEE, "AssistiveTouch ne s'ecarte pas", None
        if y is None or not visible:
            raise AssistiveBloque("AssistiveTouch a bouge, mais sa place est inconnue")
        self._coin_assistive = self._c.reels
        self._c.reels = replace(self._c.reels, zones_interdites=(assistive.zone_du_bouton(y),))
        _journal.info("publication.assistive_ecarte", y=y)
        return IssueAction.FAITE, "", y

    def _ranger_assistive(self, y: int) -> None:
        """Ramene le bouton dans son coin, sur un ecran immobile ; sinon, tout s'arrete.

        Le bouton est revenu si seules ses deux places ont change ; sur « New post »,
        aussi si « Next », visible avant, ne l'est plus. Une seconde capture laisse au
        bouton le temps de finir son mouvement.
        """
        avant = self._p.capturer()
        if not self._r.post(avant).dans_la_creation:
            # Un ecran en transition : on attend qu'il se pose avant de comparer.
            self._p.dormir(self._p.pause())
            avant = self._p.capturer()
        balayage = Balayage(assistive.X, y, assistive.X, assistive.Y_RANGER)
        self._p.jouer_sans_verifier(balayage, pause=False, controle=False)
        arrivee: int | None = None
        for _ in range(2):
            self._p.dormir(self._p.pause())
            apres = self._p.capturer()
            arrivee = assistive.position_apres_glissement(avant, apres, y)
            if arrivee is None and self._next_recache(avant, apres):
                arrivee = assistive.Y_COIN
            if arrivee is not None:
                break
        if arrivee is None or arrivee > assistive.HAUTEUR + 30:
            raise AssistiveBloque(
                f"AssistiveTouch pas range dans son coin (parti de y {y}, vu a {arrivee})"
            )
        self._c.reels = self._coin_assistive
        _journal.info("publication.assistive_range", y=arrivee)

    def _next_recache(self, avant: Capture, apres: Capture) -> bool:
        """Sur « New post », « Next » se voyait et ne se voit plus : le bouton est dessus."""
        lu_avant, lu_apres = self._r.post(avant), self._r.post(apres)
        return (
            lu_avant.est_selecteur
            and lu_avant.suivant_visible
            and lu_apres.est_selecteur
            and not lu_apres.suivant_visible
        )

    def _consulter_stats(self, demande: DemandeAction) -> tuple[IssueAction, str]:
        """L'onglet du profil, la duree prevue, puis le retour d'ou l'on venait."""
        debut = self._p.horloge()
        surface = self._n.surface
        if not self._r.reels(self._p.capturer()).barre_presente:
            return IssueAction.ECHOUEE, "pas de barre d'onglets"
        issue, raison = self._p.jouer(
            self._p.taper(self._c.creation.cible_onglet_profil),
            lambda capture: self._r.creation(capture).est_profil,
            "le profil ne s'affiche pas",
            relire=True,
        )
        if issue is IssueAction.ECHOUEE:
            return issue, raison
        self._p.attendre_le_reste(demande, debut)
        if surface is Ecran.REELS_ONGLET:
            retour, pourquoi = self._n.aller_onglet_reels(demande)
        else:
            retour, pourquoi = self._n.aller_onglet_fil(demande)
        if retour is IssueAction.ECHOUEE:
            raise SessionInterrompue.ecran(f"pas de retour du profil : {pourquoi}")
        return issue, raison

    def recevoir(self, medias: dict[int, tuple[bytes, ...]], legendes: dict[int, str]) -> None:
        """Les medias deposes ce matin sur le telephone et leurs legendes, par rang."""
        self.medias_publication = medias
        self.legendes_publication = legendes

    def actions(self) -> Actions:
        """Les actions que cette surface joue, par nom et par surface."""
        return {
            ("publier_story_modele", None): self._publier_story,
            ("publier_story_lifestyle", None): self._publier_story,
            ("publier_post", None): self._publier_post,
            ("publier_carrousel", None): self._publier_carrousel,
            ("consulter_stats", None): self._consulter_stats,
        }
