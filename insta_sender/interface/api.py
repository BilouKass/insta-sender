"""L'API HTTP : ce que la ligne de commande fait, pour un site web.

Ecrite le 2026-11-09, phase 3 du plan de l'API web. Chaque route appelle une
operation de `operations`, la meme que la commande `insta` correspondante,
et rend la meme enveloppe `{"ok", "donnees", "erreurs"}`, avec le statut HTTP
que porte le code d'erreur. Depuis le 2026-11-11, les routes vivent dans
`routes/`, un routeur par ressource ; ce module compose l'application : la
configuration, les services partages, le middleware et les erreurs HTTP.

**Versions.** Toute reponse qui porte la version du fichier de regles la donne
aussi en en-tete `ETag`. Toute ecriture exige `If-Match` avec cette version :
sans lui, 428 `regles.version_requise` ; avec une version depassee, 412
`regles.version_perimee`. `?a_blanc=true` valide et rend le diff sans ecrire,
et n'exige pas `If-Match`.

**Securite, decision du 2026-11-09.** En mode `local`, pas de jeton, mais :
- l'API n'ecoute que sur une adresse locale, sinon elle refuse de demarrer ;
- l'en-tete `Host` doit nommer la machine locale, contre le DNS rebinding, qui
  laisserait une page quelconque ouverte dans le navigateur appeler l'API ;
- seules les origines de `INSTA_API_ORIGINES` passent le CORS ;
- les parametres, `.env` compris, se modifient par `PATCH /parametres`.
Le mode `distant` demandera un JWT ; tant qu'il n'est pas ecrit, une
`ConfigurationApi` distante ne se construit pas, et le serveur refuse de
demarrer.

**Travaux longs, phase 4.** `POST /simulations` controle la demande, la met en
file et repond 202 avec un identifiant et l'en-tete `Location` ; le site lit
ensuite `GET /simulations/{id}` jusqu'a `termine` ou `echoue`. Un travail tourne
sur le fichier de regles tel qu'il est a son depart, et le rapport donne cette
version. Les travaux se perdent a l'arret du serveur.

Les routes sont synchrones : FastAPI les sert dans un fil de son pool, sans
asyncio dans notre code, que `stack.md` ecarte.
"""

from __future__ import annotations

import ipaddress
import shutil
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.routing import APIRoute, iter_route_contexts
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as ExceptionHttp

from insta_sender.compte.etat import nouvel_etat
from insta_sender.configuration.journalisation import journal
from insta_sender.configuration.parametres import Parametres, fichier_env
from insta_sender.interface.appareils import (
    IPS_FLUX_SERVEUR,
    RegistreAppareils,
    plateforme_depuis,
)
from insta_sender.interface.operations import (
    Contexte,
    ErreurOperation,
    construire_contexte,
    ouvrir_depot,
    une_erreur,
)
from insta_sender.interface.routes import ROUTEURS
from insta_sender.interface.routes.commun import (
    Services,
    rendre_echec,
    version_du_fichier,
    version_exigee,
    version_outil,
)
from insta_sender.interface.travaux import Registre
from insta_sender.scenario.chargeur import charger_regles
from insta_sender.transport.appareil import Plateforme

__all__ = [
    "COMPTES_DE_DEMONSTRATION",
    "DOSSIER_DEMO",
    "HOTES_LOCAUX",
    "BacASable",
    "ConfigurationApi",
    "adresse_locale",
    "creer_application",
    "preparer_bac_a_sable",
    "routes_servies",
    "schema_openapi",
    "servir",
    "version_du_fichier",
    "version_exigee",
]

_journal = journal("interface.api")

HOTES_LOCAUX = frozenset({"localhost", "127.0.0.1", "::1"})
"""Les noms sous lesquels la machine locale se presente dans l'en-tete `Host`."""

DOSSIER_DEMO = Path(__file__).resolve().parent / "demo"
"""La page de demonstration, servie telle quelle sur `/demo`."""


