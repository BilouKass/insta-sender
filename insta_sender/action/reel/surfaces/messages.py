"""Les messages et la note musicale ; rien n'est partage sans permission.

Surface d'`ExecutantReel` ; voir `action/reel/__init__.py`.
"""

from __future__ import annotations

from insta_sender.action.executant import (
    DemandeAction,
    IssueAction,
    SessionInterrompue,
)
from insta_sender.action.reel.catalogues import Catalogues
from insta_sender.action.reel.constantes import (
    ECART_VIGNETTE_MIN,
    PARTAGE_DESACTIVE,
    SORTIES_NOTE_MAX,
    Actions,
    IssueEtRaison,
)
from insta_sender.action.reel.navigation import Navigation
from insta_sender.action.reel.pilote import Pilote
from insta_sender.action.reel.regard import Regard
from insta_sender.action.reel.surfaces.base import Surface
from insta_sender.configuration.journalisation import journal
from insta_sender.perception.ecran_messages import (
    ecart_vignettes,
)
from insta_sender.perception.ecrans import Ecran, PileEcrans
from insta_sender.transport.modeles import (
    Capture,
)

_journal = journal("action.reel")


class Messages(Surface):
    """Les actions de l'onglet Messages et de la note musicale."""

    def __init__(
        self,
        pilote: Pilote,
        navigation: Navigation,
        regard: Regard,
        catalogues: Catalogues,
        partager_les_notes: bool = False,
        note_a_blanc: bool = False,
    ) -> None:
        super().__init__(pilote, navigation, regard, catalogues)
        self._partager_les_notes = partager_les_notes
        """Taper « Share » sur une note prete : une publication, permise par Baptiste
        seulement (2026-11-16) ; faux, la note ne s'ouvre meme pas : l'ouvrir pour
        l'abandonner coute ~250 credits, et sans partage le quota ne la rarefie plus."""
        self._note_a_blanc = note_a_blanc
        """Pour un essai : la note se joue jusqu'a « Share », puis s'abandonne."""
        self._extraits_ecoutes: list[int] = []
        """Les lignes de musique deja ecoutees dans cette note, par leur centre."""

    def _parcourir_notes(self, demande: DemandeAction) -> IssueEtRaison:
        """Un coup d'oeil sur la rangee des notes : la duree passe, rien n'est touche."""
        debut = self._p.horloge()
        if not self._r.sur_les_messages(self._p.capturer()):
            return IssueAction.ECHOUEE, "pas sur les messages"
        self._p.attendre_le_reste(demande, debut)
        return IssueAction.FAITE, ""

    def _ouvrir_creation_note(self, demande: DemandeAction) -> IssueEtRaison:
        """Un tap sur son propre avatar, dans les notes ; faite si l'editeur s'ouvre.

        Sans partage permis (ni essai a blanc), rien n'est touche : la note n'aurait
        aucune issue, et le moteur coupe l'activite.
        """
        if not (self._partager_les_notes or self._note_a_blanc):
            return IssueAction.ECHOUEE, PARTAGE_DESACTIVE
        if not self._r.sur_les_messages(self._p.capturer()):
            return IssueAction.ECHOUEE, "pas sur les messages"
        issue, raison = self._p.jouer(
            self._p.taper(self._c.messages.cible_ma_note),
            lambda capture: self._r.messages(capture).est_editeur_note,
            "editeur de note ferme",
            relire=True,
        )
        if issue is not IssueAction.ECHOUEE:
            self._extraits_ecoutes = []
            self._n.empiler("ouvrir_creation_note", Ecran.CREATION_NOTE)
        return issue, raison

    def _ouvrir_selecteur_musique(self, demande: DemandeAction) -> IssueEtRaison:
        """L'icone de la musique, jamais celle du lieu ; faite si « For you » s'ouvre."""
        if not self._r.messages(self._p.capturer()).est_editeur_note:
            return IssueAction.ECHOUEE, "pas dans l'editeur de note"
        return self._p.jouer(
            self._p.taper(self._c.messages.cible_musique),
            lambda capture: self._r.messages(capture).est_selecteur_musique,
            "selecteur de musique ferme",
            relire=True,
        )

    def _ecouter_extrait(self, demande: DemandeAction) -> IssueEtRaison:
        """La pochette d'une ligne pas encore ecoutee, de haut en bas ; puis la duree passe.

        Faite si le mini-lecteur joue une autre pochette qu'avant le tap. La pochette
        d'un extrait deja en lecture le mettrait en pause : on ne la retape jamais.
        """
        debut = self._p.horloge()
        avant = self._r.messages(self._p.capturer())
        if not avant.est_selecteur_musique:
            return IssueAction.ECHOUEE, "pas dans le selecteur de musique"
        lignes = [
            y
            for y in avant.lignes_musique
            if all(abs(y - deja) > 20 for deja in self._extraits_ecoutes)
        ]
        if not lignes:
            return IssueAction.ECHOUEE, "aucun extrait a ecouter"
        ligne = lignes[0]
        precedente = avant.vignette_lecteur

        def joue(capture: Capture) -> bool:
            apres = self._r.messages(capture)
            if not apres.est_selecteur_musique or apres.vignette_lecteur is None:
                return False
            return (
                precedente is None
                or ecart_vignettes(precedente, apres.vignette_lecteur) >= ECART_VIGNETTE_MIN
            )

        issue, raison = self._p.jouer(
            self._p.taper(self._c.messages.cible_pochette(ligne)),
            joue,
            "extrait muet",
            relire=True,
        )
        if issue is not IssueAction.ECHOUEE:
            self._extraits_ecoutes.append(ligne)
            self._p.attendre_le_reste(demande, debut)
        return issue, raison

    def _choisir_musique(self, demande: DemandeAction) -> IssueEtRaison:
        """L'extrait en lecture : la fleche, puis « Done » ; faite si la note est prete."""
        avant = self._r.messages(self._p.capturer())
        if not (avant.est_selecteur_musique and avant.lecteur_present):
            return IssueAction.ECHOUEE, "aucun extrait en lecture"
        issue, raison = self._p.jouer(
            self._p.taper(self._c.messages.cible_fleche),
            lambda capture: self._r.messages(capture).est_choix_extrait,
            "pas de choix de l'extrait",
            relire=True,
        )
        if issue is IssueAction.ECHOUEE:
            return issue, raison
        return self._p.jouer(
            self._p.taper(self._c.messages.cible_termine),
            lambda capture: self._r.messages(capture).partage_actif,
            "musique non retenue",
            relire=True,
        )

    def _partager_note(self, demande: DemandeAction) -> IssueEtRaison:
        """« Share » si c'est permis et la note prete ; sinon la note est abandonnee.

        Dans tous les cas, on finit sur les messages : une note commencee qu'on ne
        partage pas se quitte par la croix et « Discard », comme un humain qui renonce.
        """
        ecran = self._r.messages(self._p.capturer())
        if not ecran.dans_la_note:
            return IssueAction.ECHOUEE, "pas dans la note"
        if self._partager_les_notes and ecran.partage_actif:
            issue, raison = self._p.jouer(
                self._p.taper(self._c.messages.cible_partager),
                self._r.sur_les_messages,
                "note non partagee",
                relire=True,
            )
            if issue is not IssueAction.ECHOUEE:
                self._n.pile = PileEcrans(self._n.graphe, Ecran.MESSAGES)
                return issue, raison
        elif not self._partager_les_notes:
            raison = PARTAGE_DESACTIVE
        elif not ecran.est_editeur_note:
            raison = "pas dans l'editeur de note"
        else:
            raison = "note sans musique"
        self._quitter_la_note()
        return IssueAction.ECHOUEE, raison

    def _quitter_la_note(self) -> None:
        """La croix et « Discard » jusqu'aux messages ; bloque, la session s'arrete."""
        for _ in range(SORTIES_NOTE_MAX):
            ecran = self._r.messages(self._p.capturer())
            if ecran.est_messages:
                self._n.pile = PileEcrans(self._n.graphe, Ecran.MESSAGES)
                return
            if ecran.est_abandon:
                cible = self._c.messages.cible_abandon
            elif ecran.dans_la_note:
                cible = self._c.messages.cible_croix
            else:
                break
            tap = self._p.taper(cible)
            if self._p.interdit(tap):
                break
            self._p.jouer_sans_verifier(tap)
        raise SessionInterrompue.ecran("bloque dans la note : pas de retour aux messages")

    def actions(self) -> Actions:
        """Les actions que cette surface joue, par nom et par surface."""
        return {
            ("parcourir_notes", None): self._parcourir_notes,
            ("ouvrir_creation_note", None): self._ouvrir_creation_note,
            ("ouvrir_selecteur_musique", None): self._ouvrir_selecteur_musique,
            ("ecouter_extrait_suggere", None): self._ecouter_extrait,
            ("choisir_musique_suggeree", None): self._choisir_musique,
            ("partager_note", None): self._partager_note,
        }
