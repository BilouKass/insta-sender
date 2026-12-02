"""Les routes de l'API, un routeur par ressource.

`creer_application` les inclut dans cet ordre, qui est celui du schema OpenAPI.
Chaque route recoit les services du serveur par la dependance `ServicesApi` et
repond par `repondre`, la seule facon de construire une reponse.
"""

from __future__ import annotations

from fastapi import APIRouter

from insta_sender.interface.routes import (
    affectations,
    appareils,
    auth,
    comptes,
    contenu,
    etat,
    flotte,
    organisateur,
    parametres,
    regles,
    simulations,
    utilisateurs,
)

ROUTEURS: tuple[APIRouter, ...] = (
    auth.routeur,
    etat.routeur,
    regles.routeur,
    comptes.routeur,
    flotte.routeur,
    contenu.routeur,
    affectations.routeur,
    parametres.routeur,
    simulations.routeur,
    appareils.routeur,
    organisateur.routeur,
    utilisateurs.routeur,
)
"""Les routeurs de l'application, dans l'ordre ou elle les sert."""
