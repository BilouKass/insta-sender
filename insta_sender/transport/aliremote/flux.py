"""Le flux d'images d'ALI Remote : `WSS /devices/{id}/stream`.

Le serveur envoie une trame `ready`, puis une image JPEG par message binaire, au
plus 5 par seconde (2 par defaut). Un fil de lecture garde la derniere et
renvoie un `ack` apres chacune, pour que le boitier cadence au rythme reel. Le
serveur ferme a un plafond de duree en annoncant `reconnect: true` ; on se
reconnecte alors, trois fois au plus.

Chaque minute ouverte coute 20 credits : `fermer` est appele par la fermeture de
l'appareil, donc par `session_appareil`, meme en echec.

La connexion WebSocket est injectee (`FabriqueWS`) : les tests branchent une
fausse connexion, la production `websockets.sync`.
"""

from __future__ import annotations

import json
import math
import threading
import time
from collections.abc import Callable
from contextlib import suppress
from dataclasses import dataclass
from typing import Protocol

import structlog

from insta_sender.transport.aliremote.client import ClientAli
from insta_sender.transport.consommation import Poste
from insta_sender.transport.erreurs import DiffusionCoupee
from insta_sender.transport.modeles import Capture

_journal = structlog.get_logger(sous_systeme="transport.aliremote")


class ConnexionWS(Protocol):
    """Le peu qu'on demande a une connexion WebSocket synchrone."""

    def send(self, message: str) -> None:
        """Envoie un message texte."""
        ...

    def recv(self, timeout: float | None = None) -> str | bytes:
        """Attend le message suivant ; leve une exception a la fermeture."""
        ...

    def close(self) -> None:
        """Ferme la connexion ; debloque un `recv` en cours."""
        ...


FabriqueWS = Callable[[str, dict[str, str]], ConnexionWS]
"""Ouvre une connexion vers une adresse, avec des en-tetes de poignee de main."""


def connexion_websockets(url: str, entetes: dict[str, str]) -> ConnexionWS:
    """La connexion de production, par le client synchrone de `websockets`.

    `legacy=True` : depuis la version 17, `connect` attend d'etre employe en
    gestionnaire de contexte. Ici la connexion vit plus longtemps que l'appel, et
    c'est `FluxAli.fermer` ou `CanalLiveAli.fermer` qui la ferme ; c'est l'usage
    que la bibliotheque documente pour ce cas.
    """
    from websockets.sync.client import connect

    return connect(url, additional_headers=entetes, max_size=None, open_timeout=20, legacy=True)


@dataclass(frozen=True)
class ReglagesCanaux:
    """Les canaux temps reel d'un telephone ALI : flux d'images, controle live, horloge.

    Regroupes le 2026-12-09 : ils passaient un par un de la plateforme a l'appareil,
    puis au flux.
    """

    temps_reel: bool = False
    """Ouvrir le canal live a la prise de main, pour les gestes continus ; sinon, REST."""
    ips_flux: int = 2
    """Images par seconde du flux, 1 a 5 ; la minute coute le meme prix a 2 ou a 5."""
    fabrique_ws: FabriqueWS = connexion_websockets
    horloge: Callable[[], float] = time.monotonic
    delai_premiere_trame_s: float = 10.0
    pause_reconnexion_s: float = 1.0


