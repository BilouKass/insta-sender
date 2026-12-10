"""Le profil d'un auteur : stories a la une, posts recents, abonnements.

Surface d'`ExecutantReel` ; voir `action/reel/__init__.py`.
"""

from __future__ import annotations

from insta_sender.action.executant import (
    DemandeAction,
    IssueAction,
    SessionInterrompue,
)
from insta_sender.action.reel.constantes import (
    Actions,
    IssueEtRaison,
)
from insta_sender.action.reel.pilote import cadre
from insta_sender.action.reel.surfaces.base import Surface
from insta_sender.configuration.journalisation import journal
from insta_sender.geste.humain import Cadre, GesteImpossible
from insta_sender.perception.ecran_profil import (
    EcranProfil,
)
from insta_sender.perception.ecrans import Ecran
from insta_sender.transport.modeles import (
    Balayage,
    Capture,
)

_journal = journal("action.reel")


class Profil(Surface):
    """Les actions du profil d'un autre compte ; jamais « Follow »."""

    def _regarder_a_la_une(self, demande: DemandeAction) -> IssueEtRaison:
        """Une story a la une : tap sur une pastille, regarder, fermer par un balayage.

        Jamais la croix : si la story s'est fermee seule, la croix tombe sur le « ... »
        du profil et ouvre Report, Restrict, Block (releve du 2026-11-11). Jamais le bas
        ni le centre de la visionneuse : coeur, reponse, autocollants de lien.
        """
        debut = self._p.horloge()
        profil = self._lire_profil()
        if not profil.est_profil:
            return IssueAction.ECHOUEE, "pas sur un profil"
        if not profil.pastilles:
            return IssueAction.ECHOUEE, "pas de story a la une"
        pastille = profil.pastilles[0]
        tap = self._p.taper(pastille, interdites=self._interdites_profil())
        issue, raison = self._p.jouer(
            tap,
            lambda capture: self._r.profil(capture).est_visionneuse,
            "visionneuse fermee",
            relire=True,
        )
        if issue is IssueAction.ECHOUEE:
            return issue, raison
        self._n.empiler("regarder_stories_a_la_une", Ecran.VISIONNEUSE_STORY)
        self._p.attendre_le_reste(demande, debut)
        return self._fermer_visionneuse()

    def _fermer_visionneuse(self) -> IssueEtRaison:
        """Balayage vers le bas tant que la visionneuse est la, deux fois au plus."""
        for _ in range(2):
            ecran = self._lire_profil()
            if ecran.est_profil:
                self._n.depiler(Ecran.PROFIL_AUTRE)
                return IssueAction.FAITE, ""
            if not ecran.est_visionneuse:
                raise SessionInterrompue.ecran("ecran inattendu en quittant une story")
            balayage = self._p.balayer_bas(
                None, cadre(self._c.profil.zone_visionneuse), Balayage(375, 450, 375, 1000)
            )
            issue, _ = self._p.jouer(
                balayage,
                lambda capture: self._r.profil(capture).est_profil,
                "visionneuse toujours ouverte",
                relire=True,
            )
            if issue is not IssueAction.ECHOUEE:
                self._n.depiler(Ecran.PROFIL_AUTRE)
                return issue, ""
        raise SessionInterrompue.ecran("visionneuse de story qui ne se ferme pas")

    def _parcourir_posts(self, demande: DemandeAction) -> IssueEtRaison:
        """La grille du profil : monter, regarder, redescendre ; toujours sur le profil."""
        debut = self._p.horloge()
        if not self._lire_profil().est_profil:
            return IssueAction.ECHOUEE, "pas sur un profil"
        zone = cadre(self._c.profil.zone_grille)

        def sur_le_profil(capture: Capture) -> bool:
            return self._r.profil(capture).est_profil

        interdites = self._interdites_profil()
        montee = self._p.balayer_haut(None, zone, Balayage(375, 1050, 375, 750), interdites)
        issue, raison = self._p.jouer(
            montee, sur_le_profil, "plus sur le profil", relire=True, zones=interdites
        )
        if issue is IssueAction.ECHOUEE:
            return issue, raison
        self._p.attendre_le_reste(demande, debut)
        descente = self._p.balayer_bas(None, zone, Balayage(375, 750, 375, 1050), interdites)
        return self._p.jouer(
            descente, sur_le_profil, "plus sur le profil", relire=True, zones=interdites
        )

    def _consulter_abonnements(self, demande: DemandeAction) -> IssueEtRaison:
        """La liste des abonnements : l'ouvrir, la faire defiler cote gauche, revenir."""
        debut = self._p.horloge()
        if not self._lire_profil().est_profil:
            return IssueAction.ECHOUEE, "pas sur un profil"
        cible = self._c.profil.cible_abonnements
        tap = self._p.taper(cible, interdites=self._interdites_profil())
        issue, raison = self._p.jouer(
            tap,
            lambda capture: self._r.profil(capture).est_abonnements,
            "liste des abonnements fermee",
            relire=True,
            zones=self._interdites_profil(),
        )
        if issue is IssueAction.ECHOUEE:
            return issue, raison
        self._n.empiler("consulter_abonnements", Ecran.ABONNEMENTS)
        # Defiler du cote gauche : la colonne des boutons « Follow » est a droite.
        zone = cadre(self._c.profil.zone_liste)
        interdites = self._interdites_liste()
        try:
            defilement = self._p.balayer_haut(
                None, zone, Balayage(300, 1050, 300, 750), interdites
            )
        except GesteImpossible:
            # Aucun trait sur dans la liste : on la lit sans la faire defiler.
            defilement = None
        if defilement is not None:
            self._p.jouer(
                defilement,
                lambda capture: self._r.profil(capture).est_abonnements,
                "liste des abonnements fermee",
                zones=interdites,
            )
        self._p.attendre_le_reste(demande, debut)
        for _ in range(2):
            if not self._lire_profil().est_abonnements:
                break
            chevron = self._c.profil.cible_chevron
            retour = self._p.taper(chevron)
            issue, _ = self._p.jouer(
                retour,
                lambda capture: self._r.profil(capture).est_profil,
                "toujours sur la liste",
                relire=True,
            )
            if issue is not IssueAction.ECHOUEE:
                self._n.depiler(Ecran.PROFIL_AUTRE)
                return issue, ""
        raise SessionInterrompue.ecran("bloque sur la liste des abonnements")

    def _lire_profil(self) -> EcranProfil:
        """Capture et lit l'ecran comme un profil, une liste ou une visionneuse."""
        return self._r.profil(self._p.capturer())

    def _interdites_profil(self) -> tuple[Cadre, ...]:
        """Sur un profil : AssistiveTouch, et les deux boutons « Follow »."""
        boutons = (self._c.profil.bouton_suivre, self._c.profil.suivre_entete)
        return self._p.interdites() + tuple(cadre(zone) for zone in boutons)

    def _interdites_liste(self) -> tuple[Cadre, ...]:
        """Sur la liste des abonnements : AssistiveTouch et la colonne des « Follow »."""
        return (*self._p.interdites(), cadre(self._c.profil.colonne_boutons))

    def actions(self) -> Actions:
        """Les actions que cette surface joue, par nom et par surface."""
        return {
            ("regarder_stories_a_la_une", None): self._regarder_a_la_une,
            ("parcourir_posts_recents", None): self._parcourir_posts,
            ("consulter_abonnements", None): self._consulter_abonnements,
        }
