"""Regenere les sections generees de la documentation depuis le code.

    uv run python outils/maj_doc.py              # reecrit les sections
    uv run python outils/maj_doc.py --verifier   # sort en echec si une section a derive

Une section generee est encadree par deux marqueurs HTML, invisibles a la lecture :

    <!-- AUTO-GENERATED:nom -->
    ...
    <!-- /AUTO-GENERATED:nom -->

Son contenu ne s'edite jamais a la main, le texte autour si. Les sources de verite :

- les commandes : l'application typer de `insta_sender/interface/cli.py` ;
- les variables d'environnement : le modele `Parametres`, plus la variable du mot de
  passe, lue dans la valeur par defaut de l'option `--mot-de-passe-env` ;
- les codes d'erreur : les appels a `_echouer` de `cli.py`, lus dans l'arbre syntaxique,
  avec l'exception ou la commande qui les leve ;
- les evenements du journal : les appels `_journal.<niveau>("evenement", ...)` du paquet ;
- les outils : la premiere phrase de la docstring, ou de l'en-tete, de chaque script.

`tests/test_documentation.py` echoue des qu'une section a derive, et des qu'un code
d'erreur n'a pas sa conduite a tenir dans le texte ecrit a la main d'`exploitation.md`.
"""

from __future__ import annotations

import argparse
import ast
import re
import sys
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import typer.main

from insta_sender.configuration.parametres import RACINE_PROJET, Parametres
from insta_sender.interface.cli import application
from insta_sender.transport.connexion import IssueConnexion

RACINE = Path(__file__).resolve().parent.parent
DOCUMENTATION = RACINE / "documentation"
EXPLOITATION = DOCUMENTATION / "exploitation.md"
CONTRIBUER = DOCUMENTATION / "contribuer.md"
CLI = RACINE / "insta_sender" / "interface" / "cli.py"
PAQUET = RACINE / "insta_sender"
OUTILS = RACINE / "outils"

MARQUEUR = re.compile(
    r"(<!-- AUTO-GENERATED:(?P<nom>[a-z_]+) -->\n)"
    r"(?P<corps>.*?)"
    r"(<!-- /AUTO-GENERATED:(?P=nom) -->)",
    re.S,
)
NIVEAUX = ("debug", "info", "warning", "error", "exception", "critical")
TYPES_OPTION = {
    "text": "texte",
    "str": "texte",
    "float": "nombre",
    "integer": "entier",
    "int": "entier",
    "boolean": "booleen",
}


def _cellule(texte: str) -> str:
    """Un texte sur une ligne, sans barre verticale qui casserait le tableau."""
    return " ".join(texte.split()).replace("|", "\\|")


# ---------------------------------------------------------------------------
# Commandes
# ---------------------------------------------------------------------------


def _commandes() -> list[tuple[str, Any]]:
    """Les commandes feuilles, avec leur chemin complet, dans l'ordre d'enregistrement.

    Typer embarque sa propre copie de click : on parcourt par attributs, pas par type.
    """
    trouvees: list[tuple[str, Any]] = []

    def parcourir(commande: Any, chemin: list[str]) -> None:
        sous = getattr(commande, "commands", None)
        if sous:
            for nom, enfant in sous.items():
                parcourir(enfant, [*chemin, nom])
        else:
            trouvees.append((" ".join(chemin), commande))

    parcourir(typer.main.get_command(application), ["insta"])
    return trouvees


def _option(parametre: Any) -> str:
    nom = parametre.opts[0]
    drapeau = bool(getattr(parametre, "is_flag", False))
    if drapeau:
        texte = f"`{nom}`"
    else:
        type_lisible = TYPES_OPTION.get(getattr(parametre.type, "name", ""), "valeur")
        texte = f"`{nom} <{type_lisible}>`"
    if parametre.required:
        texte += ", requis"
    elif not drapeau and parametre.default not in (None, ""):
        texte += f", defaut `{parametre.default}`"
    aide = getattr(parametre, "help", None)
    return f"{texte} : {aide}" if aide else texte


def rendre_commandes() -> str:
    """Le tableau des commandes, de leur effet et de leurs options."""
    lignes = ["| Commande | Effet | Options |", "|---|---|---|"]
    for chemin, commande in _commandes():
        effet = (commande.help or "").strip().splitlines()[0] if commande.help else ""
        options = "<br>".join(_cellule(_option(p)) for p in commande.params) or "aucune"
        lignes.append(f"| `{chemin}` | {_cellule(effet)} | {options} |")
    return "\n".join(lignes)


