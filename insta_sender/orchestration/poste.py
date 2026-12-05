"""Le vrai telephone vu par l'organisateur : `PosteAppareil`, qui satisfait `Poste`.

Sorti de `interface.operations.organisation` le 2026-12-05 : l'interface compose,
elle ne definit plus d'adaptateur. Le poste prend la main sur le telephone, ouvre
Instagram par son icone, rend l'executant reel et ferme Instagram en sortant.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from insta_sender.action.reel import ExecutantReel
from insta_sender.configuration.journalisation import journal
from insta_sender.geste.configuration_humaine import ConfigGestesHumains
from insta_sender.orchestration.contenu import medias_pour_executant
from insta_sender.orchestration.journee import JourneeOuverte
from insta_sender.orchestration.main import main_de_session
from insta_sender.perception.ecran_reels import CATALOGUE_REELS_750X1334
from insta_sender.persistance.affectations import Affectation
from insta_sender.persistance.journees import SessionDuJour
from insta_sender.transport.appareil import Appareil, session_appareil
from insta_sender.transport.consommation import ConsommationAgence
from insta_sender.transport.erreurs import ErreurPlateforme
from insta_sender.transport.modeles import Controle

_journal = journal("orchestration.poste")

ETIQUETTE = "organisateur"
"""Le nom sous lequel les sessions sont declarees, lisible par l'equipe au tableau de bord."""


class TelephonePasPret(RuntimeError):
    """Le telephone n'est pas sur un ecran d'ou la session peut partir."""


class PosteAppareil:
    """Un vrai telephone : la main du compte, l'executant reel, la session declaree."""

    def __init__(
        self,
        appareil: Appareil,
        config: ConfigGestesHumains,
        dossier_echecs: Path | None = None,
        partager_les_notes: bool = False,
        publier: bool = False,
        publication_a_blanc: bool = False,
    ) -> None:
        self._appareil = appareil
        self._publier = publier
        """Toucher « Your story » ou « Share » (INSTA_PUBLIER)."""
        self._publication_a_blanc = publication_a_blanc
        """Jouer chaque publication jusqu'au bouton qui publie, sans le toucher."""
        self._config = config
        self._partager_les_notes = partager_les_notes
        """Taper « Share » sur une note prete (INSTA_PARTAGER_LES_NOTES)."""
        self._dossier_echecs = dossier_echecs
        """Ou garder les captures des echecs, par jour et par compte ; None : nulle part."""
        self._catalogue = CATALOGUE_REELS_750X1334

    def occupe(self) -> str | None:
        """Hors ligne, sans recopie d'ecran, ou tenu par quelqu'un : on ne prend pas la main."""
        etat = self._appareil.etat()
        if not etat.en_ligne:
            return "hors ligne"
        if not etat.diffuse:
            return "ne recopie pas son ecran (cast coupe)"
        if etat.controle in (Controle.PERSONNE, Controle.AUTOMATE):
            return f"tenu ({etat.controle.value})"
        return None

    def preparer_compte(self, affectation: Affectation) -> None:
        """Un seul compte par telephone tant que la phase C n'est pas ecrite : rien a faire."""

    @contextmanager
    def seance(
        self, ouverte: JourneeOuverte, session: SessionDuJour
    ) -> Iterator[ExecutantReel]:
        """Prend le telephone, ouvre Instagram, rend l'executant ; le ferme en sortant.

        Depuis le 2026-11-14, chaque session ouvre Instagram par son icone et le ferme
        par le selecteur d'apps a la fin, quoi qu'il arrive : le telephone attend la
        session suivante sur l'ecran d'accueil. Une fermeture ratee se rabat sur la
        remise en ordre vers les Reels.
        """
        catalogue = self._catalogue
        main = main_de_session(
            ouverte.etat,
            self._config,
            ouverte.journal.date.isoformat(),
            session.index,
            catalogue.largeur,
            catalogue.hauteur,
            catalogue.px_par_mm,
        )
        dossier = (
            self._dossier_echecs / ouverte.journal.date.isoformat() / ouverte.journal.compte
            if self._dossier_echecs is not None
            else None
        )
        executant = ExecutantReel(
            self._appareil,
            catalogue,
            main=main,
            dossier_echecs=dossier,
            partager_les_notes=self._partager_les_notes,
            publier=self._publier,
            publication_a_blanc=self._publication_a_blanc,
        )
        # Les medias deposes ce matin et leurs legendes, par rang (2026-12-01).
        executant.publication.recevoir(*medias_pour_executant(ouverte))
        with session_appareil(self._appareil, ETIQUETTE):
            if not executant.ouvrir_instagram():
                raise TelephonePasPret(
                    "Instagram ne s'ouvre pas : ni onglets a l'ecran, ni son icone sur "
                    "l'ecran d'accueil"
                )
            try:
                yield executant
            finally:
                if not executant.fermer_instagram():
                    _journal.warning("organisation.pas_ferme", compte=ouverte.journal.compte)
                    if not executant.ramener_aux_reels():
                        _journal.warning(
                            "organisation.pas_ramene", compte=ouverte.journal.compte
                        )

    def credits_du_jour(self) -> float | None:
        """Les credits du jour selon la plateforme, ou None si elle ne les donne pas."""
        try:
            return float(self._appareil.consommation().compteurs.get("credits", 0.0))
        except ErreurPlateforme:
            # La plateforme ne repond pas, ou sa reponse ne se lit pas.
            return None

    def credits_agence(self) -> ConsommationAgence | None:
        """Les credits de l'agence selon la plateforme ; None si elle ne les donne pas."""
        try:
            return self._appareil.consommation_agence()
        except ErreurPlateforme:
            # La plateforme ne repond pas, ou sa reponse ne se lit pas.
            return None

    def deposer_media(self, chemin: Path) -> str:
        """Depose le fichier dans la galerie et attend sa livraison (50 credits)."""
        return self._appareil.envoyer_media(chemin).reference

    def retirer_media(self, reference: str) -> None:
        """Retire de la galerie un fichier que nous y avons depose."""
        self._appareil.retirer_media(reference)
