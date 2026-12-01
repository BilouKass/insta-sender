"""L'organisateur d'un telephone, en ligne de commande : `insta organiser`.

Ajoute le 2026-11-12 (sessions reelles par compte, etape B4). Deux modes :

- **a blanc** : la journee est jouee sur une copie temporaire du depot et des
  journaux, avec une horloge simulee et des sessions simulees. Rien n'est ecrit
  dans les vraies donnees, aucun credit n'est depense : on voit en quelques
  secondes ce que le telephone ferait aujourd'hui ;
- **reel** : les sessions sont jouees sur le telephone, a leur heure, par
  l'executant reel. Le processus vit jusqu'a la fin de la journee (ou des jours
  demandes). Un arret (Ctrl+C) se reprend au lancement suivant.

Les regles sont reduites aux activites que l'executant reel sait jouer, dans les
deux modes : la journee a blanc est celle que le telephone jouera. Tant que le
changement de compte n'est pas ecrit (phase C), le mode reel refuse un telephone
qui porte plusieurs comptes : on ne jouerait pas forcement le bon.
"""

from __future__ import annotations

import itertools
import shutil
import tempfile
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from insta_sender.action.reel import ExecutantReel
from insta_sender.configuration.journalisation import journal
from insta_sender.contenu.bibliotheque import ErreurBibliotheque, lire_bibliotheque
from insta_sender.contenu.moulinette import MoulinetteMinimale
from insta_sender.contenu.publicateur import PublicateurExecutant
from insta_sender.contenu.registre import RegistreFichier
from insta_sender.contenu.source import SourceBibliotheque
from insta_sender.geste.configuration_humaine import ConfigGestesHumains, charger_config_gestes
from insta_sender.interface.appareils import plateforme_depuis
from insta_sender.interface.operations.affectations import registre_affectations
from insta_sender.interface.operations.contexte import Contexte
from insta_sender.interface.operations.erreurs import ErreurOperation
from insta_sender.orchestration.contenu import medias_pour_executant
from insta_sender.orchestration.journee import JourneeOuverte
from insta_sender.orchestration.main import main_de_session
from insta_sender.orchestration.organisateur import (
    BilanTelephone,
    HorlogeSimulee,
    PosteSimule,
    ReglagesOrganisateur,
    organiser_jour,
    prochain_minuit,
    verifier_telephone,
)
from insta_sender.perception.ecran_reels import CATALOGUE_REELS_750X1334
from insta_sender.persistance.affectations import Affectation
from insta_sender.persistance.depot import DepotFichiers
from insta_sender.persistance.journees import RegistreJournees, SessionDuJour
from insta_sender.scenario.niches import charger_niches
from insta_sender.scenario.restriction import charger_regles_restreintes
from insta_sender.scenario.schema import ReglesWarmup
from insta_sender.transport.appareil import Appareil, session_appareil
from insta_sender.transport.consommation import ConsommationAgence
from insta_sender.transport.modeles import Controle

_journal = journal("interface.organisation")

ETIQUETTE = "organisateur"
"""Le nom sous lequel les sessions sont declarees, lisible par l'equipe au tableau de bord."""
RESERVE_FERMETURE = 100.0
"""Credits au-dessus du plafond du jour, gardes pour fermer Instagram en fin de session :
une action et deux captures, 22 credits, avec de la marge."""
PLAFOND_PAR_DEFAUT = 6000.0
"""Credits d'un telephone par jour : le forfait d'un iPhone chez ALI, environ 6000."""


class TelephonePasPret(RuntimeError):
    """Le telephone n'est pas sur un ecran d'ou la session peut partir."""


class HorlogeReelle:
    """L'heure du systeme, et une vraie attente."""

    def maintenant(self) -> datetime:
        """L'instant present, en UTC."""
        return datetime.now(UTC)

    def attendre(self, secondes: float) -> None:
        """Dort."""
        time.sleep(max(0.0, secondes))


