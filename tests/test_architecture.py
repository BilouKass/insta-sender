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


NOYAU_SANS_SYSTEME = ("comportement", "compte", "scenario", "session", "simulation")
"""Le noyau statistique : il tourne sans telephone, sans reseau et sans processus fils."""


def test_le_noyau_ne_fait_aucun_appel_systeme() -> None:
    """Le noyau reste testable sans telephone et rejouable a l'identique.

    Ni reseau ni processus fils : si cette regle tombe, le simulateur a dix mille
    comptes devient impossible et tout le plan de test s'effondre.
    """
    interdits = {"httpx", "requests", "websockets", "aiohttp", "subprocess", "socket"}
    fautes: list[str] = []
    for paquet in NOYAU_SANS_SYSTEME:
        for fichier in sorted((RACINE / paquet).rglob("*.py")):
            arbre = ast.parse(fichier.read_text(encoding="utf-8"), filename=str(fichier))
            for ligne, module in _imports(arbre):
                if module.split(".")[0] in interdits:
                    fautes.append(f"{_chemin_relatif(fichier)}:{ligne} {module}")
    assert not fautes, "Le noyau fait un appel systeme :\n" + "\n".join(fautes)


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
    "insta_sender.transport.suivi",
}
# Les paquets qui ne doivent jamais savoir sur quelle plateforme ils tournent.
COUCHES_NEUTRES = (
    "action",
    "comportement",
    "compte",
    "contenu",
    "geste",
    "orchestration",
    "perception",
    "persistance",
    "scenario",
    "session",
    "simulation",
)
NOMS_DE_PLATEFORME = ("iremotech", "aliremote", "geelark")
EXCEPTIONS_NOMS: dict[str, str] = {}
"""Fichiers neutres qui nomment encore une plateforme, avec leur date et leur fin."""

# ---------------------------------------------------------------------------
# La matrice des couches : qui a le droit d'importer qui, entre paquets.
# ---------------------------------------------------------------------------

DEPENDANCES: dict[str, frozenset[str]] = {
    "configuration": frozenset(),
    # Le mode distant (2026-11-15) : utilisateurs, cles, jetons, passkeys, audit.
    "acces": frozenset({"configuration"}),
    "comportement": frozenset({"configuration"}),
    "transport": frozenset(),
    # `comportement` pour `Aleatoire`, la seule source d'aleatoire permise : la main
    # humaine tire ses gestes depuis la graine du compte (2026-11-11).
    "geste": frozenset({"comportement", "transport", "configuration"}),
    "perception": frozenset({"transport", "configuration"}),
    "action": frozenset({"geste", "perception", "transport", "configuration"}),
    "scenario": frozenset({"comportement", "configuration"}),
    "compte": frozenset({"scenario", "comportement", "configuration"}),
    "contenu": frozenset({"compte", "scenario", "comportement", "configuration"}),
    "persistance": frozenset({"compte", "scenario", "comportement", "configuration"}),
    # Le moteur de session et le parcours d'une journee, communs a la simulation et
    # aux vraies journees (sortis de `simulation` le 2026-12-05).
    "session": frozenset(
        {
            "action",
            "contenu",
            "compte",
            "scenario",
            "comportement",
            "perception",
            "transport",
            "configuration",
        }
    ),
    # La flotte, les rapports, le cout et la variabilite, sur les sessions simulees.
    "simulation": frozenset(
        {
            "session",
            "action",
            "contenu",
            "compte",
            "scenario",
            "comportement",
            "perception",
            "transport",
            "configuration",
        }
    ),
    # Les sessions reelles d'un compte (2026-11-12) : sa main, sa journee, son depot.
    "orchestration": frozenset(
        {
            "session",
            "action",
            "persistance",
            "contenu",
            "compte",
            "scenario",
            "comportement",
            "perception",
            "geste",
            "transport",
            "configuration",
        }
    ),
    "interface": frozenset(
        {
            "acces",
            "orchestration",
            "session",
            "simulation",
            "action",
            "persistance",
            "contenu",
            "compte",
            "scenario",
            "comportement",
            "perception",
            "geste",
            "transport",
            "configuration",
        }
    ),
}
"""Les paquets d'`insta_sender` et ceux qu'ils peuvent importer directement.

Lue de haut en bas : `interface` est la racine de composition et voit tout ;
`session` deroule les journees, `simulation` les agrege ; `compte`, `contenu` et
`persistance` portent ce qui survit d'un jour a l'autre ; `scenario` et
`comportement` sont le modele statistique ; `action` joue une action par `geste`
et `perception`, qui parlent a un `Appareil` par ses seuls contrats ; `transport` ne connait que
lui-meme ; `configuration` est l'infrastructure transverse (parametres, journal,
fichiers). Hors de `transport` et d'`interface`, « transport » veut dire ses
contrats seulement : le test des contrats y veille. Documentee en section 2 de
`conception/architecture.md`.
"""