# ---------------------------------------------------------------------------
# Variables d'environnement
# ---------------------------------------------------------------------------


def _defaut(valeur: Any) -> str:
    if isinstance(valeur, Path):
        try:
            return f"`<racine>/{valeur.relative_to(RACINE_PROJET).as_posix()}`"
        except ValueError:
            return f"`{valeur.as_posix()}`"
    return f"`{valeur}`"


def _variable_mot_de_passe() -> str:
    for chemin, commande in _commandes():
        if chemin == "insta compte connecter":
            for parametre in commande.params:
                if "--mot-de-passe-env" in parametre.opts:
                    return str(parametre.default)
    raise LookupError("option --mot-de-passe-env introuvable dans `insta compte connecter`")


REQUISES_PAR_MODE = {
    "geelark_token": "oui, sauf en mode cle",
    "geelark_app_id": "en mode cle",
    "geelark_api_key": "en mode cle",
}
"""Les champs dont l'obligation depend du mode d'authentification, que `Parametres`
verifie dans un validateur de modele : `is_required()` les dirait tous facultatifs."""


def rendre_variables() -> str:
    """Le tableau des variables d'environnement, tire du modele `Parametres`."""
    lignes = ["| Variable | Requise | Defaut | Role |", "|---|---|---|---|"]
    for nom, champ in Parametres.model_fields.items():
        if nom in REQUISES_PAR_MODE:
            requise_texte, defaut = REQUISES_PAR_MODE[nom], "aucun"
        else:
            requise = champ.is_required()
            requise_texte = "oui" if requise else "non"
            defaut = "aucun" if requise else _defaut(champ.default)
        lignes.append(
            f"| `{nom.upper()}` | {requise_texte} | {defaut} "
            f"| {_cellule(champ.description or '')} |"
        )
    lignes.append(
        f"| `{_variable_mot_de_passe()}` | pour `insta compte connecter` | aucun "
        "| mot de passe du compte Instagram ; le nom de la variable se change avec "
        "`--mot-de-passe-env`, la valeur ne passe jamais en argument |"
    )
    return "\n".join(lignes)


# ---------------------------------------------------------------------------
# Codes d'erreur
# ---------------------------------------------------------------------------


def _parents(arbre: ast.AST) -> dict[ast.AST, ast.AST]:
    return {
        enfant: parent for parent in ast.walk(arbre) for enfant in ast.iter_child_nodes(parent)
    }


def _nom_espace_reserve(expression: ast.expr) -> str:
    """`erreur.code` donne `code`, `resultat.issue.value` donne `issue`."""
    morceaux: list[str] = []
    courant: ast.expr = expression
    while isinstance(courant, ast.Attribute):
        morceaux.append(courant.attr)
        courant = courant.value
    if isinstance(courant, ast.Name):
        morceaux.append(courant.id)
    morceaux = [m for m in morceaux if m != "value"]
    return morceaux[0] if morceaux else "valeur"


def _motif(argument: ast.expr) -> str | None:
    if isinstance(argument, ast.Constant) and isinstance(argument.value, str):
        return argument.value
    if isinstance(argument, ast.JoinedStr):
        morceaux = []
        for partie in argument.values:
            if isinstance(partie, ast.Constant):
                morceaux.append(str(partie.value))
            elif isinstance(partie, ast.FormattedValue):
                morceaux.append(f"<{_nom_espace_reserve(partie.value)}>")
        return "".join(morceaux)
    return None


def _nom_exception(gestionnaire: ast.ExceptHandler) -> str:
    def nom(noeud: ast.expr | None) -> str:
        if isinstance(noeud, ast.Name):
            return noeud.id
        if isinstance(noeud, ast.Attribute):
            return noeud.attr
        if isinstance(noeud, ast.Tuple):
            return ", ".join(nom(e) for e in noeud.elts)
        return "?"

    return nom(gestionnaire.type)


