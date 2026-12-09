"""Les telephones vus par l'API, le site et la ligne de commande.

Ecrit le 2026-11-10. Une seule implementation depuis le 2026-12-06 : le
**registre** (`RegistreAppareils`). Le serveur HTTP le garde ouvert, pour ce qui
doit survivre a une requete : le flux d'un telephone, partage entre tous les
onglets qui le regardent, et la session de controle prise depuis le site. La
ligne de commande en ouvre un le temps d'une commande (`registre_ponctuel`), qui
referme la plateforme en sortant. Auparavant, la ligne de commande avait ses
propres fonctions, copies de celles du registre.

Le navigateur ne parle jamais a la plateforme : c'est le serveur qui ouvre le
flux et relaie les images en MJPEG, si bien que la cle reste dans `.env`. Tout
passe par le contrat `Appareil`, et la page marche donc sur ALI, sur iRemotech
demain, et sur le rejeu du bac a sable.

**Credits.** Un flux ALI coute 20 credits par minute, regarde ou non. Il se
ferme quand plus personne ne le lit (`abandon_flux_s`), et chaque spectateur
est coupe au bout de `duree_max_flux_s`. Une session sans action est rendue au
bout de `inactivite_session_s`. L'arret du serveur ferme tout.

**Comptes reels.** On ne prend jamais la main a quelqu'un : si une personne ou
une automatisation tient le telephone, `appareil.controle_repris`.
"""

from __future__ import annotations

import itertools
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager, suppress
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, TypedDict

from insta_sender.configuration.journalisation import journal
from insta_sender.configuration.parametres import Parametres
from insta_sender.interface.operations import Contexte, ErreurOperation
from insta_sender.transport.appareil import Appareil, Plateforme, SourceTrames
from insta_sender.transport.capacites import CapacitesAppareil
from insta_sender.transport.erreurs import DiffusionCoupee
from insta_sender.transport.fabrique import ouvrir_plateforme
from insta_sender.transport.modeles import (
    Accuse,
    Capture,
    Controle,
    MediaEnvoye,
    MediaSurAppareil,
    Primitive,
)
from insta_sender.transport.suivi import SuiviComptes

_journal = journal("interface.appareils")

FRONTIERE = "image"
"""La frontiere du flux `multipart/x-mixed-replace` : une partie par image."""

TYPE_FLUX = f"multipart/x-mixed-replace; boundary={FRONTIERE}"

IPS_FLUX_SERVEUR = 5
"""Images par seconde demandees a la plateforme pour le flux que le site regarde.

Le registre relaie a 5 images par seconde au plus : en demander davantage a la
plateforme couterait des credits pour des images que personne ne verrait.
"""


# ---------------------------------------------------------------------------
# Plateforme et traductions
# ---------------------------------------------------------------------------


def plateforme_depuis(parametres: Parametres, *, ips_flux: int = 2) -> Plateforme:
    """La plateforme que `INSTA_PLATEFORME` designe, ouverte avec ses parametres.

    Le rejeu dessine un ecran synthetique, pour qu'on voie le flux et le
    controle bouger sans telephone.
    """
    if parametres.plateforme == "aliremote":
        cle = parametres.aliremote_cle.get_secret_value() if parametres.aliremote_cle else ""
        return ouvrir_plateforme(
            "aliremote",
            cle=cle,
            url=parametres.aliremote_url,
            plafond_credits=parametres.aliremote_plafond_credits,
            temps_reel=False,
            ips_flux=ips_flux,
        )
    if parametres.plateforme == "rejeu":
        return ouvrir_plateforme("rejeu", imiter="aliremote", appareils=2, dessin=True)
    return ouvrir_plateforme(parametres.plateforme)


def _fermer_plateforme(plateforme: Plateforme) -> None:
    with suppress(Exception):
        plateforme.fermer()


