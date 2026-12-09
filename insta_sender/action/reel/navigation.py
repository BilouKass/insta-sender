"""Ou l'executant croit etre, et comment il change d'onglet ou revient.

La surface courante, la pile d'ecrans (une croyance que la perception confirme), les
reels memorises, les ecrans inattendus refermes et les retours par le chevron.
"""

from __future__ import annotations

from collections.abc import Callable

from insta_sender.action.executant import (
    DemandeAction,
    IssueAction,
    SessionInterrompue,
)
from insta_sender.action.reel.catalogues import Catalogues
from insta_sender.action.reel.constantes import (
    RETABLISSEMENTS_MAX,
    Actions,
    IssueEtRaison,
)
from insta_sender.action.reel.pilote import Pilote
from insta_sender.action.reel.regard import Regard
from insta_sender.configuration.journalisation import journal
from insta_sender.perception.ecran_feuille import (
    lire_ecran_feuille,
)
from insta_sender.perception.ecran_fil import (
    EcranFil,
)
from insta_sender.perception.ecran_reels import (
    CatalogueReels,
    EcranReels,
)
from insta_sender.perception.ecrans import Ecran, PileEcrans, charger_catalogue
from insta_sender.transport.erreurs import (
    ErreurPlateforme,
)
from insta_sender.transport.modeles import (
    Balayage,
    Capture,
    Primitive,
    Tap,
)

_journal = journal("action.reel")