EXCEPTIONS_DEPENDANCES: dict[tuple[str, str], str] = {}
"""Imports hors matrice toleres, par (fichier, paquet importe), avec leur date et leur fin."""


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

    L'interface, racine de composition, choisit une implementation par son nom, par la
    fabrique (`transport.fabrique`), sans l'importer (2026-12-09) ; les autres,
    simulation comprise, recoivent un `Appareil` deja construit.
    """
    fautes: list[str] = []
    for fichier in _fichiers_python():
        relatif = _chemin_relatif(fichier)
        if relatif.split("/")[0] == "transport":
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
    servies: set[str] = set()
    for couche in COUCHES_NEUTRES:
        assert (RACINE / couche).is_dir(), f"couche neutre inexistante : {couche}"
        for fichier in sorted((RACINE / couche).rglob("*.py")):
            relatif = _chemin_relatif(fichier)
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
                    if relatif in EXCEPTIONS_NOMS:
                        servies.add(relatif)
                        continue
                    fautes.append(f"{relatif}:{noeud.lineno} {texte!r}")
    assert not fautes, "Une couche neutre nomme une plateforme :\n" + "\n".join(fautes)
    perimees = set(EXCEPTIONS_NOMS) - servies
    assert not perimees, f"Exceptions qui ne servent plus, a retirer : {sorted(perimees)}"


def _paquets() -> set[str]:
    return {
        dossier.name
        for dossier in RACINE.iterdir()
        if dossier.is_dir() and (dossier / "__init__.py").exists()
    }


def test_la_matrice_couvre_exactement_les_paquets() -> None:
    """Un paquet ajoute ou supprime oblige a decider de sa place dans les couches."""
    assert set(DEPENDANCES) == _paquets()
    for paquet, cibles in DEPENDANCES.items():
        assert paquet not in cibles, paquet
        assert cibles <= set(DEPENDANCES), (paquet, cibles - set(DEPENDANCES))


def test_la_matrice_est_sans_cycle() -> None:
    """Les dependances descendent : aucun paquet ne se retrouve en dessous de lui-meme."""
    restants = dict(DEPENDANCES)
    while restants:
        feuilles = [p for p, cibles in restants.items() if not cibles & set(restants)]
        assert feuilles, f"cycle entre : {sorted(restants)}"
        for feuille in feuilles:
            del restants[feuille]


def test_les_imports_suivent_la_matrice() -> None:
    """Chaque import d'un autre paquet d'`insta_sender` est autorise par la matrice.

    Les imports differes, dans une fonction, comptent comme les autres : un import
    cache dans un corps de fonction reste une dependance.
    """
    fautes: list[str] = []
    servies: set[tuple[str, str]] = set()
    for fichier in _fichiers_python():
        relatif = _chemin_relatif(fichier)
        if "/" not in relatif:
            continue  # le `__init__` racine
        paquet = relatif.split("/")[0]
        arbre = ast.parse(fichier.read_text(encoding="utf-8"))
        for ligne, module in _imports(arbre):
            parties = module.split(".")
            if parties[0] != "insta_sender" or len(parties) < 2:
                continue
            cible = parties[1]
            if cible == paquet or cible in DEPENDANCES[paquet]:
                continue
            if (relatif, cible) in EXCEPTIONS_DEPENDANCES:
                servies.add((relatif, cible))
                continue
            fautes.append(f"{relatif}:{ligne} {paquet} -> {module}")
    assert not fautes, "Import hors de la matrice des couches :\n" + "\n".join(fautes)
    perimees = set(EXCEPTIONS_DEPENDANCES) - servies
    assert not perimees, f"Exceptions qui ne servent plus, a retirer : {sorted(perimees)}"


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


FRONTIERES_EXCEPTION: dict[str, str] = {
    "interface/api.py:_auditer": "l'audit ne doit jamais casser la reponse ; trace journalisee",
    "interface/appareils.py:RegistreAppareils._nettoyer_en_boucle": "boucle d'un fil",
    "interface/appareils.py:RegistreAppareils._fermer_flux": "nettoyage au mieux, journalise",
    "interface/appareils.py:RegistreAppareils.nettoyer": "un telephone n'arrete pas les autres",
    "interface/appareils.py:RegistreAppareils.fermer": "nettoyage au mieux, journalise",
    "interface/operations/erreurs.py:executer": "le seul endroit ou une erreur devient un code",
    "interface/routes/commun.py:autoriser": "frontiere HTTP : traduite par traduire_erreur",
    "interface/routes/commun.py:repondre": "frontiere HTTP : traduite par traduire_erreur",
    "interface/travaux.py:Registre._executer": "fil d'un travail : l'echec est rendu au client",
    "orchestration/organisateur.py:_jouer": "une session en panne n'arrete pas la journee",
    "transport/aliremote/appareil.py:AppareilAli._fermer_sans_lever": "nettoyage au mieux",
    "transport/aliremote/flux.py:FluxAli._reconnecter": "reessai de connexion du flux",
    "transport/aliremote/flux.py:FluxAli._lire": "boucle d'un fil, cause gardee",
    "transport/aliremote/flux.py:FluxAli._lire_jusqu_a_la_fin": "reconnexion du flux",
    "transport/aliremote/live.py:CanalLiveAli._envoyer": "traduite en CanalPerdu",
    "transport/aliremote/live.py:CanalLiveAli._supprimer_session": "nettoyage au mieux",
    "transport/aliremote/live.py:CanalLiveAli._renouveler": "boucle d'un fil, traduite",
}
"""Les seuls `except Exception` permis : une frontiere (fil, HTTP, nettoyage), avec sa raison.

