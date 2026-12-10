"""La recherche thematique : saisir un terme, parcourir, ouvrir un resultat, quitter.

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
from insta_sender.perception.ecrans import Ecran, PileEcrans
from insta_sender.transport.modeles import (
    Balayage,
    Capture,
    NomTouche,
    Texte,
    Touche,
)

_journal = journal("action.reel")


class Recherche(Surface):
    """Les actions de l'onglet de recherche."""

    def _saisir_terme(self, demande: DemandeAction) -> IssueEtRaison:
        """Le terme de la niche : le champ, le texte, Entree ; faite si les resultats viennent.

        Sans terme (compte sans niche), rien n'est touche. Depuis des resultats ou un
        resultat ouvert, d'abord des retours jusqu'a Explorer : un humain qui affine sa
        recherche repart du champ.
        """
        debut = self._p.horloge()
        if not demande.terme:
            return IssueAction.ECHOUEE, "aucun terme"
        if not self._n.revenir_vers(lambda capture: self._r.recherche(capture).est_explorer):
            return IssueAction.ECHOUEE, "pas sur la recherche"
        issue, raison = self._p.jouer(
            self._p.taper(self._c.recherche.cible_champ),
            lambda capture: self._r.recherche(capture).est_champ_actif,
            "champ ferme",
            relire=True,
        )
        if issue is IssueAction.ECHOUEE:
            return issue, raison
        issue, raison = self._p.jouer(
            Texte(demande.terme),
            lambda capture: self._r.recherche(capture).est_champ_actif,
            "champ ferme",
        )
        if issue is IssueAction.ECHOUEE:
            return issue, raison
        issue, raison = self._p.jouer(
            Touche(NomTouche.ENTREE),
            lambda capture: self._r.recherche(capture).est_resultats,
            "pas de resultats",
            relire=True,
        )
        if issue is not IssueAction.ECHOUEE:
            self._n.pile = PileEcrans(self._n.graphe, Ecran.RECHERCHE)
            self._p.attendre_le_reste(demande, debut)
        return issue, raison

    def _parcourir_resultats(self, demande: DemandeAction) -> IssueEtRaison:
        """Un balayage doux dans la grille, puis regarder ; jamais pres de Meta AI."""
        debut = self._p.horloge()
        ecran = self._r.recherche(self._p.capturer())
        if not (ecran.est_resultats or ecran.est_explorer):
            return IssueAction.ECHOUEE, "pas sur des resultats"
        zone = self._c.recherche.zone_grille
        x = (zone.x0 + zone.x1) // 2
        balayage = self._p.balayer_haut(demande.vitesse, cadre(zone), Balayage(x, 1000, x, 720))

        def encore(capture: Capture) -> bool:
            apres = self._r.recherche(capture)
            return apres.est_resultats or apres.est_explorer

        issue, raison = self._p.jouer(balayage, encore, "plus sur les resultats")
        if issue is not IssueAction.ECHOUEE:
            self._p.attendre_le_reste(demande, debut)
        return issue, raison

    def _ouvrir_resultat(self, demande: DemandeAction) -> IssueEtRaison:
        """Un tap sur une vignette, colonne de droite ; faite si elle s'ouvre en plein ecran."""
        ecran = self._r.recherche(self._p.capturer())
        if not (ecran.est_resultats or ecran.est_explorer):
            return IssueAction.ECHOUEE, "pas sur des resultats"
        issue, raison = self._p.jouer(
            self._p.taper(self._c.recherche.cible_vignette),
            lambda capture: self._r.plein_ecran(capture) is not None,
            "pas ouvert en plein ecran",
            relire=True,
        )
        if issue is not IssueAction.ECHOUEE:
            self._n.empiler("ouvrir_reel_depuis_resultats", Ecran.REELS_PLEIN_ECRAN)
            self._n.surface = Ecran.REELS_PLEIN_ECRAN
            self._n.reel_quitte = self._n.reel_a_repasser = self._n.reel_du_profil = None
        return issue, raison

    def _quitter_recherche(self, demande: DemandeAction) -> IssueEtRaison:
        """Des retours jusqu'a la barre d'onglets ; deja la, rien n'est touche."""
        if not self._n.revenir_vers(
            lambda capture: self._r.reels(capture).barre_presente, retours=4
        ):
            raise SessionInterrompue.ecran(
                "bloque dans la recherche : pas de retour a la barre"
            )
        self._n.surface = Ecran.REELS_ONGLET
        self._n.pile = PileEcrans(self._n.graphe, Ecran.RECHERCHE)
        return IssueAction.FAITE, ""

    def actions(self) -> Actions:
        """Les actions que cette surface joue, par nom et par surface."""
        return {
            ("saisir_terme_recherche", None): self._saisir_terme,
            ("parcourir_resultats", None): self._parcourir_resultats,
            ("ouvrir_reel_depuis_resultats", None): self._ouvrir_resultat,
            ("quitter_recherche", None): self._quitter_recherche,
        }
