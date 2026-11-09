"""L'API HTTP : ce que la ligne de commande fait, pour un site web.

Ecrite le 2026-11-09, phase 3 du plan de l'API web. Chaque route appelle une
operation de `operations.py`, la meme que la commande `insta` correspondante,
et rend la meme enveloppe `{"ok", "donnees", "erreurs"}`, avec le statut HTTP
que porte le code d'erreur.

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
Le mode `distant` demandera un JWT ; tant qu'il n'est pas ecrit, il refuse de
demarrer, et `PATCH /parametres` y serait refuse de toute facon.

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
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from importlib.metadata import PackageNotFoundError
from importlib.metadata import version as version_paquet
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Header, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from starlette.exceptions import HTTPException as ExceptionHttp

from insta_sender.configuration.journalisation import journal
from insta_sender.configuration.parametres import Parametres, fichier_env
from insta_sender.interface import operations
from insta_sender.interface.operations import (
    Contexte,
    Echec,
    EchecOperation,
    ErreurOperation,
    construire_contexte,
)
from insta_sender.interface.travaux import Registre
from insta_sender.scenario import edition

_journal = journal("interface.api")

HOTES_LOCAUX = frozenset({"localhost", "127.0.0.1", "::1"})
"""Les noms sous lesquels la machine locale se presente dans l'en-tete `Host`."""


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


@dataclass(frozen=True)
class ConfigurationApi:
    """Ce que le serveur fixe a son demarrage ; le reste se relit a chaque requete."""

    mode: str = "local"
    origines: tuple[str, ...] = ()
    hotes: frozenset[str] = HOTES_LOCAUX
    fichier_env: Path = field(default_factory=fichier_env)

    @classmethod
    def depuis_parametres(cls, parametres: Parametres) -> ConfigurationApi:
        """La configuration des parametres, ou un refus si elle n'est pas sure.

        Raises:
            ErreurOperation: `non_ecrit` en mode distant, tant que le JWT n'existe
                pas ; `parametres.invalides` si le mode local ecoute au-dela de
                la machine.
        """
        if parametres.api_mode == "distant":
            raise ErreurOperation(
                "non_ecrit",
                "le mode distant exige un JWT, pas encore ecrit : INSTA_API_MODE=local",
            )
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
        )


# ---------------------------------------------------------------------------
# Corps des requetes
# ---------------------------------------------------------------------------


