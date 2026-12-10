"""La facade `ExecutantReel` : elle compose les objets et tient la table des actions."""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

from insta_sender.action.executant import (
    DemandeAction,
    IssueAction,
    NatureInterruption,
    ResultatAction,
    SessionInterrompue,
)
from insta_sender.action.reel.catalogues import Catalogues
from insta_sender.action.reel.constantes import (
    DEBORDEMENT_MAX_S,
    INTERRUPTIONS,
    SORTI_PAR_RETOUR,
    Actions,
)
from insta_sender.action.reel.navigation import Navigation
from insta_sender.action.reel.permissions import Permissions
from insta_sender.action.reel.pilote import Pilote
from insta_sender.action.reel.regard import Regard
from insta_sender.action.reel.suivi import Suivi
from insta_sender.action.reel.surfaces.application import Application
from insta_sender.action.reel.surfaces.fil import Fil
from insta_sender.action.reel.surfaces.messages import Messages
from insta_sender.action.reel.surfaces.plein_ecran import PleinEcran
from insta_sender.action.reel.surfaces.profil import Profil
from insta_sender.action.reel.surfaces.publication import Publication
from insta_sender.action.reel.surfaces.recherche import Recherche
from insta_sender.action.reel.surfaces.reels import Reels
from insta_sender.action.reel.surfaces.signet import Signet
from insta_sender.configuration.journalisation import journal
from insta_sender.geste.humain import GesteImpossible, MainHumaine
from insta_sender.perception.ecrans import Ecran
from insta_sender.transport.appareil import Appareil
from insta_sender.transport.erreurs import ErreurPlateforme
from insta_sender.transport.modeles import Primitive

_journal = journal("action.reel")


