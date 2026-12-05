"""La configuration que le serveur de l'API fixe a son demarrage.

Sortie de `api.py` le 2026-12-05 : `routes/commun.py` en a besoin, et l'importer
depuis `api.py`, qui importe les routes, faisait un cycle.
"""

from __future__ import annotations

import ipaddress
import re
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlparse

from insta_sender.acces.jetons import verifier_secret
from insta_sender.acces.utilisateurs import ErreurAcces
from insta_sender.configuration.parametres import Parametres, fichier_env
from insta_sender.interface.operations.erreurs import ErreurOperation

HOTES_LOCAUX = frozenset({"localhost", "127.0.0.1", "::1"})
"""Les noms sous lesquels la machine locale se presente dans l'en-tete `Host`."""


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
