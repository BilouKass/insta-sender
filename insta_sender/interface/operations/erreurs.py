"""Les erreurs : une exception, un code stable, un statut HTTP, et l'enveloppe.

C'est ici, une seule fois, qu'une exception devient un code stable : que
`insta compte etat inconnu` et `GET /comptes/inconnu` repondent le meme
`compte.inconnu`. Chaque code porte le statut HTTP que l'API renverra.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, NotRequired, TypedDict

from pydantic import ValidationError

from insta_sender.acces.utilisateurs import ErreurAcces
from insta_sender.configuration.fichiers import ErreurPersistance
from insta_sender.configuration.journalisation import journal
from insta_sender.configuration.verrou import ErreurVerrou
from insta_sender.interface.operations.contexte import Contexte
from insta_sender.persistance.affectations import ErreurAffectation
from insta_sender.scenario.edition import ErreurEdition
from insta_sender.scenario.schema import ErreurRegles
from insta_sender.transport.erreurs import ErreurPlateforme

_journal = journal("interface.operations")


class ErreurOperation(Exception):
    """Un echec prevu, qui porte deja son code stable : `compte.inconnu`..."""

    def __init__(self, code: str, message: str, donnees: Any = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.donnees = donnees


STATUT_HTTP: dict[str, int] = {
    "argument": 400,
    "fichier.introuvable": 404,
    "compte.inconnu": 404,
    # Affectations compte, telephone, pseudo, ajoutees le 2026-11-12.
    "affectation.invalide": 422,
    "affectation.existante": 409,
    "affectation.telephone_plein": 409,
    "affectation.inconnue": 404,
    "regles.structure": 422,
    "regles.semantique": 422,
    "regles.chemin": 404,
    "regles.operation": 400,
    "regles.version_perimee": 412,
    "regles.version_inconnue": 404,
    "regles.version_requise": 428,
    "parametres.inconnus": 400,
    # Mode distant, ajoute le 2026-11-15 : utilisateurs, connexion, roles.
    "utilisateur.invalide": 422,
    "utilisateur.existant": 409,
    "utilisateur.inconnu": 404,
    "invitation.invalide": 410,
    "auth.requise": 401,
    "auth.refusee": 401,
    "auth.limite_debit": 429,
    "auth.non_configuree": 503,
    "api.https_requis": 403,
    "organisateur.deja_lance": 409,
    "organisateur.non_lance": 409,
    "api.interdit": 403,
    "api.hote_refuse": 400,
    "api.route_inconnue": 404,
    "api.methode": 405,
    "dependance.manquante": 500,
    "travail.inconnu": 404,
    "parametres.invalides": 422,
    "non_ecrit": 501,
    "interrompu": 503,
    "interne": 500,
    # Telephones, ajoutes le 2026-11-10 : les codes de transport.erreurs.
    "appareil.inconnu": 404,
    "appareil.controle_repris": 409,
    "appareil.session_requise": 409,
    "appareil.sans_flux": 409,
    "appareil.hors_ligne": 503,
    "appareil.diffusion_coupee": 503,
    "appareil.sans_reponse": 504,
    "appareil.canal_perdu": 503,
    "plateforme.injoignable": 504,
    "persistance.corrompue": 500,
    "persistance.verrou": 503,
    "primitive.non_supportee": 422,
    "plateforme.limite_debit": 429,
    "plateforme.forfait_epuise": 429,
    "plateforme.acces_refuse": 403,
    "plateforme.indisponible": 503,
    "plateforme.erreur": 502,
}
"""Le statut HTTP de chaque code. Un code absent de la table vaut 500."""


class ErreurRendue(TypedDict):
    """Une erreur de l'enveloppe : son code stable et un message lisible."""

    code: str
    message: str


class Enveloppe(TypedDict):
    """L'enveloppe `{"ok", "donnees", "erreurs"}` que rendent la CLI et l'API."""

    ok: bool
    donnees: Any
    erreurs: list[ErreurRendue]


@dataclass(frozen=True)
class Echec:
    """Un echec traduit : des erreurs a code stable, et des donnees d'appoint."""

    erreurs: list[ErreurRendue]
    donnees: Any = None

    @property
    def statut_http(self) -> int:
        """Le statut du premier code : c'est lui qui nomme l'echec."""
        return STATUT_HTTP.get(self.erreurs[0]["code"], 500) if self.erreurs else 500

    def enveloppe(self) -> Enveloppe:
        """L'enveloppe `{"ok", "donnees", "erreurs"}` d'un echec."""
        return {"ok": False, "donnees": self.donnees or {}, "erreurs": self.erreurs}


class EchecOperation(Exception):
    """Porte un `Echec` deja traduit jusqu'a l'interface qui le rend."""

    def __init__(self, echec: Echec) -> None:
        super().__init__(echec.erreurs[0]["message"] if echec.erreurs else "echec")
        self.echec = echec


def reussite(donnees: Any) -> Enveloppe:
    """L'enveloppe `{"ok", "donnees", "erreurs"}` d'une reussite."""
    return {"ok": True, "donnees": donnees, "erreurs": []}


