"""Le client REST d'ALI Remote : une cle, des appels, des erreurs a code stable.

Tout appel passe par `ClientAli.requete`. Il pose la cle en en-tete (jamais dans
l'adresse, qui finit dans les journaux), traduit chaque document RFC 7807 vers
une erreur de `transport.erreurs`, et ne reprend lui-meme que deux cas que l'API
designe comme sans effet : `rate_limited` et `kernel_timeout` (« rien n'a ete
envoye au telephone »), une seule fois, apres le `Retry-After` annonce s'il ne
depasse pas une minute.

Une coupure reseau (aucune reponse) n'est reprise qu'une fois, et seulement sur
une lecture ou un appel idempotent, avec la meme `Idempotency-Key` : l'API rend
alors la premiere reponse sans toucher deux fois le telephone. Sinon elle remonte
en `PlateformeInjoignable` avec `effet_incertain`. Seul un 2xx est un succes.

`device_not_provisioned_for_action` n'est jamais repris ici : l'API demande une
seule nouvelle tentative une minute plus tard, et c'est une decision de
l'executeur, pas du client. Le `X-Request-Id` de la reponse est garde dans le
message de chaque erreur : c'est ce que le support d'ALI demande.
"""

from __future__ import annotations

import time
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Any

import httpx
import structlog

from insta_sender.transport.erreurs import (
    AccesRefuse,
    AppareilHorsLigne,
    AppareilInconnu,
    AppareilSansReponse,
    ControleRepris,
    ErreurPlateforme,
    ForfaitEpuise,
    LimiteDebit,
    PlateformeInjoignable,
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

DELAI_REPRISE_MAX_S = 60.0
"""Au-dela, un `Retry-After` remonte a l'appelant au lieu de bloquer le fil."""

_journal = structlog.get_logger(sous_systeme="transport.aliremote")


def traduire_probleme(
    reponse: httpx.Response, *, effet_incertain: bool = False
) -> ErreurPlateforme:
    """Le document RFC 7807 d'une reponse en echec, vers notre erreur.

    Un code absent de `ERREURS` reste la racine `ErreurPlateforme`, sauf sur une
    erreur serveur (5xx) : la plateforme n'a pas su repondre, c'est une
    `PlateformeInjoignable`, avec `effet_incertain` si la requete modifiait.
    """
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
    message = f"{code} : {detail} (X-Request-Id {requete})"
    if code not in ERREURS and reponse.status_code >= 500:
        return PlateformeInjoignable(
            message,
            effet_incertain=effet_incertain,
            reessayer_dans_s=reessayer,
            code_plateforme=code,
        )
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
        modifie = methode.upper() != "GET"
        rejouable = not modifie or idempotent
        for tentative in range(2):
            try:
                reponse = self._http.request(
                    methode, chemin, json=json, params=params, headers=entetes
                )
            except httpx.TransportError as coupure:
                nature = type(coupure).__name__
                if tentative == 0 and rejouable:
                    _journal.warning(
                        "aliremote.reprise_apres_coupure",
                        methode=methode,
                        chemin=chemin,
                        coupure=nature,
                    )
                    continue
                raise PlateformeInjoignable(
                    f"{methode} {chemin} : pas de reponse ({nature})",
                    effet_incertain=modifie,
                    code_plateforme=nature,
                ) from coupure
            if 200 <= reponse.status_code < 300:
                return reponse
            erreur = traduire_probleme(reponse, effet_incertain=modifie)
            delai = erreur.reessayer_dans_s or 1.0
            if (
                tentative == 0
                and erreur.code_plateforme in REPRISES_SURES
                and delai <= DELAI_REPRISE_MAX_S
            ):
                self.attendre(delai)
                continue
            raise erreur
        raise AssertionError("inatteignable")  # pragma: no cover

    def lire(self, chemin: str, params: dict[str, Any] | None = None) -> Any:
        """Un GET dont on veut le JSON."""
        return self.requete("GET", chemin, params=params).json()

    def deposer(self, url: str, donnees: bytes, type_mime: str) -> None:
        """Un PUT direct vers le stockage, sans la cle : l'URL est deja signee."""
        try:
            reponse = self._stockage.put(
                url, content=donnees, headers={"Content-Type": type_mime}
            )
        except httpx.TransportError as coupure:
            # Le depot modifie : une reprise ne se fait pas ici, l'appelant libere la source.
            raise PlateformeInjoignable(
                f"depot vers le stockage : pas de reponse ({type(coupure).__name__})",
                effet_incertain=True,
                code_plateforme=type(coupure).__name__,
            ) from coupure
        if reponse.status_code >= 400:
            raise ErreurPlateforme(
                f"depot refuse par le stockage : HTTP {reponse.status_code}",
                code_plateforme="upload_failed",
            )

    def fermer(self) -> None:
        """Ferme les connexions HTTP."""
        self._http.close()
        self._stockage.close()


@contextmanager
def reponse_lisible(quoi: str) -> Iterator[None]:
    """Traduit une reponse de forme inattendue en `ErreurPlateforme`.

    Le transport traduit a sa frontiere (2026-12-06) : un JSON illisible, une cle
    absente ou une valeur d'un autre type deviennent `reponse_illisible`, et les
    appelants n'attrapent plus que `ErreurPlateforme`. Le bloc ne doit contenir que
    l'appel et la lecture de la reponse.
    """
    try:
        yield
    except (AttributeError, KeyError, TypeError, ValueError) as erreur:
        raise ErreurPlateforme(
            f"{quoi} : reponse illisible ({type(erreur).__name__} : {erreur})",
            code_plateforme="reponse_illisible",
        ) from erreur
