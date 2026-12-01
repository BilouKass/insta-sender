"""Un faux serveur ALI Remote, en memoire, pour tester l'adaptateur sans telephone.

Il repond par `httpx.MockTransport` aux chemins que l'adaptateur emploie, dans
les formes de l'OpenAPI v1 (`documentation/reference/aliremoteapiv1.json`) :
`Device`, `ActionResult`, `Usage`, documents RFC 7807, sessions de controle et
sessions live. Il decompte les credits au prix de `GET /usage`, ce qui laisse la
suite de contrat verifier qu'une action est bien payee et qu'un refus ne l'est
pas. `fabrique_ws` lui donne de fausses connexions WebSocket pour le flux et le
canal live. On peut lui injecter une panne par route.
"""

from __future__ import annotations

import json
import queue
import re
from dataclasses import dataclass, field
from typing import Any

import httpx

CLE = "ali_live_simule_secret"
JPEG = b"\xff\xd8\xff\xe0capture simulee\xff\xd9"
GESTES = {"swipe", "drag", "hold_drag", "swipe_direction", "scroll"}
ACTIONS = GESTES | {
    "tap",
    "long_press",
    "text",
    "press",
    "open_url",
    "app_launch",
    "calibrate",
    "recast",
    "app_close",
}


@dataclass
class TelephoneSimule:
    """Un iPhone du faux parc."""

    public_id: str
    name: str
    status: str = "online"
    casting: bool = True
    largeur: int = 750
    hauteur: int = 1334
    detenteur: str = "free"
    """`free`, `person` ou `automation`, comme `held_by`."""
    nous: bool = False
    live_disponible: bool = True

    def vers_json(self) -> dict[str, Any]:
        """Le schema `Device` de l'OpenAPI."""
        return {
            "public_id": self.public_id,
            "name": self.name,
            "inventory_id": None,
            "status": self.status,
            "casting": self.casting,
            "screen": {"width": self.largeur, "height": self.hauteur},
            "ios_version": "26.1",
            "group_ids": [],
            "region": None,
            "box": {"version": "1.0.0-simule"},
        }


@dataclass
class Panne:
    """Une reponse en echec a servir a la place de la vraie, `fois` fois."""

    methode: str
    suffixe: str
    statut: int
    code: str
    retry_after: float | None = None
    fois: int = 1
    coupure: type[httpx.TransportError] | None = None
    """Si posee, la requete ne recoit aucune reponse : cette exception est levee."""


class FausseConnexion:
    """Une connexion WebSocket : une file de messages a recevoir, la liste des envoyes."""

    def __init__(self, url: str, entetes: dict[str, str], messages: list[str | bytes]) -> None:
        self.url = url
        self.entetes = entetes
        self.envoyes: list[str] = []
        self.fermee = False
        self._file: queue.Queue[str | bytes | None] = queue.Queue()
        for message in messages:
            self._file.put(message)

    def pousser(self, message: str | bytes) -> None:
        """Fait arriver un message du serveur."""
        self._file.put(message)

    def send(self, message: str) -> None:
        if self.fermee:
            raise ConnectionError("connexion fermee")
        self.envoyes.append(message)

    def recv(self, timeout: float | None = None) -> str | bytes:
        message = self._file.get(timeout=timeout)
        if message is None:
            raise ConnectionError("connexion fermee")
        return message

    def close(self) -> None:
        if not self.fermee:
            self.fermee = True
            self._file.put(None)

    def messages_envoyes(self) -> list[dict[str, Any]]:
        """Les messages envoyes, decodes."""
        return [json.loads(message) for message in self.envoyes]