# ---------------------------------------------------------------------------
# Configuration du serveur
# ---------------------------------------------------------------------------


def adresse_locale(hote: str) -> bool:
    """Vrai pour `localhost` et toute adresse de bouclage, IPv4 ou IPv6."""
    if hote.strip("[]") in HOTES_LOCAUX:
        return True
    try:
        return ipaddress.ip_address(hote.strip("[]")).is_loopback
    except ValueError:
        return False


def _refuser_le_mode_distant(mode: str) -> None:
    if mode != "local":
        raise ErreurOperation(
            "non_ecrit",
            "le mode distant exige un JWT, pas encore ecrit : INSTA_API_MODE=local",
        )


@dataclass(frozen=True)
class ConfigurationApi:
    """Ce que le serveur fixe a son demarrage ; le reste se relit a chaque requete.

    Seul le mode `local` se construit : tant que le JWT n'existe pas, aucune
    configuration distante ne peut servir une route, et les routes n'ont donc
    pas a verifier le mode.

    Raises:
        ErreurOperation: `non_ecrit` pour tout autre mode que `local`.
    """

    mode: str = "local"
    origines: tuple[str, ...] = ()
    hotes: frozenset[str] = HOTES_LOCAUX
    fichier_env: Path = field(default_factory=fichier_env)
    bac_a_sable: bool = False
    flux_max_s: float = 600.0
    """Duree maximale d'un flux video regarde depuis le site."""

    def __post_init__(self) -> None:
        _refuser_le_mode_distant(self.mode)

    @classmethod
    def depuis_parametres(cls, parametres: Parametres) -> ConfigurationApi:
        """La configuration des parametres, ou un refus si elle n'est pas sure.

        Raises:
            ErreurOperation: `non_ecrit` en mode distant, tant que le JWT n'existe
                pas ; `parametres.invalides` si le mode local ecoute au-dela de
                la machine.
        """
        _refuser_le_mode_distant(parametres.api_mode)
        if not adresse_locale(parametres.api_hote):
            raise ErreurOperation(
                "parametres.invalides",
                f"le mode local n'ecoute que sur une adresse locale, pas "
                f"{parametres.api_hote!r} : sans jeton, toute machine du reseau "
                "piloterait l'outil",
            )
        return cls(
            mode=parametres.api_mode,
            origines=tuple(parametres.api_origines),
            hotes=HOTES_LOCAUX | {parametres.api_hote.strip("[]")},
            flux_max_s=parametres.api_flux_max_minutes * 60,
        )


# ---------------------------------------------------------------------------
# Bac a sable
# ---------------------------------------------------------------------------

COMPTES_DE_DEMONSTRATION = ("demo_1", "demo_2", "demo_3")


@dataclass(frozen=True)
class BacASable:
    """Une copie jetable des regles, des comptes et du `.env`, pour la demonstration."""

    dossier: Path
    regles: Path
    fichier_env: Path
    dossier_donnees: Path

    def fabrique(self) -> Contexte:
        """Le contexte du bac a sable : son `.env`, ses regles, ses donnees, jamais les vrais.

        Les parametres se relisent a chaque requete, comme hors du bac a sable ;
        les regles et le dossier des donnees restent ceux de la copie quoi que dise
        son `.env`.
        """
        parametres = Parametres(  # type: ignore[call-arg]
            _env_file=self.fichier_env,
            regles=self.regles,
            dossier_donnees=self.dossier_donnees,
            depot="json",
        )
        return Contexte(parametres, ouvrir_depot(parametres))


