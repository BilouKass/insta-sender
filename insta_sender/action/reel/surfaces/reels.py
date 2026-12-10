"""Les Reels : regarder, defiler, remonter, repasser, aimer, ouvrir un profil et en revenir.

Surface d'`ExecutantReel` ; voir `action/reel/__init__.py`.
"""

from __future__ import annotations

from collections.abc import Callable

from insta_sender.action.executant import (
    DemandeAction,
    IssueAction,
    SessionInterrompue,
)
from insta_sender.action.reel.constantes import (
    COEUR_TOUJOURS_VIDE,
    PUBLICITE,
    Actions,
    IssueEtRaison,
)
from insta_sender.action.reel.pilote import cadre
from insta_sender.action.reel.surfaces.base import Surface
from insta_sender.configuration.journalisation import journal
from insta_sender.perception.ecran_reels import (
    EcranReels,
    a_change_de_reel,
)
from insta_sender.perception.ecrans import Ecran
from insta_sender.transport.modeles import (
    Capture,
    Tap,
)

_journal = journal("action.reel")


class Reels(Surface):
    """Les actions de l'onglet Reels."""

    def _regarder(self, demande: DemandeAction) -> IssueEtRaison:
        self._p.dormir(demande.duree_prevue_s)
        return IssueAction.FAITE, ""

    def _defiler(self, demande: DemandeAction) -> IssueEtRaison:
        avant = self._n.lire_sur_les_reels()
        balayage = self._p.balayer_haut(
            demande.vitesse, cadre(self._c.reels.zone_balayage), self._p.trait_reels()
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
            return hors_reel or a_change_de_reel(avant, ecran, self._c.reels)

        issue, raison = self._p.jouer(balayage, self._r.sur_reels(suivant), "meme reel")
        if issue is not IssueAction.ECHOUEE:
            self._n.reel_quitte, self._n.reel_a_repasser = avant, None
        return issue, raison

    def _remonter(self, demande: DemandeAction) -> IssueEtRaison:
        """Le reel qu'on vient de quitter : balayage vers le bas, et on doit y retomber."""
        avant = self._n.lire_sur_les_reels()
        quitte = self._n.reel_quitte
        if quitte is None:
            return IssueAction.ECHOUEE, "aucun reel quitte"
        balayage = self._p.balayer_bas(
            demande.vitesse,
            cadre(self._c.reels.zone_balayage),
            self._p.trait_reels(vers_le_bas=True),
        )

        def revenu(ecran: EcranReels) -> bool:
            return ecran.est_reels and not a_change_de_reel(quitte, ecran, self._c.reels)

        issue, raison = self._p.jouer(
            balayage, self._r.sur_reels(revenu), "pas sur le reel quitte"
        )
        if issue is not IssueAction.ECHOUEE:
            self._n.reel_a_repasser, self._n.reel_quitte = avant, None
        return issue, raison

    def _repasser(self, demande: DemandeAction) -> IssueEtRaison:
        """Apres une remontee, le reel d'ou l'on venait : balayage vers le haut."""
        avant = self._n.lire_sur_les_reels()
        cible = self._n.reel_a_repasser
        if cible is None:
            return IssueAction.ECHOUEE, "aucun reel a repasser"
        balayage = self._p.balayer_haut(
            demande.vitesse, cadre(self._c.reels.zone_balayage), self._p.trait_reels()
        )

        def repasse(ecran: EcranReels) -> bool:
            return ecran.est_reels and not a_change_de_reel(cible, ecran, self._c.reels)

        issue, raison = self._p.jouer(
            balayage, self._r.sur_reels(repasse), "pas sur le reel repasse"
        )
        if issue is not IssueAction.ECHOUEE:
            self._n.reel_quitte, self._n.reel_a_repasser = avant, None
        return issue, raison

    def _ouvrir_profil(self, demande: DemandeAction) -> IssueEtRaison:
        """Le profil de l'auteur : un tap sur le debut de son pseudo, lu sur l'image."""
        avant = self._n.lire_sur_les_reels()
        if avant.est_pub:
            return IssueAction.ECHOUEE, PUBLICITE
        if avant.pseudo is None:
            # Encart, feuille, reel en collaboration : le pseudo ouvrirait autre chose.
            return IssueAction.ECHOUEE, "pseudo introuvable"
        tap = self._p.taper(avant.pseudo)
        issue, raison = self._p.jouer(
            tap, self._r.sur_profil, "pas arrive sur le profil", relire=True
        )
        if issue is not IssueAction.ECHOUEE:
            self._n.reel_du_profil = avant
            self._n.empiler("ouvrir_profil_auteur", Ecran.PROFIL_AUTRE)
        return issue, raison

    def _revenir_aux_reels(self, demande: DemandeAction) -> IssueEtRaison:
        """Du profil au reel d'ou on l'a ouvert."""
        lus: list[EcranReels] = []

        def revenu(ecran: EcranReels) -> bool:
            lus.append(ecran)
            return ecran.est_reels

        return self._revenir(self._r.sur_reels(revenu), lus)

    def _revenir_au_fil(self, demande: DemandeAction) -> IssueEtRaison:
        """Du profil au fil d'ou on l'a ouvert."""
        return self._revenir(self._r.sur_le_fil, [])

    def _revenir(
        self, verifier: Callable[[Capture], bool], lus: list[EcranReels]
    ) -> IssueEtRaison:
        """Du profil a la surface d'ou on l'a ouvert : un tap sur le chevron, deux fois au plus.

        Hors d'un profil, rien n'est touche. Un retour qui ne prend pas est retente
        une fois, parce qu'un profil se quitte toujours par le meme chevron ; apres
        deux echecs, la session s'arrete plutot que de jouer des gestes sur un ecran
        ou l'on reste bloque.
        """
        for tentative in range(2):
            if not self._r.sur_profil(self._p.capturer()):
                if tentative == 0:
                    return IssueAction.ECHOUEE, "pas sur un profil"
                break
            tap = self._p.taper(self._c.profil.cible_chevron)
            issue, raison = self._p.jouer(tap, verifier, "toujours sur le profil", relire=True)
            if issue is IssueAction.ECHOUEE:
                continue
            self._n.depiler(self._n.surface)
            quitte = self._n.reel_du_profil
            self._n.reel_du_profil = None
            if quitte is not None and lus and a_change_de_reel(quitte, lus[-1], self._c.reels):
                raison = raison or "revenu sur un autre reel"
            return issue, raison
        raise SessionInterrompue.ecran("bloque sur un profil : deux retours n'ont rien donne")

    def _aimer(self, demande: DemandeAction) -> IssueEtRaison:
        avant = self._n.lire_sur_les_reels()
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

        tap = self._p.taper(
            self._c.reels.cible_coeur.decaler(avant.decalage),
            exact=Tap(*self._c.reels.point_coeur_a(avant.decalage)),
        )
        # Le coeur s'anime en se remplissant : une seconde lecture, jamais un second tap.
        issue, raison = self._p.jouer(
            tap, self._r.sur_reels(aime), COEUR_TOUJOURS_VIDE, relire=True
        )
        if issue is IssueAction.ECHOUEE and raison == COEUR_TOUJOURS_VIDE:
            # Le tap est parti : le like a peut-etre eu lieu sans qu'on le voie. Incertain,
            # il compte dans les quotas : mieux vaut un like compte pour rien qu'un vrai
            # like hors quota (essai E du 2026-11-13).
            return IssueAction.INCERTAINE, raison
        return issue, raison

    def actions(self) -> Actions:
        """Les actions que cette surface joue, par nom et par surface."""
        return {
            ("charger_reel", None): self._regarder,
            ("regarder_reel", None): self._regarder,
            ("revisionner_reel", None): self._regarder,
            ("depasser_reprise_boucle", None): self._regarder,
            ("afficher_photo", None): self._regarder,
            ("regarder_photo", None): self._regarder,
            ("afficher_carrousel", None): self._regarder,
            ("charger_video", None): self._regarder,
            ("regarder_video", None): self._regarder,
            ("scroller_reel_suivant", None): self._defiler,
            ("aimer_contenu", None): self._aimer,
            ("scroller_reel_precedent", None): self._remonter,
            ("repasser_reel_deja_vu", None): self._repasser,
            ("ouvrir_profil_auteur", None): self._ouvrir_profil,
            ("revenir_en_arriere", None): self._revenir_aux_reels,
            ("revenir_en_arriere", Ecran.FIL): self._revenir_au_fil,
        }
