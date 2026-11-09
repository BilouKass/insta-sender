"""Le client REST d'ALI Remote : une cle, des appels, des erreurs a code stable.

Tout appel passe par `ClientAli.requete`. Il pose la cle en en-tete (jamais dans
l'adresse, qui finit dans les journaux), traduit chaque document RFC 7807 vers
une erreur de `transport.erreurs`, et ne reprend lui-meme que deux cas que l'API
designe comme sans effet : `rate_limited` et `kernel_timeout` (« rien n'a ete
envoye au telephone »), une seule fois, apres le `Retry-After` annonce.

`device_not_provisioned_for_action` n'est jamais repris ici : l'API demande une
seule nouvelle tentative une minute plus tard, et c'est une decision de
l'executeur, pas du client. Le `X-Request-Id` de la reponse est garde dans le
message de chaque erreur : c'est ce que le support d'ALI demande.
"""

from __future__ import annotations

import time
import uuid
from collections.abc import Callable
from typing import Any

import httpx

from insta_sender.transport.erreurs import (
    AccesRefuse,
    AppareilHorsLigne,
    AppareilInconnu,
    AppareilSansReponse,
    ControleRepris,
    ErreurPlateforme,
    ForfaitEpuise,
    LimiteDebit,
    PrimitiveNonSupportee,
)

URL_DEFAUT = "https://api.aliremote.com/api/v1"

ERREURS: dict[str, type[ErreurPlateforme]] = {
    "device_offline": AppareilHorsLigne,
    "device_unprovisioned": AppareilHorsLigne,
    "device_blocked": AppareilHorsLigne,
    "device_in_use": ControleRepris,
    "rate_limited": LimiteDebit,
    "quota_exceeded": ForfaitEpuise,
    "credits_exhausted": ForfaitEpuise,
    "unauthorized": AccesRefuse,
    "forbidden": AccesRefuse,
    "scope_required": AccesRefuse,
    "key_unscoped": AccesRefuse,
    "key_orphaned": AccesRefuse,
    "agency_disabled": AccesRefuse,
    "device_not_found": AppareilInconnu,
    "invalid_action": PrimitiveNonSupportee,
    "kernel_timeout": AppareilSansReponse,
    "device_not_provisioned_for_action": AppareilSansReponse,
}
"""Code ALI vers notre erreur. Un code absent devient une `ErreurPlateforme`."""

REPRISES_SURES = {"rate_limited", "kernel_timeout"}
"""Les refus dont l'API garantit qu'ils n'ont rien fait au telephone."""


def traduire_probleme(reponse: httpx.Response) -> ErreurPlateforme:
    """Le document RFC 7807 d'une reponse en echec, vers notre erreur."""
    try:
        corps = reponse.json()
    except ValueError:
        corps = {}
    if not isinstance(corps, dict):
        corps = {}
    code = str(corps.get("code") or f"http_{reponse.status_code}")
    detail = str(corps.get("detail") or reponse.reason_phrase)
    requete = reponse.headers.get("X-Request-Id") or corps.get("request_id") or "?"
    reessayer: float | None = None
    if "Retry-After" in reponse.headers:
        try:
            reessayer = float(reponse.headers["Retry-After"])
        except ValueError:
            reessayer = None
    classe = ERREURS.get(code, ErreurPlateforme)
    return classe(
        f"{code} : {detail} (X-Request-Id {requete})",
        reessayer_dans_s=reessayer,
        code_plateforme=code,
    )


class ClientAli:
    """Un client synchrone, une cle, une base d'URL."""

    def __init__(
        self,
        cle: str,
        url: str = URL_DEFAUT,
        transport: httpx.BaseTransport | None = None,
        attendre: Callable[[float], None] = time.sleep,
        delai_s: float = 40.0,
    ) -> None:
        if not cle:
            raise AccesRefuse(
                "aucune cle ALI Remote : renseigner INSTA_ALIREMOTE_CLE dans .env"
            )
        self._cle = cle
        self.url = url.rstrip("/")
        self.attendre = attendre
        self._http = httpx.Client(
            base_url=self.url,
            headers={"Authorization": f"Bearer {cle}"},
            timeout=delai_s,
            transport=transport,
        )
        self._stockage = httpx.Client(timeout=delai_s * 3, transport=transport)

    @property
    def entetes_websocket(self) -> dict[str, str]:
        """L'en-tete d'authentification, a poser sur la poignee de main WebSocket."""
        return {"Authorization": f"Bearer {self._cle}"}

    def url_websocket(self, chemin: str) -> str:
        """L'adresse `wss://` d'un chemin de l'API."""
        base = self.url.replace("https://", "wss://", 1).replace("http://", "ws://", 1)
        return base + chemin

    def requete(
        self,
        methode: str,
        chemin: str,
        *,
        json: Any = None,
        params: dict[str, Any] | None = None,
        idempotent: bool = False,
    ) -> httpx.Response:
        """Un appel ; leve l'erreur traduite si la plateforme refuse.

        `idempotent` pose une `Idempotency-Key`, la meme pour la reprise : une
        action rejouee renvoie la premiere reponse au lieu de toucher deux fois.
        """
        entetes = {"Idempotency-Key": uuid.uuid4().hex} if idempotent else {}
        for tentative in range(2):
            reponse = self._http.request(
                methode, chemin, json=json, params=params, headers=entetes
            )
            if reponse.status_code < 400:
                return reponse
            erreur = traduire_probleme(reponse)
            if tentative == 0 and erreur.code_plateforme in REPRISES_SURES:
                self.attendre(erreur.reessayer_dans_s or 1.0)
                continue
            raise erreur
        raise AssertionError("inatteignable")  # pragma: no cover

    def lire(self, chemin: str, params: dict[str, Any] | None = None) -> Any:
        """Un GET dont on veut le JSON."""
        return self.requete("GET", chemin, params=params).json()

    def deposer(self, url: str, donnees: bytes, type_mime: str) -> None:
        """Un PUT direct vers le stockage, sans la cle : l'URL est deja signee."""
        reponse = self._stockage.put(url, content=donnees, headers={"Content-Type": type_mime})
        if reponse.status_code >= 400:
            raise ErreurPlateforme(
                f"depot refuse par le stockage : HTTP {reponse.status_code}",
                code_plateforme="upload_failed",
            )

    def fermer(self) -> None:
        """Ferme les connexions HTTP."""
        self._http.close()
        self._stockage.close()
