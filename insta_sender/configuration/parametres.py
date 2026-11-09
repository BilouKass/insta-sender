"""Les parametres d'execution, lus dans l'environnement.

Decision Q13 : les secrets vivent hors du depot. Le fichier `.env` de la racine du
projet est lu s'il existe ; il est dans `.gitignore`. Les variables portent le
prefixe `INSTA_` : `INSTA_DOSSIER_DONNEES`, `INSTA_REGLES`, `INSTA_DEPOT`,
`INSTA_NIVEAU_JOURNAL`.

Les chemins relatifs sont ancres sur la racine du projet, jamais sur le dossier
courant : une commande lancee d'ailleurs lit les memes donnees. Aucun secret n'est
encore necessaire ; la cle iRemotech viendra avec le paquet `transport`.
"""

from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

RACINE = Path(__file__).resolve().parent.parent.parent
"""La racine du depot : le dossier qui contient `pyproject.toml`."""


class Parametres(BaseSettings):
    """Ce qu'une commande lit avant de commencer."""

    model_config = SettingsConfigDict(
        env_prefix="INSTA_",
        env_file=RACINE / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    dossier_donnees: Path = Field(
        default=RACINE / "donnees",
        description="etats de compte, base SQLite, rapports",
    )
    regles: Path = Field(
        default=RACINE / "regles" / "warmup_client.yaml",
        description="le fichier de regles par defaut des commandes",
    )
    depot: Literal["json", "sqlite"] = Field(
        default="json",
        description="l'implementation de DepotComptes : un JSON par compte, ou SQLite",
    )
    niveau_journal: str = Field(default="info", description="debug, info, warning, error")
    plateforme: Literal["rejeu", "iremotech", "aliremote"] = Field(
        default="rejeu",
        description="la plateforme d'appareils, construite par transport.fabrique",
    )
    aliremote_cle: SecretStr | None = Field(
        default=None,
        description="cle d'API ALI Remote, ali_live_<id>_<secret>, a garder dans .env",
    )
    aliremote_url: str = Field(
        default="https://api.aliremote.com/api/v1",
        description="la base de l'API ALI Remote",
    )
    aliremote_appareil: str | None = Field(
        default=None,
        description="le seul telephone que les tests reels ont le droit de toucher",
    )
    aliremote_live: bool = Field(
        default=False,
        description="ouvrir le canal temps reel (session live) a chaque session",
    )
    aliremote_plafond_credits: float = Field(
        default=300.0,
        description="credits qu'une session de test peut depenser au plus",
    )

    @field_validator("dossier_donnees", "regles", mode="after")
    @classmethod
    def _ancrer(cls, chemin: Path) -> Path:
        """Un chemin relatif se lit depuis la racine du projet."""
        return chemin if chemin.is_absolute() else RACINE / chemin

    @property
    def dossier_comptes(self) -> Path:
        """Le dossier du depot JSON."""
        return self.dossier_donnees / "comptes"

    @property
    def base_sqlite(self) -> Path:
        """Le fichier du depot SQLite."""
        return self.dossier_donnees / "insta.sqlite3"


def charger_parametres(**surcharges: object) -> Parametres:
    """Lit l'environnement et le `.env` ; les surcharges nommees l'emportent."""
    return Parametres(**surcharges)  # type: ignore[arg-type]