Un gestionnaire qui nettoie puis releve (`raise` nu en derniere instruction) n'avale rien :
il n'a pas a figurer ici.

Ailleurs, on attrape l'erreur precise ; le transport traduit les reponses illisibles en
`ErreurPlateforme` (`reponse_lisible`, 2026-12-06)."""


def _attrape_exception(gestionnaire: ast.ExceptHandler) -> bool:
    """Attrape `Exception` ou `BaseException` sans les relever a la fin."""
    derniere = gestionnaire.body[-1]
    if isinstance(derniere, ast.Raise) and derniere.exc is None:
        return False
    types = gestionnaire.type
    noms = types.elts if isinstance(types, ast.Tuple) else [types]
    return any(isinstance(n, ast.Name) and n.id in {"Exception", "BaseException"} for n in noms)


def test_except_exception_seulement_aux_frontieres() -> None:
    """Un `except Exception` cache les erreurs precises : seulement aux frontieres listees.

    Un `except:` nu est refuse partout.
    """
    trouves: set[str] = set()
    fautes: list[str] = []

    def visiter(noeud: ast.AST, pile: list[str], relatif: str) -> None:
        for enfant in ast.iter_child_nodes(noeud):
            suite = pile
            if isinstance(enfant, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                suite = [*pile, enfant.name]
            if isinstance(enfant, ast.ExceptHandler):
                lieu = f"{relatif}:{'.'.join(pile)}"
                if enfant.type is None:
                    fautes.append(f"{lieu}:{enfant.lineno} except nu")
                elif _attrape_exception(enfant):
                    trouves.add(lieu)
                    if lieu not in FRONTIERES_EXCEPTION:
                        fautes.append(f"{lieu}:{enfant.lineno} except Exception")
            visiter(enfant, suite, relatif)

    for fichier in _fichiers_python():
        arbre = ast.parse(fichier.read_text(encoding="utf-8"), filename=str(fichier))
        visiter(arbre, [], _chemin_relatif(fichier))

    perimees = sorted(set(FRONTIERES_EXCEPTION) - trouves)
    assert not fautes, "Exception attrapee hors d'une frontiere listee :\n" + "\n".join(fautes)
    assert not perimees, "Derogations qui n'ont plus lieu d'etre :\n" + "\n".join(perimees)


# ---------------------------------------------------------------------------
# Le budget de taille (2026-12-09, roadmap V1 R4) : une classe, un constructeur ou un
# module qui grossit sans bruit finit en objet a tout faire. Les depassements d'aujourd'hui
# sont des derogations datees, plafonnees a leur valeur du jour : un cliquet. Grossir au-dela
# fait echouer la suite ; une derogation devenue inutile aussi, pour qu'on la retire.
# ---------------------------------------------------------------------------

LIGNES_PAR_CLASSE_MAX = 300
PARAMETRES_DE_CONSTRUCTEUR_MAX = 8
IMPORTS_INTERNES_MAX = 15

DEROGATIONS_LIGNES: dict[str, tuple[int, str]] = {
    "action/reel/surfaces/publication.py:Publication": (
        569,
        "2026-12-09 : story, post et carrousel ; a couper par genre",
    ),
    "session/moteur.py:MoteurSession": (464, "2026-12-09 : apres le decoupage de 900baa5"),
    "interface/appareils.py:RegistreAppareils": (340, "2026-12-09 : flux, sessions, medias"),
    "transport/aliremote/appareil.py:AppareilAli": (339, "2026-12-09 : tout le contrat ALI"),
    "action/reel/navigation.py:Navigation": (303, "2026-12-09 : pile, onglets, retours"),
}
DEROGATIONS_CONSTRUCTEUR: dict[str, tuple[int, str]] = {
    "transport/aliremote/flux.py:FluxAli": (10, "2026-12-09 : objet parametre a faire (R5)"),
    "transport/aliremote/appareil.py:AppareilAli": (
        9,
        "2026-12-09 : objet parametre a faire (R5)",
    ),
}
DEROGATIONS_IMPORTS: dict[str, tuple[int, str]] = {
    "action/reel/executant.py": (22, "2026-12-09 : la facade compose toutes les surfaces"),
    "session/parcours.py": (19, "2026-12-09 : la journee assemble placement, moteur, contenu"),
    "interface/operations/organisation.py": (17, "2026-12-09 : racine de composition"),
}


def _mesures() -> tuple[dict[str, int], dict[str, int], dict[str, int]]:
    """Lignes par classe, parametres de constructeur, modules internes importes."""
    lignes: dict[str, int] = {}
    parametres: dict[str, int] = {}
    imports: dict[str, int] = {}
    for fichier in _fichiers_python():
        relatif = _chemin_relatif(fichier)
        arbre = ast.parse(fichier.read_text(encoding="utf-8"), filename=str(fichier))
        imports[relatif] = len(
            {module for _, module in _imports(arbre) if module.startswith("insta_sender")}
        )
        for classe in (n for n in ast.walk(arbre) if isinstance(n, ast.ClassDef)):
            nom = f"{relatif}:{classe.name}"
            assert classe.end_lineno is not None
            lignes[nom] = classe.end_lineno - classe.lineno + 1
            init = next(
                (
                    m
                    for m in classe.body
                    if isinstance(m, ast.FunctionDef) and m.name == "__init__"
                ),
                None,
            )
            if init is not None:
                parametres[nom] = len(init.args.args) + len(init.args.kwonlyargs) - 1
    return lignes, parametres, imports


def _hors_budget(
    mesures: dict[str, int], plafond: int, derogations: dict[str, tuple[int, str]], quoi: str
) -> list[str]:
    fautes = []
    for nom, valeur in sorted(mesures.items()):
        if nom in derogations:
            plafond_deroge = derogations[nom][0]
            if valeur > plafond_deroge:
                fautes.append(
                    f"{nom} : {valeur} {quoi}, au-dela de sa derogation ({plafond_deroge})"
                )
            elif valeur <= plafond:
                fautes.append(f"{nom} : {valeur} {quoi}, la derogation n'a plus lieu d'etre")
        elif valeur > plafond:
            fautes.append(f"{nom} : {valeur} {quoi}, au-dela de {plafond}")
    fautes += [
        f"{nom} : derogation sur un nom disparu" for nom in set(derogations) - set(mesures)
    ]
    return fautes


def test_le_budget_de_taille_est_tenu() -> None:
    """Classes, constructeurs et modules restent sous leur plafond, ou sous leur derogation."""
    lignes, parametres, imports = _mesures()
    fautes = (
        _hors_budget(lignes, LIGNES_PAR_CLASSE_MAX, DEROGATIONS_LIGNES, "lignes")
        + _hors_budget(
            parametres, PARAMETRES_DE_CONSTRUCTEUR_MAX, DEROGATIONS_CONSTRUCTEUR, "parametres"
        )
        + _hors_budget(imports, IMPORTS_INTERNES_MAX, DEROGATIONS_IMPORTS, "imports internes")
    )
    assert not fautes, "Budget de taille depasse :\n" + "\n".join(fautes)
