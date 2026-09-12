"""Tests d'architecture : des regles de conception rendues executables.

Un document qui dit "ne jamais appeler random directement" est une intention.
Un test qui fait echouer la construction est une garantie. Ces tests coutent
quelques millisecondes et empechent la derive silencieuse sur deux ans de
maintenance en solo.
"""

from __future__ import annotations

import ast
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent / "insta_sender"

# Seul module autorise a toucher aux generateurs bruts.
DEROGATIONS_ALEATOIRE = {"comportement/aleatoire.py"}


def _fichiers_python() -> list[Path]:
    return sorted(RACINE.rglob("*.py"))


def _chemin_relatif(fichier: Path) -> str:
    return fichier.relative_to(RACINE).as_posix()


def test_aucun_appel_direct_a_random() -> None:
    """L'aleatoire passe par la classe injectee, sinon rien n'est reproductible.

    On cherche les imports du module `random` et les acces a `numpy.random`
    ailleurs que dans le module de derogation.
    """
    fautes: list[str] = []

    for fichier in _fichiers_python():
        relatif = _chemin_relatif(fichier)
        if relatif in DEROGATIONS_ALEATOIRE:
            continue
        arbre = ast.parse(fichier.read_text(encoding="utf-8"), filename=str(fichier))

        for noeud in ast.walk(arbre):
            if isinstance(noeud, ast.Import):
                for alias in noeud.names:
                    if alias.name == "random" or alias.name.startswith("random."):
                        fautes.append(f"{relatif}:{noeud.lineno} import {alias.name}")
            elif (
                isinstance(noeud, ast.ImportFrom)
                and noeud.module
                and noeud.module.split(".")[0] == "random"
            ):
                fautes.append(f"{relatif}:{noeud.lineno} from {noeud.module}")
            # Detecte np.random.xxx et numpy.random.xxx
            elif (
                isinstance(noeud, ast.Attribute)
                and isinstance(noeud.value, ast.Attribute)
                and noeud.value.attr == "random"
                and isinstance(noeud.value.value, ast.Name)
                and noeud.value.value.id in {"np", "numpy"}
            ):
                fautes.append(
                    f"{relatif}:{noeud.lineno} {noeud.value.value.id}.random.{noeud.attr}"
                )

    assert not fautes, (
        "Aleatoire hors de la classe injectee, la reproductibilite est cassee :\n"
        + "\n".join(fautes)
    )


def test_la_couche_comportement_ignore_le_transport() -> None:
    """La couche comportement doit rester testable sans telephone.

    Elle ne connait ni GeeLark, ni ADB, ni uiautomator2. Si cette regle tombe,
    le simulateur devient impossible et tout le plan de test s'effondre.
    """
    interdits = {"httpx", "requests", "uiautomator2", "adbutils", "subprocess", "socket"}
    fautes: list[str] = []

    for fichier in sorted((RACINE / "comportement").rglob("*.py")):
        arbre = ast.parse(fichier.read_text(encoding="utf-8"), filename=str(fichier))
        for noeud in ast.walk(arbre):
            if isinstance(noeud, ast.Import):
                for alias in noeud.names:
                    if alias.name.split(".")[0] in interdits:
                        fautes.append(f"{_chemin_relatif(fichier)}:{noeud.lineno} {alias.name}")
            elif (
                isinstance(noeud, ast.ImportFrom)
                and noeud.module
                and noeud.module.split(".")[0] in interdits
            ):
                fautes.append(f"{_chemin_relatif(fichier)}:{noeud.lineno} {noeud.module}")

    assert not fautes, "La couche comportement touche au transport :\n" + "\n".join(fautes)


def test_tout_module_porte_une_docstring() -> None:
    """Documentation par module, exigence explicite du projet."""
    manquants = [
        _chemin_relatif(fichier)
        for fichier in _fichiers_python()
        if ast.get_docstring(ast.parse(fichier.read_text(encoding="utf-8"))) is None
    ]
    assert not manquants, "Modules sans docstring :\n" + "\n".join(manquants)


def test_toute_fonction_publique_porte_une_docstring() -> None:
    """Documentation par fonction, exigence explicite du projet.

    Deux exemptions volontaires.

    Les noms prefixes d'un souligne sont internes.

    Une methode qui SURCHARGE un contrat deja documente dans le meme fichier
    herite de sa documentation. Repeter "tire une valeur dans la loi" sur les neuf
    implementations de `tirer` serait du bruit, et le bruit finit par etre ignore.
    """
    manquants: list[str] = []

    for fichier in _fichiers_python():
        arbre = ast.parse(fichier.read_text(encoding="utf-8"), filename=str(fichier))

        # Noms de methodes documentes au moins une fois dans ce fichier.
        contrats_documentes = {
            membre.name
            for classe in ast.walk(arbre)
            if isinstance(classe, ast.ClassDef)
            for membre in classe.body
            if isinstance(membre, (ast.FunctionDef, ast.AsyncFunctionDef))
            and ast.get_docstring(membre) is not None
        }

        for classe in ast.walk(arbre):
            if not isinstance(classe, ast.ClassDef):
                continue
            if not classe.name.startswith("_") and ast.get_docstring(classe) is None:
                manquants.append(f"{_chemin_relatif(fichier)}:{classe.lineno} {classe.name}")
            for membre in classe.body:
                if not isinstance(membre, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    continue
                if membre.name.startswith("_"):
                    continue
                if ast.get_docstring(membre) is not None:
                    continue
                if membre.name in contrats_documentes:
                    continue  # surcharge d'un contrat documente
                manquants.append(
                    f"{_chemin_relatif(fichier)}:{membre.lineno} {classe.name}.{membre.name}"
                )

        for noeud in arbre.body:
            if not isinstance(noeud, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            if noeud.name.startswith("_"):
                continue
            if ast.get_docstring(noeud) is None:
                manquants.append(f"{_chemin_relatif(fichier)}:{noeud.lineno} {noeud.name}")

    assert not manquants, "Sans docstring :\n" + "\n".join(manquants)
