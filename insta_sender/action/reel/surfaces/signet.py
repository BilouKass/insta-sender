"""Enregistrer le contenu courant, sur les Reels, le fil ou en plein ecran.

Surface d'`ExecutantReel` ; voir `action/reel/__init__.py`.
"""

from __future__ import annotations

from collections.abc import Callable

import structlog

from insta_sender.action.executant import (
    DemandeAction,
    IssueAction,
)
from insta_sender.action.reel.constantes import (
    PUBLICITE,
    SIGNET_TOUJOURS_VIDE,
    Actions,
    IssueEtRaison,
)
from insta_sender.action.reel.surfaces.base import Surface
from insta_sender.perception.ecran_feuille import (
    lire_ecran_feuille,
)
from insta_sender.perception.ecran_fil import (
    rangee_courante,
)
from insta_sender.perception.ecrans import Ecran
from insta_sender.perception.geometrie import Zone
from insta_sender.transport.modeles import (
    Capture,
)

_journal = structlog.get_logger(sous_systeme="action.reel")


class Signet(Surface):
    """L'enregistrement prive du contenu courant."""

    def _sauvegarder(self, demande: DemandeAction) -> IssueEtRaison:
        """Un tap sur le signet du contenu courant ; jamais sur un signet deja plein.

        Comme le like : un tap sur un signet plein retirerait l'enregistrement, on n'y
        touche pas ; un signet reste vide apres le tap est incertain, et compte.
        """
        if self._n.surface is Ecran.FIL:
            avant_fil = self._n.lire_sur_le_fil()
            rangee = rangee_courante(
                avant_fil, self._c.reels.zones_interdites, self._c.fil, cible="signet"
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
                    for r in self._r.fil(capture).rangees
                )

            return self._taper_le_signet(rangee.signet, enregistre_fil)
        if self._n.surface is Ecran.REELS_PLEIN_ECRAN:
            lu = self._n.lire_plein_ecran()
            if lu is None:
                return IssueAction.ECHOUEE, "signet introuvable"
            avant, catalogue = lu

            def enregistre_plein(capture: Capture) -> bool:
                apres = self._r.plein_ecran(capture)
                return apres is not None and apres[0].signet_enregistre

            enregistre: Callable[[Capture], bool] = enregistre_plein
        else:
            avant, catalogue = self._n.lire_sur_les_reels(), self._c.reels
            enregistre = self._r.sur_reels(lambda ecran: ecran.signet_enregistre)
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
            return lire_ecran_feuille(capture, self._c.feuille, self._c.reels).est_feuille

        issue, raison = self._p.jouer(
            self._p.taper(cible), enregistre_ou_feuille, SIGNET_TOUJOURS_VIDE, relire=True
        )
        if issue is not IssueAction.ECHOUEE:
            self._refermer_la_feuille()
        elif raison == SIGNET_TOUJOURS_VIDE:
            return IssueAction.INCERTAINE, raison
        return issue, raison

    def _refermer_la_feuille(self) -> None:
        """Referme la feuille ouverte par un enregistrement, d'un tap au-dessus d'elle.

        Sans place au-dessus, rien n'est touche : la remise en ordre de l'action suivante
        s'en chargera, ou la session s'arretera devant un ecran inconnu.
        """
        feuille = lire_ecran_feuille(self._p.capturer(), self._c.feuille, self._c.reels)
        if not feuille.est_feuille or feuille.zone_au_dessus is None:
            return
        self._p.jouer(
            self._p.taper(feuille.zone_au_dessus),
            lambda capture: (
                not lire_ecran_feuille(capture, self._c.feuille, self._c.reels).est_feuille
            ),
            "feuille toujours ouverte",
            relire=True,
        )

    def actions(self) -> Actions:
        """Les actions que cette surface joue, par nom et par surface."""
        return {
            ("sauvegarder_contenu", None): self._sauvegarder,
        }
