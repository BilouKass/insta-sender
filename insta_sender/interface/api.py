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

**Mode distant, ecrit le 2026-11-15.** L'API ecoute toujours sur la machine, mais
derriere Caddy, qui sert le HTTPS sur `INSTA_API_DOMAINE` :
- toute route exige `Authorization: Bearer <jeton>`, sauf la connexion (`/auth/...`)
  et `/sante` ; le jeton s'obtient par une cle SSH (`insta connexion`) ou une passkey
  (le site) ; chaque route exige un role minimal, voir `routes/droits.py` ;
- une requete qui n'est pas arrivee en HTTPS est refusee (`api.https_requis`) ;
- l'en-tete `Host` doit nommer le domaine ;
- le serveur refuse de demarrer sans secret de jetons, sans domaine, ou sans admin ;
- toute ecriture, et tout refus, laisse une ligne au journal d'audit.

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
import re
import shutil
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from fastapi import Depends, FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.routing import APIRoute, iter_route_contexts
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException as ExceptionHttp

from insta_sender.acces.audit import JournalAudit
from insta_sender.acces.jetons import verifier_secret
from insta_sender.acces.utilisateurs import ErreurAcces, RegistreUtilisateurs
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
    EchecOperation,
    ErreurOperation,
    construire_contexte,
    ouvrir_depot,
    une_erreur,
)
from insta_sender.interface.organisateurs import (
    PiloteOrganisateurs,
    PiloteProcessus,
    PiloteSystemd,
)
from insta_sender.interface.routes import ROUTEURS
from insta_sender.interface.routes.commun import (
    Services,
    autoriser,
    nom_d_hote,
    nom_de_route,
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


_DOMAINE = re.compile(r"^(?=.{1,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$")
PORT_PAR_DEFAUT = 8765


def domaine_valide(domaine: str | None) -> str:
    """Le domaine du mode distant, en minuscules ; `parametres.invalides` sinon."""
    propre = (domaine or "").strip().lower().rstrip(".")
    # `localhost` : la chaine distante complete essayee sur le PC, Caddy en HTTPS local.
    if propre != "localhost" and not _DOMAINE.match(propre):
        raise ErreurOperation(
            "parametres.invalides",
            f"INSTA_API_DOMAINE doit nommer le serveur (insta.exemple.fr), pas {domaine!r}",
        )
    return propre


@dataclass(frozen=True)
class ConfigurationApi:
    """Ce que le serveur fixe a son demarrage ; le reste se relit a chaque requete.

    En mode `distant`, la configuration exige le secret des jetons et le domaine ;
    `rp_id` et `origines_webauthn` sont ceux des passkeys (le domaine et son
    origine HTTPS ; `localhost` en local).

    Raises:
        ErreurOperation: `argument` pour un mode inconnu ; `auth.non_configuree`
            sans secret en distant ; `parametres.invalides` sans domaine en distant.
    """

    mode: str = "local"
    origines: tuple[str, ...] = ()
    hotes: frozenset[str] = HOTES_LOCAUX
    fichier_env: Path = field(default_factory=fichier_env)
    bac_a_sable: bool = False
    flux_max_s: float = 600.0
    """Duree maximale d'un flux video regarde depuis le site."""
    secret: str | None = field(default=None, repr=False)
    """Le secret des jetons de session, `INSTA_API_JWT_SECRET` ; jamais affiche."""
    domaine: str | None = None
    rp_id: str = "localhost"
    origines_webauthn: tuple[str, ...] = (
        "http://localhost",
        f"http://localhost:{PORT_PAR_DEFAUT}",
    )
    pilote_organisateur: str = "processus"
    """`processus` (un fils du serveur) ou `systemd` (un service par telephone)."""

    def __post_init__(self) -> None:
        if self.mode not in ("local", "distant"):
            raise ErreurOperation("argument", f"mode inconnu : {self.mode!r} (local, distant)")
        if self.mode == "distant":
            try:
                verifier_secret(self.secret)
            except ErreurAcces as erreur:
                raise ErreurOperation(erreur.code, erreur.message) from None
            domaine_valide(self.domaine)
            if self.bac_a_sable:
                raise ErreurOperation(
                    "argument", "le bac a sable est une demonstration locale, pas un serveur"
                )

    @classmethod
    def depuis_parametres(cls, parametres: Parametres) -> ConfigurationApi:
        """La configuration des parametres, ou un refus si elle n'est pas sure.

        Dans les deux modes, l'API n'ecoute que sur la machine : en local parce
        qu'elle n'a pas de jeton, en distant parce que Caddy, devant elle, sert le
        HTTPS.

        Raises:
            ErreurOperation: `parametres.invalides` pour une adresse d'ecoute non
                locale ou un domaine absent en distant ; `auth.non_configuree` sans
                secret en distant.
        """
        if not adresse_locale(parametres.api_hote):
            raison = (
                "sans jeton, toute machine du reseau piloterait l'outil"
                if parametres.api_mode == "local"
                else "en distant, Caddy recoit le HTTPS et transmet a l'API en local"
            )
            raise ErreurOperation(
                "parametres.invalides",
                f"l'API n'ecoute que sur une adresse locale, pas {parametres.api_hote!r} :"
                f" {raison}",
            )
        secret = (
            None
            if parametres.api_jwt_secret is None
            else parametres.api_jwt_secret.get_secret_value()
        )
        if parametres.api_mode == "distant":
            domaine = domaine_valide(parametres.api_domaine)
            origine = f"https://{domaine}"
            return cls(
                mode="distant",
                origines=tuple(dict.fromkeys([origine, *parametres.api_origines])),
                hotes=HOTES_LOCAUX | {domaine},
                flux_max_s=parametres.api_flux_max_minutes * 60,
                secret=secret,
                domaine=domaine,
                rp_id=domaine,
                origines_webauthn=(origine,),
                pilote_organisateur=parametres.api_pilote_organisateur,
            )
        locales = [o for o in parametres.api_origines if urlparse(o).hostname == "localhost"]
        return cls(
            mode="local",
            origines=tuple(parametres.api_origines),
            hotes=HOTES_LOCAUX | {parametres.api_hote.strip("[]")},
            flux_max_s=parametres.api_flux_max_minutes * 60,
            secret=secret,
            origines_webauthn=tuple(
                dict.fromkeys([f"http://localhost:{parametres.api_port}", *locales])
            ),
            pilote_organisateur=parametres.api_pilote_organisateur,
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


ENTETES_DE_SECURITE = {
    "Strict-Transport-Security": "max-age=31536000",
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
}
"""Ajoutes a toute reponse du mode distant : HTTPS impose, pas de cadre, pas de referent."""


def _auditer(services: Services, requete: Request, reponse: Response) -> None:
    """Note au journal toute ecriture et tout refus d'acces ; jamais la connexion elle-meme.

    Les routes `/auth/...` notent elles-memes, avec la raison d'un refus ; une lecture
    reussie ne laisse pas de trace. Un journal illisible ne fait jamais echouer la
    requete.
    """
    route = nom_de_route(requete)
    chemin = route.split(" ", 1)[1]
    if chemin.startswith(("/auth/", "/demo")) or chemin == "/sante":
        return
    lecture = requete.method in ("GET", "HEAD", "OPTIONS")
    if lecture and reponse.status_code not in (401, 403, 429):
        return
    qui = getattr(requete.state, "appelant", None)
    try:
        JournalAudit(services.fabrique().parametres.fichier_audit).noter(
            None if qui is None else qui.nom,
            route,
            statut=reponse.status_code,
            ip=requete.client.host if requete.client is not None else None,
        )
    except Exception:
        _journal.exception("api.audit_impossible", route=route)


def pilote_par_defaut(
    fabrique: Callable[[], Contexte], reglages: ConfigurationApi
) -> PiloteOrganisateurs:
    """Le pilote des organisateurs que la configuration nomme ; les dossiers se relisent."""

    def donnees() -> Path:
        return fabrique().parametres.dossier_donnees

    if reglages.pilote_organisateur == "systemd":
        return PiloteSystemd(lambda: donnees() / "organisateurs")
    return PiloteProcessus(lambda: donnees() / "rapports")


def creer_application(
    fabrique: Callable[[], Contexte] = construire_contexte,
    configuration: ConfigurationApi | None = None,
    registre: Registre | None = None,
    telephones: RegistreAppareils | None = None,
    organisateurs: PiloteOrganisateurs | None = None,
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
    if organisateurs is None:
        organisateurs = pilote_par_defaut(fabrique, reglages)
    services = Services(fabrique, reglages, travaux, telephones, organisateurs=organisateurs)

    @asynccontextmanager
    async def cycle_de_vie(_application: FastAPI) -> AsyncIterator[None]:
        yield
        services.travaux.fermer()
        services.appareils.fermer()
        services.organisateurs.fermer()

    distant = reglages.mode == "distant"
    application = FastAPI(
        lifespan=cycle_de_vie,
        title="insta-sender",
        version=version_outil(),
        description="Piloter l'outil depuis un site web : regles, comptes, parametres. "
        "Enveloppe {ok, donnees, erreurs}, codes d'erreur stables.",
        dependencies=[Depends(autoriser)],
        # En distant, ni documentation interactive ni schema : rien sans jeton.
        docs_url=None if distant else "/docs",
        redoc_url=None if distant else "/redoc",
        openapi_url=None if distant else "/openapi.json",
    )

    @application.middleware("http")
    async def garder_l_entree(
        requete: Request, suivant: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        """`Host` de la machine ou du domaine (DNS rebinding), HTTPS en distant, audit."""
        entete = requete.headers.get("host", "")
        if nom_d_hote(entete) not in reglages.hotes:
            refus = une_erreur("api.hote_refuse", f"en-tete Host refuse : {entete!r}")
            return rendre_echec(refus)
        if distant and requete.url.scheme != "https" and requete.url.path != "/sante":
            refus = une_erreur(
                "api.https_requis", "le mode distant ne repond qu'en HTTPS, par le domaine"
            )
            return rendre_echec(refus)
        reponse = await suivant(requete)
        if distant:
            for nom, valeur in ENTETES_DE_SECURITE.items():
                reponse.headers.setdefault(nom, valeur)
        await run_in_threadpool(_auditer, services, requete, reponse)
        return reponse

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

    @application.exception_handler(EchecOperation)
    async def echec_d_acces(_requete: Request, echec: EchecOperation) -> JSONResponse:
        """Un refus de la dependance `autoriser` : 401 avec `WWW-Authenticate`, ou 403."""
        reponse = rendre_echec(echec.echec)
        if reponse.status_code == 401:
            reponse.headers["WWW-Authenticate"] = 'Bearer realm="insta-sender"'
        return reponse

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
        application.state.services.organisateurs.fermer()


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
    if configuration.mode == "distant":
        verifier_qu_un_admin_existe(parametres)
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
        # Derriere Caddy : l'adresse du client et le schema https viennent des en-tetes
        # X-Forwarded-*, crus seulement s'ils viennent de la machine elle-meme.
        proxy_headers=True,
        forwarded_allow_ips="127.0.0.1,::1",
        server_header=False,
    )


def verifier_qu_un_admin_existe(parametres: Parametres) -> None:
    """Refuse un serveur distant que personne ne pourrait administrer.

    Raises:
        ErreurOperation: `parametres.invalides` sans admin qui ait une cle ou une passkey.
    """
    admins = [
        u
        for u in RegistreUtilisateurs(parametres.fichier_utilisateurs).lister()
        if u.role == "admin" and (u.cles_ssh or u.passkeys or u.invitation)
    ]
    if not admins:
        raise ErreurOperation(
            "parametres.invalides",
            "le mode distant exige un admin avec une cle SSH, une passkey ou une invitation"
            " en cours : insta utilisateur ajouter <nom> --role admin"
            " --cle ~/.ssh/id_ed25519.pub",
        )