class AccuseDecrit(TypedDict):
    """L'accuse d'une primitive, tel que l'API le rend."""

    primitive: str
    confirme: bool
    effet_observe: bool | None
    donnees: dict[str, Any]


def decrire_accuse(accuse: Accuse) -> AccuseDecrit:
    """Ce que la plateforme a repondu, sans jamais pretendre que l'ecran a change."""
    return {
        "primitive": type(accuse.primitive).__name__,
        "confirme": accuse.confirme,
        "effet_observe": accuse.effet_observe,
        "donnees": accuse.donnees,
    }


class CapacitesDecrites(TypedDict):
    """Les capacites d'un telephone utiles a un ecran de pilotage."""

    largeur: int
    hauteur: int
    flux_ips: float
    pointeur_hz: int
    chemin_max_points: int
    duree_balayage_fixe_ms: int | None
    appui_tap_reglable: bool
    texte_max: int


def decrire_capacites(capacites: CapacitesAppareil) -> CapacitesDecrites:
    """Les capacites qui comptent pour un ecran de pilotage."""
    return {
        "largeur": capacites.largeur,
        "hauteur": capacites.hauteur,
        "flux_ips": capacites.flux_ips,
        "pointeur_hz": capacites.pointeur_hz,
        "chemin_max_points": capacites.chemin_max_points,
        "duree_balayage_fixe_ms": capacites.duree_balayage_fixe_ms,
        "appui_tap_reglable": capacites.appui_tap_reglable,
        "texte_max": capacites.texte_max,
    }


class ConsommationDecrite(TypedDict):
    """Les compteurs consommes du jour et l'instant de leur remise a zero."""

    compteurs: dict[str, float]
    remise_a_zero: str | None


class EtatPlateforme(TypedDict):
    """Un telephone tel que la plateforme le dit : etat, capacites, consommation."""

    identifiant: str
    en_ligne: bool
    diffuse: bool
    controle: str
    capacites: CapacitesDecrites
    consommation: ConsommationDecrite


def _decrire_etat(appareil: Appareil) -> EtatPlateforme:
    etat = appareil.etat()
    consommation = appareil.consommation()
    return {
        "identifiant": appareil.identifiant,
        "en_ligne": etat.en_ligne,
        "diffuse": etat.diffuse,
        "controle": etat.controle.value,
        "capacites": decrire_capacites(appareil.capacites),
        "consommation": {
            "compteurs": consommation.compteurs,
            "remise_a_zero": consommation.remise_a_zero,
        },
    }


def _refuser_si_tenu(appareil: Appareil) -> None:
    controle = appareil.etat().controle
    if controle in (Controle.PERSONNE, Controle.AUTOMATE):
        qui = "une personne" if controle is Controle.PERSONNE else "une automatisation"
        raise ErreurOperation(
            "appareil.controle_repris",
            f"{appareil.identifiant} est tenu par {qui} : on ne prend pas la main",
        )


# ---------------------------------------------------------------------------
# Descriptions et operations hors telephone
# ---------------------------------------------------------------------------


class MediaDepose(TypedDict):
    """Un media depose, tel que la liste le rend."""

    reference: str
    statut: str
    present: bool
    erreur: str | None


def decrire_media(media: MediaSurAppareil) -> MediaDepose:
    """Un media depose, tel que la liste le rend."""
    return {
        "reference": media.reference,
        "statut": media.statut,
        "present": media.present,
        "erreur": media.erreur,
    }


class DepotMedia(TypedDict):
    """Un depot dans la galerie : la reference a garder pour le retirer."""

    reference: str
    fichier: str
    octets: int


def decrire_depot(media: MediaEnvoye) -> DepotMedia:
    """Ce qu'un depot rend : la reference a garder pour le retirer."""
    return {"reference": media.reference, "fichier": media.nom_fichier, "octets": media.octets}


