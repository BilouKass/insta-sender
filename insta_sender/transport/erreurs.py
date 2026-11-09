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


class PlateformeIndisponible(ErreurPlateforme):
    """La plateforme demandee n'est pas connue, ou son adaptateur n'est pas installe."""

    code = "plateforme.indisponible"
