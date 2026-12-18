"""La seule porte vers l'appareil : capturer, jouer un geste, le verifier, attendre.

Sorti d'`ExecutantReel` le 2026-12-05. Aucun geste ne part sans passer par `jouer` ou
`jouer_sans_verifier`, qui refusent tous deux les zones interdites (le bouton
AssistiveTouch). Sans main, chaque geste est celui, exact, que l'appelant donne.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Sequence
from dataclasses import replace

from insta_sender.action.executant import (
    DemandeAction,
    IssueAction,
    SessionInterrompue,
)
from insta_sender.action.reel.catalogues import Catalogues
from insta_sender.action.reel.constantes import (
    IssueEtRaison,
)
from insta_sender.configuration.journalisation import journal
from insta_sender.geste.humain import Cadre, MainHumaine
from insta_sender.perception import assistive
from insta_sender.perception.geometrie import Zone
from insta_sender.transport.appareil import Appareil
from insta_sender.transport.erreurs import (
    ErreurPlateforme,
    PlateformeInjoignable,
)
from insta_sender.transport.modeles import (
    Balayage,
    Capture,
    Primitive,
    Tap,
)

_journal = journal("action.reel")


def cadre(zone: Zone) -> Cadre:
    """Le rectangle d'une zone, tel que la main l'attend."""
    return zone.x0, zone.y0, zone.x1, zone.y1


class Pilote:
    """L'appareil, la main du compte et l'horloge ; chaque geste passe par lui."""

    def __init__(
        self,
        appareil: Appareil,
        catalogues: Catalogues,
        main: MainHumaine | None = None,
        attendre: Callable[[float], None] = time.sleep,
        horloge: Callable[[], float] = time.monotonic,
        stabilisation_s: float = 0.5,
    ) -> None:
        self.appareil = appareil
        self._c = catalogues
        self.main = main
        """La main du compte : ou tombent ses taps, comment partent ses balayages, et ses
        pauses. Sans elle, chaque geste vise le point exact que l'appelant donne."""
        self.dormir = attendre
        self.horloge = horloge
        self.stabilisation_s = stabilisation_s
        """Pause entre un geste et la capture qui le verifie : l'animation se termine."""
        self.derniere_capture: Capture | None = None
        self.capture_avant_geste: Capture | None = None
        self.dernier_geste: Primitive | None = None
        """La primitive jouee par la derniere action, pour le journal de l'appelant."""
        self._assistive_vu: Zone | None = None
        """Ou la capture precedente montrait AssistiveTouch."""
        self._assistive_repere = False

    def capturer(self) -> Capture:
        """Une capture de l'appareil, retenue pour garder celle d'un echec."""
        capture = self.appareil.capture()
        self.derniere_capture = capture
        if not self._assistive_repere:
            self._reperer_assistive(capture)
        return capture

    def _reperer_assistive(self, capture: Capture) -> None:
        """Met la zone interdite la ou AssistiveTouch se voit, une fois par session.

        Deux captures de suite doivent le montrer a la meme place : une image du fil ne
        suffit pas a deplacer la zone. Tant qu'il ne se reconnait pas (fond charge),
        celle du catalogue reste. Ensuite, seule la publication le deplace, et elle suit
        elle-meme sa zone.
        """
        vue = assistive.reperer(capture)
        confirmee = (
            vue is not None
            and self._assistive_vu is not None
            and (vue.x0 == self._assistive_vu.x0 and abs(vue.y1 - self._assistive_vu.y1) <= 6)
        )
        self._assistive_vu = vue
        if vue is None or not confirmee:
            return
        self._assistive_repere = True
        self._c.reels = replace(self._c.reels, zones_interdites=(vue,))
        _journal.info("reel.assistive", x0=vue.x0, y0=vue.y0, x1=vue.x1, y1=vue.y1)

    def attendre(self, secondes: float) -> float:
        """Laisse passer ce temps ; rend le temps mesure, pas le temps demande."""
        debut = self.horloge()
        self.dormir(secondes)
        return self.horloge() - debut

    def attendre_le_reste(self, demande: DemandeAction, debut: float) -> None:
        """Laisse passer ce qui reste de la duree prevue de l'action."""
        reste = demande.duree_prevue_s - (self.horloge() - debut)
        if reste > 0:
            self.dormir(reste)

    def jouer(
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
        if self.interdit(primitive, zones):
            return IssueAction.ECHOUEE, "geste dans une zone interdite"
        self.dernier_geste = primitive
        self.capture_avant_geste = self.derniere_capture
        try:
            self.appareil.executer(primitive)
        except PlateformeInjoignable as erreur:
            if not erreur.effet_incertain:
                raise
            return self._trancher_le_doute(verifier)
        self.dormir(self.pause())
        if verifier(self.capturer()):
            return IssueAction.FAITE, ""
        if relire:
            self.dormir(self.pause())
            if verifier(self.capturer()):
                return IssueAction.FAITE, ""
        return IssueAction.ECHOUEE, raison_echec

    def pause(self) -> float:
        """La pause avant de relire l'ecran : tiree par la main, sinon fixe."""
        if self.main is None:
            return self.stabilisation_s
        return self.main.pause_stabilisation()

    def interdites(self) -> tuple[Cadre, ...]:
        """Les zones ou aucun geste ne part : le bouton AssistiveTouch, ou qu'il soit."""
        return tuple(cadre(zone) for zone in self._c.reels.zones_interdites)

    def interdit(self, primitive: Primitive, zones: Sequence[Cadre] = ()) -> bool:
        """Vrai si la primitive toucherait une zone interdite du catalogue ou de `zones`."""
        if isinstance(primitive, Tap):
            points = [(primitive.x, primitive.y)]
        elif isinstance(primitive, Balayage):
            points = [(primitive.x1, primitive.y1), (primitive.x2, primitive.y2)]
        else:
            points = []
        return any(self._c.reels.interdit(x, y) for x, y in points) or any(
            x0 <= x < x1 and y0 <= y < y1 for x0, y0, x1, y1 in zones for x, y in points
        )

    def _trancher_le_doute(self, verifier: Callable[[Capture], bool]) -> IssueEtRaison:
        """Le geste est parti sans reponse : l'ecran dit s'il a agi, sinon c'est incertain."""
        try:
            self.dormir(self.pause())
            constate = verifier(self.capturer())
        except (ErreurPlateforme, SessionInterrompue):
            return IssueAction.INCERTAINE, "geste sans reponse, ecran illisible"
        if constate:
            return IssueAction.FAITE, "geste sans reponse, effet constate"
        return IssueAction.INCERTAINE, "geste sans reponse, effet non constate"

    def taper(
        self,
        zone: Zone,
        exact: Tap | None = None,
        interdites: Sequence[Cadre] | None = None,
    ) -> Tap:
        """Un tap dans la zone : tire par la main ; sans main, `exact`, sinon son centre."""
        if self.main is None:
            return exact or Tap((zone.x0 + zone.x1) // 2, (zone.y0 + zone.y1) // 2)
        return self.main.taper(
            cadre(zone), self.interdites() if interdites is None else interdites
        )

    def trait_reels(self, vers_le_bas: bool = False) -> Balayage:
        """Le trait fixe du catalogue des Reels, celui d'un geste sans main."""
        x, y_depart, y_arrivee = self._c.reels.balayage
        if vers_le_bas:
            return Balayage(x, y_arrivee, x, y_depart)
        return Balayage(x, y_depart, x, y_arrivee)

    def balayer_haut(
        self,
        vitesse: str | None,
        cadre: Cadre,
        exact: Balayage,
        interdites: Sequence[Cadre] | None = None,
    ) -> Balayage:
        """Un balayage vers le haut dans le cadre : tire par la main ; sans main, `exact`."""
        if self.main is None:
            return exact
        return self.main.balayer_vers_le_haut(
            vitesse, cadre, self.interdites() if interdites is None else interdites
        )

    def balayer_bas(
        self,
        vitesse: str | None,
        cadre: Cadre,
        exact: Balayage,
        interdites: Sequence[Cadre] | None = None,
    ) -> Balayage:
        """Un balayage vers le bas dans le cadre : tire par la main ; sans main, `exact`."""
        if self.main is None:
            return exact
        return self.main.balayer_vers_le_bas(
            vitesse, cadre, self.interdites() if interdites is None else interdites
        )

    def balayer_gauche(self, cadre: Cadre, exact: Balayage) -> Balayage:
        """Un balayage de droite a gauche : tire par la main ; sans main, `exact`."""
        if self.main is None:
            return exact
        return self.main.balayer_vers_la_gauche(cadre, self.interdites())

    def jouer_sans_verifier(
        self, primitive: Primitive, pause: bool = True, controle: bool = True
    ) -> None:
        """Joue un geste dont l'appelant relit lui-meme l'effet (une sortie, un retour).

        Comme `_geste`, il ne part pas dans une zone interdite : la session s'arrete
        plutot que de toucher AssistiveTouch. `controle` faux est reserve au glissement
        du bouton lui-meme.
        """
        if controle and self.interdit(primitive):
            raise SessionInterrompue.ecran("geste dans une zone interdite : rien n'est parti")
        self.dernier_geste = primitive
        self.appareil.executer(primitive)
        if pause:
            self.dormir(self.pause())
