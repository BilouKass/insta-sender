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
from insta_sender.transport.aliremote.flux import FabriqueWS, connexion_websockets
from insta_sender.transport.erreurs import AccesRefuse

__all__ = ["AppareilAli", "ClientAli", "PlateformeAli", "depuis_options"]


def depuis_options(
    cle: str | None = None,
    url: str | None = None,
    plafond_credits: float | None = None,
    temps_reel: bool | None = None,
    transport: httpx.BaseTransport | None = None,
    fabrique_ws: FabriqueWS | None = None,
    ips_flux: int = 2,
) -> PlateformeAli:
    """La plateforme ALI ; ce qui n'est pas donne se lit dans les parametres."""
    if cle is None or url is None or temps_reel is None:
        from insta_sender.configuration.parametres import charger_parametres

        parametres = charger_parametres()
        if cle is None and parametres.aliremote_cle is not None:
            cle = parametres.aliremote_cle.get_secret_value()
        url = url or parametres.aliremote_url
        temps_reel = parametres.aliremote_live if temps_reel is None else temps_reel
    if not cle:
        raise AccesRefuse("aucune cle ALI Remote : renseigner INSTA_ALIREMOTE_CLE dans .env")
    client = ClientAli(cle, url or URL_DEFAUT, transport=transport)
    return PlateformeAli(
        client,
        plafond_credits=plafond_credits,
        temps_reel=temps_reel,
        fabrique_ws=fabrique_ws or connexion_websockets,
        ips_flux=ips_flux,
    )
