"""Les erreurs de plateforme, a code stable.

Chaque adaptateur traduit les documents RFC 7807 de sa plateforme vers ces
classes, et le reste du projet ne branche que sur elles. Le `code` suit la
convention de la ligne de commande (`interface/cli.py`) : un nom pointe, stable,
qu'un agent peut lire sans analyser de prose.

Les reprises (`tenacity`) vivent dans l'adaptateur, pas ici : une erreur qui
arrive jusqu'au metier est une erreur que la plateforme n'a pas su absorber.
"""

from __future__ import annotations


class ErreurPlateforme(Exception):
    """Racine de toutes les erreurs remontees par une plateforme."""

    code = "plateforme.erreur"

    def __init__(
        self,
        message: str,
        *,
        reessayer_dans_s: float | None = None,
        code_plateforme: str | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.reessayer_dans_s = reessayer_dans_s
        """Delai conseille par la plateforme (`Retry-After`), s'il y en a un."""
        self.code_plateforme = code_plateforme
        """Le code d'origine, `device_offline` par exemple, pour le journal."""


class AppareilInconnu(ErreurPlateforme):
    """Aucun appareil de ce nom n'est atteint par la cle."""

    code = "appareil.inconnu"


class AppareilHorsLigne(ErreurPlateforme):
    """L'appareil ne repond plus a la plateforme."""

    code = "appareil.hors_ligne"


class DiffusionCoupee(ErreurPlateforme):
    """L'appareil est en ligne mais ne recopie plus son ecran : relancer la diffusion."""

    code = "appareil.diffusion_coupee"


class CanalPerdu(ErreurPlateforme):
    """Le canal temps reel du pointeur est tombe ; retomber sur le REST ou le rouvrir.

    A ne pas confondre avec `ControleRepris` : ici personne n'a pris la main, c'est
    la connexion qui a lache.
    """

    code = "appareil.canal_perdu"


class ControleRepris(ErreurPlateforme):
    """Quelqu'un d'autre tient l'appareil : s'arreter, ne pas reessayer."""

    code = "appareil.controle_repris"


class AppareilSansReponse(ErreurPlateforme):
    """L'appareil n'a pas repondu a temps ; rien n'a ete fait, on peut reessayer une fois."""

    code = "appareil.sans_reponse"


class LimiteDebit(ErreurPlateforme):
    """Trop de demandes a la fois ; `reessayer_dans_s` dit quand reprendre."""

    code = "plateforme.limite_debit"


class ForfaitEpuise(ErreurPlateforme):
    """Le forfait du jour ou le plafond de la cle est atteint."""

    code = "plateforme.forfait_epuise"


class AccesRefuse(ErreurPlateforme):
    """Cle invalide, perimetre manquant, appareil hors de portee de la cle."""

    code = "plateforme.acces_refuse"


class PrimitiveNonSupportee(ErreurPlateforme):
    """L'appareil ne sait pas jouer cette primitive ; levee avant tout appel reseau."""

    code = "primitive.non_supportee"


class PlateformeInjoignable(ErreurPlateforme):
    """Pas de reponse exploitable : coupure, delai depasse, ou erreur serveur sans code connu.

    `effet_incertain` vaut vrai quand la requete modifiait quelque chose : le
    telephone a peut-etre agi. L'appelant doit alors relire l'ecran avant de
    rejouer, jamais rejouer a l'aveugle.
    """

    code = "plateforme.injoignable"

    def __init__(
        self,
        message: str,
        *,
        effet_incertain: bool,
        reessayer_dans_s: float | None = None,
        code_plateforme: str | None = None,
    ) -> None:
        super().__init__(
            message, reessayer_dans_s=reessayer_dans_s, code_plateforme=code_plateforme
        )
        self.effet_incertain = effet_incertain


class PlateformeIndisponible(ErreurPlateforme):
    """La plateforme demandee n'est pas connue, ou son adaptateur n'est pas installe."""

    code = "plateforme.indisponible"