def codes_erreur() -> list[tuple[str, str]]:
    """Chaque code d'erreur stable de la ligne de commande, avec ce qui le leve.

    Les issues de connexion sont depliees depuis `IssueConnexion`, sauf la reussite.
    """
    arbre = ast.parse(CLI.read_text(encoding="utf-8"))
    parents = _parents(arbre)
    rappels = {getattr(c.callback, "__name__", ""): chemin for chemin, c in _commandes()}
    origines: dict[str, list[str]] = {}

    for noeud in ast.walk(arbre):
        if not (
            isinstance(noeud, ast.Call)
            and isinstance(noeud.func, ast.Name)
            and noeud.func.id == "_echouer"
            and noeud.args
        ):
            continue
        motif = _motif(noeud.args[0])
        if motif is None:
            continue
        origine = "?"
        fonction_englobante = None
        ancetre = parents.get(noeud)
        while ancetre is not None:
            if isinstance(ancetre, ast.ExceptHandler) and origine == "?":
                origine = f"exception `{_nom_exception(ancetre)}`"
            if isinstance(ancetre, ast.FunctionDef):
                fonction_englobante = ancetre.name
            ancetre = parents.get(ancetre)
        if origine == "?" and fonction_englobante is not None:
            commande = rappels.get(fonction_englobante)
            origine = (
                f"commande `{commande}`" if commande else f"fonction `{fonction_englobante}`"
            )
        if motif == "connexion.<issue>":
            for issue in IssueConnexion:
                if issue is not IssueConnexion.CONNECTE:
                    code = f"connexion.{issue.value}"
                    origines.setdefault(code, []).append(f"{origine}, issue `{issue.value}`")
            continue
        origines.setdefault(motif, []).append(origine)

    return [(code, " ; ".join(dict.fromkeys(sources))) for code, sources in origines.items()]


def rendre_codes() -> str:
    """Le tableau des codes d'erreur et de ce qui les leve."""
    lignes = ["| Code | Leve par |", "|---|---|"]
    lignes += [f"| `{code}` | {_cellule(origine)} |" for code, origine in codes_erreur()]
    return "\n".join(lignes)


# ---------------------------------------------------------------------------
# Evenements du journal
# ---------------------------------------------------------------------------


def _evenements() -> Iterator[tuple[str, str, str]]:
    for fichier in sorted(PAQUET.rglob("*.py")):
        arbre = ast.parse(fichier.read_text(encoding="utf-8"))
        for noeud in ast.walk(arbre):
            if (
                isinstance(noeud, ast.Call)
                and isinstance(noeud.func, ast.Attribute)
                and noeud.func.attr in NIVEAUX
                and isinstance(noeud.func.value, ast.Name)
                and noeud.func.value.id == "_journal"
                and noeud.args
                and isinstance(noeud.args[0], ast.Constant)
                and isinstance(noeud.args[0].value, str)
            ):
                module = fichier.relative_to(RACINE).as_posix()
                yield noeud.args[0].value, noeud.func.attr, module


def rendre_evenements() -> str:
    """Le tableau des evenements que le journal peut emettre."""
    lignes = ["| Evenement | Niveau | Emis par |", "|---|---|---|"]
    for evenement, niveau, module in sorted(set(_evenements())):
        lignes.append(f"| `{evenement}` | {niveau} | `{module}` |")
    return "\n".join(lignes)


# ---------------------------------------------------------------------------
# Outils
# ---------------------------------------------------------------------------


def _premiere_phrase(texte: str) -> str:
    texte = " ".join(texte.split())
    fin = texte.find(". ")
    return texte if fin < 0 else texte[: fin + 1]


def _description_outil(fichier: Path) -> str:
    if fichier.suffix == ".py":
        docstring = ast.get_docstring(ast.parse(fichier.read_text(encoding="utf-8"))) or ""
        return _premiere_phrase(docstring.split("\n\n")[0])
    lignes = []
    for ligne in fichier.read_text(encoding="utf-8").splitlines()[1:]:
        if not ligne.startswith("#"):
            break
        contenu = ligne.lstrip("#").strip()
        if contenu.startswith("---"):
            continue
        if not contenu:
            break
        lignes.append(contenu)
    texte = " ".join(lignes)
    for separateur in (" — ", " - ", " : "):
        if texte.startswith(fichier.name) and separateur in texte:
            texte = texte.split(separateur, 1)[1]
            break
    return _premiere_phrase(texte[:1].upper() + texte[1:])


