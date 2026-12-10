"""Le canal temps reel d'ALI Remote : une session live, `POST /devices/{id}/live`.

L'OpenAPI decrit un WebSocket de controle ou l'on envoie des trames `mouse`
(`buttons: 1` presse et deplace, `buttons: 0` releve) dans l'espace du flux. Le
jeton vit 60 secondes : un fil le renouvelle a `renew_after` et le renvoie en
`auth` sur la socket. Une minute de session coute 20 credits, payee d'avance.

Sonde du 2026-12-10 sur le 1953 (`api_aliremote_implementee.md`, section 8) : le canal
s'ouvre, un glisse lent est suivi fidelement, mais le pointeur voyage vers chaque
position a sa propre vitesse, si bien qu'un lancer (leve en mouvement) perd sa fin et
n'a pas d'elan. Restent inconnues : la cadence maximale (30 Hz ici, valeur prudente),
la vitesse propre du pointeur, et la disponibilite sur les autres telephones
(`409 live_unavailable` sinon, auquel cas l'appareil retombe sur le pilote REST).

Deux pertes se distinguent. `ControleRepris` : le renouvellement dit que quelqu'un
d'autre tient le telephone, on s'arrete. `CanalPerdu` : la connexion a lache
(renouvellement en echec, reponse mal formee, nouveau boitier injoignable, socket
morte a l'envoi) ; personne n'a pris la main, l'appelant peut retomber sur le REST.
Dans les deux cas le fil s'arrete, la socket est fermee et la cause est journalisee.
"""

from __future__ import annotations

import json
import threading
from collections.abc import Callable
from contextlib import suppress
from datetime import UTC, datetime
from typing import Any

import structlog

from insta_sender.transport.aliremote.client import ClientAli
from insta_sender.transport.aliremote.flux import ConnexionWS, FabriqueWS, connexion_websockets
from insta_sender.transport.consommation import Poste
from insta_sender.transport.erreurs import CanalPerdu, ControleRepris, ErreurPlateforme

_journal = structlog.get_logger(sous_systeme="transport.aliremote")

CADENCE_LIVE_HZ = 30
"""Messages par seconde que l'on s'autorise ; non publie par ALI [a sonder]."""


