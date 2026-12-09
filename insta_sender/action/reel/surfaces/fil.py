"""Le fil d'accueil : defiler, aimer, ouvrir un profil, balayer un carrousel.

Surface d'`ExecutantReel` ; voir `action/reel/__init__.py`.
"""

from __future__ import annotations

from insta_sender.action.executant import (
    DemandeAction,
    IssueAction,
)
from insta_sender.action.reel.constantes import (
    COEUR_TOUJOURS_VIDE,
    INERTIE_FIL_S,
    PUBLICITE,
    Actions,
    IssueEtRaison,
)
from insta_sender.action.reel.pilote import cadre
from insta_sender.action.reel.surfaces.base import Surface
from insta_sender.configuration.journalisation import journal
from insta_sender.perception.ecran_fil import (
    a_defile,
    rangee_courante,
)
from insta_sender.perception.ecrans import Ecran
from insta_sender.perception.geometrie import Zone
from insta_sender.transport.modeles import (
    Balayage,
    Capture,
)

_journal = journal("action.reel")


class Fil(Surface):
    """Les actions du fil d'accueil."""

    def _defiler_fil(self, demande: DemandeAction) -> IssueEtRaison:
        """Le post suivant : un balayage vers le haut, loin des Follow et des menus.

        L'inertie fait le reste (300 px de trait, 900 px de fil le 2026-11-13) : on
        arrive ou l'on arrive, comme un pouce qui lance le fil. Faite si le fil a bouge.
        """
        avant = self._n.lire_sur_le_fil()
        zone = self._c.fil.zone_balayage
        x = (zone.x0 + zone.x1) // 2
        balayage = self._p.balayer_haut(demande.vitesse, cadre(zone), Balayage(x, 950, x, 650))

        def suivant(capture: Capture) -> bool:
            apres = self._r.fil(capture)
            return apres.est_fil and a_defile(avant, apres, self._c.fil)

        issue, raison = self._p.jouer(balayage, suivant, "le fil n'a pas bouge")
        if issue is not IssueAction.ECHOUEE:
            # L'inertie court encore apres la capture qui a vu le fil bouger : sans cette
            # attente, l'action suivante visait une rangee qui glissait (sonde du
            # 2026-11-15 : rangee lue en y 562, arretee en y 414, tap a cote).
            self._p.dormir(INERTIE_FIL_S)
        return issue, raison

    def _aimer_dans_le_fil(self) -> IssueEtRaison:
        """Le coeur du post courant : la rangee la plus basse qu'on peut toucher."""
        avant = self._n.lire_sur_le_fil()
        rangee = rangee_courante(avant, self._c.reels.zones_interdites, self._c.fil)
        if rangee is None:
            # Aucune rangee, ou seulement sous AssistiveTouch : on ne tape pas.
            raison = "coeur hors d'atteinte" if avant.rangees else "coeur introuvable"
            return IssueAction.ECHOUEE, raison
        if rangee.est_pub:
            return IssueAction.ECHOUEE, PUBLICITE
        if rangee.coeur_aime:
            return IssueAction.ECHOUEE, "deja aime"
        tap = self._p.taper(rangee.coeur)

        def aime(capture: Capture) -> bool:
            apres = self._r.fil(capture)
            return any(abs(r.y - rangee.y) <= 20 and r.coeur_aime for r in apres.rangees)

        issue, raison = self._p.jouer(tap, aime, COEUR_TOUJOURS_VIDE, relire=True)
        if issue is IssueAction.ECHOUEE and raison == COEUR_TOUJOURS_VIDE:
            # Comme sur les Reels : le tap est parti, le like compte dans les quotas.
            return IssueAction.INCERTAINE, raison
        return issue, raison

    def _ouvrir_profil_depuis_le_fil(self) -> IssueEtRaison:
        """Le premier pseudo d'en-tete lisible ; jamais un en-tete pose sur une video."""
        avant = self._n.lire_sur_le_fil()
        interdites = self._p.interdites()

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
        tap = self._p.taper(pseudo, interdites=interdites)
        issue, raison = self._p.jouer(
            tap, self._r.sur_profil, "pas arrive sur le profil", relire=True
        )
        if issue is not IssueAction.ECHOUEE:
            self._n.empiler("ouvrir_profil_auteur", Ecran.PROFIL_AUTRE)
        return issue, raison

    def _balayer_carrousel(self, demande: DemandeAction) -> IssueEtRaison:
        """La diapositive suivante, si le post courant est un carrousel ; sinon, regarder.

        Le moteur tire le format sans voir l'ecran : devant une photo ou une video, la
        diapositive se regarde sans geste, le temps prevu. Faite si le point bleu a
        bouge ; un carrousel deja a sa derniere diapositive ne bouge plus : echec, et
        le moteur arrete ses repetitions.
        """
        debut = self._p.horloge()
        avant = self._n.lire_sur_le_fil()
        courante = avant.rangees[-1] if avant.rangees else None
        if courante is None or courante.image is None or courante.point_carrousel is None:
            self._p.attendre_le_reste(demande, debut)
            return IssueAction.FAITE, "pas de carrousel a l'ecran"
        point = courante.point_carrousel
        image = courante.image
        milieu = (image.y0 + image.y1) // 2
        balayage = self._p.balayer_gauche(
            cadre(image), Balayage(image.x1 - 60, milieu, image.x0 + 60, milieu)
        )

        def suivante(capture: Capture) -> bool:
            apres = self._r.fil(capture)
            return any(
                abs(r.y - courante.y) <= 20
                and r.point_carrousel is not None
                and abs(r.point_carrousel - point) >= 8
                for r in apres.rangees
            )

        issue, raison = self._p.jouer(balayage, suivante, "diapositive inchangee", relire=True)
        if issue is not IssueAction.ECHOUEE:
            self._p.attendre_le_reste(demande, debut)
        return issue, raison

    def actions(self) -> Actions:
        """Les actions que cette surface joue, par nom et par surface."""
        return {
            ("scroller_fil_suivant", None): self._defiler_fil,
            ("regarder_slide_carrousel", None): self._balayer_carrousel,
            ("aimer_contenu", Ecran.FIL): lambda _demande: self._aimer_dans_le_fil(),
            ("ouvrir_profil_auteur", Ecran.FIL): lambda _demande: (
                self._ouvrir_profil_depuis_le_fil()
            ),
        }