class FluxAli:
    """La derniere image de l'ecran, tenue a jour par un fil de lecture."""

    def __init__(
        self,
        client: ClientAli,
        identifiant: str,
        largeur: int,
        hauteur: int,
        debiter: Callable[[Poste, float], None],
        reglages: ReglagesCanaux | None = None,
    ) -> None:
        reglages = reglages if reglages is not None else ReglagesCanaux()
        self._client = client
        self._identifiant = identifiant
        self._largeur = largeur
        self._hauteur = hauteur
        self._debiter = debiter
        self._ips = max(1, min(5, reglages.ips_flux))
        self._fabrique = reglages.fabrique_ws
        self._horloge = reglages.horloge
        self._delai = reglages.delai_premiere_trame_s
        self._pause = reglages.pause_reconnexion_s
        self._verrou = threading.Lock()
        self._arret = threading.Event()
        self._premiere = threading.Event()
        self._connexion: ConnexionWS | None = None
        self._fil: threading.Thread | None = None
        self._derniere: Capture | None = None
        self._trames = 0
        self._ouvert_le = 0.0
        self._perte: str | None = None
        """La cause, une fois le flux perdu sans retour ; None tant qu'il tient."""

    def ouvrir(self) -> None:
        """Ouvre le flux et attend la premiere image, `delai_premiere_trame_s` au plus."""
        if self._fil is not None:
            return
        self._arret.clear()
        self._premiere.clear()
        self._perte = None
        self._ouvert_le = self._horloge()
        self._connexion = self._connecter()
        self._fil = threading.Thread(target=self._lire, name="flux-aliremote", daemon=True)
        self._fil.start()
        self._premiere.wait(self._delai)

    def fermer(self) -> None:
        """Ferme le flux et decompte les minutes entamees. Sans effet s'il l'est deja."""
        if self._fil is None:
            return
        self._arret.set()
        if self._connexion is not None:
            with suppress(Exception):
                self._connexion.close()
        self._fil.join(timeout=5)
        minutes = math.ceil((self._horloge() - self._ouvert_le) / 60.0)
        self._debiter(Poste.MINUTE_FLUX, float(max(1, minutes)))
        with self._verrou:
            self._derniere = None
        self._fil = None
        self._connexion = None

    def derniere_trame(self) -> Capture | None:
        """L'image la plus recente, ou None si aucune n'est arrivee ou le flux est ferme.

        Leve `DiffusionCoupee` quand le flux est tombe sans pouvoir se reconnecter :
        servir la derniere image en silence ferait agir sur un ecran qui n'est plus.
        """
        if self._perte is not None:
            raise DiffusionCoupee(f"flux de {self._identifiant} perdu : {self._perte}")
        with self._verrou:
            return self._derniere

    @property
    def trames_recues(self) -> int:
        """Les images recues depuis la creation."""
        return self._trames

    def _connecter(self) -> ConnexionWS:
        chemin = f"/devices/{self._identifiant}/stream?fps={self._ips}"
        return self._fabrique(
            self._client.url_websocket(chemin), self._client.entetes_websocket
        )

    def _reconnecter(self) -> bool:
        """Trois tentatives espacees ; faux si aucune ne passe ou si l'on ferme."""
        for tentative in range(3):
            if self._arret.is_set():
                return False
            if self._connexion is not None:
                with suppress(Exception):
                    self._connexion.close()
            try:
                self._connexion = self._connecter()
            except Exception:
                if self._arret.wait(self._pause * (1 + tentative)):
                    return False
                continue
            return True
        return False

    def _lire(self) -> None:
        """Le fil : tient la derniere image a jour, et dit pourquoi s'il s'arrete."""
        try:
            self._lire_jusqu_a_la_fin()
        except Exception as erreur:
            self._perdre(f"{type(erreur).__name__} : {erreur}")

    def _perdre(self, cause: str) -> None:
        if self._arret.is_set():
            return
        self._perte = cause
        _journal.warning("aliremote.flux_perdu", appareil=self._identifiant, cause=cause)

    def _lire_jusqu_a_la_fin(self) -> None:
        while not self._arret.is_set():
            connexion = self._connexion
            if connexion is None:
                return
            try:
                message = connexion.recv()
            except Exception as erreur:
                if self._arret.is_set():
                    return
                if not self._reconnecter():
                    self._perdre(f"reconnexion impossible apres {type(erreur).__name__}")
                    return
                continue
            if isinstance(message, bytes):
                capture = Capture(message, self._largeur, self._hauteur, self._horloge())
                with self._verrou:
                    self._derniere = capture
                    self._trames += 1
                self._premiere.set()
                with suppress(Exception):
                    connexion.send(json.dumps({"type": "ack"}))
                continue
            try:
                trame = json.loads(message)
            except ValueError:
                continue
            if not isinstance(trame, dict):
                continue
            if trame.get("type") == "ready":
                ecran = trame.get("screen") or {}
                with suppress(AttributeError, TypeError, ValueError):
                    largeur = int(ecran.get("width", self._largeur))
                    hauteur = int(ecran.get("height", self._hauteur))
                    self._largeur, self._hauteur = largeur, hauteur
            elif (
                trame.get("type") == "closing"
                and trame.get("reconnect")
                and not self._reconnecter()
            ):
                self._perdre("reconnexion annoncee par le serveur impossible")
                return
