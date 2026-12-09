"""Un resultat de recherche ouvert en plein ecran : defiler et aimer.

Surface d'`ExecutantReel` ; voir `action/reel/__init__.py`.
"""

from __future__ import annotations

from insta_sender.action.executant import (
    DemandeAction,
    IssueAction,
)
from insta_sender.action.reel.constantes import (
    COEUR_TOUJOURS_VIDE,
    NON_JOUE_PLEIN_ECRAN,
    ORDRE_DU_COEUR,
    PUBLICITE,
    Actions,
    IssueEtRaison,
)
from insta_sender.action.reel.pilote import cadre
from insta_sender.action.reel.surfaces.base import Surface
from insta_sender.configuration.journalisation import journal
from insta_sender.perception.ecran_reels import (
    a_change_de_reel,
)
from insta_sender.perception.ecrans import Ecran
from insta_sender.transport.modeles import (
    Balayage,
    Capture,
    Tap,
)

_journal = journal("action.reel")


class PleinEcran(Surface):
    """Les actions d'un resultat ouvert en plein ecran."""

    def _defiler_plein_ecran(self, demande: DemandeAction) -> IssueEtRaison:
        """Le resultat suivant : un balayage vers le haut ; faite si l'auteur a change."""
        lu = self._n.lire_plein_ecran()
        if lu is None:
            return IssueAction.ECHOUEE, "pas en plein ecran"
        avant, catalogue = lu
        zone = catalogue.zone_balayage
        x = (zone.x0 + zone.x1) // 2
        balayage = self._p.balayer_haut(demande.vitesse, cadre(zone), Balayage(x, 900, x, 620))

        def suivant(capture: Capture) -> bool:
            apres = self._r.plein_ecran(capture)
            return apres is not None and a_change_de_reel(avant, apres[0], apres[1])

        return self._p.jouer(balayage, suivant, "meme contenu")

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
        if self._n.lire_plein_ecran() is None:
            return IssueAction.ECHOUEE, "coeur introuvable"
        capture = self._p.derniere_capture
        lu = None if capture is None else self._r.plein_ecran(capture, ORDRE_DU_COEUR)
        if lu is None or lu[0].decalage is None:
            return IssueAction.ECHOUEE, "coeur introuvable"
        avant, catalogue = lu
        if avant.est_pub:
            return IssueAction.ECHOUEE, PUBLICITE
        if avant.coeur_aime:
            return IssueAction.ECHOUEE, "deja aime"
        decalage = avant.decalage or 0
        tap = self._p.taper(
            catalogue.cible_coeur.decaler(decalage),
            exact=Tap(*catalogue.point_coeur_a(decalage)),
        )

        def aime(capture: Capture) -> bool:
            apres = self._r.plein_ecran(capture, ORDRE_DU_COEUR)
            return apres is not None and apres[0].coeur_aime

        issue, raison = self._p.jouer(tap, aime, COEUR_TOUJOURS_VIDE, relire=True)
        if issue is IssueAction.ECHOUEE and raison == COEUR_TOUJOURS_VIDE:
            return IssueAction.INCERTAINE, raison
        return issue, raison

    def actions(self) -> Actions:
        """Les actions que cette surface joue, par nom et par surface."""
        return {
            ("scroller_reel_suivant", Ecran.REELS_PLEIN_ECRAN): self._defiler_plein_ecran,
            ("aimer_contenu", Ecran.REELS_PLEIN_ECRAN): lambda _demande: (
                self._aimer_plein_ecran()
            ),
            # Pas encore joues depuis un resultat de recherche (2026-11-14) : echec sans
            # geste, le moteur coupe l'activite.
            ("scroller_reel_precedent", Ecran.REELS_PLEIN_ECRAN): _non_joue,
            ("repasser_reel_deja_vu", Ecran.REELS_PLEIN_ECRAN): _non_joue,
            ("ouvrir_profil_auteur", Ecran.REELS_PLEIN_ECRAN): _non_joue,
        }


def _non_joue(_demande: DemandeAction) -> IssueEtRaison:
    """Une action des Reels que le plein ecran ne joue pas encore."""
    return IssueAction.ECHOUEE, NON_JOUE_PLEIN_ECRAN
