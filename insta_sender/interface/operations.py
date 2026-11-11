"""Les operations de l'outil, communes a la ligne de commande et a l'API HTTP.

Une operation recoit un `Contexte` et des arguments nommes, renvoie des donnees
serialisables en JSON, et signale un echec en levant une exception. Elle ne sait
rien de la facon dont on l'appelle : ni typer, ni HTTP, ni sortie standard.

La traduction d'une exception en code stable vit ici aussi, une seule fois, pour
que `insta compte etat inconnu` et `GET /comptes/inconnu` repondent le meme
`compte.inconnu`. Chaque code porte le statut HTTP que l'API renverra.

Ecrit le 2026-11-09, phase 1 du plan de l'API : le corps des commandes sort de
`cli.py` sans changer leur comportement.
"""

from __future__ import annotations

import json
import os
import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, PrivateAttr, ValidationError, model_validator
from pydantic_core import InitErrorDetails, PydanticCustomError

from insta_sender.configuration.fichiers import ErreurPersistance, ecrire_atomiquement
from insta_sender.configuration.journalisation import configurer_journal, journal
from insta_sender.configuration.parametres import Parametres, charger_parametres, fichier_env
from insta_sender.persistance.depot import DepotComptes, DepotFichiers
from insta_sender.scenario import edition
from insta_sender.scenario.chargeur import (
    charger_regles,
    ligne_de,
    regles_depuis_donnees,
)
from insta_sender.scenario.edition import ErreurEdition, ResultatEdition
from insta_sender.scenario.schema import ErreurRegles, ReglesWarmup
from insta_sender.transport.erreurs import ErreurPlateforme

_journal = journal("interface.operations")


# ---------------------------------------------------------------------------
# Contexte
# ---------------------------------------------------------------------------


@dataclass
class Contexte:
    """Ce dont une operation dispose : les parametres et le depot des comptes."""

    parametres: Parametres
    depot: DepotComptes


def ouvrir_depot(parametres: Parametres) -> DepotComptes:
    """Le depot que les parametres designent : un JSON par compte, ou SQLite."""
    if parametres.depot == "sqlite":
        from insta_sender.persistance.sqlite import DepotSqlite

        return DepotSqlite(parametres.base_sqlite)
    return DepotFichiers(parametres.dossier_comptes)


def construire_contexte() -> Contexte:
    """Lit l'environnement, configure le journal, ouvre le depot."""
    parametres = charger_parametres()
    configurer_journal(parametres.niveau_journal)
    depot = ouvrir_depot(parametres)
    _journal.info(
        "operation.contexte", depot=parametres.depot, donnees=str(parametres.dossier_donnees)
    )
    return Contexte(parametres, depot)


# ---------------------------------------------------------------------------
# Erreurs : une exception, un code stable, un statut HTTP
# ---------------------------------------------------------------------------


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
    "regles.structure": 422,
    "regles.semantique": 422,
    "regles.chemin": 404,
    "regles.operation": 400,
    "regles.version_perimee": 412,
    "regles.version_inconnue": 404,
    "regles.version_requise": 428,
    "parametres.inconnus": 400,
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
    "primitive.non_supportee": 422,
    "plateforme.limite_debit": 429,
    "plateforme.forfait_epuise": 429,
    "plateforme.acces_refuse": 403,
    "plateforme.indisponible": 503,
    "plateforme.erreur": 502,
}
"""Le statut HTTP de chaque code. Un code absent de la table vaut 500."""


@dataclass(frozen=True)
class Echec:
    """Un echec traduit : des erreurs a code stable, et des donnees d'appoint."""

    erreurs: list[dict[str, Any]]
    donnees: Any = None

    @property
    def statut_http(self) -> int:
        """Le statut du premier code : c'est lui qui nomme l'echec."""
        return STATUT_HTTP.get(self.erreurs[0]["code"], 500) if self.erreurs else 500

    def enveloppe(self) -> dict[str, Any]:
        """L'enveloppe `{"ok", "donnees", "erreurs"}` d'un echec."""
        return {"ok": False, "donnees": self.donnees or {}, "erreurs": self.erreurs}


class EchecOperation(Exception):
    """Porte un `Echec` deja traduit jusqu'a l'interface qui le rend."""

    def __init__(self, echec: Echec) -> None:
        super().__init__(echec.erreurs[0]["message"] if echec.erreurs else "echec")
        self.echec = echec