@dataclass
class ServeurAli:
    """Le faux parc et ce qu'il a vu passer."""

    telephones: dict[str, TelephoneSimule] = field(
        default_factory=lambda: {"ph_simule_01": TelephoneSimule("ph_simule_01", "1953")}
    )
    prix: dict[str, int] = field(
        default_factory=lambda: {
            "requests": 1,
            "management": 1,
            "actions": 2,
            "snapshots": 10,
            "uploads": 50,
            "stream_minutes": 20,
        }
    )
    taille_page: int = 50
    statut_actions: int = 200
    requetes: list[httpx.Request] = field(default_factory=list)
    actions: list[dict[str, Any]] = field(default_factory=list)
    pannes: list[Panne] = field(default_factory=list)
    connexions: list[FausseConnexion] = field(default_factory=list)
    depenses: dict[str, dict[str, dict[str, int]]] = field(default_factory=dict)
    sessions_live: dict[str, str] = field(default_factory=dict)
    renouvellement: dict[str, Any] = field(default_factory=dict)
    """Champs a imposer a la reponse d'un renouvellement live ; None retire le champ."""
    ws_refusees: set[str] = field(default_factory=set)
    """Adresses WebSocket dont la poignee de main echoue."""
    medias: dict[str, str] = field(default_factory=dict)
    """Les medias envoyes, par `asset_id`, et leur statut de livraison."""
    echecs_de_livraison: int = 0
    """Combien de lectures d'une livraison rendent `failed` avant `delivered` (le
    2026-11-30, ALI a rendu `failed` sur des envois qu'il revérifiait encore)."""
    statut_retrait: str = "removed"
    """Ou aboutit un retrait : `removed`, `removing` (bloque) ou `delivered` (non confirme)."""
    credits_autres_cles: int = 0
    """Les credits du jour depenses par l'agence hors de notre cle (les assistantes)."""
    comptes_instagram: list[dict[str, Any]] = field(default_factory=list)
    """Les comptes du suivi Instagram, au schema `InstagramAccount`."""
    posts_instagram: list[dict[str, Any]] = field(default_factory=list)
    """Leurs posts et reels, au schema `InstagramPost`."""

    # -- branchements ----------------------------------------------------------

    def transport(self) -> httpx.MockTransport:
        """Le transport a donner a `httpx.Client`."""
        return httpx.MockTransport(self.repondre)

    def fabrique_ws(self, url: str, entetes: dict[str, str]) -> FausseConnexion:
        """Une fausse connexion : flux (ready puis une image) ou controle live."""
        if url in self.ws_refusees:
            raise ConnectionRefusedError(f"poignee de main refusee : {url}")
        if "/stream" in url:
            ready = json.dumps(
                {"type": "ready", "device": "ph", "screen": {"width": 750, "height": 1334}}
            )
            messages: list[str | bytes] = [ready, JPEG]
        else:
            messages = [json.dumps({"type": "connected"})]
        connexion = FausseConnexion(url, entetes, messages)
        self.connexions.append(connexion)
        return connexion

    def injecter(self, panne: Panne) -> None:
        """Ajoute une panne a servir."""
        self.pannes.append(panne)

    def credits(self, public_id: str) -> int:
        """Credits depenses sur ce telephone."""
        return sum(d["credits"] for d in self.depenses.get(public_id, {}).values())

    # -- le serveur ------------------------------------------------------------

    def _depenser(self, public_id: str, nature: str, unites: int = 1) -> None:
        par_nature = self.depenses.setdefault(public_id, {})
        ligne = par_nature.setdefault(nature, {"count": 0, "credits": 0})
        ligne["count"] += unites
        ligne["credits"] += unites * self.prix[nature]

    @staticmethod
    def _probleme(
        statut: int, code: str, detail: str = "", retry_after: float | None = None
    ) -> httpx.Response:
        entetes = {"X-Request-Id": "req_simule"}
        if retry_after is not None:
            entetes["Retry-After"] = str(retry_after)
        corps = {
            "status": statut,
            "code": code,
            "detail": detail or code,
            "request_id": "req_simule",
        }
        return httpx.Response(statut, json=corps, headers=entetes)

    def repondre(self, requete: httpx.Request) -> httpx.Response:
        """Le routage du faux serveur."""
        self.requetes.append(requete)
        if requete.url.host == "stockage.simule":
            return httpx.Response(200)
        if requete.headers.get("Authorization") != f"Bearer {CLE}":
            return self._probleme(401, "unauthorized")
        chemin = requete.url.path.removeprefix("/api/v1")
        for panne in self.pannes:
            if (
                panne.fois > 0
                and requete.method == panne.methode
                and chemin.endswith(panne.suffixe)
            ):
                panne.fois -= 1
                if panne.coupure is not None:
                    raise panne.coupure("coupure simulee", request=requete)
                return self._probleme(panne.statut, panne.code, retry_after=panne.retry_after)
        if chemin == "/devices":
            return self._lister(requete)
        if chemin == "/usage":
            return self._usage()
        if chemin == "/instagram/accounts":
            return httpx.Response(
                200, json={"accounts": self.comptes_instagram, "allowance": {}, "devices": []}
            )
        if chemin == "/instagram/posts":
            return self._posts_instagram(requete)
        trouve = re.fullmatch(r"/devices/([^/]+)(/.*)?", chemin)
        if trouve is None:
            return self._probleme(404, "not_found")
        telephone = self.telephones.get(trouve.group(1))
        if telephone is None:
            return self._probleme(404, "device_not_found")
        return self._appareil(requete, telephone, trouve.group(2) or "")

    def _lister(self, requete: httpx.Request) -> httpx.Response:
        tous = sorted(self.telephones.values(), key=lambda t: t.public_id)
        debut = int(requete.url.params.get("cursor", "0"))
        page = tous[debut : debut + self.taille_page]
        suivant = debut + self.taille_page
        curseur = str(suivant) if suivant < len(tous) else None
        return httpx.Response(
            200, json={"devices": [t.vers_json() for t in page], "next_cursor": curseur}
        )

    def _posts_instagram(self, requete: httpx.Request) -> httpx.Response:
        params = requete.url.params
        if params.get("window", "7d") not in ("24h", "7d", "30d", "90d", "all"):
            return self._probleme(400, "invalid_request")
        posts = [
            p
            for p in self.posts_instagram
            if "account_id" not in params or p["account_id"] == params["account_id"]
        ]
        limite = int(params.get("limit", "60"))
        return httpx.Response(
            200,
            json={
                "posts": posts[:limite],
                "summary": {},
                "by_account": [],
                "truncated": len(posts) > limite,
            },
        )

    def _usage(self) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "credits": {"used": 0, "budget": 35_000, "remaining": 35_000},
                "included_credits": 6_000 * len(self.telephones) + 2_500,
                "agency_credits_used": sum(self.credits(t) for t in self.telephones)
                + self.credits_autres_cles,
                "price": dict(self.prix),
                "devices": self.depenses,
                "resets_at": "2026-11-10T00:00:00Z",
            },
        )

    def _appareil(
        self, requete: httpx.Request, telephone: TelephoneSimule, suite: str
    ) -> httpx.Response:
        methode = requete.method
        ident = telephone.public_id
        if suite == "" and methode == "GET":
            self._depenser(ident, "requests")
            return httpx.Response(200, json=telephone.vers_json())
        if suite == "/snapshot":
            self._depenser(ident, "snapshots")
            return httpx.Response(200, content=JPEG, headers={"Content-Type": "image/jpeg"})
        if suite == "/actions" and methode == "POST":
            return self._action(requete, telephone)
        if suite == "/control-session":
            return self._session(methode, telephone)
        if suite.startswith("/live"):
            return self._live(methode, telephone, suite)
        if suite.startswith("/media"):
            return self._media(methode, telephone, suite)
        return self._probleme(404, "not_found")

    def _action(self, requete: httpx.Request, telephone: TelephoneSimule) -> httpx.Response:
        if telephone.detenteur == "person":
            return self._probleme(409, "device_in_use")
        if not telephone.casting:
            return self._probleme(503, "device_offline")
        corps = json.loads(requete.content)
        if corps.get("type") not in ACTIONS:
            return self._probleme(400, "invalid_action")
        corps["_idempotence"] = requete.headers.get("Idempotency-Key")
        self.actions.append(corps)
        self._depenser(telephone.public_id, "actions", int(corps.get("times", 1)))
        reponse: dict[str, Any] = {"device_ack": self.statut_actions == 200}
        if corps["type"] in GESTES:
            reponse["effect_observed"] = False
        return httpx.Response(self.statut_actions, json=reponse)

    def _session(self, methode: str, telephone: TelephoneSimule) -> httpx.Response:
        if methode == "POST":
            if telephone.detenteur == "person":
                return self._probleme(409, "device_in_use")
            telephone.detenteur, telephone.nous = "automation", True
            self._depenser(telephone.public_id, "requests")
            return httpx.Response(200, json={"device": telephone.public_id, "label": "test"})
        if methode == "DELETE":
            if telephone.nous:
                telephone.detenteur, telephone.nous = "free", False
            return httpx.Response(200, json={"device": telephone.public_id, "released": True})
        self._depenser(telephone.public_id, "requests")
        return httpx.Response(
            200,
            json={
                "device": telephone.public_id,
                "held_by": telephone.detenteur,
                "name": None,
                "since": None,
                "yours": telephone.nous,
            },
        )

    def _live(self, methode: str, telephone: TelephoneSimule, suite: str) -> httpx.Response:
        if methode == "DELETE":
            self.sessions_live.pop(suite.split("/")[2], None)
            return httpx.Response(204)
        if not telephone.live_disponible:
            return self._probleme(409, "live_unavailable")
        session_id = "11111111-2222-3333-4444-555555555555"
        self.sessions_live[session_id] = telephone.public_id
        self._depenser(telephone.public_id, "stream_minutes")
        corps = self._corps_live(session_id, telephone)
        if suite != "/live":
            for cle, valeur in self.renouvellement.items():
                if valeur is None:
                    corps.pop(cle, None)
                else:
                    corps[cle] = valeur
        return httpx.Response(201 if suite == "/live" else 200, json=corps)

    @staticmethod
    def _corps_live(session_id: str, telephone: TelephoneSimule) -> dict[str, Any]:
        return {
            "session_id": session_id,
            "device": telephone.public_id,
            "device_ref": "ref_" + telephone.public_id,
            "token": "jeton_live",
            "expires_at": "2099-01-01T00:01:00Z",
            "renew_after": "2099-01-01T00:00:30Z",
            "paid_through": "2099-01-01T00:01:00Z",
            "stream_url": "wss://box.simule/stream",
            "audio_url": "wss://box.simule/audio",
            "control_url": "wss://box.simule/control",
            "control": True,
            "control_holder": None,
            "screen": {"width": telephone.largeur, "height": telephone.hauteur},
        }

    def _media(self, methode: str, telephone: TelephoneSimule, suite: str) -> httpx.Response:
        if suite == "/media" and methode == "POST":
            self._depenser(telephone.public_id, "uploads")
            rang = len(self.medias)
            reference = f"asset_simule_{rang}" if rang else "asset_simule"
            self.medias[reference] = "awaiting_upload"
            return httpx.Response(
                201,
                json={
                    "asset_id": reference,
                    "upload_url": f"https://stockage.simule/put/{reference}",
                    "upload_expires_at": "2099-01-01T00:15:00Z",
                    "status": "awaiting_upload",
                },
            )
        if suite == "/media" and methode == "GET":
            self._depenser(telephone.public_id, "requests")
            # La forme relevee sur le 1953 le 2026-11-30 : le media et sa livraison.
            livraisons = [
                {
                    "asset": {"id": ref, "filename": f"{ref}.jpg", "status": "ready"},
                    "delivery": {
                        "device": telephone.public_id,
                        "asset_id": ref,
                        "status": statut,
                        "album": None,
                        "error": None,
                        "error_code": None,
                        "updated_at": "2099-01-01T00:00:00Z",
                    },
                }
                for ref, statut in reversed(self.medias.items())
            ]
            return httpx.Response(
                200,
                json={"device": telephone.public_id, "items": livraisons, "next_cursor": None},
            )
        reference = suite.removeprefix("/media/").removesuffix("/complete")
        if suite.endswith("/complete"):
            self.medias[reference] = "delivered"
            return httpx.Response(202, json={"asset_id": reference, "status": "queued"})
        if methode == "DELETE":
            if self.medias.get(reference) in (None, "removed"):
                return self._probleme(404, "not_found")
            self.medias[reference] = self.statut_retrait
            return httpx.Response(202, json={"asset_id": reference, "status": "removing"})
        statut = self.medias.get(reference, "delivered")
        if statut == "delivered" and self.echecs_de_livraison > 0:
            self.echecs_de_livraison -= 1
            return httpx.Response(
                200,
                json={
                    "asset_id": reference,
                    "status": "failed",
                    "error": "This ran, but we could not confirm the result on the phone yet.",
                    "error_code": "unconfirmed",
                },
            )
        corps: dict[str, Any] = {"asset_id": reference, "status": statut}
        if statut == "delivered" and self.statut_retrait == "delivered":
            corps.update(error="removal not confirmed", error_code="removal_unconfirmed")
        return httpx.Response(200, json=corps)