class HorlogeAcceleree:
    """Pour un essai : le temps reel passe, mais les attentes entre sessions sont sautees.

    Une session reelle dure sa vraie duree (l'executant dort pour de vrai) ; l'attente
    jusqu'a la suivante, elle, avance l'heure sans dormir. Une journee d'un compte,
    une vingtaine de minutes de sessions, se joue donc en une vingtaine de minutes.
    """

    def __init__(self, depart: datetime) -> None:
        if depart.tzinfo is None:
            raise ValueError("l'heure de depart doit porter son fuseau")
        self._depart = depart
        self._origine = time.monotonic()
        self._saut_s = 0.0

    def maintenant(self) -> datetime:
        """Le depart, plus le temps reel ecoule, plus les attentes sautees."""
        ecoule = time.monotonic() - self._origine + self._saut_s
        return self._depart + timedelta(seconds=ecoule)

    def attendre(self, secondes: float) -> None:
        """Saute l'attente, sans dormir."""
        self._saut_s += max(0.0, secondes)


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
        executant.medias_publication, executant.legendes_publication = medias_pour_executant(
            ouverte
        )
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
        except Exception:
            return None

    def credits_agence(self) -> ConsommationAgence | None:
        """Les credits de l'agence selon la plateforme ; None si elle ne les donne pas."""
        lire = getattr(self._appareil, "consommation_agence", None)
        if not callable(lire):
            return None
        try:
            agence = lire()
        except Exception:
            return None
        return agence if isinstance(agence, ConsommationAgence) else None

    def deposer_media(self, chemin: Path) -> str:
        """Depose le fichier dans la galerie et attend sa livraison (50 credits)."""
        return self._appareil.envoyer_media(chemin).reference

    def retirer_media(self, reference: str) -> None:
        """Retire de la galerie un fichier que nous y avons depose."""
        self._appareil.retirer_media(reference)


def organiser(
    contexte: Contexte,
    telephone: str,
    a_blanc: bool = False,
    depuis: str | None = None,
    plafond_credits: float | None = PLAFOND_PAR_DEFAUT,
    jours: int = 1,
    accelere: bool = False,
) -> dict[str, Any]:
    """Joue la journee des comptes du telephone ; a blanc, sur une copie, en un instant.

    `depuis` (HH:MM, a blanc ou accelere) fait partir la journee de cette heure, au
    lieu de maintenant. `accelere` (reel seulement, un jour) joue les sessions pour de
    vrai mais saute les attentes entre elles : pour un essai.

    Raises:
        ErreurOperation: `affectation.inconnue` si le telephone ne porte aucun compte ;
            `argument` pour une heure ou un nombre de jours impropre ; `non_ecrit` si
            le mode reel trouve plusieurs comptes sur le telephone.
    """
    affectations = registre_affectations(contexte).du_telephone(telephone)
    if not affectations:
        raise ErreurOperation(
            "affectation.inconnue", f"aucun compte affecte au telephone {telephone!r}"
        )
    try:
        verifier_telephone(affectations)
    except ValueError as erreur:
        raise ErreurOperation("argument", str(erreur)) from None
    if jours < 0 or (jours == 0 and (a_blanc or accelere)):
        raise ErreurOperation(
            "argument", "--jours : au moins 1 ; 0 (sans fin) seulement en reel, sans --accelere"
        )
    regles = charger_regles_restreintes(contexte.parametres.regles)
    fichier_niches = contexte.parametres.fichier_niches
    reglages = ReglagesOrganisateur(
        plafond_credits=plafond_credits,
        plafond_agence=contexte.parametres.plafond_agence,
        lexique=charger_niches(fichier_niches) if fichier_niches.exists() else None,
    )
    if a_blanc:
        if accelere:
            raise ErreurOperation("argument", "--accelere ne sert qu'en reel")
        return _a_blanc(contexte, regles, affectations, reglages, depuis, jours)
    if depuis is not None and not accelere:
        raise ErreurOperation("argument", "--depuis ne sert qu'a blanc ou avec --accelere")
    if accelere and jours != 1:
        raise ErreurOperation("argument", "--accelere joue une seule journee")
    if len(affectations) > 1:
        raise ErreurOperation(
            "non_ecrit",
            f"{len(affectations)} comptes sur {telephone} : le changement de compte n'est"
            " pas encore ecrit (phase C, conception/changement_de_compte.md)",
        )
    horloge: HorlogeReelle | HorlogeAcceleree = (
        HorlogeAcceleree(_depart(affectations[0], depuis)) if accelere else HorlogeReelle()
    )
    return _reel(contexte, regles, affectations, reglages, jours, horloge)


