"""Les parametres d'execution : lus, et reecrits dans `.env` sans toucher au reste."""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any, NotRequired, TypedDict

from pydantic import ValidationError

from insta_sender.configuration.fichiers import ecrire_atomiquement
from insta_sender.configuration.journalisation import journal
from insta_sender.configuration.parametres import Parametres, fichier_env
from insta_sender.interface.operations.contexte import Contexte
from insta_sender.interface.operations.erreurs import ErreurOperation, echec_parametres

_journal = journal("interface.operations")


PARAMETRES_AU_DEMARRAGE = frozenset(
    {
        "api_hote",
        "api_port",
        "api_origines",
        "api_mode",
        "api_jwt_secret",
        "api_flux_max_minutes",
        "api_domaine",
        "api_pilote_organisateur",
        # Le serveur ouvre la plateforme des telephones une fois, au premier appel.
        "plateforme",
        "aliremote_cle",
        "aliremote_url",
        "aliremote_plafond_credits",
    }
)
"""Parametres lus une fois, au lancement du serveur : les changer demande un redemarrage."""


class LigneParametre(TypedDict):
    """Un parametre : sa variable, d'ou il vient, et sa valeur sauf si c'est un secret."""

    variable: str
    description: str | None
    secret: bool
    masque_par_environnement: bool
    au_demarrage: bool
    valeur: NotRequired[Any]
    """Absente pour un secret, qui ne dit que s'il est `defini`."""
    defini: NotRequired[bool]


class ParametresLus(TypedDict):
    """Les parametres en vigueur, par nom, et le `.env` d'ou ils se lisent."""

    fichier_env: str
    parametres: dict[str, LigneParametre]


class ParametresEcrits(TypedDict):
    """Ce qu'une ecriture de parametres a change, et ce qui ne vaudra qu'au redemarrage."""

    fichier_env: str
    ecrit: bool
    modifies: list[str]
    au_demarrage: list[str]
    masques_par_environnement: list[str]


def _variable(nom: str) -> str:
    return f"INSTA_{nom.upper()}"


def _est_secret(nom: str) -> bool:
    return "SecretStr" in str(Parametres.model_fields[nom].annotation)


def _masque(nom: str) -> bool:
    """Vrai si l'environnement du processus definit la variable : il l'emporte sur `.env`."""
    return _variable(nom) in {cle.upper() for cle in os.environ}


def _en_json(valeur: Any) -> Any:
    return json.loads(json.dumps(valeur, ensure_ascii=False, default=str))


def lire_parametres(contexte: Contexte, *, fichier: Path | None = None) -> ParametresLus:
    """Les parametres en vigueur, leur variable, et d'ou ils viennent ; jamais un secret.

    Un secret ne dit que s'il est defini. `masque_par_environnement` signale une
    variable posee dans l'environnement du processus : l'ecrire dans `.env` ne
    changerait rien tant qu'elle y est.
    """
    lignes: dict[str, LigneParametre] = {}
    for nom, champ in Parametres.model_fields.items():
        valeur = getattr(contexte.parametres, nom)
        ligne: LigneParametre = {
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
) -> ParametresEcrits:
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
