"""Ce que les routes partagent : les services du serveur et l'unique facon de repondre.

Chaque route demande `Services` par la dependance `ServicesApi`, et rend ce que
`repondre` construit : l'enveloppe `{"ok", "donnees", "erreurs"}`, le statut
HTTP du code d'erreur, et l'`ETag` quand les donnees portent la version du
fichier de regles.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from importlib.metadata import PackageNotFoundError
from importlib.metadata import version as version_paquet
from typing import TYPE_CHECKING, Annotated, Any

from fastapi import Depends, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict

from insta_sender.interface import operations
from insta_sender.interface.appareils import RegistreAppareils
from insta_sender.interface.operations import Contexte, Echec, EchecOperation, ErreurOperation
from insta_sender.interface.travaux import Registre

if TYPE_CHECKING:
    from insta_sender.interface.api import ConfigurationApi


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

    def avec_contexte(self, operation: Callable[[Contexte], Any]) -> Callable[[], Any]:
        """Le travail qui construit le contexte de la requete, puis execute l'operation."""
        return lambda: operations.executer(self.fabrique, operation)


def services(requete: Request) -> Services:
    """La dependance FastAPI : les services que `creer_application` a poses."""
    trouves: Services = requete.app.state.services
    return trouves


ServicesApi = Annotated[Services, Depends(services)]
"""Le parametre qu'une route declare pour recevoir les services."""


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