def _ouvrir_ali(contexte: Contexte) -> Plateforme:
    """ALI Remote, quelle que soit `INSTA_PLATEFORME` : ses chiffres sont ceux de l'agence,
    pas d'un telephone. Il faut la cle ALI."""
    cle = contexte.parametres.aliremote_cle
    if cle is None:
        raise ErreurOperation(
            "argument", "les stats viennent d'ALI Remote : il faut ALIREMOTE_APIKEY dans .env"
        )
    return ouvrir_plateforme(
        "aliremote", cle=cle.get_secret_value(), url=contexte.parametres.aliremote_url
    )


def _suivi_instagram(contexte: Contexte) -> tuple[Plateforme, SuiviComptes]:
    """La plateforme ALI ouverte et son suivi Instagram ; a fermer par l'appelant."""
    plateforme = _ouvrir_ali(contexte)
    suivi = plateforme.suivi_instagram()
    if suivi is None:
        plateforme.fermer()
        raise ErreurOperation("argument", f"{plateforme.nom} ne suit aucun compte Instagram")
    return plateforme, suivi


def stats_comptes(contexte: Contexte, fenetre: str = "7d") -> list[dict[str, Any]]:
    """Les comptes Instagram suivis par ALI : abonnes, vues, posts, sur la fenetre."""
    plateforme, suivi = _suivi_instagram(contexte)
    try:
        return [compte.vers_dict() for compte in suivi.comptes(fenetre)]
    except ValueError as erreur:
        raise ErreurOperation("argument", str(erreur)) from erreur
    finally:
        plateforme.fermer()


class PublicationsSuivies(TypedDict):
    """Les publications suivies par ALI, et si la liste a ete tronquee."""

    publications: list[dict[str, Any]]
    tronque: bool


def stats_publications(
    contexte: Contexte,
    pseudo: str | None = None,
    fenetre: str = "7d",
    tri: str = "newest",
    limite: int = 60,
) -> PublicationsSuivies:
    """Les posts et reels suivis par ALI, d'un compte (son pseudo) ou de tous."""
    plateforme, suivi = _suivi_instagram(contexte)
    try:
        compte: str | None = None
        if pseudo:
            pseudo = pseudo.removeprefix("@")
            compte = next(
                (c.identifiant for c in suivi.comptes(fenetre) if c.pseudo == pseudo), None
            )
            if compte is None:
                raise ErreurOperation("compte.inconnu", f"{pseudo} n'est pas suivi par ALI")
        publications, tronque = suivi.publications(
            compte=compte, fenetre=fenetre, tri=tri, limite=limite
        )
    except ValueError as erreur:
        raise ErreurOperation("argument", str(erreur)) from erreur
    finally:
        plateforme.fermer()
    return {"publications": [p.vers_dict() for p in publications], "tronque": tronque}


EXTENSIONS_DEPOSABLES = frozenset({".jpg", ".jpeg", ".png", ".heic", ".mp4", ".mov"})
OCTETS_DEPOSABLES_MAX = 200 * 1024 * 1024


def televerser_media(
    contexte: Contexte, nom: str, donnees: bytes, envoyer: Callable[[Path], DepotMedia]
) -> DepotMedia:
    """Le depot depuis le site : les octets recus, poses le temps de `envoyer`, puis effaces.

    Le nom ne garde que sa derniere composante ; son extension dit a ALI le type du media.
    """
    propre = Path(nom.replace("\\", "/")).name
    if not propre or Path(propre).suffix.lower() not in EXTENSIONS_DEPOSABLES:
        raise ErreurOperation(
            "argument",
            f"nom de fichier refuse : {nom!r} (extensions : "
            + ", ".join(sorted(EXTENSIONS_DEPOSABLES))
            + ")",
        )
    if not donnees:
        raise ErreurOperation("argument", "fichier vide")
    if len(donnees) > OCTETS_DEPOSABLES_MAX:
        raise ErreurOperation("argument", "fichier de plus de 200 Mo")
    dossier = contexte.parametres.dossier_donnees / "televersements"
    dossier.mkdir(parents=True, exist_ok=True)
    chemin = dossier / f"{time.time_ns()}_{propre}"
    chemin.write_bytes(donnees)
    try:
        return envoyer(chemin)
    finally:
        chemin.unlink(missing_ok=True)


