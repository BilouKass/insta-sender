"""Les parametres d'execution, lus dans l'environnement.

Decision Q13 : les secrets vivent hors du depot. Le fichier `.env` de la racine du
projet est lu s'il existe ; il est dans `.gitignore`.

**Deux modes d'authentification, l'un ou l'autre.** Le mode jeton lit le jeton
Bearer dans `GEELARK_TOKEN`, le meme nom que le CLI officiel, donc un poste deja
configure pour lui l'est pour nous. Le mode cle lit la paire `GEELARK_APP_ID` et
`GEELARK_API_KEY`, l'identifiant d'equipe et la cle d'API de la page API du client
GeeLark, et signe chaque requete. Les deux ont ete verifies sur l'API reelle le
2026-10-02. Quand les deux sont poses, le jeton l'emporte : c'est le mode le moins
cher, aucune empreinte a calculer. Sans aucun des deux, le chargement echoue en
nommant `geelark_token`, le champ qu'un poste neuf cherche en premier.

Les noms de variables sont ceux des champs, en majuscules. Un champ inconnu dans
l'environnement est ignore, un champ connu mal forme fait echouer le chargement
avant le premier appel reseau : on ne decouvre pas un delai illisible au milieu
d'une session facturee.

**Les chemins ne dependent pas du repertoire courant.** Le `.env` et le dossier des
donnees sont ancres sur la racine du projet. Sinon une commande lancee depuis un
autre dossier lirait un autre `.env` et balaierait un autre dossier de baux, vide :
un telephone laisse allume par un processus tue resterait allume sans un mot. Un
`DOSSIER_DONNEES` relatif se resout lui aussi contre la racine, et un chemin absolu
reste la porte de sortie pour une installation hors de l'arbre source.

**Les secrets ne partent jamais en clair.** L'URL de l'API doit etre en `https`, sauf
vers la machine locale, pour les tests.
"""

from __future__ import annotations

from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from pydantic import Field, SecretStr, ValidationError, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

URL_GEELARK_PAR_DEFAUT = "https://openapi.geelark.com/open/v1"

RACINE_PROJET = Path(__file__).resolve().parents[2]
"""La racine de l'arbre source. Juste tant que le paquet est installe en mode editable."""

HOTES_LOCAUX = frozenset({"localhost", "127.0.0.1", "::1"})

ModeAuthentification = Literal["jeton", "cle"]


class Parametres(BaseSettings):
    """Tout ce qu'une commande a besoin de savoir sur son environnement."""

    model_config = SettingsConfigDict(
        env_file=RACINE_PROJET / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
        # `GEELARK_TOKEN=` sans valeur serait sinon un Bearer vide, donc un 40003 au
        # premier appel au lieu du mode cle ou d'une erreur de parametres claire.
        env_ignore_empty=True,
    )

    geelark_token: SecretStr | None = Field(
        default=None,
        description=(
            "jeton Bearer de l'API GeeLark, mode jeton ; obligatoire sans la paire"
            " GEELARK_APP_ID et GEELARK_API_KEY, et prioritaire sur elle"
        ),
    )
    geelark_app_id: str | None = Field(
        default=None,
        description=(
            "identifiant d'equipe du mode cle, avec GEELARK_API_KEY ; inutile avec le jeton"
        ),
    )
    geelark_api_key: SecretStr | None = Field(
        default=None,
        description="cle d'API du mode cle, signe chaque requete ; inutile avec le jeton",
    )
    geelark_url: str = Field(
        default=URL_GEELARK_PAR_DEFAUT, description="base de l'API, prefixe /open/v1 compris"
    )
    delai_http_s: float = Field(default=30.0, gt=0, description="delai d'un appel HTTP")
    delai_demarrage_s: float = Field(
        default=180.0, gt=0, description="attente maximale du demarrage d'un telephone"
    )
    delai_adb_s: float = Field(
        default=60.0, gt=0, description="attente maximale des coordonnees ADB apres activation"
    )
    adb: str = Field(
        default="adb",
        description=(
            "executable adb ; `adb` le cherche dans le PATH puis prend celui"
            " qu'embarque adbutils, un chemin complet force ce chemin"
        ),
    )
    dossier_donnees: Path = Field(
        default=RACINE_PROJET / "donnees",
        description="racine des etats, baux et journaux locaux ; relatif = sous la racine",
    )
    duree_max_bail_min: float = Field(
        default=120.0,
        gt=0,
        description="au-dela, un bail est orphelin meme si son processus semble vivre",
    )

    @field_validator("geelark_url")
    @classmethod
    def _https_obligatoire(cls, url: str) -> str:
        """Le jeton et les mots de passe ne partent jamais en clair."""
        parties = urlsplit(url)
        if parties.scheme == "https" and parties.hostname:
            return url
        if parties.scheme == "http" and parties.hostname in HOTES_LOCAUX:
            return url
        raise ValueError("l'URL de l'API doit etre en https, sauf vers la machine locale")

    @field_validator("dossier_donnees")
    @classmethod
    def _ancrer_sur_la_racine(cls, dossier: Path) -> Path:
        """Un chemin relatif se lit depuis la racine du projet, jamais le dossier courant."""
        return dossier if dossier.is_absolute() else RACINE_PROJET / dossier

    @model_validator(mode="after")
    def _un_mode_d_authentification(self) -> Parametres:
        """Le jeton, ou la paire complete. L'erreur porte sur `geelark_token`.

        Une erreur de modele n'aurait pas de champ, et la ligne de commande ne
        saurait pas quoi nommer. On fabrique donc une erreur de champ, placee sur
        le jeton, qui est ce qu'un poste neuf cherche en premier. L'entree n'y est
        pas recopiee : le `.env` entier passerait sinon dans le message.
        """
        if self.geelark_token is not None:
            return self
        if self.geelark_app_id and self.geelark_api_key is not None:
            return self
        raise ValidationError.from_exception_data(
            self.__class__.__name__,
            [
                {
                    "type": "value_error",
                    "loc": ("geelark_token",),
                    "input": None,
                    "ctx": {
                        "error": ValueError(
                            "GEELARK_TOKEN, le jeton Bearer, ou la paire GEELARK_APP_ID"
                            " et GEELARK_API_KEY est obligatoire"
                        )
                    },
                }
            ],
        )

    @property
    def mode_authentification(self) -> ModeAuthentification:
        """`jeton` si le Bearer est pose, `cle` sinon. Le jeton l'emporte sur la paire."""
        return "jeton" if self.geelark_token is not None else "cle"

    @property
    def dossier_baux(self) -> Path:
        """Ou vivent les baux des telephones allumes."""
        return self.dossier_donnees / "baux"


def charger_parametres(**surcharges: object) -> Parametres:
    """Lit l'environnement et le `.env` de la racine, avec des surcharges pour les tests."""
    return Parametres(**surcharges)  # type: ignore[arg-type]
