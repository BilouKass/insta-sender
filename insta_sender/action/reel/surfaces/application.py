"""Ouvrir Instagram par son icone, le fermer par le selecteur d'apps, et sortir d'un ecran
sans issue par le geste de retour (D7, 2026-12-10).

Surface d'`ExecutantReel` ; voir `action/reel/__init__.py`.
"""

from __future__ import annotations

from insta_sender.action.executant import (
    SessionInterrompue,
)
from insta_sender.action.reel.catalogues import Catalogues
from insta_sender.action.reel.constantes import (
    ECHAPPEMENTS_MAX,
    RETOUR_ARRIVEE,
    RETOUR_DEPART,
    RETOURS_PAR_ECHAPPEMENT,
)
from insta_sender.action.reel.navigation import Navigation
from insta_sender.action.reel.pilote import Pilote
from insta_sender.action.reel.regard import Regard
from insta_sender.action.reel.surfaces.base import Surface
from insta_sender.configuration.journalisation import journal
from insta_sender.geste.humain import GesteImpossible
from insta_sender.perception.ecran_accueil_ios import (
    lire_accueil_ios,
)
from insta_sender.perception.ecrans import Ecran, PileEcrans
from insta_sender.transport.erreurs import (
    ErreurPlateforme,
)
from insta_sender.transport.modeles import (
    Balayage,
    FermerApplication,
    NomTouche,
    Primitive,
    Touche,
)

_journal = journal("action.reel")


class Application(Surface):
    """L'application Instagram elle-meme : l'ouvrir, la fermer, sortir d'un ecran sans issue."""

    def __init__(
        self, pilote: Pilote, navigation: Navigation, regard: Regard, catalogues: Catalogues
    ) -> None:
        super().__init__(pilote, navigation, regard, catalogues)
        self.echappements_restants = ECHAPPEMENTS_MAX
        """Les ecrans sans issue dont cette session peut encore sortir par le retour."""

    def echapper_par_retour(self) -> bool:
        """Sort d'un ecran sans issue par le geste de retour ; vrai si les onglets reviennent.

        Definition d'un incident (D7, `orchestration/incidents.py`) : un ecran sans issue
        n'en est un que si ce retour echoue. Le retour ne sert qu'a quitter un ecran sans
        barre d'onglets : si elle est deja la, l'ecran est connu et c'est Instagram qui ne
        reagit pas (un onglet tape trois fois sans effet) ; rien a tenter, faux. Sinon
        jusqu'a `RETOURS_PAR_ECHAPPEMENT` balayages depuis le bord gauche, chacun relu, et
        jamais de tap ; des que les onglets reviennent, la pile repart de l'ecran vu.
        `ECHAPPEMENTS_MAX` par session au plus.
        """
        if self.echappements_restants <= 0:
            return False
        largeur, hauteur = self._c.reels.largeur, self._c.reels.hauteur
        retour = Balayage(
            round(largeur * RETOUR_DEPART),
            hauteur // 2,
            round(largeur * RETOUR_ARRIVEE),
            hauteur // 2,
        )
        try:
            if self._r.reels(self._p.capturer()).barre_presente:
                return False
            self.echappements_restants -= 1
            for _ in range(RETOURS_PAR_ECHAPPEMENT):
                self._p.jouer_sans_verifier(retour)
                capture = self._p.capturer()
                if self._r.sur_le_fil(capture):
                    self._n.pile_sur(Ecran.FIL)
                    return True
                if self._r.reels(capture).barre_presente:
                    if self._r.sur_reels(lambda ecran: ecran.est_reels)(capture):
                        self._n.pile = PileEcrans(self._n.graphe, Ecran.REELS_ONGLET)
                        self._n.surface = Ecran.REELS_ONGLET
                        return True
                    return self._n.retablir(capture)
        except (ErreurPlateforme, SessionInterrompue, GesteImpossible):
            # La plateforme, une capture illisible ou une zone interdite : pas d'issue.
            return False
        return False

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
            capture = self._p.capturer()
            if self._r.reels(capture).barre_presente:
                return True
            icone = lire_accueil_ios(capture, self._c.accueil).icone_instagram
            essais: list[Primitive] = [Touche(NomTouche.ACCUEIL)]
            essais += [Balayage(600, 560, 150, 560)] * pages
            for geste in essais:
                if icone is not None:
                    break
                self._p.jouer_sans_verifier(geste)
                accueil = lire_accueil_ios(self._p.capturer(), self._c.accueil)
                icone = accueil.icone_instagram
            if icone is None:
                _journal.warning("reel.ouverture", raison="icone d'Instagram introuvable")
                return False
            tap = self._p.taper(icone)
            self._p.jouer_sans_verifier(tap, pause=False)
            for _ in range(lectures):
                self._p.dormir(self._p.pause() + 1.0)
                if self._r.reels(self._p.capturer()).barre_presente:
                    self._n.pile = PileEcrans(self._n.graphe, Ecran.FIL)
                    self._n.surface = Ecran.REELS_ONGLET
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
            if lire_accueil_ios(self._p.capturer(), self._c.accueil).icone_instagram:
                return True
            geste = FermerApplication()
            self._p.jouer_sans_verifier(geste)
            capture = self._p.capturer()
            if lire_accueil_ios(capture, self._c.accueil).icone_instagram is not None:
                return True
            # Une autre page de l'ecran d'accueil : pas d'icone, mais plus de barre non plus.
            return not self._r.reels(capture).barre_presente
        except (ErreurPlateforme, SessionInterrompue, ValueError):
            return False