def preparer_bac_a_sable(parametres: Parametres) -> BacASable:
    """Refait de zero `donnees/bac_a_sable` : copie des regles, `.env` vide, trois comptes.

    Le dossier n'est efface que s'il porte la marque `.bac_a_sable` : un dossier
    du meme nom cree a la main n'est jamais supprime.

    Raises:
        ErreurOperation: `argument` si le dossier existe sans la marque.
    """
    dossier = parametres.dossier_donnees / "bac_a_sable"
    marque = dossier / ".bac_a_sable"
    if dossier.exists():
        if not marque.exists():
            raise ErreurOperation(
                "argument",
                f"{dossier} existe et n'est pas un bac a sable : le deplacer ou le supprimer",
            )
        shutil.rmtree(dossier)
    dossier.mkdir(parents=True)
    marque.write_text("cree par insta api servir --bac-a-sable\n", encoding="utf-8")
    regles = dossier / "regles.yaml"
    shutil.copyfile(parametres.regles, regles)
    env = dossier / ".env"
    env.write_text(
        "# .env du bac a sable : le vrai .env n'est ni lu ni ecrit.\n", encoding="utf-8"
    )
    bac = BacASable(dossier, regles, env, dossier / "donnees")
    contexte = bac.fabrique()
    charges = charger_regles(regles)
    for identifiant in COMPTES_DE_DEMONSTRATION:
        contexte.depot.enregistrer(nouvel_etat(charges, identifiant))
    _journal.info("api.bac_a_sable", dossier=str(dossier))
    return bac


# ---------------------------------------------------------------------------
# Application
# ---------------------------------------------------------------------------


def _nom_d_hote(entete: str) -> str:
    """Le nom d'un en-tete `Host`, sans port ni crochets : `[::1]:8765` donne `::1`."""
    if entete.startswith("["):
        return entete[1:].split("]", 1)[0]
    return entete.rsplit(":", 1)[0] if entete.count(":") == 1 else entete


