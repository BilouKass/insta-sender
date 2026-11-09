"""Le canal temps reel d'ALI Remote : une session live, `POST /devices/{id}/live`.

L'OpenAPI decrit un WebSocket de controle ou l'on envoie des trames `mouse`
(`buttons: 1` presse et deplace, `buttons: 0` releve) dans l'espace du flux. Le
jeton vit 60 secondes : un fil le renouvelle a `renew_after` et le renvoie en
`auth` sur la socket. Une minute de session coute 20 credits, payee d'avance.

Trois inconnues, a mesurer par le test reel sous `INSTA_ALIREMOTE_LIVE=1` :
la cadence que le canal accepte (30 Hz ici, valeur prudente), si iOS recoit nos
positions telles quelles, et si tous les telephones l'ont (`409 live_unavailable`
sinon, auquel cas l'appareil retombe sur le pilote REST).
"""

from __future__ import annotations

import json
import threading
from collections.abc import Callable
from contextlib import suppress
from datetime import UTC, datetime
from typing import Any

from insta_sender.transport.aliremote.client import ClientAli
from insta_sender.transport.aliremote.flux import ConnexionWS, FabriqueWS, connexion_websockets
from insta_sender.transport.consommation import Poste
from insta_sender.transport.erreurs import ControleRepris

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
    ) -> None:
        self._client = client
        self._identifiant = identifiant
        self._etiquette = etiquette[:64]
        self._debiter = debiter
        self._fabrique = fabrique_ws
        self._maintenant = maintenant
        self._verrou = threading.Lock()
        self._arret = threading.Event()
        self._fil: threading.Thread | None = None
        self._connexion: ConnexionWS | None = None
        self._session: str | None = None
        self._reference = ""
        self._adresse = ""
        self._renouveler_a = ""
        self._perdu = False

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
        self._authentifier(session["token"])
        self._arret.clear()
        self._fil = threading.Thread(
            target=self._renouveler, name="live-aliremote", daemon=True
        )
        self._fil.start()

    def deplacer(self, x: int, y: int, appuye: bool) -> None:
        """Place le pointeur, bouton tenu ou releve."""
        if self._perdu or self._connexion is None:
            raise ControleRepris("le controle du telephone a ete repris")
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
            raise ControleRepris("canal live ferme")
        with self._verrou:
            connexion.send(json.dumps(message))

    def _authentifier(self, jeton: str) -> None:
        self._envoyer({"type": "auth", "token": jeton})

    def _supprimer_session(self) -> None:
        if self._session is None:
            return
        with suppress(Exception):
            self._client.requete("DELETE", f"/devices/{self._identifiant}/live/{self._session}")
        self._session = None

    def _secondes_avant_renouvellement(self) -> float:
        try:
            echeance = datetime.fromisoformat(self._renouveler_a.replace("Z", "+00:00"))
        except ValueError:
            return 25.0
        # Un jeton vit 60 s : une echeance plus lointaine est une horloge fausse.
        return min(60.0, max(1.0, (echeance - self._maintenant()).total_seconds()))

    def _renouveler(self) -> None:
        while not self._arret.wait(self._secondes_avant_renouvellement()):
            try:
                session = self._client.requete(
                    "POST",
                    f"/devices/{self._identifiant}/live/{self._session}/renew",
                    json={},
                ).json()
            except Exception:
                self._perdu = True
                return
            self._debiter(Poste.REQUETE, 1.0)
            self._debiter(Poste.MINUTE_FLUX, 0.5)
            if not session.get("control"):
                self._perdu = True
                return
            self._renouveler_a = session["renew_after"]
            adresse = session.get("control_url") or self._adresse
            if adresse != self._adresse:
                # Le telephone a change de boitier : nouvelle socket, nouveau jeton.
                ancienne = self._connexion
                self._adresse = adresse
                self._connexion = self._fabrique(adresse, {})
                if ancienne is not None:
                    with suppress(Exception):
                        ancienne.close()
            with suppress(Exception):
                self._authentifier(session["token"])