# ---------------------------------------------------------------------------
# Registre : flux partages, sessions
# ---------------------------------------------------------------------------


@dataclass
class _Spectateur:
    vu_le: float


@dataclass
class _Telephone:
    appareil: Appareil
    etat_verrou: threading.Lock = field(default_factory=threading.Lock)
    action_verrou: threading.Lock = field(default_factory=threading.Lock)
    etiquette: str | None = None
    derniere_action: float = 0.0
    spectateurs: dict[int, _Spectateur] = field(default_factory=dict)
    flux_ouvert_le: float | None = None


class DescriptionTelephone(TypedDict):
    """Un telephone tel que la liste le rend."""

    identifiant: str
    nom: str
    plateforme: str
    en_ligne: bool
    diffuse: bool
    version_ios: str | None


class SessionServeur(TypedDict):
    """La session de controle prise depuis le serveur, et quand elle sera rendue."""

    etiquette: str
    rendue_dans_s: float


class FluxPartage(TypedDict):
    """Le flux partage d'un telephone : spectateurs, age, duree maximale."""

    spectateurs: int
    ouvert_depuis_s: float | None
    duree_max_s: float


class EtatTelephone(EtatPlateforme):
    """L'etat d'un telephone, avec la session et le flux que le serveur tient."""

    session: SessionServeur | None
    flux: FluxPartage


class MediaRetire(TypedDict):
    """Un media retire de la galerie."""

    reference: str
    retire: bool


class MainPrise(TypedDict):
    """La main prise sur un telephone, sous son etiquette."""

    identifiant: str
    etiquette: str | None


class MainRendue(TypedDict):
    """La main rendue, ou non si on ne la tenait pas."""

    identifiant: str
    rendue: bool