def rendre_outils() -> str:
    """Le tableau des scripts de `outils/`, de leur usage et de leur role."""
    lignes = ["| Script | Lancer | Role |", "|---|---|---|"]
    for fichier in sorted(OUTILS.iterdir()):
        if fichier.suffix not in (".py", ".sh") or fichier.name.startswith("_"):
            continue
        lancer = (
            f"`uv run python outils/{fichier.name}`"
            if fichier.suffix == ".py"
            else f"`bash outils/{fichier.name} <ip:port>`"
        )
        lignes.append(
            f"| `{fichier.name}` | {lancer} | {_cellule(_description_outil(fichier))} |"
        )
    return "\n".join(lignes)


# ---------------------------------------------------------------------------
# Reecriture
# ---------------------------------------------------------------------------

SECTIONS: dict[Path, dict[str, Callable[[], str]]] = {
    EXPLOITATION: {
        "variables": rendre_variables,
        "commandes": rendre_commandes,
        "codes_erreur": rendre_codes,
        "evenements": rendre_evenements,
    },
    CONTRIBUER: {"outils": rendre_outils},
}


def _lire(fichier: Path) -> tuple[str, str]:
    """Le texte en fins de ligne LF, et la fin de ligne d'origine, pour la rendre intacte."""
    brut = fichier.read_bytes().decode("utf-8")
    fin = "\r\n" if "\r\n" in brut else "\n"
    return brut.replace("\r\n", "\n"), fin


def regenerer(texte: str, sections: dict[str, Callable[[], str]], nom_fichier: str) -> str:
    """Le texte avec chaque section generee remplacee par son rendu actuel.

    Raises:
        LookupError: une section attendue n'a pas ses marqueurs dans le fichier.
    """
    trouvees = {m.group("nom") for m in MARQUEUR.finditer(texte)}
    if manquantes := set(sections) - trouvees:
        raise LookupError(f"{nom_fichier} : marqueurs absents pour {sorted(manquantes)}")

    def remplacer(m: re.Match[str]) -> str:
        nom = m.group("nom")
        if nom not in sections:
            return m.group(0)
        return f"{m.group(1)}{sections[nom]()}\n{m.group(4)}"

    return MARQUEUR.sub(remplacer, texte)


def sections_perimees() -> list[str]:
    """Les fichiers dont une section generee ne correspond plus au code."""
    perimes = []
    for fichier, sections in SECTIONS.items():
        texte, _ = _lire(fichier)
        if regenerer(texte, sections, fichier.name) != texte:
            perimes.append(fichier.relative_to(RACINE).as_posix())
    return perimes


def codes_sans_conduite() -> list[str]:
    """Les codes d'erreur que le texte ecrit a la main d'`exploitation.md` ne traite pas.

    Un code `geelark.<code>` est couvert par une ligne generique ; les autres doivent
    apparaitre en toutes lettres, hors des sections generees.
    """
    texte, _ = _lire(EXPLOITATION)
    manuel = MARQUEUR.sub("", texte)
    return [code for code, _ in codes_erreur() if f"`{code}`" not in manuel]


def principal() -> None:
    """Point d'entree en ligne de commande."""
    analyseur = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    analyseur.add_argument(
        "--verifier",
        action="store_true",
        help="ne rien ecrire, sortir en echec si une section a derive du code",
    )
    arguments = analyseur.parse_args()

    if arguments.verifier:
        perimes = sections_perimees()
        orphelins = codes_sans_conduite()
        if not perimes and not orphelins:
            print("Les sections generees sont a jour, et chaque code a sa conduite a tenir.")
            return
        for fichier in perimes:
            print(
                f"{fichier} a derive du code. Lance : uv run python outils/maj_doc.py",
                file=sys.stderr,
            )
        for code in orphelins:
            print(f"code `{code}` sans conduite a tenir dans exploitation.md", file=sys.stderr)
        raise SystemExit(1)

    for fichier, sections in SECTIONS.items():
        texte, fin = _lire(fichier)
        nouveau = regenerer(texte, sections, fichier.name)
        if nouveau == texte:
            print(f"{fichier.name} etait deja a jour.")
            continue
        fichier.write_bytes(nouveau.replace("\n", fin).encode("utf-8"))
        print(f"{fichier.name} regenere depuis le code.")


if __name__ == "__main__":
    principal()