def une_erreur(code: str, message: str, donnees: Any = None) -> Echec:
    """Un echec a une seule erreur : le cas de presque toutes les operations."""
    return Echec([{"code": code, "message": message}], donnees)


class DonneesPlateforme(TypedDict):
    """Les donnees d'appoint d'une erreur de plateforme, chacune seulement si connue."""

    code_plateforme: NotRequired[str]
    reessayer_dans_s: NotRequired[float]
    effet_incertain: NotRequired[bool]


def _donnees_plateforme(erreur: ErreurPlateforme) -> DonneesPlateforme:
    """Ce qu'un appelant doit savoir pour reagir : code d'origine, delai, effet incertain."""
    donnees: DonneesPlateforme = {}
    if erreur.code_plateforme is not None:
        donnees["code_plateforme"] = erreur.code_plateforme
    if erreur.reessayer_dans_s is not None:
        donnees["reessayer_dans_s"] = erreur.reessayer_dans_s
    effet_incertain = getattr(erreur, "effet_incertain", None)
    if effet_incertain is not None:
        donnees["effet_incertain"] = effet_incertain
    return donnees


class ChampFautif(TypedDict):
    """Un champ refuse par la validation : son chemin, le type d'erreur, le message."""

    champ: str
    type: str
    message: str


def champs_fautifs(erreur: ValidationError) -> list[ChampFautif]:
    """Nomme les champs fautifs sans jamais recopier une valeur lue.

    Le texte d'une `ValidationError` porte le dictionnaire d'entree complet, et
    pydantic-settings y met toutes les variables du `.env` : un secret pose a cote
    sortirait en clair.
    """
    return [
        {"champ": ".".join(str(p) for p in e["loc"]), "type": e["type"], "message": e["msg"]}
        for e in erreur.errors(include_input=False, include_url=False)
    ]


def echec_parametres(erreur: ValidationError) -> Echec:
    """Traduit des parametres d'environnement invalides, lus avant toute operation."""
    champs = champs_fautifs(erreur)
    return une_erreur(
        "parametres.invalides",
        "; ".join(f"{c['champ']} : {c['message']}" for c in champs),
        {"champs": champs},
    )


def traduire_erreur(erreur: BaseException) -> Echec:
    """Traduit une exception levee par une operation en codes stables.

    A appeler dans le bloc `except` : une erreur imprevue est journalisee avec sa
    pile, et sort quand meme en code `interne`, pour qu'un agent ait toujours
    quelque chose a lire.
    """
    if isinstance(erreur, ErreurOperation):
        return une_erreur(erreur.code, erreur.message, erreur.donnees)
    if isinstance(erreur, ErreurEdition):
        return une_erreur(erreur.code, erreur.message)
    if isinstance(erreur, ErreurPersistance | ErreurVerrou):
        return une_erreur(erreur.code, erreur.message, {"fichier": str(erreur.chemin)})
    if isinstance(erreur, ErreurPlateforme):
        return une_erreur(erreur.code, erreur.message, _donnees_plateforme(erreur) or None)
    if isinstance(erreur, ErreurRegles):
        lignes = [ligne.strip(" -") for ligne in str(erreur).splitlines() if ligne.strip(" -")]
        if lignes and lignes[0].startswith("Validation semantique"):
            lignes = lignes[1:]
        return Echec(
            [{"code": "regles.semantique", "message": ligne} for ligne in lignes or ["?"]]
        )
    if isinstance(erreur, ValidationError):
        champs = champs_fautifs(erreur)
        return Echec(
            [
                {"code": "regles.structure", "message": f"{c['champ']} : {c['message']}"}
                for c in champs
            ],
            {"champs": champs},
        )
    if isinstance(erreur, FileNotFoundError):
        return une_erreur("fichier.introuvable", str(erreur.filename or erreur))
    if isinstance(erreur, NotImplementedError):
        return une_erreur("non_ecrit", str(erreur))
    if isinstance(erreur, ErreurAffectation):
        return une_erreur(erreur.code, str(erreur))
    if isinstance(erreur, ErreurAcces):
        return une_erreur(erreur.code, erreur.message)
    if isinstance(erreur, ValueError):
        return une_erreur("argument", str(erreur))
    if isinstance(erreur, KeyboardInterrupt):
        return une_erreur("interrompu", str(erreur) or "interruption")
    _journal.exception("operation.erreur_interne")
    return une_erreur("interne", f"{type(erreur).__name__}: {erreur}"[:500])


def executer(fabrique: Callable[[], Contexte], operation: Callable[[Contexte], Any]) -> Any:
    """Construit le contexte puis execute ; leve `EchecOperation` avec l'echec traduit.

    C'est le seul endroit ou une exception devient un code stable. La ligne de
    commande et l'API n'ont plus qu'a rendre l'echec a leur facon.
    """
    try:
        contexte = fabrique()
    except ValidationError as erreur:
        raise EchecOperation(echec_parametres(erreur)) from erreur
    try:
        return operation(contexte)
    except (Exception, KeyboardInterrupt) as erreur:
        raise EchecOperation(traduire_erreur(erreur)) from erreur
