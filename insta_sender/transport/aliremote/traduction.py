"""Nos primitives vers les actions d'ALI Remote, et leurs reponses vers un accuse.

Fonctions pures, testees sans reseau. Deux choix delibres.

Tout balayage part avec `precise: true` : ALI sait « dessiner comme une main »,
mais par une gigue uniforme de 5 a 15 % commune a tout son parc, une signature
de flotte et non de personne. La variation est la notre, dans la trajectoire.

`OuvrirApplication` passe par `app_launch`, donc par l'application d'aide « ALI
Remote » installee sur l'iPhone, qu'Instagram voit comme application source. Les
capacites le declarent dans `signaux_a_eviter` ; c'est a l'action de choisir
l'ecran d'accueil et un tap a la place.
"""

from __future__ import annotations

from typing import Any

import httpx

from insta_sender.transport.erreurs import PrimitiveNonSupportee
from insta_sender.transport.modeles import (
    Accuse,
    AppuiLong,
    Balayage,
    Chemin,
    Defilement,
    FermerApplication,
    NomTouche,
    OuvrirApplication,
    Primitive,
    Recentrer,
    Tap,
    Texte,
    Touche,
)

NOMS_TOUCHE = {
    NomTouche.ACCUEIL: "home",
    NomTouche.MULTITACHE: "appswitcher",
    NomTouche.VERROUILLAGE: "lock",
    NomTouche.ENTREE: "enter",
    NomTouche.EFFACER: "backspace",
}

ADRESSES_APPLICATION = {"instagram": "instagram://"}
"""Les seules applications dont l'ouverture par `app_launch` est documentee."""


def vers_action(primitive: Primitive) -> dict[str, Any]:
    """Le corps de `POST /devices/{id}/actions` pour cette primitive."""
    match primitive:
        case Tap(x, y, None):
            return {"type": "tap", "x": x, "y": y}
        case Tap():
            raise PrimitiveNonSupportee("ALI ne regle pas la duree d'un tap")
        case AppuiLong(x, y, appui_ms):
            return {"type": "long_press", "x": x, "y": y, "hold_ms": appui_ms}
        case Balayage(x1, y1, x2, y2):
            return {"type": "swipe", "x1": x1, "y1": y1, "x2": x2, "y2": y2, "precise": True}
        case Chemin():
            raise PrimitiveNonSupportee("ALI n'a pas d'action de chemin")
        case Defilement(x, y, dy):
            return {"type": "scroll", "x": x, "y": y, "dy": dy, "precise": True}
        case Texte(texte):
            return {"type": "text", "text": texte}
        case Touche(nom):
            return {"type": "press", "name": NOMS_TOUCHE[nom]}
        case OuvrirApplication(cible):
            if cible not in ADRESSES_APPLICATION:
                raise PrimitiveNonSupportee(f"application {cible!r} non ouvrable chez ALI")
            return {"type": "app_launch", "url": ADRESSES_APPLICATION[cible]}
        case FermerApplication():
            return {"type": "app_close"}
        case Recentrer():
            return {"type": "calibrate"}
    raise PrimitiveNonSupportee(f"primitive inconnue : {primitive!r}")


def accuse_depuis(primitive: Primitive, reponse: httpx.Response) -> Accuse:
    """L'accuse d'une action : `device_ack`, `effect_observed`, et le reste en donnees.

    Une reponse 202 dit que le boitier n'a pas pu confirmer ; `confirme` vaut
    alors faux, quoi qu'en dise le corps. `device_ack` est obligatoire dans
    `ActionResult` : absent, ou corps illisible (un portail captif rend du HTML
    en 200), l'action n'est pas confirmee.
    """
    try:
        corps = reponse.json()
    except ValueError:
        corps = {}
    if not isinstance(corps, dict):
        corps = {}
    confirme = corps.pop("device_ack", False) is True
    if reponse.status_code == 202:
        confirme = False
    effet = corps.pop("effect_observed", None)
    return Accuse(
        primitive,
        confirme=confirme,
        effet_observe=None if effet is None else bool(effet),
        donnees=corps,
    )
