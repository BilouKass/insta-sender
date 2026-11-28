"""Choisir une plateforme par son nom, sans importer celles qu'on n'utilise pas.

Le nom vient de `Parametres.plateforme` (`INSTA_PLATEFORME`). Chaque adaptateur
est importe a la demande : l'extra `appareil` (`websockets`, `pillow`) reste
facultatif, et un poste sans cle ALI n'a pas a charger son client.
"""

from __future__ import annotations

from importlib import import_module
from typing import Any

from insta_sender.transport.appareil import Plateforme
from insta_sender.transport.erreurs import PlateformeIndisponible

ADAPTATEURS = {
    "rejeu": "insta_sender.transport.rejeu:depuis_options",
    "iremotech": "insta_sender.transport.iremotech:depuis_options",
    "aliremote": "insta_sender.transport.aliremote:depuis_options",
}
"""Nom de plateforme vers `module:fonction`.

`aliremote` est la plateforme retenue (decision Q1 du 2026-11-10). `iremotech`
reste une option annoncee dont l'adaptateur n'est pas ecrit : l'ouvrir leve
`PlateformeIndisponible`, ce qu'un test de contrat verifie.
"""


def ouvrir_plateforme(nom: str, **options: Any) -> Plateforme:
    """La plateforme de ce nom, construite avec ses options."""
    cible = ADAPTATEURS.get(nom)
    if cible is None:
        raise PlateformeIndisponible(
            f"plateforme inconnue {nom!r}, attendu {sorted(ADAPTATEURS)}"
        )
    chemin_module, nom_fonction = cible.split(":")
    try:
        module = import_module(chemin_module)
    except ModuleNotFoundError as erreur:
        if erreur.name != chemin_module:
            raise
        raise PlateformeIndisponible(f"adaptateur {nom!r} pas encore ecrit") from None
    fabriquer = getattr(module, nom_fonction)
    plateforme: Plateforme = fabriquer(**options)
    return plateforme
