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


def _imports(arbre: ast.AST) -> list[tuple[int, str]]:
    """Les modules importes par un fichier, avec leur ligne."""
    trouves: list[tuple[int, str]] = []
    for noeud in ast.walk(arbre):
        if isinstance(noeud, ast.Import):
            trouves.extend((noeud.lineno, alias.name) for alias in noeud.names)
        elif isinstance(noeud, ast.ImportFrom) and noeud.module:
            trouves.append((noeud.lineno, noeud.module))
    return trouves


# Les contrats de transport que le reste du projet a le droit d'importer.
CONTRATS_TRANSPORT = {
    "insta_sender.transport",
    "insta_sender.transport.modeles",
    "insta_sender.transport.capacites",
    "insta_sender.transport.consommation",
    "insta_sender.transport.erreurs",
    "insta_sender.transport.appareil",
    "insta_sender.transport.fabrique",
}
# Les couches qui ne doivent jamais savoir sur quelle plateforme elles tournent.
COUCHES_NEUTRES = ("action", "perception", "geste", "orchestration")
NOMS_DE_PLATEFORME = ("iremotech", "aliremote", "geelark")


def test_seuls_les_adaptateurs_de_plateforme_parlent_au_reseau() -> None:
    """`httpx` et `websockets` ne vivent que dans `transport/<plateforme>/`.

    Le contrat, le rejeu et tout le reste du projet restent testables sans reseau.
    """
    reseau = {"httpx", "websockets", "requests", "aiohttp"}
    fautes: list[str] = []
    for fichier in _fichiers_python():
        relatif = _chemin_relatif(fichier)
        parties = relatif.split("/")
        if parties[0] == "transport" and len(parties) > 2:
            continue  # un sous-paquet de plateforme, transport/iremotech/... par exemple
        arbre = ast.parse(fichier.read_text(encoding="utf-8"))
        for ligne, module in _imports(arbre):
            if module.split(".")[0] in reseau:
                fautes.append(f"{relatif}:{ligne} {module}")
    assert not fautes, "Acces reseau hors d'un adaptateur de plateforme :\n" + "\n".join(fautes)


def test_hors_du_transport_on_n_importe_que_ses_contrats() -> None:
    """Le metier ne connait ni le rejeu, ni les profils, ni un adaptateur.

    Seule l'interface, racine de composition, et la simulation, qui imite une
    plateforme, peuvent choisir une implementation ; les autres recoivent un
    `Appareil` deja construit.
    """
    fautes: list[str] = []
    for fichier in _fichiers_python():
        relatif = _chemin_relatif(fichier)
        if relatif.split("/")[0] in {"transport", "interface", "simulation"}:
            continue
        arbre = ast.parse(fichier.read_text(encoding="utf-8"))
        for ligne, module in _imports(arbre):
            if module.startswith("insta_sender.transport") and module not in CONTRATS_TRANSPORT:
                fautes.append(f"{relatif}:{ligne} {module}")
    assert not fautes, "Implementation de transport importee par le metier :\n" + "\n".join(
        fautes
    )


def test_les_couches_neutres_ne_nomment_aucune_plateforme() -> None:
    """Ni identifiant ni chaine de code ne nomme une plateforme ; les docstrings, oui.

    Une condition `if plateforme == "aliremote"` dans une action est exactement
    ce que les capacites declarees remplacent.
    """
    fautes: list[str] = []
    for couche in COUCHES_NEUTRES:
        for fichier in sorted((RACINE / couche).rglob("*.py")):
            arbre = ast.parse(fichier.read_text(encoding="utf-8"))
            docstrings = {
                id(noeud.body[0].value)
                for noeud in ast.walk(arbre)
                if isinstance(noeud, (ast.Module, ast.ClassDef, ast.FunctionDef))
                and noeud.body
                and isinstance(noeud.body[0], ast.Expr)
                and isinstance(noeud.body[0].value, ast.Constant)
            }
            for noeud in ast.walk(arbre):
                texte = None
                if isinstance(noeud, ast.Constant) and isinstance(noeud.value, str):
                    if id(noeud) in docstrings:
                        continue
                    texte = noeud.value
                elif isinstance(noeud, ast.Name):
                    texte = noeud.id
                elif isinstance(noeud, ast.Attribute):
                    texte = noeud.attr
                if texte and any(nom in texte.lower() for nom in NOMS_DE_PLATEFORME):
                    fautes.append(f"{_chemin_relatif(fichier)}:{noeud.lineno} {texte!r}")
    assert not fautes, "Une couche neutre nomme une plateforme :\n" + "\n".join(fautes)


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