def reussite(donnees: Any) -> dict[str, Any]:
    """L'enveloppe `{"ok", "donnees", "erreurs"}` d'une reussite."""
    return {"ok": True, "donnees": donnees, "erreurs": []}


def _une_erreur(code: str, message: str, donnees: Any = None) -> Echec:
    return Echec([{"code": code, "message": message}], donnees)


def _donnees_plateforme(erreur: ErreurPlateforme) -> dict[str, Any]:
    """Ce qu'un appelant doit savoir pour reagir : code d'origine, delai, effet incertain."""
    donnees: dict[str, Any] = {}
    if erreur.code_plateforme is not None:
        donnees["code_plateforme"] = erreur.code_plateforme
    if erreur.reessayer_dans_s is not None:
        donnees["reessayer_dans_s"] = erreur.reessayer_dans_s
    effet_incertain = getattr(erreur, "effet_incertain", None)
    if effet_incertain is not None:
        donnees["effet_incertain"] = effet_incertain
    return donnees


def champs_fautifs(erreur: ValidationError) -> list[dict[str, str]]:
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
    return _une_erreur(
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
        return _une_erreur(erreur.code, erreur.message, erreur.donnees)
    if isinstance(erreur, ErreurEdition):
        return _une_erreur(erreur.code, erreur.message)
    if isinstance(erreur, ErreurPersistance):
        return _une_erreur(erreur.code, erreur.message, {"fichier": str(erreur.chemin)})
    if isinstance(erreur, ErreurPlateforme):
        return _une_erreur(erreur.code, erreur.message, _donnees_plateforme(erreur) or None)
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
        return _une_erreur("fichier.introuvable", str(erreur.filename or erreur))
    if isinstance(erreur, NotImplementedError):
        return _une_erreur("non_ecrit", str(erreur))
    if isinstance(erreur, ValueError):
        return _une_erreur("argument", str(erreur))
    if isinstance(erreur, KeyboardInterrupt):
        return _une_erreur("interrompu", str(erreur) or "interruption")
    _journal.exception("operation.erreur_interne")
    return _une_erreur("interne", f"{type(erreur).__name__}: {erreur}"[:500])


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


# ---------------------------------------------------------------------------
# regles
# ---------------------------------------------------------------------------


def _chemin_regles(contexte: Contexte, fichier: Path | None) -> Path:
    chemin = fichier if fichier is not None else contexte.parametres.regles
    if not chemin.exists():
        raise FileNotFoundError(str(chemin))
    return chemin


def resumer_regles(regles: ReglesWarmup) -> dict[str, Any]:
    """Ce qu'un fichier de regles charge contient, en une ligne par section."""
    return {
        "version_schema": regles.version_schema,
        "jours": [jour.jour for jour in regles.programme],
        "maintien": regles.maintien is not None,
        "activites": sorted(regles.activites),
        "plans_journee": sorted(regles.plans_journee),
        "profils": sorted(regles.profils),
        "publication": regles.publication is not None,
        "facturation": regles.facturation is not None,
    }


def valider_regles(
    contexte: Contexte,
    *,
    fichier: Path | None = None,
    profil: str | None = None,
    variante: str | None = None,
) -> dict[str, Any]:
    """Valide structure, semantique et expressions ; resume ce qui a ete charge."""
    chemin = _chemin_regles(contexte, fichier)
    regles = charger_regles(chemin, profil=profil, variante=variante)
    _journal.info(
        "operation.regles_validees", fichier=str(chemin), profil=profil, variante=variante
    )
    return {"fichier": str(chemin), "profil": profil, "variante": variante} | resumer_regles(
        regles
    )


def schema_regles(*, sortie: Path | None = None) -> dict[str, Any]:
    """Le schema JSON du fichier de regles, ou sa taille s'il est ecrit dans `sortie`."""
    schema = ReglesWarmup.model_json_schema()
    if sortie is None:
        return {"schema": schema}
    texte = json.dumps(schema, indent=2, ensure_ascii=False) + "\n"
    sortie.parent.mkdir(parents=True, exist_ok=True)
    sortie.write_text(texte, encoding="utf-8")
    return {"sortie": str(sortie), "octets": len(texte.encode("utf-8"))}


# ---------------------------------------------------------------------------
# regles : lecture et edition
# ---------------------------------------------------------------------------


def dossier_historique(contexte: Contexte) -> Path:
    """Ou vivent les versions remplacees du fichier de regles et le journal des ecritures."""
    return contexte.parametres.dossier_donnees / "regles_historique"


def _rendre_edition(chemin: Path, resultat: ResultatEdition) -> dict[str, Any]:
    return {
        "fichier": str(chemin),
        "version_avant": resultat.version_avant,
        "version": resultat.version,
        "ecrit": resultat.ecrit,
        "diff": resultat.diff,
    } | resumer_regles(resultat.regles)


def lire_regles(
    contexte: Contexte,
    *,
    fichier: Path | None = None,
    chemin: str | list[str] | None = None,
    texte: bool = False,
) -> dict[str, Any]:
    """Le fichier de regles et sa version : en JSON, un seul element, ou le texte brut.

    La version est celle qu'une modification doit rappeler pour ne pas ecraser
    un changement fait entre-temps.
    """
    source = _chemin_regles(contexte, fichier)
    document = edition.lire_fichier(source)
    donnees: dict[str, Any] = {"fichier": str(source), "version": document.version}
    if texte:
        return donnees | {"texte": document.texte}
    arbre = edition.charger_texte(document.texte)
    if chemin is None:
        return donnees | {"document": edition.vers_json(arbre)}
    return donnees | {
        "chemin": chemin,
        "valeur": edition.vers_json(edition.element(arbre, chemin)),
        "ligne": ligne_de(arbre, chemin),
    }


def modifier_regles(
    contexte: Contexte,
    *,
    operations: list[Any],
    si_version: str | None = None,
    a_blanc: bool = False,
    fichier: Path | None = None,
) -> dict[str, Any]:
    """Applique un lot d'operations au fichier de regles, valide d'un bloc, puis ecrit.

    `si_version` refuse l'ecriture si le fichier a change depuis cette version ;
    `a_blanc` valide et rend le diff sans rien ecrire.
    """
    source = _chemin_regles(contexte, fichier)
    resultat = edition.modifier(
        source,
        edition.lire_operations(operations),
        version_attendue=si_version,
        a_blanc=a_blanc,
        historique=dossier_historique(contexte),
    )
    return _rendre_edition(source, resultat)


def remplacer_texte_regles(
    contexte: Contexte,
    *,
    texte: str,
    si_version: str | None = None,
    a_blanc: bool = False,
    fichier: Path | None = None,
) -> dict[str, Any]:
    """Remplace tout le fichier de regles par un texte YAML, apres validation."""
    source = _chemin_regles(contexte, fichier)
    resultat = edition.remplacer_texte(
        source,
        texte,
        version_attendue=si_version,
        a_blanc=a_blanc,
        historique=dossier_historique(contexte),
    )
    return _rendre_edition(source, resultat)


def historique_regles(contexte: Contexte) -> list[dict[str, Any]]:
    """Les ecritures du fichier de regles, la plus recente d'abord."""
    return edition.lister_historique(dossier_historique(contexte))


def restaurer_regles(
    contexte: Contexte,
    *,
    version: str,
    si_version: str | None = None,
    a_blanc: bool = False,
    fichier: Path | None = None,
) -> dict[str, Any]:
    """Remet le fichier de regles dans une version de l'historique."""
    source = _chemin_regles(contexte, fichier)
    resultat = edition.restaurer(
        source,
        version,
        version_attendue=si_version,
        a_blanc=a_blanc,
        historique=dossier_historique(contexte),
    )
    return _rendre_edition(source, resultat)


def valider_texte_regles(
    contexte: Contexte,
    *,
    texte: str | None = None,
    profil: str | None = None,
    variante: str | None = None,
) -> dict[str, Any]:
    """Valide un texte de regles sans l'ecrire, ou le fichier courant si `texte` manque.

    Le texte passe la meme validation qu'une ecriture : sans profil, puis avec
    chaque profil et chaque bras ; `profil` et `variante` en ajoutent une.
    """
    if texte is None:
        return valider_regles(contexte, profil=profil, variante=variante)
    regles = edition.valider_texte(texte)
    if profil or variante:
        regles = regles_depuis_donnees(edition.charger_brut(texte), profil, variante)
    return {
        "version": edition.version_de(texte),
        "profil": profil,
        "variante": variante,
    } | resumer_regles(regles)


# ---------------------------------------------------------------------------
# parametres : le `.env`, lu et reecrit
# ---------------------------------------------------------------------------

PARAMETRES_AU_DEMARRAGE = frozenset(
    {
        "api_hote",
        "api_port",
        "api_origines",
        "api_mode",
        "api_jwt_secret",
        "api_flux_max_minutes",
        # Le serveur ouvre la plateforme des telephones une fois, au premier appel.
        "plateforme",
        "aliremote_cle",
        "aliremote_url",
        "aliremote_plafond_credits",
    }
)
"""Parametres lus une fois, au lancement du serveur : les changer demande un redemarrage."""


def _variable(nom: str) -> str:
    return f"INSTA_{nom.upper()}"


def _est_secret(nom: str) -> bool:
    return "SecretStr" in str(Parametres.model_fields[nom].annotation)


def _masque(nom: str) -> bool:
    """Vrai si l'environnement du processus definit la variable : il l'emporte sur `.env`."""
    return _variable(nom) in {cle.upper() for cle in os.environ}


def _en_json(valeur: Any) -> Any:
    return json.loads(json.dumps(valeur, ensure_ascii=False, default=str))


def lire_parametres(contexte: Contexte, *, fichier: Path | None = None) -> dict[str, Any]:
    """Les parametres en vigueur, leur variable, et d'ou ils viennent ; jamais un secret.

    Un secret ne dit que s'il est defini. `masque_par_environnement` signale une
    variable posee dans l'environnement du processus : l'ecrire dans `.env` ne
    changerait rien tant qu'elle y est.
    """
    lignes: dict[str, Any] = {}
    for nom, champ in Parametres.model_fields.items():
        valeur = getattr(contexte.parametres, nom)
        ligne: dict[str, Any] = {
            "variable": _variable(nom),
            "description": champ.description,
            "secret": _est_secret(nom),
            "masque_par_environnement": _masque(nom),
            "au_demarrage": nom in PARAMETRES_AU_DEMARRAGE,
        }
        if ligne["secret"]:
            ligne["defini"] = valeur is not None
        else:
            ligne["valeur"] = _en_json(valeur)
        lignes[nom] = ligne
    return {"fichier_env": str(fichier or fichier_env()), "parametres": lignes}


_SANS_GUILLEMETS = re.compile(r"[A-Za-z0-9_./:\\+@,-]*")


def _ecrire_valeur(valeur: Any) -> str:
    """Une valeur telle que `.env` l'attend : JSON pour une liste, guillemets si besoin."""
    if isinstance(valeur, bool):
        texte = "true" if valeur else "false"
    elif isinstance(valeur, list | dict):
        texte = json.dumps(valeur, ensure_ascii=False)
    else:
        texte = str(valeur)
    if _SANS_GUILLEMETS.fullmatch(texte):
        return texte
    if "'" not in texte and "\n" not in texte:
        return f"'{texte}'"
    echappe = texte.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")
    return f'"{echappe}"'


def _reecrire_env(texte: str, valeurs: dict[str, Any]) -> str:
    """Remplace, ajoute ou retire les lignes `INSTA_*` visees ; le reste ne bouge pas.

    Une variable ecrite deux fois n'en garde qu'une : la seconde l'emporterait a
    la lecture et rendrait la modification sans effet.
    """
    par_variable = {_variable(nom): nom for nom in valeurs}
    ecrites: set[str] = set()
    sortie: list[str] = []
    for ligne in texte.splitlines():
        cle = ligne.strip().removeprefix("export ").split("=", 1)[0].strip().upper()
        nom = par_variable.get(cle)
        if nom is None or ligne.lstrip().startswith("#") or "=" not in ligne:
            sortie.append(ligne)
            continue
        if nom not in ecrites and valeurs[nom] is not None:
            sortie.append(f"{_variable(nom)}={_ecrire_valeur(valeurs[nom])}")
        ecrites.add(nom)
    ajouts = [
        f"{_variable(nom)}={_ecrire_valeur(valeur)}"
        for nom, valeur in valeurs.items()
        if valeur is not None and nom not in ecrites
    ]
    if ajouts:
        if sortie and sortie[-1].strip():
            sortie.append("")
        sortie.append("# Ecrit par l'API ou `insta parametres modifier`.")
        sortie.extend(ajouts)
    return "\n".join(sortie) + "\n"


def modifier_parametres(
    contexte: Contexte,
    *,
    valeurs: dict[str, Any],
    a_blanc: bool = False,
    fichier: Path | None = None,
) -> dict[str, Any]:
    """Valide puis ecrit des parametres dans `.env` ; `None` retire la ligne.

    La validation porte sur l'ensemble des parametres apres changement, et ne
    recopie aucune valeur dans ses messages. Les lignes que l'outil ne gere pas,
    commentaires et cles d'autres outils compris, restent telles quelles.

    Raises:
        ErreurOperation: `parametres.inconnus`, ou `parametres.invalides`.
    """
    inconnus = sorted(set(valeurs) - set(Parametres.model_fields))
    if inconnus:
        raise ErreurOperation(
            "parametres.inconnus",
            f"parametres inconnus : {', '.join(inconnus)}",
            {"inconnus": inconnus},
        )
    apres = {nom: getattr(contexte.parametres, nom) for nom in Parametres.model_fields}
    for nom, valeur in valeurs.items():
        apres[nom] = Parametres.model_fields[nom].get_default() if valeur is None else valeur
    try:
        Parametres(_env_file=None, **apres)  # type: ignore[call-arg]
    except ValidationError as erreur:
        echec = echec_parametres(erreur)
        raise ErreurOperation(
            "parametres.invalides", echec.erreurs[0]["message"], echec.donnees
        ) from erreur

    chemin = fichier or fichier_env()
    if not a_blanc:
        brut = chemin.read_bytes().decode("utf-8") if chemin.exists() else ""
        fin = "\r\n" if "\r\n" in brut else "\n"
        nouveau = _reecrire_env(brut.replace("\r\n", "\n"), valeurs)
        ecrire_atomiquement(chemin, nouveau.replace("\n", fin))
        _journal.info("operation.parametres_ecrits", fichier=str(chemin), noms=sorted(valeurs))
    return {
        "fichier_env": str(chemin),
        "ecrit": not a_blanc,
        "modifies": sorted(valeurs),
        "au_demarrage": sorted(set(valeurs) & PARAMETRES_AU_DEMARRAGE),
        "masques_par_environnement": sorted(n for n in valeurs if _masque(n)),
    }


# ---------------------------------------------------------------------------
# simuler
# ---------------------------------------------------------------------------


def lire_jours(texte: str) -> range:
    """Lit `0-11` ou `3` : une plage de jours du protocole, bornes comprises."""
    premier, _, dernier = texte.partition("-")
    try:
        debut = int(premier)
        fin = int(dernier) if dernier else debut
    except ValueError as erreur:
        raise ValueError(f"plage de jours illisible : {texte!r}, attendu 0-11") from erreur
    if fin < debut or debut < 0:
        raise ValueError(f"plage de jours invalide : {texte!r}")
    return range(debut, fin + 1)


def _champ_fautif(champ: str, valeur: Any, message: str) -> InitErrorDetails:
    """Une erreur de validation rattachee a son champ, avec un message deja redige."""
    return InitErrorDetails(
        type=PydanticCustomError("value_error", "{message}", {"message": message}),
        loc=(champ,),
        input=valeur,
    )


class DemandeSimulation(BaseModel):
    """Une simulation de flotte hors ligne : ses champs, leurs defauts, leurs controles.

    Ecrite une seule fois pour la ligne de commande, qui y lit ses defauts, pour
    l'API, dont le corps de `POST /simulations` en derive, et pour les
    operations, qui la recoivent deja controlee. La plage de jours et la date du
    jour 0 sont lues a la validation, une fois : `plage` et `date_debut`.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    comptes: int = Field(default=100, ge=1, description="nombre de comptes simules")
    jours: str = Field(default="0-11", description="jours du protocole, ex : 0-11 ou 3")
    profil: str | None = Field(default=None, description="profil de surcharge des regles")
    debut: str = Field(default="2026-09-12", description="date du jour 0, AAAA-MM-JJ")
    processus: int | None = Field(
        default=None,
        ge=1,
        description="processus fils ; 1 = dans le serveur, vide = automatique",
    )

    _plage: range = PrivateAttr()
    _date_debut: date = PrivateAttr()

    @model_validator(mode="after")
    def _lire_jours_et_date(self) -> DemandeSimulation:
        fautes: list[InitErrorDetails] = []
        try:
            self._plage = lire_jours(self.jours)
        except ValueError as erreur:
            fautes.append(_champ_fautif("jours", self.jours, str(erreur)))
        try:
            self._date_debut = date.fromisoformat(self.debut)
        except ValueError:
            message = f"date du jour 0 illisible : {self.debut!r}, attendu AAAA-MM-JJ"
            fautes.append(_champ_fautif("debut", self.debut, message))
        if fautes:
            raise ValidationError.from_exception_data(type(self).__name__, fautes)
        return self

    @property
    def plage(self) -> range:
        """Les jours du protocole a simuler, bornes comprises."""
        return self._plage

    @property
    def date_debut(self) -> date:
        """La date du jour 0."""
        return self._date_debut

    @classmethod
    def lire(cls, **valeurs: Any) -> DemandeSimulation:
        """La demande, ou `argument` qui nomme les champs fautifs sans recopier de valeur.

        Raises:
            ErreurOperation: `argument` si une valeur est refusee.
        """
        try:
            return cls(**valeurs)
        except ValidationError as erreur:
            champs = champs_fautifs(erreur)
            raise ErreurOperation(
                "argument",
                "; ".join(f"{c['champ']} : {c['message']}" for c in champs),
                {"champs": champs},
            ) from erreur


def verifier_simulation(contexte: Contexte, demande: DemandeSimulation) -> dict[str, Any]:
    """Controle une demande de simulation avant de la mettre en file.

    La demande a deja ses champs controles ; reste le profil, qui depend du
    fichier de regles. Le site recoit ainsi tout de suite un profil inconnu,
    plutot qu'un travail qui echoue quelques secondes plus tard.
    """
    chemin = _chemin_regles(contexte, None)
    if demande.profil:
        charger_regles(chemin, profil=demande.profil)
    return {
        "comptes": demande.comptes,
        "jours": demande.jours,
        "journees": demande.comptes * len(demande.plage),
        "profil": demande.profil,
        "debut": demande.debut,
        "processus": demande.processus,
    }


def simuler(
    contexte: Contexte,
    demande: DemandeSimulation,
    *,
    regles: Path | None = None,
    rapport: Path | None = None,
) -> dict[str, Any]:
    """Simule une flotte hors ligne et agrege : moyennes par jour, histogrammes, cout.

    Avec `rapport`, ecrit le JSON complet et sa version texte, et retire les
    histogrammes de la reponse : ils sont dans le fichier.
    """
    from insta_sender.simulation.rapport_simulation import rendre_texte, simuler_rapport

    chemin = _chemin_regles(contexte, regles)
    resultat = simuler_rapport(
        chemin,
        comptes=demande.comptes,
        jours=demande.plage,
        debut=demande.date_debut,
        profil=demande.profil,
        processus=demande.processus,
    )
    donnees = resultat.vers_dict()
    if rapport is not None:
        rapport.parent.mkdir(parents=True, exist_ok=True)
        rapport.write_text(
            json.dumps(donnees, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        texte = rapport.with_suffix(".txt")
        texte.write_text(rendre_texte(resultat), encoding="utf-8")
        donnees["rapport"] = str(rapport)
        donnees["rapport_texte"] = str(texte)
        del donnees["histogrammes"]
    _journal.info(
        "operation.simulation",
        comptes=demande.comptes,
        journees=resultat.journees,
        duree_s=round(resultat.duree_s, 1),
    )
    return donnees


# ---------------------------------------------------------------------------
# comptes
# ---------------------------------------------------------------------------


def lister_comptes(contexte: Contexte) -> list[dict[str, Any]]:
    """Les comptes du depot, avec leur dernier jour vecu."""
    lignes: list[dict[str, Any]] = []
    for identifiant in contexte.depot.identifiants():
        etat = contexte.depot.charger(identifiant)
        if etat is None:
            continue
        lignes.append(
            {
                "identifiant": identifiant,
                "dernier_jour": etat.dernier_jour,
                "derniere_date": etat.derniere_date.isoformat() if etat.derniere_date else None,
                "jour_rupture": list(etat.profil.jour_rupture),
            }
        )
    return lignes


def etat_compte(contexte: Contexte, identifiant: str) -> dict[str, Any]:
    """L'etat complet d'un compte, tel que le depot l'enregistre.

    Raises:
        ErreurOperation: `compte.inconnu` si le depot n'a pas ce compte.
    """
    etat = contexte.depot.charger(identifiant)
    if etat is None:
        raise ErreurOperation("compte.inconnu", f"aucun compte {identifiant!r} dans le depot")
    return etat.vers_dict()