class ExecutantReel:
    """Un `Executant` qui joue Instagram sur un appareil et verifie chaque geste a l'image."""

    def __init__(
        self,
        appareil: Appareil,
        catalogues: Catalogues | None = None,
        *,
        permissions: Permissions | None = None,
        main: MainHumaine | None = None,
        dossier_echecs: Path | None = None,
        attendre: Callable[[float], None] = time.sleep,
        horloge: Callable[[], float] = time.monotonic,
        stabilisation_s: float = 0.5,
    ) -> None:
        """Compose le pilote, le regard, la navigation et les surfaces.

        Args:
            catalogues: les ecrans du modele de telephone ; 750 x 1334 par defaut. Copie :
                la publication y remplace le catalogue des Reels, et deux executants ne
                doivent jamais se le partager.
            permissions: ce qui engage le compte ; rien par defaut.
        """
        self._c = replace(catalogues) if catalogues is not None else Catalogues()
        permis = permissions if permissions is not None else Permissions()
        self._p = Pilote(appareil, self._c, main, attendre, horloge, stabilisation_s)
        self._r = Regard(self._c)
        self._n = Navigation(self._p, self._r, self._c)
        self._suivi = Suivi(self._p, dossier_echecs)
        self._application = Application(self._p, self._n, self._r, self._c)
        self.publication = Publication(
            self._p,
            self._n,
            self._r,
            self._c,
            publier=permis.publier,
            publication_a_blanc=permis.publication_a_blanc,
            musique_post=permis.musique_post,
        )
        """La surface de publication : l'appelant y depose medias et legendes du jour."""
        outils = (self._p, self._n, self._r, self._c)
        self._actions: Actions = dict(self._n.actions())
        for surface in (
            Reels(*outils),
            PleinEcran(*outils),
            Profil(*outils),
            Fil(*outils),
            Signet(*outils),
            Recherche(*outils),
            Messages(
                *outils,
                partager_les_notes=permis.partager_les_notes,
                note_a_blanc=permis.note_a_blanc,
            ),
            self.publication,
        ):
            self._actions.update(surface.actions())

    @property
    def actions_supportees(self) -> frozenset[str]:
        """Les actions du moteur que cet executant joue ; les autres rendent `ECHOUEE`."""
        return frozenset(nom for nom, _ in self._actions)

    @property
    def ecran_cru(self) -> Ecran:
        """L'ecran ou la pile croit etre, confirme par la perception a chaque retour."""
        return self._n.pile.courant

    @property
    def dernier_geste(self) -> Primitive | None:
        """La primitive jouee par la derniere action, pour le journal de l'appelant."""
        return self._p.dernier_geste

    def executer(self, demande: DemandeAction) -> ResultatAction:
        """Joue l'action ; leve `SessionInterrompue` si la session doit s'arreter.

        Un ecran sans issue (`NatureInterruption.ECRAN`) passe d'abord par le geste de
        retour : s'il ramene les onglets, l'action est seulement echouee et la session
        continue (D7, 2026-12-10). Sinon, l'interruption remonte : c'est un incident.
        """
        debut = self._p.horloge()
        try:
            return self._executer(demande)
        except SessionInterrompue as interruption:
            if interruption.nature is not NatureInterruption.ECRAN:
                raise
            if not self._application.echapper_par_retour():
                _journal.warning("reel.sans_issue", nom=demande.nom, raison=str(interruption))
                raise
            _journal.warning("reel.echappement", nom=demande.nom, raison=str(interruption))
            return ResultatAction(
                IssueAction.ECHOUEE,
                self._p.horloge() - debut,
                f"{SORTI_PAR_RETOUR} : {interruption}",
            )

    def _executer(self, demande: DemandeAction) -> ResultatAction:
        """Joue l'action ; leve `SessionInterrompue` si la session doit s'arreter."""
        debut = self._p.horloge()
        # La surface courante d'abord (aimer sur le fil, en plein ecran), sinon l'action
        # commune a toutes : celle des Reels, comme avant le decoupage.
        action = self._actions.get((demande.nom, self._n.surface)) or self._actions.get(
            (demande.nom, None)
        )
        self._p.dernier_geste = None
        try:
            if action is None:
                issue, raison = IssueAction.ECHOUEE, "non supportee"
            else:
                issue, raison = action(demande)
        except SessionInterrompue as interruption:
            _journal.warning(
                "reel.action",
                nom=demande.nom,
                issue="interrompue",
                raison=str(interruption),
                duree_s=round(self._p.horloge() - debut, 3),
            )
            raise
        except INTERRUPTIONS as erreur:
            raison = f"{erreur.code} : {erreur.message}"
            _journal.warning(
                "reel.action",
                nom=demande.nom,
                issue="interrompue",
                raison=raison,
                duree_s=round(self._p.horloge() - debut, 3),
            )
            raise SessionInterrompue.canal(raison) from erreur
        except ErreurPlateforme as erreur:
            issue, raison = IssueAction.ECHOUEE, erreur.code
        except GesteImpossible:
            # La main n'a trouve aucun geste sur : rien n'est parti, l'action echoue.
            issue, raison = IssueAction.ECHOUEE, "aucun geste sur"
        resultat = ResultatAction(issue, self._p.horloge() - debut, raison)
        _journal.info(
            "reel.action",
            nom=demande.nom,
            issue=resultat.issue.value,
            raison=resultat.raison,
            duree_s=round(resultat.duree_s, 3),
            geste=repr(self._p.dernier_geste) if self._p.dernier_geste is not None else None,
        )
        if resultat.duree_s > demande.duree_prevue_s + DEBORDEMENT_MAX_S:
            raise SessionInterrompue(
                f"{demande.nom} a dure {resultat.duree_s:.0f} s pour "
                f"{demande.duree_prevue_s:.0f} prevues : le temps a saute (veille ?)",
                nature=NatureInterruption.TEMPS,
            )
        self._suivi.garder_l_echec(demande, resultat)
        self._suivi.compter_les_echecs(demande, resultat)
        return resultat

    def attendre(self, secondes: float) -> float:
        """Laisse passer ce temps ; rend le temps mesure, pas le temps demande."""
        return self._p.attendre(secondes)

    def ouvrir_instagram(self, pages: int = 2, lectures: int = 4) -> bool:
        """Ouvre Instagram comme une personne ; vrai s'il montre sa barre d'onglets."""
        return self._application.ouvrir_instagram(pages, lectures)

    def fermer_instagram(self) -> bool:
        """Ferme Instagram par le selecteur d'apps ; vrai si l'ecran d'accueil revient."""
        return self._application.fermer_instagram()

    def ramener_aux_reels(self, essais: int = 4) -> bool:
        """Ramene le telephone sur les Reels apres une session : vrai s'il y est."""
        return self._n.ramener_aux_reels(essais)