def _chaine_de_contenu(contexte: Contexte, regles: ReglesWarmup) -> dict[str, Any]:
    """La bibliotheque, son registre et la moulinette, si la journee peut publier.

    Rien sans `INSTA_BIBLIOTHEQUE`, ni sans `INSTA_PUBLIER` ou l'essai a blanc : un
    depot coute 50 credits, et l'executant refuserait d'ouvrir la creation.
    """
    parametres = contexte.parametres
    if parametres.bibliotheque is None or regles.publication is None:
        return {}
    if not (parametres.publier or parametres.publication_a_blanc):
        return {}
    try:
        bibliotheque = lire_bibliotheque(parametres.bibliotheque, regles.publication.types)
    except (OSError, ErreurBibliotheque) as erreur:
        raise ErreurOperation("argument", f"bibliotheque illisible : {erreur}") from erreur
    source = SourceBibliotheque(
        bibliotheque,
        RegistreFichier(parametres.dossier_donnees / "registre_derivation.json"),
        MoulinetteMinimale(parametres.dossier_donnees / "medias"),
        regles.publication.sources,
    )
    return {"source": source, "publicateur": PublicateurExecutant()}


def _depart(affectation: Affectation, depuis: str | None) -> datetime:
    """Maintenant, dans le fuseau du telephone, ou aujourd'hui a l'heure `depuis`."""
    depart = datetime.now(affectation.zone)
    if depuis is None:
        return depart
    try:
        heure = datetime.strptime(depuis, "%H:%M")
    except ValueError:
        raise ErreurOperation("argument", f"--depuis : HH:MM, pas {depuis!r}") from None
    return depart.replace(hour=heure.hour, minute=heure.minute, second=0, microsecond=0)


def _a_blanc(
    contexte: Contexte,
    regles: ReglesWarmup,
    affectations: list[Affectation],
    reglages: ReglagesOrganisateur,
    depuis: str | None,
    jours: int,
) -> dict[str, Any]:
    """La journee sur une copie : depot et journaux recopies dans un dossier jetable."""
    horloge = HorlogeSimulee(_depart(affectations[0], depuis))
    reelles = RegistreJournees(contexte.parametres.dossier_journees)
    with tempfile.TemporaryDirectory(prefix="insta_a_blanc_") as dossier:
        depot = DepotFichiers(Path(dossier) / "comptes")
        journees = RegistreJournees(Path(dossier) / "journees")
        for affectation in affectations:
            etat = contexte.depot.charger(affectation.compte)
            if etat is not None:
                depot.enregistrer(etat)
            source = reelles.dossier / affectation.compte
            if source.is_dir():
                shutil.copytree(source, journees.dossier / affectation.compte)
        poste = PosteSimule(horloge, reglages.credits_par_minute)
        rendus = []
        for rang in range(jours):
            if rang:
                maintenant = horloge.maintenant()
                horloge.attendre((prochain_minuit(maintenant) - maintenant).total_seconds())
                poste.credits = 0.0
            bilan = organiser_jour(
                regles, depot, journees, affectations, poste, horloge, reglages
            )
            rendus.append(_rendre(bilan, journees, affectations))
    return {"mode": "a_blanc", "telephone": affectations[0].telephone, "jours": rendus}


