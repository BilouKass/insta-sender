"""Parite entre la ligne de commande et l'API, et documentation de l'API a jour.

Une commande `insta` ajoutee sans sa route, ou une route sans sa commande, fait
echouer ce test, a moins de figurer dans les exceptions ci-dessous avec sa
raison. C'est ce qui garde vraie, dans la duree, la promesse que le site pilote
tout l'outil.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import typer.main

from insta_sender.interface import cli
from insta_sender.interface.api import (
    ConfigurationApi,
    creer_application,
    routes_servies,
    schema_openapi,
)
from insta_sender.interface.operations import (
    STATUT_HTTP,
    DemandeSimulation,
    construire_contexte,
)
from insta_sender.interface.routes.droits import DROITS, PUBLIQUES
from insta_sender.interface.routes.simulations import CorpsSimulation

DOCUMENTATION = Path(__file__).resolve().parent.parent / "documentation" / "conception"

CORRESPONDANCES: dict[str, str] = {
    "regles valider": "POST /regles/valider",
    "regles schema": "GET /regles/schema",
    "regles lire": "GET /regles",
    "regles modifier": "PATCH /regles",
    "regles remplacer": "PUT /regles/texte",
    "regles historique": "GET /regles/historique",
    "regles restaurer": "POST /regles/restaurer",
    "simuler": "POST /simulations",
    "compte lister": "GET /comptes",
    "compte etat": "GET /comptes/{identifiant}",
    "parametres lire": "GET /parametres",
    "parametres modifier": "PATCH /parametres",
    "appareil lister": "GET /appareils",
    "appareil etat": "GET /appareils/{identifiant}",
    "appareil capture": "GET /appareils/{identifiant}/capture",
    "appareil action": "POST /appareils/{identifiant}/actions",
    "affectation lister": "GET /affectations",
    "affectation ajouter": "PUT /affectations/{compte}",
    "affectation retirer": "DELETE /affectations/{compte}",
    # Quarantaine des comptes, D7, 2026-12-10.
    "compte quarantaine lister": "GET /flotte/quarantaines",
    "compte quarantaine mettre": "PUT /comptes/{compte}/quarantaine",
    "compte quarantaine lever": "DELETE /comptes/{compte}/quarantaine",
    # Statut des comptes, 2026-12-11.
    "compte statut lister": "GET /flotte/statuts",
    "compte statut voir": "GET /comptes/{compte}/statut",
    "compte statut verifier": "POST /flotte/statuts/verification",
    # Mode distant, 2026-11-15.
    "utilisateur lister": "GET /utilisateurs",
    "utilisateur ajouter": "PUT /utilisateurs/{nom}",
    "utilisateur retirer": "DELETE /utilisateurs/{nom}",
    "utilisateur cle": "POST /utilisateurs/{nom}/cles",
    "utilisateur inviter": "POST /utilisateurs/{nom}/invitation",
    "utilisateur reinitialiser": "POST /utilisateurs/{nom}/reinitialisation",
    "audit": "GET /audit",
    # Lance en fond par le serveur, sans fin (W4, 2026-11-15).
    "organiser": "POST /organisateur/{telephone}",
    # Le rapport de flotte, 2026-12-01.
    "flotte rapport": "GET /flotte/rapport",
    # Le site, 2026-12-02 (T1).
    "bibliotheque lister": "GET /bibliotheque",
    "stats comptes": "GET /stats/comptes",
    "stats publications": "GET /stats/publications",
    "appareil media lister": "GET /appareils/{identifiant}/medias",
    "appareil media envoyer": "POST /appareils/{identifiant}/medias",
    "appareil media retirer": "DELETE /appareils/{identifiant}/medias/{reference}",
}
"""Chaque commande et la route qui fait la meme chose."""

COMMANDES_SANS_ROUTE = {
    "api servir": "lance le serveur lui-meme",
    "api schema": "ecrit ce que le serveur sert deja a /openapi.json",
    "connexion": "le client de POST /auth/defi et POST /auth/jeton : il signe le defi sur "
    "la machine de la personne (2026-11-15)",
}
ROUTES_SANS_COMMANDE = {
    "GET /etat": "decrit le serveur lance, que la ligne de commande n'est pas",
    "GET /simulations": "les travaux de fond n'existent que dans un serveur lance",
    "GET /simulations/{identifiant}": "idem ; `insta simuler` rend son rapport directement",
    "GET /appareils/{identifiant}/flux": "un flux video n'a pas de sens en ligne de commande ; "
    "`insta appareil capture` en prend une image",
    "POST /appareils/{identifiant}/session": "`insta appareil action` prend la main et la rend "
    "le temps d'une action ; une session qui dure n'existe que dans un serveur lance",
    "DELETE /appareils/{identifiant}/session": "idem",
    # Mode distant, 2026-11-15 : la connexion n'a de sens que face a un serveur.
    "GET /sante": "la sonde d'un serveur lance",
    "GET /moi": "qui est connecte au serveur ; `insta connexion` le rend a la connexion",
    "POST /auth/defi": "`insta connexion` l'appelle",
    "POST /auth/jeton": "`insta connexion` l'appelle",
    "POST /auth/passkey/options": "les passkeys sont celles du navigateur, pas de la CLI",
    "POST /auth/passkey/jeton": "idem",
    "POST /auth/invitation/options": "l'inscription d'une passkey se fait dans le navigateur ; "
    "`insta utilisateur inviter` cree le lien",
    "POST /auth/invitation/inscription": "idem",
    "POST /auth/ticket": "le ticket sert a une balise <img> du site",
    "GET /organisateur": "l'etat des organisateurs que le serveur a lances",
    "DELETE /organisateur/{telephone}": "en ligne de commande : Ctrl+C, ou systemctl stop",
    "GET /bibliotheque/vignette": "une image pour une balise <img> du site ; en ligne de "
    "commande, les fichiers sont sur le disque",
}


def _commandes() -> set[str]:
    # Un groupe se reconnait a ses sous-commandes : typer recent ne construit plus
    # des `click.Group`, mais garde leur attribut `commands`.
    def parcourir(commande: Any, prefixe: str) -> set[str]:
        fils = getattr(commande, "commands", None)
        if fils:
            return {
                nom
                for nom_fils, sous_commande in fils.items()
                for nom in parcourir(sous_commande, f"{prefixe} {nom_fils}".strip())
            }
        return {prefixe}

    return parcourir(typer.main.get_command(cli.application), "")


def _routes() -> set[str]:
    application = creer_application(construire_contexte, ConfigurationApi())
    application.state.registre.fermer()
    return routes_servies(application)


def test_chaque_commande_a_sa_route_et_chaque_route_sa_commande() -> None:
    commandes, routes = _commandes(), _routes()
    sans_route = commandes - set(CORRESPONDANCES) - set(COMMANDES_SANS_ROUTE)
    sans_commande = routes - set(CORRESPONDANCES.values()) - set(ROUTES_SANS_COMMANDE)
    assert not sans_route, f"commandes sans route ni exception : {sorted(sans_route)}"
    assert not sans_commande, f"routes sans commande ni exception : {sorted(sans_commande)}"


def test_les_correspondances_ne_nomment_rien_qui_n_existe_plus() -> None:
    commandes, routes = _commandes(), _routes()
    assert set(CORRESPONDANCES) | set(COMMANDES_SANS_ROUTE) <= commandes
    assert set(CORRESPONDANCES.values()) | set(ROUTES_SANS_COMMANDE) <= routes


def test_chaque_route_a_son_droit_en_mode_distant() -> None:
    """Une route absente de la table exigerait `admin` : on veut que ce soit voulu."""
    routes = _routes()
    sans_droit = routes - set(DROITS) - PUBLIQUES
    assert not sans_droit, f"routes sans droit dans routes/droits.py : {sorted(sans_droit)}"
    assert set(DROITS) | PUBLIQUES <= routes, "droits de routes qui n'existent plus"
    assert not set(DROITS) & PUBLIQUES


def test_la_commande_et_la_route_simulent_avec_les_memes_defauts() -> None:
    """`insta simuler` et `POST /simulations` lisent leurs defauts dans le meme modele."""
    modele = {nom: champ.default for nom, champ in DemandeSimulation.model_fields.items()}
    route = {nom: champ.default for nom, champ in CorpsSimulation.model_fields.items()}
    commande = typer.main.get_command(cli.application).commands["simuler"]  # type: ignore[attr-defined]
    options = {p.name: p.default for p in commande.params if p.name in modele}
    assert modele == route == options
    assert modele["jours"] == "0-11" and modele["debut"] == "2026-09-12"


def test_la_documentation_nomme_chaque_route_et_chaque_code() -> None:
    texte = (DOCUMENTATION / "api.md").read_text(encoding="utf-8")
    manquantes = [route for route in _routes() if f"`{route}`" not in texte]
    assert not manquantes, f"routes absentes de api.md : {sorted(manquantes)}"
    codes = [code for code in STATUT_HTTP if f"`{code}`" not in texte]
    assert not codes, f"codes absents de api.md : {codes}"


def test_le_schema_openapi_commite_est_a_jour() -> None:
    commite = json.loads((DOCUMENTATION / "openapi.json").read_text(encoding="utf-8"))
    assert commite == schema_openapi(), (
        "openapi.json a derive : uv run insta api schema "
        "--sortie documentation/conception/openapi.json"
    )
