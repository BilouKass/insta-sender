"""L'adaptateur ALI Remote : le contrat `Plateforme` sur l'API REST v1 et ses WebSockets.

`client` parle HTTP et traduit les erreurs ; `traduction` passe de nos primitives
a leurs actions ; `appareil` tient le contrat ; `flux` et `live` portent les deux
WebSockets. Reference : `documentation/reference/aliremoteapiv1.json`.

La cle se lit dans `.env`, sous `INSTA_ALIREMOTE_CLE` ou `ALIREMOTE_APIKEY`,
jamais dans le depot.
"""

from __future__ import annotations

import httpx

from insta_sender.transport.aliremote.appareil import AppareilAli, PlateformeAli
from insta_sender.transport.aliremote.client import URL_DEFAUT, ClientAli
from insta_sender.transport.aliremote.flux import (
    FabriqueWS,
    ReglagesCanaux,
    connexion_websockets,
)
from insta_sender.transport.erreurs import AccesRefuse

__all__ = ["AppareilAli", "ClientAli", "PlateformeAli", "depuis_options"]


def depuis_options(
    cle: str | None = None,
    url: str = URL_DEFAUT,
    plafond_credits: float | None = None,
    temps_reel: bool = False,
    transport: httpx.BaseTransport | None = None,
    fabrique_ws: FabriqueWS | None = None,
    ips_flux: int = 2,
) -> PlateformeAli:
    """La plateforme ALI, construite avec ce qu'on lui donne.

    Le transport ne lit jamais la configuration lui-meme : c'est la racine de
    composition (`interface/appareils.py`, `plateforme_depuis`) qui lit les
    parametres et les passe ici. Sans cle, rien ne part.
    """
    if not cle:
        raise AccesRefuse("aucune cle ALI Remote : renseigner INSTA_ALIREMOTE_CLE dans .env")
    client = ClientAli(cle, url or URL_DEFAUT, transport=transport)
    return PlateformeAli(
        client,
        plafond_credits=plafond_credits,
        canaux=ReglagesCanaux(
            temps_reel=temps_reel,
            ips_flux=ips_flux,
            fabrique_ws=fabrique_ws or connexion_websockets,
        ),
    )