def _reel(
    contexte: Contexte,
    regles: ReglesWarmup,
    affectations: list[Affectation],
    reglages: ReglagesOrganisateur,
    jours: int,
    horloge: HorlogeReelle | HorlogeAcceleree,
) -> dict[str, Any]:
    """Les journees sur le telephone, a l'heure reelle ; la plateforme rouverte chaque jour.

    La chaine de contenu n'est branchee qu'ici : a blanc, la journee simulee
    « publierait » dans le vrai registre de derivation.
    """
    reglages = replace(reglages, **_chaine_de_contenu(contexte, regles))
    journees = RegistreJournees(contexte.parametres.dossier_journees)
    config = charger_config_gestes()
    parametres = contexte.parametres
    if reglages.plafond_credits is not None:
        # La butee de la plateforme laisse de quoi fermer Instagram : une session plus
        # chere que son estimation ne doit pas le laisser ouvert (sonde du 2026-11-15).
        parametres = parametres.model_copy(
            update={"aliremote_plafond_credits": reglages.plafond_credits + RESERVE_FERMETURE}
        )
    rendus: list[dict[str, Any]] = []
    # jours == 0 : sans fin, jour apres jour, pour le service systemd du serveur
    # (2026-11-15) ; on ne garde que les sept derniers bilans.
    for rang in itertools.count() if jours == 0 else range(jours):
        if rang:
            rendus = rendus[-6:]
            maintenant = horloge.maintenant().astimezone(affectations[0].zone)
            horloge.attendre((prochain_minuit(maintenant) - maintenant).total_seconds())
        plateforme = plateforme_depuis(parametres)
        try:
            telephone = affectations[0].telephone
            poste = PosteAppareil(
                plateforme.appareil(telephone),
                config,
                dossier_echecs=contexte.parametres.dossier_donnees / "echecs" / telephone,
                partager_les_notes=contexte.parametres.partager_les_notes,
                publier=contexte.parametres.publier,
                publication_a_blanc=contexte.parametres.publication_a_blanc,
            )
            bilan = organiser_jour(
                regles, contexte.depot, journees, affectations, poste, horloge, reglages
            )
        finally:
            fermer = getattr(plateforme, "fermer", None)
            if callable(fermer):
                fermer()
        rendus.append(_rendre(bilan, journees, affectations))
    return {"mode": "reel", "telephone": affectations[0].telephone, "jours": rendus}


def _heure(minutes: float | None) -> str | None:
    if minutes is None:
        return None
    total = round(minutes)
    return f"{total // 60:02d}:{total % 60:02d}"


def _rendre(
    bilan: BilanTelephone, journees: RegistreJournees, affectations: list[Affectation]
) -> dict[str, Any]:
    """Le bilan du jour et les sessions de chaque compte, lisibles."""
    comptes: dict[str, Any] = {}
    for affectation in affectations:
        journal_jour = journees.charger(affectation.compte, bilan.jour)
        comptes[affectation.compte] = (
            None
            if journal_jour is None
            else {
                "numero": journal_jour.numero,
                "close": journal_jour.close,
                "sessions": [
                    {
                        "rang": s.index,
                        "creneau": s.creneau,
                        "debut": _heure(s.debut_minutes),
                        "debut_sur_telephone": _heure(s.debut_sur_telephone),
                        "duree_min": round(s.duree_minutes, 1),
                        "duree_jouee_min": (
                            None
                            if s.duree_jouee_minutes is None
                            else round(s.duree_jouee_minutes, 1)
                        ),
                        "statut": s.statut,
                        "detail": s.detail,
                    }
                    for s in journal_jour.sessions
                ],
            }
        )
    return {
        "jour": bilan.jour.isoformat(),
        "faites": len(bilan.faites),
        "manquees": bilan.manquees,
        "credits_estimes": round(bilan.credits_estimes),
        "arret": bilan.arret,
        "comptes": comptes,
    }
