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
import shutil
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass, field, replace
from importlib.metadata import PackageNotFoundError
from importlib.metadata import version as version_paquet
from pathlib import Path
from typing import Annotated, Any, Literal

from fastapi import FastAPI, Header, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, RedirectResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, RootModel
from starlette.exceptions import HTTPException as ExceptionHttp

from insta_sender.compte.etat import nouvel_etat
from insta_sender.configuration.journalisation import journal
from insta_sender.configuration.parametres import Parametres, fichier_env
from insta_sender.interface import operations
from insta_sender.interface.appareils import (
    TYPE_FLUX,
    RegistreAppareils,
    plateforme_depuis,
    primitive_depuis,
)
from insta_sender.interface.operations import (
    Contexte,
    Echec,
    EchecOperation,
    ErreurOperation,
    construire_contexte,
    ouvrir_depot,
)
from insta_sender.interface.travaux import Registre
from insta_sender.scenario import edition
from insta_sender.scenario.chargeur import charger_regles
from insta_sender.transport.appareil import Plateforme
from insta_sender.transport.modeles import Capture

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


@dataclass(frozen=True)
class ConfigurationApi:
    """Ce que le serveur fixe a son demarrage ; le reste se relit a chaque requete."""

    mode: str = "local"
    origines: tuple[str, ...] = ()
    hotes: frozenset[str] = HOTES_LOCAUX
    fichier_env: Path = field(default_factory=fichier_env)
    bac_a_sable: bool = False
    flux_max_s: float = 600.0
    """Duree maximale d'un flux video regarde depuis le site."""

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


class CorpsSession(_Corps):
    """Prendre la main : l'etiquette que l'equipe verra sur le telephone."""

    etiquette: str = Field("insta-sender site", min_length=1, max_length=64)


Coordonnee = Annotated[int, Field(ge=0, le=10_000)]


class ActionTap(_Corps):
    """Une pression breve en (x, y), pixels de la capture."""

    type: Literal["tap"]
    x: Coordonnee
    y: Coordonnee


class ActionAppuiLong(_Corps):
    """Une pression tenue `appui_ms` millisecondes."""

    type: Literal["appui_long"]
    x: Coordonnee
    y: Coordonnee
    appui_ms: int = Field(ge=0, le=10_000)


class ActionBalayage(_Corps):
    """Un balayage de (x1, y1) a (x2, y2), au rythme de la plateforme."""

    type: Literal["balayage"]
    x1: Coordonnee
    y1: Coordonnee
    x2: Coordonnee
    y2: Coordonnee


class ActionDefilement(_Corps):
    """Faire defiler la vue de `dy` pixels a partir de (x, y), positif vers le bas."""

    type: Literal["defilement"]
    x: Coordonnee
    y: Coordonnee
    dy: int = Field(ge=-10_000, le=10_000)


class ActionTexte(_Corps):
    """Saisir un texte dans le champ qui a le focus."""

    type: Literal["texte"]
    texte: str = Field(min_length=1, max_length=4096)


class ActionTouche(_Corps):
    """Presser un bouton systeme."""

    type: Literal["touche"]
    nom: Literal["accueil", "multitache", "verrouillage", "entree", "effacer"]


class ActionRecentrer(_Corps):
    """Remettre le pointeur a une position connue."""

    type: Literal["recentrer"]


class CorpsAction(
    RootModel[
        Annotated[
            ActionTap
            | ActionAppuiLong
            | ActionBalayage
            | ActionDefilement
            | ActionTexte
            | ActionTouche
            | ActionRecentrer,
            Field(discriminator="type"),
        ]
    ]
):
    """Une action sur un telephone, distinguee par `type`."""


# ---------------------------------------------------------------------------
# Reponses
# ---------------------------------------------------------------------------


def _enveloppe_echec(echec: Echec) -> JSONResponse:
    return JSONResponse(echec.enveloppe(), status_code=echec.statut_http)


def _une_erreur(code: str, message: str, donnees: Any = None) -> JSONResponse:
    return _enveloppe_echec(Echec([{"code": code, "message": message}], donnees))


