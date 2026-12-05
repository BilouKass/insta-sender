"""Ce que les routes partagent : les services du serveur et l'unique facon de repondre.

Chaque route demande `Services` par la dependance `ServicesApi`, et rend ce que
`repondre` construit : l'enveloppe `{"ok", "donnees", "erreurs"}`, le statut
HTTP du code d'erreur, et l'`ETag` quand les donnees portent la version du
fichier de regles.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from importlib.metadata import PackageNotFoundError
from importlib.metadata import version as version_paquet
from typing import TYPE_CHECKING, Annotated, Any

from fastapi import Depends, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict

from insta_sender.acces.jetons import AUDIENCE, AUDIENCE_IMAGE, Defis, Limiteur, verifier_jeton
from insta_sender.acces.passkeys import Ceremonies
from insta_sender.acces.utilisateurs import RegistreUtilisateurs, au_moins
from insta_sender.interface import operations
from insta_sender.interface.appareils import RegistreAppareils
from insta_sender.interface.operations import Contexte, Echec, EchecOperation, ErreurOperation
from insta_sender.interface.routes.droits import ROUTES_IMAGE, role_exige
from insta_sender.interface.travaux import Registre

if TYPE_CHECKING:
    from insta_sender.interface.configuration_api import ConfigurationApi


class Corps(BaseModel):
    """La base des corps de requete : un champ inconnu est une erreur, pas un oubli."""

    model_config = ConfigDict(extra="forbid")


@dataclass(frozen=True)
class Services:
    """Ce que le serveur garde d'une requete a l'autre, partage par toutes les routes."""

    fabrique: Callable[[], Contexte]
    """Construit le contexte de chaque requete : un parametre change vaut aussitot."""
    reglages: ConfigurationApi
    travaux: Registre
    appareils: RegistreAppareils
    defis: Defis = field(default_factory=Defis)
    """Les defis de connexion SSH en cours (mode distant, 2026-11-15)."""
    limiteur: Limiteur = field(default_factory=Limiteur)
    """Essais de connexion par minute : 30 par adresse IP, 10 par nom."""
    ceremonies: Ceremonies = field(default_factory=Ceremonies)
    """Les defis WebAuthn en cours."""
    organisateurs: Any = None
    """Les organisateurs lances par l'API, un par telephone (W4)."""

    def avec_contexte(self, operation: Callable[[Contexte], Any]) -> Callable[[], Any]:
        """Le travail qui construit le contexte de la requete, puis execute l'operation."""
        return lambda: operations.executer(self.fabrique, operation)


def services(requete: Request) -> Services:
    """La dependance FastAPI : les services que `creer_application` a poses."""
    trouves: Services = requete.app.state.services
    return trouves


ServicesApi = Annotated[Services, Depends(services)]
"""Le parametre qu'une route declare pour recevoir les services."""


# ---------------------------------------------------------------------------
# Qui appelle, et a-t-il le droit (mode distant, 2026-11-15)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Appelant:
    """La personne derriere la requete, et son role du moment."""

    nom: str
    role: str


APPELANT_LOCAL = Appelant("local", "admin")
"""En mode local, l'API n'ecoute que sur la machine : celui qui l'appelle a tous les droits."""


def nom_d_hote(entete: str) -> str:
    """Le nom d'un en-tete `Host`, sans port ni crochets : `[::1]:8765` donne `::1`."""
    if entete.startswith("["):
        return entete[1:].split("]", 1)[0]
    return entete.rsplit(":", 1)[0] if entete.count(":") == 1 else entete


def nom_de_route(requete: Request) -> str:
    """`METHODE /chemin` de la route servie, avec ses `{parametres}` : la cle des droits."""
    route = requete.scope.get("route")
    chemin = getattr(route, "path", None) or requete.url.path
    return f"{requete.method} {chemin}"