class Navigation:
    """La surface courante, la pile d'ecrans, les onglets, les retours, les retablissements."""

    def __init__(self, pilote: Pilote, regard: Regard, catalogues: Catalogues) -> None:
        self._p = pilote
        self._r = regard
        self._c = catalogues
        self.surface = Ecran.REELS_ONGLET
        """L'onglet de contenu ou jouent aimer, ouvrir un profil et en revenir : les
        Reels, ou le fil depuis que l'activite du fil l'a ouvert."""
        self.retablissements_restants = RETABLISSEMENTS_MAX
        """Les ecrans inattendus que cette session peut encore refermer."""
        self.graphe = charger_catalogue()
        self.pile = PileEcrans(self.graphe, Ecran.REELS_ONGLET)
        """Ou l'executant croit etre : une croyance, que la perception confirme."""
        self.reel_quitte: EcranReels | None = None
        """Le reel d'avant le dernier passage au suivant : celui d'une remontee."""
        self.reel_a_repasser: EcranReels | None = None
        """Le reel d'ou l'on est remonte : celui d'un repassage."""
        self.reel_du_profil: EcranReels | None = None
        """Le reel d'ou l'on a ouvert un profil : celui ou le retour doit ramener."""

    def revenir_a_la_surface(self, demande: DemandeAction, surface: Ecran) -> None:
        """Apres une publication, l'onglet d'ou l'on venait : les Reels s'ils l'etaient."""
        if surface is Ecran.REELS_ONGLET:
            self.aller_onglet_reels(demande)

    def pile_sur(self, ecran: Ecran) -> None:
        """Repart de cet ecran, vu a l'image ; le fil devient la surface s'il l'est."""
        self.pile = PileEcrans(self.graphe, ecran)
        if ecran is Ecran.FIL:
            self.surface = Ecran.FIL

    def ramener_aux_reels(self, essais: int = 4) -> bool:
        """Ramene le telephone sur les Reels apres une session : vrai s'il y est.

        Ecran par ecran, ce que la perception reconnait : une story se ferme par un
        balayage vers le bas, une liste d'abonnements ou un profil se quitte par le
        chevron. Devant un ecran inconnu (feuille, menu), rien n'est touche : c'est
        faux, et une personne regarde. Une erreur de la plateforme rend faux aussi.
        """
        try:
            for _ in range(essais):
                capture = self._p.capturer()
                reels = self._r.reels(capture)
                if reels.est_reels and reels.barre_presente:
                    self.pile = PileEcrans(self.graphe, Ecran.REELS_ONGLET)
                    self.surface = Ecran.REELS_ONGLET
                    return True
                profil = self._r.profil(capture)
                geste: Primitive | None
                if profil.est_visionneuse:
                    geste = Balayage(375, 450, 375, 1000)
                elif profil.est_profil or profil.est_abonnements:
                    cible = self._c.profil.cible_chevron
                    geste = Tap((cible.x0 + cible.x1) // 2, (cible.y0 + cible.y1) // 2)
                else:
                    geste = self.geste_de_retablissement(capture)
                if geste is None:
                    return False
                self._p.jouer_sans_verifier(geste)
        except (ErreurPlateforme, SessionInterrompue):
            return False
        return False

    def aller_onglet_reels(self, demande: DemandeAction) -> IssueEtRaison:
        """Un tap sur l'onglet Reels, meme actif ; depuis un resultat ouvert, des retours."""
        if not self.lire_reels().barre_presente and not self.revenir_vers(
            lambda capture: self._r.reels(capture).barre_presente
        ):
            # Depuis un resultat ouvert, des retours par le chevron ; ailleurs, taper
            # toucherait une vignette ou la video : on ne touche a rien.
            return IssueAction.ECHOUEE, "pas de barre d'onglets"

        def sur_les_reels(ecran: EcranReels) -> bool:
            return ecran.est_reels and ecran.barre_presente

        tap = self._p.taper(
            self._c.reels.cible_onglet_reels, exact=Tap(*self._c.reels.point_onglet_reels)
        )
        issue, raison = self._p.jouer(
            tap, self._r.sur_reels(sur_les_reels), "pas arrive sur les Reels", relire=True
        )
        if issue is not IssueAction.ECHOUEE:
            # Taper l'onglet repart de lui : la pile se vide, les reels memorises aussi,
            # car l'onglet retape peut avoir recharge la file.
            self.pile = PileEcrans(self.graphe, Ecran.REELS_ONGLET)
            self.surface = Ecran.REELS_ONGLET
            self.reel_quitte = self.reel_a_repasser = self.reel_du_profil = None
        return issue, raison

    def empiler(self, action: str, vers: Ecran) -> None:
        """La pile croit avoir suivi l'arete ; si elle est perdue, elle repart de l'ecran vu."""
        arete = next(
            (t for t in self.graphe.aretes(self.pile.courant) if t.action == action),
            None,
        )
        if arete is None or arete.vers is not vers:
            self.pile.confirmer(vers)
        else:
            self.pile.appliquer(arete)

    def depiler(self, observe: Ecran) -> None:
        """Un retour : la pile depile, puis la perception confirme ou la remplace."""
        if self.pile.profondeur > 0:
            self.pile.retour()
        self.pile.confirmer(observe)

    def lire_reels(self) -> EcranReels:
        """Capture et lit l'ecran des Reels."""
        return self._r.reels(self._p.capturer())

    def lire_sur_les_reels(self) -> EcranReels:
        """L'ecran avant un geste ; s'il n'est pas celui des Reels, la session s'arrete.

        Sauf devant un ecran inattendu que l'on sait refermer (une feuille, un autre
        onglet), dans la limite de `RETABLISSEMENTS_MAX` par session.
        """
        capture = self._p.capturer()
        ecran = self._r.reels(capture)
        if not ecran.est_reels and self.retablir(capture):
            ecran = self.lire_reels()
        if not ecran.est_reels:
            raise SessionInterrompue("ecran inattendu : pas sur les Reels, aucun geste joue")
        return ecran

    def geste_de_retablissement(
        self, capture: Capture, vers: Ecran = Ecran.REELS_ONGLET
    ) -> Primitive | None:
        """Le geste qui referme l'ecran inattendu de la capture, ou None s'il est inconnu.

        Releve du 2026-11-12 : une demi-feuille se ferme par un tap sur la video au-dessus
        d'elle, une feuille pleine par un long balayage parti de son contenu, un autre
        onglet (Messages, l'accueil) par l'onglet Reels. Jamais de geste dans une
        feuille : contacts, emojis et options y enverraient quelque chose.
        """
        feuille = lire_ecran_feuille(capture, self._c.feuille, self._c.reels)
        zone = feuille.zone_au_dessus
        if zone is not None:
            return self._p.taper(zone)
        if feuille.est_pleine:
            return Balayage(*self._c.feuille.balayage_pleine)
        if feuille.est_feuille:
            return None  # une demi-feuille sans place au-dessus : on ne sait pas
        if self._r.reels(capture).barre_presente:
            cible = (
                self._c.fil.cible_onglet_accueil
                if vers is Ecran.FIL
                else self._c.reels.cible_onglet_reels
            )
            return self._p.taper(cible)
        return None

    def retablir(self, capture: Capture, vers: Ecran = Ecran.REELS_ONGLET) -> bool:
        """Referme l'ecran inattendu de la capture ; vrai si l'on est revenu sur `vers`,
        les Reels ou le fil."""
        if self.retablissements_restants <= 0:
            return False
        geste = self.geste_de_retablissement(capture, vers)
        if geste is None:
            return False
        self.retablissements_restants -= 1
        arrivee = (
            self._r.sur_le_fil
            if vers is Ecran.FIL
            else self._r.sur_reels(lambda ecran: ecran.est_reels)
        )
        issue, _ = self._p.jouer(geste, arrivee, f"toujours hors de {vers.value}", relire=True)
        if issue is IssueAction.ECHOUEE:
            return False
        _journal.info("reel.retablissement", geste=repr(geste), vers=vers.value)
        self.pile = PileEcrans(self.graphe, vers)
        return True

    def lire_plein_ecran(self) -> tuple[EcranReels, CatalogueReels] | None:
        """Le resultat ouvert ; devant une feuille, on la referme d'abord, une fois.

        Journee du 2026-11-18 : un tap de like tombe sur le compteur d'une photo ouverte
        depuis la recherche ouvre la feuille « Likes », et cinq « pas en plein ecran »
        arretaient la session. Comme sur les Reels : un tap au-dessus de la feuille,
        dans la limite des retablissements de la session.
        """
        capture = self._p.capturer()
        lu = self._r.plein_ecran(capture)
        if lu is not None or self.retablissements_restants <= 0:
            return lu
        feuille = lire_ecran_feuille(capture, self._c.feuille, self._c.reels)
        if not feuille.est_feuille or feuille.zone_au_dessus is None:
            return None
        self.retablissements_restants -= 1
        issue, _ = self._p.jouer(
            self._p.taper(feuille.zone_au_dessus),
            lambda apres: self._r.plein_ecran(apres) is not None,
            "feuille toujours ouverte",
            relire=True,
        )
        if issue is IssueAction.ECHOUEE:
            return None
        _journal.info("reel.retablissement", geste="feuille refermee", vers="plein ecran")
        return self._r.plein_ecran(self._p.capturer())

    def revenir_vers(self, but: Callable[[Capture], bool], retours: int = 3) -> bool:
        """Des retours par le chevron jusqu'a ce que `but` soit vrai ; vrai s'il l'est.

        Le chevron n'est tape que la ou il est : le champ actif, les resultats, ou un
        resultat ouvert. Ailleurs, rien n'est touche.
        """
        for rang in range(retours + 1):
            capture = self._p.capturer()
            if but(capture):
                return True
            if rang == retours:
                break
            ecran = self._r.recherche(capture)
            # Une pub ouverte n'a pas de colonne lisible, mais son chevron blanc, si
            # (journee du 2026-11-18 : bloque sans barre d'onglets). Une colonne sans
            # chevron ne suffit que si l'on a soi-meme ouvert un resultat : sur l'onglet
            # Reels, une barre mal lue ferait taper en haut a gauche, le « + » de creation.
            ouvert = ecran.resultat_ouvert or (
                self.surface is Ecran.REELS_PLEIN_ECRAN
                and self._r.plein_ecran(capture) is not None
            )
            if not (ecran.est_champ_actif or ecran.est_resultats or ouvert):
                return False
            tap = self._p.taper(self._c.recherche.cible_chevron)
            self._p.jouer_sans_verifier(tap)
        return False

    def aller_onglet_recherche(self, demande: DemandeAction) -> IssueEtRaison:
        """Un tap sur la loupe ; depuis un resultat ouvert, d'abord des retours."""
        if not self._r.reels(self._p.capturer()).barre_presente and not (
            self.revenir_vers(lambda capture: self._r.reels(capture).barre_presente)
        ):
            return IssueAction.ECHOUEE, "pas de barre d'onglets"
        tap = self._p.taper(self._c.recherche.cible_onglet)
        issue, raison = self._p.jouer(
            tap,
            lambda capture: self._r.recherche(capture).est_explorer,
            "pas arrive sur la recherche",
            relire=True,
        )
        if issue is not IssueAction.ECHOUEE:
            self.pile = PileEcrans(self.graphe, Ecran.RECHERCHE)
            self.surface = Ecran.RECHERCHE
        return issue, raison

    def lire_sur_le_fil(self) -> EcranFil:
        """L'ecran avant un geste ; s'il n'est pas le fil, la session s'arrete.

        Sauf devant un ecran inattendu que l'on sait refermer (une feuille, un autre
        onglet, quitte par l'accueil), dans la limite de `RETABLISSEMENTS_MAX`.
        """
        capture = self._p.capturer()
        ecran = self._r.fil(capture)
        if not ecran.est_fil and self.retablir(capture, Ecran.FIL):
            ecran = self._r.fil(self._p.capturer())
        if not ecran.est_fil:
            raise SessionInterrompue("ecran inattendu : pas sur le fil, aucun geste joue")
        return ecran

    def aller_onglet_fil(self, demande: DemandeAction) -> IssueEtRaison:
        """Un tap sur l'accueil, meme s'il est deja actif : le fil remonte en haut."""
        if not self._r.reels(self._p.capturer()).barre_presente and not self.revenir_vers(
            lambda capture: self._r.reels(capture).barre_presente
        ):
            return IssueAction.ECHOUEE, "pas de barre d'onglets"
        cible = self._c.fil.cible_onglet_accueil
        tap = self._p.taper(cible)
        issue, raison = self._p.jouer(
            tap, self._r.sur_le_fil, "pas arrive sur le fil", relire=True
        )
        if issue is not IssueAction.ECHOUEE:
            self.pile = PileEcrans(self.graphe, Ecran.FIL)
            self.surface = Ecran.FIL
            self.reel_quitte = self.reel_a_repasser = self.reel_du_profil = None
        return issue, raison

    def aller_onglet_messages(self, demande: DemandeAction) -> IssueEtRaison:
        """Un tap sur l'avion de la barre ; depuis un resultat ouvert, d'abord des retours."""
        if not self._r.reels(self._p.capturer()).barre_presente and not (
            self.revenir_vers(lambda capture: self._r.reels(capture).barre_presente)
        ):
            return IssueAction.ECHOUEE, "pas de barre d'onglets"
        issue, raison = self._p.jouer(
            self._p.taper(self._c.messages.cible_onglet),
            self._r.sur_les_messages,
            "pas arrive sur les messages",
            relire=True,
        )
        if issue is not IssueAction.ECHOUEE:
            self.pile = PileEcrans(self.graphe, Ecran.MESSAGES)
            self.surface = Ecran.MESSAGES
            self.reel_quitte = self.reel_a_repasser = self.reel_du_profil = None
        return issue, raison

    def actions(self) -> Actions:
        """Les actions que cette surface joue, par nom et par surface."""
        return {
            ("aller_onglet_reels", None): self.aller_onglet_reels,
            ("aller_onglet_fil", None): self.aller_onglet_fil,
            ("aller_onglet_recherche", None): self.aller_onglet_recherche,
            ("aller_onglet_messages", None): self.aller_onglet_messages,
        }