def creer_application(
    fabrique: Callable[[], Contexte] = construire_contexte,
    configuration: ConfigurationApi | None = None,
    registre: Registre | None = None,
    telephones: RegistreAppareils | None = None,
) -> FastAPI:
    """L'application FastAPI ; `fabrique` construit le contexte de chaque requete.

    Le contexte est reconstruit a chaque requete : un parametre change par
    `PATCH /parametres` vaut des la requete suivante, sauf ceux lus au
    demarrage, que la reponse signale. La plateforme des telephones est de
    ceux-la : elle s'ouvre au premier appel et vit jusqu'a l'arret. Le bac a
    sable impose le rejeu, quoi que dise son `.env`.
    """
    reglages = configuration or ConfigurationApi()
    travaux = registre or Registre()
    if telephones is None:

        def ouvrir() -> Plateforme:
            parametres = fabrique().parametres
            if reglages.bac_a_sable:
                parametres = parametres.model_copy(update={"plateforme": "rejeu"})
            return plateforme_depuis(parametres, ips_flux=IPS_FLUX_SERVEUR)

        telephones = RegistreAppareils(
            ouvrir, duree_max_flux_s=reglages.flux_max_s, ips=IPS_FLUX_SERVEUR
        )
    services = Services(fabrique, reglages, travaux, telephones)

    @asynccontextmanager
    async def cycle_de_vie(_application: FastAPI) -> AsyncIterator[None]:
        yield
        services.travaux.fermer()
        services.appareils.fermer()

    application = FastAPI(
        lifespan=cycle_de_vie,
        title="insta-sender",
        version=version_outil(),
        description="Piloter l'outil depuis un site web : regles, comptes, parametres. "
        "Enveloppe {ok, donnees, erreurs}, codes d'erreur stables.",
    )

    @application.middleware("http")
    async def verifier_hote(
        requete: Request, suivant: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        """Refuse un en-tete `Host` qui ne nomme pas la machine : DNS rebinding."""
        entete = requete.headers.get("host", "")
        if _nom_d_hote(entete) not in reglages.hotes:
            refus = une_erreur("api.hote_refuse", f"en-tete Host refuse : {entete!r}")
            return rendre_echec(refus)
        return await suivant(requete)

    application.add_middleware(
        CORSMiddleware,
        allow_origins=list(reglages.origines),
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Content-Type", "If-Match", "Authorization"],
        expose_headers=["ETag"],
    )

    @application.exception_handler(RequestValidationError)
    async def requete_invalide(
        _requete: Request, erreur: RequestValidationError
    ) -> JSONResponse:
        """Un corps ou un parametre mal forme : code `argument`, sans recopier de valeur."""
        champs = [
            {
                "champ": ".".join(str(p) for p in e.get("loc", ())),
                "type": e.get("type", ""),
                "message": e.get("msg", ""),
            }
            for e in erreur.errors()
        ]
        message = "; ".join(f"{c['champ']} : {c['message']}" for c in champs)
        echec = une_erreur("argument", message or "requete invalide", {"champs": champs})
        return rendre_echec(echec)

    @application.exception_handler(ExceptionHttp)
    async def erreur_http(_requete: Request, erreur: ExceptionHttp) -> JSONResponse:
        """Route inconnue ou methode refusee : la meme enveloppe que le reste."""
        codes = {404: "api.route_inconnue", 405: "api.methode"}
        code = codes.get(erreur.status_code, "api.http")
        reponse = rendre_echec(une_erreur(code, str(erreur.detail)))
        reponse.status_code = erreur.status_code
        return reponse

    for routeur in ROUTEURS:
        application.include_router(routeur)

    if DOSSIER_DEMO.is_dir():
        application.mount("/demo", StaticFiles(directory=DOSSIER_DEMO, html=True), name="demo")

        async def accueil(_requete: Request) -> RedirectResponse:
            return RedirectResponse("/demo/")

        application.add_route("/", accueil, methods=["GET"])

    application.state.services = services
    application.state.registre = services.travaux
    application.state.telephones = services.appareils
    return application


def routes_servies(application: FastAPI) -> set[str]:
    """Les routes de l'API, `METHODE /chemin`, celles des routeurs inclus comprises.

    `application.routes` ne liste plus que les routeurs inclus, pas leurs
    routes : on les parcourt comme le fait FastAPI pour le schema OpenAPI.
    """
    return {
        f"{methode} {contexte.path}"
        for contexte in iter_route_contexts(application.routes)
        if isinstance(contexte.original_route, APIRoute)
        for methode in contexte.methods or ()
    }


def schema_openapi() -> dict[str, Any]:
    """Le schema OpenAPI de l'API, celui que le serveur sert a `/openapi.json`.

    Construit sans demarrer de serveur ni lire de parametre : le contexte n'est
    jamais demande, et la file des travaux est fermee aussitot.
    """
    application = creer_application(construire_contexte, ConfigurationApi())
    try:
        return application.openapi()
    finally:
        application.state.registre.fermer()
        application.state.telephones.fermer()


def servir(
    parametres: Parametres,
    hote: str | None = None,
    port: int | None = None,
    bac_a_sable: bool = False,
) -> None:
    """Lance le serveur et ne rend la main qu'a son arret.

    Avec `bac_a_sable`, le serveur travaille sur une copie jetable des regles,
    des comptes et du `.env` : la demonstration ne touche jamais aux vrais.

    Raises:
        ErreurOperation: si la configuration n'est pas sure, voir `ConfigurationApi`.
    """
    import uvicorn

    if hote is not None:
        parametres = parametres.model_copy(update={"api_hote": hote})
    configuration = ConfigurationApi.depuis_parametres(parametres)
    fabrique: Callable[[], Contexte] = construire_contexte
    if bac_a_sable:
        bac = preparer_bac_a_sable(parametres)
        fabrique = bac.fabrique
        configuration = replace(configuration, fichier_env=bac.fichier_env, bac_a_sable=True)
    port_final = port or parametres.api_port
    _journal.info(
        "api.demarrage",
        hote=parametres.api_hote,
        port=port_final,
        mode=configuration.mode,
        origines=list(configuration.origines),
        bac_a_sable=configuration.bac_a_sable,
        demo=f"http://{parametres.api_hote}:{port_final}/demo/",
    )
    uvicorn.run(
        creer_application(fabrique, configuration),
        host=parametres.api_hote,
        port=port_final,
        log_level=parametres.niveau_journal.lower(),
    )