def _jeton_presente(requete: Request, route: str) -> tuple[str | None, str]:
    """Le jeton de la requete et son audience : en-tete `Authorization`, ou ticket d'image."""
    entete = requete.headers.get("authorization", "")
    schema, _, valeur = entete.partition(" ")
    if schema.lower() == "bearer" and valeur.strip():
        return valeur.strip(), AUDIENCE
    ticket = requete.query_params.get("ticket")
    if route in ROUTES_IMAGE and ticket:
        return ticket, AUDIENCE_IMAGE
    return None, AUDIENCE


def autoriser(requete: Request) -> None:
    """La dependance de toute route : en distant, un jeton valide et un role suffisant.

    Pose `requete.state.appelant` (None pour une route publique en distant), que le
    journal d'audit et les routes relisent. Le role est celui du registre au moment
    de la requete, pas celui ecrit dans le jeton.

    Raises:
        EchecOperation: `auth.requise` (401) sans jeton valide, `api.interdit` (403)
            pour un role insuffisant.
    """
    trouves: Services = requete.app.state.services
    if trouves.reglages.mode == "local":
        requete.state.appelant = APPELANT_LOCAL
        return
    route = nom_de_route(requete)
    exige = role_exige(route)
    requete.state.appelant = None
    if exige is None:
        return
    jeton, audience = _jeton_presente(requete, route)
    if jeton is None:
        raise EchecOperation(
            operations.une_erreur(
                "auth.requise", "jeton requis : Authorization: Bearer <jeton>"
            )
        )
    try:
        contexte = trouves.fabrique()
        registre = RegistreUtilisateurs(contexte.parametres.fichier_utilisateurs)
        utilisateur = verifier_jeton(jeton, trouves.reglages.secret or "", registre, audience)
    except Exception as erreur:
        raise EchecOperation(operations.traduire_erreur(erreur)) from None
    requete.state.appelant = Appelant(utilisateur.nom, utilisateur.role)
    if not au_moins(utilisateur.role, exige):
        raise EchecOperation(
            operations.une_erreur(
                "api.interdit",
                f"{route} exige le role {exige} ;"
                f" {utilisateur.nom} a le role {utilisateur.role}",
            )
        )


def appelant(requete: Request) -> Appelant | None:
    """La personne que `autoriser` a reconnue ; None pour une route publique en distant."""
    trouve: Appelant | None = getattr(requete.state, "appelant", None)
    return trouve


AppelantApi = Annotated[Appelant | None, Depends(appelant)]
"""Le parametre qu'une route declare pour savoir qui l'appelle."""


def auteur(qui: Appelant | None) -> str:
    """Le nom a inscrire au journal d'audit."""
    return qui.nom if qui is not None else "inconnu"


def version_outil() -> str:
    """La version du paquet installe, ou `inconnue` hors installation."""
    try:
        return version_paquet("insta-sender")
    except PackageNotFoundError:
        return "inconnue"


def rendre_echec(echec: Echec) -> JSONResponse:
    """L'enveloppe d'un echec, avec le statut HTTP de son premier code."""
    return JSONResponse(echec.enveloppe(), status_code=echec.statut_http)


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


def repondre(
    travail: Callable[[], Any],
    *,
    etag: bool = True,
    rendu: Callable[[Any], Response] | None = None,
) -> Response:
    """Execute le travail et rend sa reponse ; la seule facon dont une route repond.

    Un `EchecOperation` garde l'echec deja traduit, par exemple les parametres
    invalides du contexte ; toute autre exception est traduite ici en code
    stable. Une reussite rend l'enveloppe JSON, avec l'`ETag` si `etag` et si
    les donnees portent une version, ou ce que `rendu` construit des donnees :
    une image, un flux, un 202.
    """
    try:
        donnees = travail()
    except EchecOperation as echec:
        return rendre_echec(echec.echec)
    except Exception as erreur:
        return rendre_echec(operations.traduire_erreur(erreur))
    if rendu is not None:
        return rendu(donnees)
    reponse = JSONResponse(operations.reussite(donnees))
    version = version_du_fichier(donnees) if etag else None
    if version is not None:
        reponse.headers["ETag"] = f'"{version}"'
    return reponse