class RegistreAppareils:
    """Les telephones ouverts par un processus, leurs flux et leurs sessions.

    Le serveur le garde toute sa vie ; la ligne de commande le ferme apres chaque
    commande (`registre_ponctuel`).
    """

    def __init__(
        self,
        fabrique_plateforme: Callable[[], Plateforme],
        *,
        duree_max_flux_s: float = 600.0,
        abandon_flux_s: float = 10.0,
        inactivite_session_s: float = 120.0,
        ips: float = 5.0,
        horloge: Callable[[], float] = time.monotonic,
        attendre: Callable[[float], None] = time.sleep,
        nettoyage_auto: bool = True,
    ) -> None:
        self._fabrique = fabrique_plateforme
        self.duree_max_flux_s = duree_max_flux_s
        self.abandon_flux_s = abandon_flux_s
        self.inactivite_session_s = inactivite_session_s
        self._periode = 1.0 / ips
        self._horloge = horloge
        self._attendre = attendre
        self._nettoyage_auto = nettoyage_auto
        self._verrou = threading.Lock()
        self._telephones: dict[str, _Telephone] = {}
        self._plateforme: Plateforme | None = None
        self._jetons = itertools.count(1)
        self._arret = threading.Event()
        self._fil: threading.Thread | None = None

    # -- acces -----------------------------------------------------------------

    def plateforme(self) -> Plateforme:
        """La plateforme, construite a la premiere demande."""
        with self._verrou:
            if self._plateforme is None:
                self._plateforme = self._fabrique()
            return self._plateforme

    def _telephone(self, identifiant: str) -> _Telephone:
        plateforme = self.plateforme()
        with self._verrou:
            telephone = self._telephones.get(identifiant)
            if telephone is not None:
                return telephone
        appareil = plateforme.appareil(identifiant)
        with self._verrou:
            telephone = self._telephones.setdefault(appareil.identifiant, _Telephone(appareil))
            self._telephones.setdefault(identifiant, telephone)
            self._demarrer_nettoyage()
            return telephone

    def _demarrer_nettoyage(self) -> None:
        if self._nettoyage_auto and self._fil is None:
            self._fil = threading.Thread(
                target=self._nettoyer_en_boucle, name="nettoyage-appareils", daemon=True
            )
            self._fil.start()

    def _nettoyer_en_boucle(self) -> None:
        while not self._arret.wait(2.0):
            try:
                self.nettoyer()
            except Exception:
                # Le fil ne doit jamais mourir : une panne se dit et la boucle continue.
                _journal.exception("appareil.nettoyage_echoue", appareil=None)

    # -- lecture ---------------------------------------------------------------

    def lister(self) -> list[DescriptionTelephone]:
        """Les telephones de la plateforme."""
        return [
            {
                "identifiant": d.identifiant,
                "nom": d.nom,
                "plateforme": d.plateforme,
                "en_ligne": d.etat.en_ligne,
                "diffuse": d.etat.diffuse,
                "version_ios": d.version_ios,
            }
            for d in self.plateforme().lister_appareils()
        ]

    def decrire(self, identifiant: str) -> EtatTelephone:
        """L'etat, la session prise depuis le serveur et le flux en cours."""
        telephone = self._telephone(identifiant)
        etat = _decrire_etat(telephone.appareil)
        maintenant = self._horloge()
        session: SessionServeur | None = None
        if telephone.etiquette is not None:
            reste = self.inactivite_session_s - (maintenant - telephone.derniere_action)
            session = {
                "etiquette": telephone.etiquette,
                "rendue_dans_s": max(0.0, round(reste, 1)),
            }
        flux: FluxPartage = {
            "spectateurs": len(telephone.spectateurs),
            "ouvert_depuis_s": None
            if telephone.flux_ouvert_le is None
            else round(maintenant - telephone.flux_ouvert_le, 1),
            "duree_max_s": self.duree_max_flux_s,
        }
        return {**etat, "session": session, "flux": flux}

    def capturer(self, identifiant: str) -> Capture:
        """Une capture a l'instant ; 10 credits chez ALI."""
        return self._telephone(identifiant).appareil.capture()

    # -- medias de la galerie (2026-12-02) -------------------------------------

    def lister_medias(self, identifiant: str) -> list[MediaDepose]:
        """Les fichiers que nous avons deposes, du plus recent au plus ancien."""
        return [decrire_media(m) for m in self._telephone(identifiant).appareil.lister_medias()]

    def envoyer_media(self, identifiant: str, chemin: Path) -> DepotMedia:
        """Depose un fichier et attend sa livraison (50 credits chez ALI, des minutes)."""
        if not chemin.is_file():
            raise ErreurOperation("argument", f"fichier introuvable : {chemin}")
        media = self._telephone(identifiant).appareil.envoyer_media(chemin)
        _journal.info("appareil.media_envoye", appareil=identifiant, reference=media.reference)
        return decrire_depot(media)

    def retirer_media(self, identifiant: str, reference: str) -> MediaRetire:
        """Retire de la galerie un fichier que nous y avons depose ; attend la confirmation."""
        self._telephone(identifiant).appareil.retirer_media(reference)
        _journal.info("appareil.media_retire", appareil=identifiant, reference=reference)
        return {"reference": reference, "retire": True}

    # -- session et actions ----------------------------------------------------

    def prendre(self, identifiant: str, etiquette: str) -> MainPrise:
        """Prend la main sous `etiquette` ; idempotent si on la tient deja."""
        telephone = self._telephone(identifiant)
        with telephone.etat_verrou:
            if telephone.etiquette is None:
                _refuser_si_tenu(telephone.appareil)
                telephone.appareil.ouvrir(etiquette)
                telephone.etiquette = etiquette
                _journal.info(
                    "appareil.session_prise", appareil=identifiant, etiquette=etiquette
                )
            telephone.derniere_action = self._horloge()
        return {"identifiant": telephone.appareil.identifiant, "etiquette": telephone.etiquette}

    def rendre(self, identifiant: str) -> MainRendue:
        """Rend la main ; sans effet si on ne la tenait pas."""
        with self._verrou:
            telephone = self._telephones.get(identifiant)
        if telephone is None:
            return {"identifiant": identifiant, "rendue": False}
        with telephone.etat_verrou:
            rendue = self._rendre(telephone)
        return {"identifiant": telephone.appareil.identifiant, "rendue": rendue}

    def _rendre(self, telephone: _Telephone) -> bool:
        """A appeler sous `etat_verrou`. Rouvre le flux si quelqu'un le regarde encore."""
        if telephone.etiquette is None:
            return False
        telephone.appareil.fermer()
        _journal.info("appareil.session_rendue", appareil=telephone.appareil.identifiant)
        telephone.etiquette = None
        if telephone.spectateurs:
            flux = telephone.appareil.flux()
            if flux is not None:
                flux.ouvrir()
                telephone.flux_ouvert_le = self._horloge()
        return True

    def executer(self, identifiant: str, primitive: Primitive) -> AccuseDecrit:
        """Joue une primitive dans la session prise ; une a la fois par telephone."""
        telephone = self._telephone(identifiant)
        if telephone.etiquette is None:
            raise ErreurOperation(
                "appareil.session_requise",
                f"prendre la main d'abord : POST /appareils/{identifiant}/session",
            )
        with telephone.action_verrou:
            accuse = telephone.appareil.executer(primitive)
            telephone.derniere_action = self._horloge()
        _journal.info(
            "appareil.action",
            appareil=identifiant,
            etiquette=telephone.etiquette,
            primitive=repr(primitive),
        )
        return decrire_accuse(accuse)

    def executer_dans_une_session(
        self, identifiant: str, primitive: Primitive, etiquette: str
    ) -> AccuseDecrit:
        """Prend la main, joue une primitive et rend la main, quoi qu'il arrive.

        Pour la ligne de commande : une action isolee, jamais sur un telephone tenu.
        """
        self.prendre(identifiant, etiquette)
        try:
            return self.executer(identifiant, primitive)
        finally:
            self.rendre(identifiant)

    # -- flux --------------------------------------------------------------------

    def regarder(self, identifiant: str) -> Iterator[bytes]:
        """Ouvre le flux s'il ne l'est pas, et rend les parties MJPEG d'un spectateur."""
        telephone = self._telephone(identifiant)
        flux = telephone.appareil.flux()
        if flux is None:
            raise ErreurOperation(
                "appareil.sans_flux", f"{identifiant} ne fournit pas de flux d'images"
            )
        with telephone.etat_verrou:
            if not telephone.spectateurs:
                flux.ouvrir()
                telephone.flux_ouvert_le = self._horloge()
            jeton = next(self._jetons)
            telephone.spectateurs[jeton] = _Spectateur(self._horloge())
        return self._images(telephone, flux, jeton)

    def _images(self, telephone: _Telephone, flux: SourceTrames, jeton: int) -> Iterator[bytes]:
        debut = self._horloge()
        derniere: Capture | None = None
        try:
            while not self._arret.is_set():
                spectateur = telephone.spectateurs.get(jeton)
                maintenant = self._horloge()
                if spectateur is None or maintenant - debut >= self.duree_max_flux_s:
                    return
                spectateur.vu_le = maintenant
                try:
                    trame = flux.derniere_trame()
                except DiffusionCoupee as coupure:
                    _journal.warning(
                        "appareil.flux_coupe",
                        appareil=telephone.appareil.identifiant,
                        detail=coupure.message,
                    )
                    return
                if trame is not None and trame is not derniere and trame.donnees:
                    derniere = trame
                    yield (
                        (
                            f"--{FRONTIERE}\r\nContent-Type: image/jpeg\r\n"
                            f"Content-Length: {len(trame.donnees)}\r\n\r\n"
                        ).encode("ascii")
                        + trame.donnees
                        + b"\r\n"
                    )
                self._attendre(self._periode)
        finally:
            self._quitter(telephone, jeton)

    def _quitter(self, telephone: _Telephone, jeton: int) -> None:
        with telephone.etat_verrou:
            telephone.spectateurs.pop(jeton, None)
            if not telephone.spectateurs:
                self._fermer_flux(telephone)

    def _fermer_flux(self, telephone: _Telephone) -> None:
        """A appeler sous `etat_verrou`."""
        if telephone.flux_ouvert_le is None:
            return
        flux = telephone.appareil.flux()
        if flux is not None:
            try:
                flux.fermer()
            except Exception:
                _journal.warning(
                    "appareil.liberation_echouee",
                    appareil=telephone.appareil.identifiant,
                    quoi="flux",
                    exc_info=True,
                )
        telephone.flux_ouvert_le = None
        _journal.info("appareil.flux_ferme", appareil=telephone.appareil.identifiant)

    # -- nettoyage ---------------------------------------------------------------

    def nettoyer(self) -> None:
        """Evince les spectateurs partis, ferme les flux orphelins, rend les sessions oisives.

        Appelee toutes les deux secondes par un fil, et a la main par les tests.
        """
        maintenant = self._horloge()
        with self._verrou:
            telephones = {id(t): t for t in self._telephones.values()}.values()
        for telephone in telephones:
            try:
                with telephone.etat_verrou:
                    self._nettoyer_un(telephone, maintenant)
            except Exception:
                # Un telephone en panne ne bloque jamais le nettoyage des autres.
                _journal.exception(
                    "appareil.nettoyage_echoue", appareil=telephone.appareil.identifiant
                )

    def _nettoyer_un(self, telephone: _Telephone, maintenant: float) -> None:
        """A appeler sous `etat_verrou`."""
        partis = [
            jeton
            for jeton, spectateur in telephone.spectateurs.items()
            if maintenant - spectateur.vu_le > self.abandon_flux_s
        ]
        for jeton in partis:
            del telephone.spectateurs[jeton]
        if partis and not telephone.spectateurs:
            self._fermer_flux(telephone)
        oisive = maintenant - telephone.derniere_action > self.inactivite_session_s
        if telephone.etiquette is not None and oisive:
            self._rendre(telephone)

    def fermer(self) -> None:
        """Ferme tous les flux et rend toutes les sessions : l'arret du serveur."""
        self._arret.set()
        with self._verrou:
            telephones = {id(t): t for t in self._telephones.values()}.values()
            plateforme = self._plateforme
        for telephone in telephones:
            with telephone.etat_verrou:
                telephone.spectateurs.clear()
                self._fermer_flux(telephone)
                if telephone.etiquette is not None:
                    try:
                        telephone.appareil.fermer()
                    except Exception:
                        _journal.warning(
                            "appareil.liberation_echouee",
                            appareil=telephone.appareil.identifiant,
                            quoi="session_controle",
                            exc_info=True,
                        )
                    telephone.etiquette = None
        if plateforme is not None:
            _fermer_plateforme(plateforme)
        if self._fil is not None:
            self._fil.join(timeout=3)


@contextmanager
def registre_ponctuel(contexte: Contexte) -> Iterator[RegistreAppareils]:
    """Un registre le temps d'une commande : la plateforme ouverte, puis refermee.

    Sans fil de nettoyage : rien ne survit a la commande, `fermer` rend tout.
    """
    registre = RegistreAppareils(
        lambda: plateforme_depuis(contexte.parametres), nettoyage_auto=False
    )
    try:
        yield registre
    finally:
        registre.fermer()