class _Corps(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CorpsOperations(_Corps):
    """Un lot d'operations : `definir`, `ajouter`, `supprimer`, valide d'un bloc."""

    operations: list[dict[str, Any]]


class CorpsTexte(_Corps):
    """Le fichier de regles complet, en YAML, commentaires compris."""

    texte: str


class CorpsValider(_Corps):
    """Un texte a valider sans l'ecrire ; sans texte, le fichier courant."""

    texte: str | None = None
    profil: str | None = None
    variante: str | None = None


class CorpsRestaurer(_Corps):
    """La version de l'historique a remettre."""

    version: str


class CorpsSimulation(_Corps):
    """Une simulation de flotte hors ligne, sur le fichier de regles courant."""

    comptes: int = Field(100, ge=1, description="nombre de comptes simules")
    jours: str = Field("0-11", description="jours du protocole, ex : 0-11 ou 3")
    profil: str | None = Field(None, description="profil de surcharge des regles")
    debut: str = Field("2026-09-12", description="date du jour 0, AAAA-MM-JJ")
    processus: int | None = Field(
        None, ge=1, description="processus fils ; 1 = dans le serveur, vide = automatique"
    )


class CorpsParametres(_Corps):
    """Les parametres a ecrire dans `.env` ; `null` retire la ligne."""

    valeurs: dict[str, Any]


# ---------------------------------------------------------------------------
# Reponses
# ---------------------------------------------------------------------------


def _enveloppe_echec(echec: Echec) -> JSONResponse:
    return JSONResponse(echec.enveloppe(), status_code=echec.statut_http)


def _une_erreur(code: str, message: str, donnees: Any = None) -> JSONResponse:
    return _enveloppe_echec(Echec([{"code": code, "message": message}], donnees))


def version_exigee(if_match: str | None, a_blanc: bool) -> str | None:
    """La version qu'une ecriture exige, lue dans `If-Match`.

    `*` accepte n'importe quelle version, comme en HTTP. Une ecriture a blanc
    n'ecrit rien, donc n'exige rien.

    Raises:
        ErreurOperation: `regles.version_requise` si une ecriture n'en donne pas.
    """
    if if_match is None or not if_match.strip():
        if a_blanc:
            return None
        raise ErreurOperation(
            "regles.version_requise",
            "une ecriture exige l'en-tete If-Match avec la version lue (ETag de GET /regles)",
        )
    valeur = if_match.strip().removeprefix("W/").strip('"')
    return None if valeur == "*" else valeur


def _nom_d_hote(entete: str) -> str:
    """Le nom d'un en-tete `Host`, sans port ni crochets : `[::1]:8765` donne `::1`."""
    if entete.startswith("["):
        return entete[1:].split("]", 1)[0]
    return entete.rsplit(":", 1)[0] if entete.count(":") == 1 else entete


# ---------------------------------------------------------------------------
# Application
# ---------------------------------------------------------------------------


def creer_application(
    fabrique: Callable[[], Contexte] = construire_contexte,
    configuration: ConfigurationApi | None = None,
    registre: Registre | None = None,
) -> FastAPI:
    """L'application FastAPI ; `fabrique` construit le contexte de chaque requete.

    Le contexte est reconstruit a chaque requete : un parametre change par
    `PATCH /parametres` vaut des la requete suivante, sauf ceux lus au
    demarrage, que la reponse signale.
    """
    reglages = configuration or ConfigurationApi()
    travaux = registre or Registre()

    @asynccontextmanager
    async def cycle_de_vie(_application: FastAPI) -> AsyncIterator[None]:
        yield
        travaux.fermer()

    application = FastAPI(
        lifespan=cycle_de_vie,
        title="insta-sender",
        version=_version_outil(),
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
            return _une_erreur("api.hote_refuse", f"en-tete Host refuse : {entete!r}")
        return await suivant(requete)

    application.add_middleware(
        CORSMiddleware,
        allow_origins=list(reglages.origines),
        allow_methods=["GET", "POST", "PUT", "PATCH"],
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
        return _une_erreur("argument", message or "requete invalide", {"champs": champs})

    @application.exception_handler(ExceptionHttp)
    async def erreur_http(_requete: Request, erreur: ExceptionHttp) -> JSONResponse:
        """Route inconnue ou methode refusee : la meme enveloppe que le reste."""
        codes = {404: "api.route_inconnue", 405: "api.methode"}
        reponse = _une_erreur(codes.get(erreur.status_code, "api.http"), str(erreur.detail))
        reponse.status_code = erreur.status_code
        return reponse

    def repondre(operation: Callable[[Contexte], Any]) -> JSONResponse:
        try:
            donnees = operations.executer(fabrique, operation)
        except EchecOperation as echec:
            return _enveloppe_echec(echec.echec)
        reponse = JSONResponse(operations.reussite(donnees))
        if isinstance(donnees, dict) and isinstance(donnees.get("version"), str):
            reponse.headers["ETag"] = f'"{donnees["version"]}"'
        return reponse

    # --- etat ---------------------------------------------------------------

    @application.get("/etat")
    def etat() -> JSONResponse:
        """L'outil repond : sa version, le mode de l'API, le fichier de regles et sa version."""

        def operation(contexte: Contexte) -> dict[str, Any]:
            regles = contexte.parametres.regles
            return {
                "outil": "insta-sender",
                "version_outil": _version_outil(),
                "mode": reglages.mode,
                "regles": str(regles),
                "version_regles": edition.lire_fichier(regles).version
                if regles.exists()
                else None,
            }

        return repondre(operation)

    # --- regles : lecture ---------------------------------------------------

    @application.get("/regles")
    def lire_regles(
        chemin: str | None = Query(None, description="un element : creneaux_horaires.soir"),
        morceau: list[str] | None = Query(
            None, description="le chemin en morceaux, pour une cle qui contient un point"
        ),
        texte: bool = Query(False, description="le YAML brut, commentaires compris"),
    ) -> JSONResponse:
        """Le fichier de regles et sa version, aussi en `ETag` : JSON, element ou texte."""
        cible: str | list[str] | None = morceau or chemin
        return repondre(
            lambda contexte: operations.lire_regles(contexte, chemin=cible, texte=texte)
        )

    @application.get("/regles/schema")
    def schema_regles() -> JSONResponse:
        """Le schema JSON du fichier de regles, pour generer les formulaires."""
        return repondre(lambda _contexte: operations.schema_regles())

    @application.get("/regles/historique")
    def historique_regles() -> JSONResponse:
        """Les ecritures du fichier, la plus recente d'abord, avec les versions restaurables."""
        return repondre(operations.historique_regles)

    @application.post("/regles/valider")
    def valider_regles(corps: CorpsValider | None = None) -> JSONResponse:
        """Valide un texte sans l'ecrire, ou le fichier courant, avec un profil au besoin."""
        demande = corps or CorpsValider()
        return repondre(
            lambda contexte: operations.valider_texte_regles(
                contexte, texte=demande.texte, profil=demande.profil, variante=demande.variante
            )
        )

    # --- regles : ecriture --------------------------------------------------

    @application.patch("/regles")
    def modifier_regles(
        corps: CorpsOperations,
        a_blanc: bool = Query(False, description="valide et rend le diff sans ecrire"),
        if_match: str | None = Header(None, description="la version lue, ETag de GET /regles"),
    ) -> JSONResponse:
        """Applique un lot d'operations valide d'un bloc ; rend la version et le diff."""
        return repondre(
            lambda contexte: operations.modifier_regles(
                contexte,
                operations=corps.operations,
                si_version=version_exigee(if_match, a_blanc),
                a_blanc=a_blanc,
            )
        )

    @application.put("/regles/texte")
    def remplacer_texte(
        corps: CorpsTexte,
        a_blanc: bool = Query(False, description="valide et rend le diff sans ecrire"),
        if_match: str | None = Header(None, description="la version lue, ETag de GET /regles"),
    ) -> JSONResponse:
        """Remplace tout le fichier par un texte YAML, apres la meme validation."""
        return repondre(
            lambda contexte: operations.remplacer_texte_regles(
                contexte,
                texte=corps.texte,
                si_version=version_exigee(if_match, a_blanc),
                a_blanc=a_blanc,
            )
        )

    @application.post("/regles/restaurer")
    def restaurer_regles(
        corps: CorpsRestaurer,
        a_blanc: bool = Query(False, description="valide et rend le diff sans ecrire"),
        if_match: str | None = Header(None, description="la version lue, ETag de GET /regles"),
    ) -> JSONResponse:
        """Remet le fichier dans une version de l'historique."""
        return repondre(
            lambda contexte: operations.restaurer_regles(
                contexte,
                version=corps.version,
                si_version=version_exigee(if_match, a_blanc),
                a_blanc=a_blanc,
            )
        )

    # --- comptes ------------------------------------------------------------

    @application.get("/comptes")
    def lister_comptes() -> JSONResponse:
        """Les comptes du depot, avec leur dernier jour vecu."""
        return repondre(operations.lister_comptes)

    @application.get("/comptes/{identifiant}")
    def etat_compte(identifiant: str) -> JSONResponse:
        """L'etat complet d'un compte, tel que le depot l'enregistre."""
        return repondre(lambda contexte: operations.etat_compte(contexte, identifiant))

    # --- parametres ---------------------------------------------------------

    @application.get("/parametres")
    def lire_parametres() -> JSONResponse:
        """Les parametres en vigueur et leur variable ; un secret ne dit que s'il est defini."""
        return repondre(
            lambda contexte: operations.lire_parametres(contexte, fichier=reglages.fichier_env)
        )

    @application.patch("/parametres")
    def modifier_parametres(
        corps: CorpsParametres,
        a_blanc: bool = Query(False, description="valide sans ecrire"),
    ) -> JSONResponse:
        """Ecrit des parametres dans `.env`, en mode local seulement."""
        if reglages.mode != "local":
            return _une_erreur(
                "api.interdit", "les parametres ne se modifient a distance qu'avec un JWT"
            )
        return repondre(
            lambda contexte: operations.modifier_parametres(
                contexte, valeurs=corps.valeurs, a_blanc=a_blanc, fichier=reglages.fichier_env
            )
        )

    # --- simulations : travaux longs -----------------------------------------

    @application.post("/simulations", status_code=202)
    def lancer_simulation(corps: CorpsSimulation) -> JSONResponse:
        """Controle la demande, la met en file, repond 202 avec l'identifiant du travail."""
        demande = corps.model_dump()
        try:
            operations.executer(
                fabrique, lambda contexte: operations.verifier_simulation(contexte, **demande)
            )
        except EchecOperation as echec:
            return _enveloppe_echec(echec.echec)
        travail = travaux.soumettre(
            "simulation",
            demande,
            lambda: operations.executer(
                fabrique, lambda contexte: operations.simuler(contexte, **demande)
            ),
        )
        return JSONResponse(
            operations.reussite(travail),
            status_code=202,
            headers={"Location": f"/simulations/{travail['identifiant']}"},
        )

    @application.get("/simulations")
    def lister_simulations() -> JSONResponse:
        """Les travaux connus, le plus recent d'abord, sans leurs resultats."""
        return JSONResponse(operations.reussite(travaux.lister()))

    @application.get("/simulations/{identifiant}")
    def lire_simulation(identifiant: str) -> JSONResponse:
        """L'etat d'un travail ; une fois termine, le rapport de simulation complet."""
        travail = travaux.lire(identifiant)
        if travail is None:
            return _une_erreur(
                "travail.inconnu",
                f"aucun travail {identifiant!r} : inconnu, oublie, ou serveur redemarre",
            )
        return JSONResponse(operations.reussite(travail))

    application.state.registre = travaux
    return application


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


def _version_outil() -> str:
    try:
        return version_paquet("insta-sender")
    except PackageNotFoundError:
        return "inconnue"


def servir(parametres: Parametres, hote: str | None = None, port: int | None = None) -> None:
    """Lance le serveur et ne rend la main qu'a son arret.

    Raises:
        ErreurOperation: si la configuration n'est pas sure, voir `ConfigurationApi`.
    """
    import uvicorn

    if hote is not None:
        parametres = parametres.model_copy(update={"api_hote": hote})
    configuration = ConfigurationApi.depuis_parametres(parametres)
    port_final = port or parametres.api_port
    _journal.info(
        "api.demarrage",
        hote=parametres.api_hote,
        port=port_final,
        mode=configuration.mode,
        origines=list(configuration.origines),
    )
    uvicorn.run(
        creer_application(configuration=configuration),
        host=parametres.api_hote,
        port=port_final,
        log_level=parametres.niveau_journal.lower(),
    )