class CanalLiveAli:
    """Le pointeur de l'appareil, pilote position par position."""

    def __init__(
        self,
        client: ClientAli,
        identifiant: str,
        etiquette: str,
        debiter: Callable[[Poste, float], None],
        fabrique_ws: FabriqueWS = connexion_websockets,
        maintenant: Callable[[], datetime] = lambda: datetime.now(UTC),
        delai_min_s: float = 1.0,
    ) -> None:
        self._client = client
        self._identifiant = identifiant
        self._etiquette = etiquette[:64]
        self._debiter = debiter
        self._fabrique = fabrique_ws
        self._maintenant = maintenant
        self._delai_min_s = delai_min_s
        self._verrou = threading.Lock()
        self._arret = threading.Event()
        self._fil: threading.Thread | None = None
        self._connexion: ConnexionWS | None = None
        self._session: str | None = None
        self._reference = ""
        self._adresse = ""
        self._renouveler_a = ""
        self._perte: ErreurPlateforme | None = None
        """Pourquoi le canal ne sert plus, une fois perdu ; None tant qu'il tient."""

    @property
    def cadence_max_hz(self) -> int:
        """La cadence que l'on s'autorise sur ce canal."""
        return CADENCE_LIVE_HZ

    def ouvrir(self) -> None:
        """Ouvre une session live avec le controle ; leve si quelqu'un tient le telephone."""
        session = self._client.requete(
            "POST",
            f"/devices/{self._identifiant}/live",
            json={"control": True, "label": self._etiquette},
        ).json()
        self._session = session["session_id"]
        self._debiter(Poste.MINUTE_FLUX, 1.0)
        if not session.get("control") or not session.get("control_url"):
            detenteur = session.get("control_holder") or {}
            self._supprimer_session()
            raise ControleRepris(
                f"le telephone est tenu par {detenteur.get('name') or 'quelqu un'}"
            )
        self._reference = session["device_ref"]
        self._adresse = session["control_url"]
        self._renouveler_a = session["renew_after"]
        self._connexion = self._fabrique(self._adresse, {})
        self._perte = None
        self._authentifier(session["token"])
        self._arret.clear()
        self._fil = threading.Thread(
            target=self._renouveler, name="live-aliremote", daemon=True
        )
        self._fil.start()

    def deplacer(self, x: int, y: int, appuye: bool) -> None:
        """Place le pointeur, bouton tenu ou releve."""
        perte = self._perte
        if perte is not None:
            raise type(perte)(perte.message, code_plateforme=perte.code_plateforme)
        if self._connexion is None:
            raise CanalPerdu("canal live ferme")
        self._envoyer(
            {
                "type": "mouse",
                "device_id": self._reference,
                "data": {"x": x, "y": y, "buttons": 1 if appuye else 0},
            }
        )

    def fermer(self) -> None:
        """Arrete le renouvellement, ferme la socket et la session. Sans effet si deja fait."""
        self._arret.set()
        if self._fil is not None:
            self._fil.join(timeout=5)
            self._fil = None
        if self._connexion is not None:
            with suppress(Exception):
                self._connexion.close()
            self._connexion = None
        self._supprimer_session()

    def _envoyer(self, message: dict[str, Any]) -> None:
        connexion = self._connexion
        if connexion is None:
            raise CanalPerdu("canal live ferme")
        try:
            with self._verrou:
                connexion.send(json.dumps(message))
        except Exception as erreur:
            perte = CanalPerdu(f"envoi impossible sur le canal live : {type(erreur).__name__}")
            self._perdre(perte, erreur)
            raise perte from erreur

    def _authentifier(self, jeton: str) -> None:
        self._envoyer({"type": "auth", "token": jeton})

    def _supprimer_session(self) -> None:
        if self._session is None:
            return
        try:
            self._client.requete("DELETE", f"/devices/{self._identifiant}/live/{self._session}")
        except Exception:
            # La session live expire d'elle-meme ; on le dit, sans lever a la fermeture.
            _journal.warning(
                "aliremote.liberation_echouee",
                appareil=self._identifiant,
                quoi="session_live",
                exc_info=True,
            )
        self._session = None

    def _secondes_avant_renouvellement(self) -> float:
        try:
            echeance = datetime.fromisoformat(self._renouveler_a.replace("Z", "+00:00"))
        except ValueError:
            return 25.0
        # Un jeton vit 60 s : une echeance plus lointaine est une horloge fausse.
        restant = (echeance - self._maintenant()).total_seconds()
        return min(60.0, max(self._delai_min_s, restant))

    def _renouveler(self) -> None:
        """Le fil : renouvelle le jeton a chaque echeance, jusqu'a l'arret ou la perte."""
        while not self._arret.wait(self._secondes_avant_renouvellement()):
            try:
                self._renouveler_une_fois()
            except ErreurPlateforme as perte:
                self._perdre(perte, perte)
                return
            except Exception as erreur:
                self._perdre(
                    CanalPerdu(f"renouvellement live impossible : {type(erreur).__name__}"),
                    erreur,
                )
                return

    def _renouveler_une_fois(self) -> None:
        try:
            session = self._client.requete(
                "POST",
                f"/devices/{self._identifiant}/live/{self._session}/renew",
                json={},
            ).json()
        except ErreurPlateforme as erreur:
            if isinstance(erreur, ControleRepris):
                raise
            raise CanalPerdu(
                f"renouvellement live refuse : {erreur.message}",
                code_plateforme=erreur.code_plateforme,
            ) from erreur
        self._debiter(Poste.REQUETE, 1.0)
        self._debiter(Poste.MINUTE_FLUX, 0.5)
        if not session.get("control"):
            detenteur = session.get("control_holder") or {}
            raise ControleRepris(
                f"le telephone est tenu par {detenteur.get('name') or 'quelqu un'}"
            )
        renouveler_a = session["renew_after"]
        jeton = session["token"]
        adresse = session.get("control_url") or self._adresse
        if adresse != self._adresse:
            # Le telephone a change de boitier : nouvelle socket, nouveau jeton.
            ancienne = self._connexion
            self._connexion = self._fabrique(adresse, {})
            self._adresse = adresse
            if ancienne is not None:
                with suppress(Exception):
                    ancienne.close()
        self._renouveler_a = renouveler_a
        self._authentifier(jeton)

    def _perdre(self, perte: ErreurPlateforme, cause: BaseException) -> None:
        """Marque le canal perdu, ferme la socket, et le dit au journal."""
        if self._perte is not None:
            return
        self._perte = perte
        _journal.warning(
            "aliremote.live_perdu",
            appareil=self._identifiant,
            code=perte.code,
            cause=type(cause).__name__,
            detail=str(cause),
        )
        connexion = self._connexion
        if connexion is not None:
            with suppress(Exception):
                connexion.close()
