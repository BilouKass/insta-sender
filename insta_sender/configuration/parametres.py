"""Les parametres d'execution, lus dans l'environnement.

Decision Q13 : les secrets vivent hors du depot. Le fichier `.env` de la racine du
projet est lu s'il existe ; il est dans `.gitignore`. Les variables portent le
prefixe `INSTA_` : `INSTA_DOSSIER_DONNEES`, `INSTA_REGLES`, `INSTA_DEPOT`,
`INSTA_NIVEAU_JOURNAL`.

Les chemins relatifs sont ancres sur la racine du projet, jamais sur le dossier
courant : une commande lancee d'ailleurs lit les memes donnees. Deux secrets, tous
deux dans `.env` : la cle ALI Remote (`INSTA_ALIREMOTE_CLE`, ou `ALIREMOTE_APIKEY`)
et le secret JWT du mode distant de l'API.
"""

from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import AliasChoices, Field, SecretStr, field_validator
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
        # Un champ a alias se passe aussi par son nom : Parametres(aliremote_cle=...).
        populate_by_name=True,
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
        # Deux noms lus : celui du projet d'abord, puis le nom usuel d'ALI Remote.
        validation_alias=AliasChoices("INSTA_ALIREMOTE_CLE", "ALIREMOTE_APIKEY"),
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
    aliremote_plafond_credits: float = Field(
        default=300.0,
        description="credits qu'une session de test peut depenser au plus",
    )
    # La note musicale (2026-11-16) : la partager est une publication, que Baptiste
    # permet ou non ; faux, l'executant abandonne la note juste avant « Share ».
    partager_les_notes: bool = Field(
        default=False,
        description="taper Share sur une note prete ; faux : la note est abandonnee",
    )
    # La publication dans les vraies journees (2026-12-01) : la bibliotheque de contenu,
    # et la permission de publier, que Baptiste donne ou non. A blanc, chaque
    # publication va jusqu'au bouton qui publie, puis s'abandonne.
    bibliotheque: Path | None = Field(
        default=None,
        description="dossier <modele>/<type>/<source>/ des medias a publier ; vide : rien",
    )
    publier: bool = Field(
        default=False,
        description="toucher Your story ou Share : publier pour de vrai",
    )
    plafond_agence: float | None = Field(
        default=None,
        description="credits de toute l'agence au-dela desquels aucune session ne part ;"
        " vide : le forfait inclus du jour",
    )
    incidents_avant_quarantaine: int = Field(
        default=3,
        ge=1,
        description="incidents de suite qui mettent un compte en quarantaine (D7) ;"
        " definition d'un incident : orchestration/incidents.py",
    )
    publication_a_blanc: bool = Field(
        default=False,
        description="jouer chaque publication jusqu'au bouton qui publie, sans le toucher",
    )
    # API HTTP, ajoutee le 2026-11-09. Decision avec Baptiste : le site tourne en
    # local d'abord, sans HTTPS, mais l'adresse reste reglable ; en local, l'API
    # modifie aussi ces parametres ; a distance, il faudra un JWT.
    api_hote: str = Field(
        default="127.0.0.1",
        description="adresse d'ecoute de l'API ; une adresse locale en mode local",
    )
    api_port: int = Field(default=8765, ge=1, le=65535, description="port de l'API")
    api_origines: list[str] = Field(
        default=["http://localhost:5173", "http://127.0.0.1:5173"],
        description='URL du site autorisees a appeler l\'API (CORS), en JSON : ["http://..."]',
    )
    api_mode: Literal["local", "distant"] = Field(
        default="local",
        description="local : sans jeton, sur une adresse locale ; distant : JWT obligatoire",
    )
    api_flux_max_minutes: float = Field(
        default=10.0,
        gt=0,
        le=120,
        description="duree maximale d'un flux regarde depuis le site ; 20 credits/min chez ALI",
    )
    api_jwt_secret: SecretStr | None = Field(
        default=None,
        description="secret de signature des JWT du mode distant, 32 caracteres au moins,"
        " a garder dans .env",
    )
    # Mode distant, ajoute le 2026-11-15 : l'API ecoute en local derriere Caddy, qui
    # sert le HTTPS sur ce domaine ; WebAuthn lie les passkeys a ce meme domaine.
    api_domaine: str | None = Field(
        default=None,
        description="nom de domaine du serveur en mode distant (insta.exemple.fr) ;"
        " les passkeys y sont liees",
    )
    api_pilote_organisateur: Literal["processus", "systemd"] = Field(
        default="processus",
        description="comment l'API lance un organisateur : un processus fils, ou un"
        " service systemd utilisateur insta-organisateur@<telephone> sur le serveur",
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

    @property
    def fichier_affectations(self) -> Path:
        """Quel compte vit sur quel telephone, sous quel pseudo : a cote du depot."""
        return self.dossier_donnees / "affectations.json"

    @property
    def fichier_niches(self) -> Path:
        """Le vocabulaire des niches, a cote du fichier de regles."""
        return self.regles.parent / "niches.yaml"

    @property
    def fichier_utilisateurs(self) -> Path:
        """Qui peut se connecter en mode distant, avec quelles cles et quel role."""
        return self.dossier_donnees / "utilisateurs.json"

    @property
    def fichier_audit(self) -> Path:
        """Le journal de qui a fait quoi, une ligne JSON par evenement."""
        return self.dossier_donnees / "audit.jsonl"

    @property
    def dossier_journees(self) -> Path:
        """Le plan du jour de chaque compte et le statut de ses sessions."""
        return self.dossier_donnees / "journees"

    @property
    def dossier_incidents(self) -> Path:
        """Les incidents et la quarantaine de chaque compte, un fichier par compte (D7)."""
        return self.dossier_donnees / "incidents"

    @property
    def dossier_statuts(self) -> Path:
        """La sante observee de chaque compte, un fichier par compte (statuts, 2026-12-11)."""
        return self.dossier_donnees / "statuts"


def fichier_env() -> Path:
    """Le `.env` que `Parametres` lit, et que l'API reecrit en mode local."""
    return Path(str(Parametres.model_config.get("env_file")))


def charger_parametres(**surcharges: object) -> Parametres:
    """Lit l'environnement et le `.env` ; les surcharges nommees l'emportent."""
    return Parametres(**surcharges)  # type: ignore[arg-type]