def version_du_fichier(donnees: Any) -> str | None:
    """La version du fichier tel qu'il est sur le disque apres la requete, pour l'`ETag`.

    Une edition a blanc rend la version qu'aurait le fichier : l'`ETag` doit
    rester celle qu'il a, `version_avant`, sinon le site enverrait ensuite une
    version qui n'a jamais existe et se ferait refuser en 412.
    """
    if not isinstance(donnees, dict):
        return None
    if "version_avant" in donnees:
        version = donnees.get("version") if donnees.get("ecrit") else donnees["version_avant"]
    else:
        version = donnees.get("version")
    return version if isinstance(version, str) else None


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
            return plateforme_depuis(parametres, ips_flux=5)

        telephones = RegistreAppareils(ouvrir, duree_max_flux_s=reglages.flux_max_s)
    appareils = telephones

    @asynccontextmanager
    async def cycle_de_vie(_application: FastAPI) -> AsyncIterator[None]:
        yield
        travaux.fermer()
        appareils.fermer()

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
        return _une_erreur("argument", message or "requete invalide", {"champs": champs})

    @application.exception_handler(ExceptionHttp)
    async def erreur_http(_requete: Request, erreur: ExceptionHttp) -> JSONResponse:
        """Route inconnue ou methode refusee : la meme enveloppe que le reste."""
        codes = {404: "api.route_inconnue", 405: "api.methode"}
        reponse = _une_erreur(codes.get(erreur.status_code, "api.http"), str(erreur.detail))
        reponse.status_code = erreur.status_code
        return reponse

    def repondre(operation: Callable[[Contexte], Any], etag: bool = True) -> JSONResponse:
        try:
            donnees = operations.executer(fabrique, operation)
        except EchecOperation as echec:
            return _enveloppe_echec(echec.echec)
        reponse = JSONResponse(operations.reussite(donnees))
        version = version_du_fichier(donnees) if etag else None
        if version is not None:
            reponse.headers["ETag"] = f'"{version}"'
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
                "bac_a_sable": reglages.bac_a_sable,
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
        # La version rendue est celle du texte valide, pas celle du fichier : pas d'ETag.
        return repondre(
            lambda contexte: operations.valider_texte_regles(
                contexte, texte=demande.texte, profil=demande.profil, variante=demande.variante
            ),
            etag=False,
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

    # --- telephones : flux et controle ---------------------------------------

    def repondre_appareil(travail: Callable[[], Any]) -> JSONResponse:
        if reglages.mode != "local":
            return _une_erreur(
                "api.interdit", "les telephones ne se pilotent a distance qu'avec un JWT"
            )
        try:
            donnees = travail()
        except Exception as erreur:
            return _enveloppe_echec(operations.traduire_erreur(erreur))
        return JSONResponse(operations.reussite(donnees))

    @application.get("/appareils")
    def lister_appareils() -> JSONResponse:
        """Les telephones de la plateforme configuree : en ligne, diffuse, version d'iOS."""
        return repondre_appareil(appareils.lister)

    @application.get("/appareils/{identifiant}")
    def decrire_appareil(identifiant: str) -> JSONResponse:
        """Etat, qui le tient, capacites, credits du jour, session et flux en cours."""
        return repondre_appareil(lambda: appareils.decrire(identifiant))

    @application.get("/appareils/{identifiant}/capture", response_model=None)
    def capturer_appareil(identifiant: str) -> Response:
        """Une capture JPEG a l'instant ; 10 credits chez ALI."""
        capturees: list[Capture] = []
        reponse = repondre_appareil(lambda: capturees.append(appareils.capturer(identifiant)))
        if reponse.status_code != 200:
            return reponse
        capture = capturees[0]
        return Response(
            capture.donnees, media_type="image/jpeg", headers={"Cache-Control": "no-store"}
        )

    @application.get("/appareils/{identifiant}/flux", response_model=None)
    def regarder_appareil(identifiant: str) -> Response:
        """Le flux d'images en MJPEG : une balise `<img>` l'affiche telle quelle.

        Un seul flux par telephone, partage entre les spectateurs ; il se ferme
        quand le dernier part, et chaque spectateur est coupe au bout de
        `INSTA_API_FLUX_MAX_MINUTES`.
        """
        images: list[Any] = []
        echec = repondre_appareil(lambda: images.append(appareils.regarder(identifiant)))
        if echec.status_code != 200:
            return echec
        return StreamingResponse(
            images[0], media_type=TYPE_FLUX, headers={"Cache-Control": "no-store"}
        )

    @application.post("/appareils/{identifiant}/session")
    def prendre_appareil(identifiant: str, corps: CorpsSession) -> JSONResponse:
        """Prend la main sous une etiquette visible par l'equipe ; jamais a quelqu'un."""
        return repondre_appareil(lambda: appareils.prendre(identifiant, corps.etiquette))

    @application.delete("/appareils/{identifiant}/session")
    def rendre_appareil(identifiant: str) -> JSONResponse:
        """Rend la main ; sans effet si on ne la tenait pas."""
        return repondre_appareil(lambda: appareils.rendre(identifiant))

    @application.post("/appareils/{identifiant}/actions")
    def agir_appareil(identifiant: str, corps: CorpsAction) -> JSONResponse:
        """Une action en pixels de capture, dans la session prise ; rend l'accuse."""
        return repondre_appareil(
            lambda: appareils.executer(identifiant, primitive_depuis(corps.root.model_dump()))
        )

    # --- demonstration ------------------------------------------------------

    if DOSSIER_DEMO.is_dir():
        application.mount("/demo", StaticFiles(directory=DOSSIER_DEMO, html=True), name="demo")

        async def accueil(_requete: Request) -> RedirectResponse:
            return RedirectResponse("/demo/")

        application.add_route("/", accueil, methods=["GET"])

    application.state.registre = travaux
    application.state.telephones = appareils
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
        application.state.telephones.fermer()


def _version_outil() -> str:
    try:
        return version_paquet("insta-sender")
    except PackageNotFoundError:
        return "inconnue"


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
