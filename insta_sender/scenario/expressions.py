"""Mini-langage des gardes du fichier de regles.

Porte depuis le prototype de conception, voir `documentation/archive/portage_prototype.md`, avec
un registre de variables limite a ce que le moteur alimente vraiment.

Objectif : permettre d'ecrire des gardes lisibles par un non-developpeur

    "temps_visionnage_s >= 3 et (ratio_visionnage >= 0.5 ou temps_visionnage_s >= 10)"

sans jamais exposer un `eval` Python complet.

Trois principes de conception.

1. MOTS-CLES EN FRANCAIS. `et`, `ou`, `non`, `vrai`, `faux` sont traduits avant
   analyse syntaxique.

2. LISTE BLANCHE DE NOEUDS. Tout ce qui n'est pas une comparaison, une operation
   arithmetique simple ou un appel de fonction autorisee est refuse AU CHARGEMENT,
   donc avant le premier geste envoye sur un telephone facture a la minute.

3. CONTEXTE PLAT. Seules des variables scalaires, jamais d'attributs. On ecrit
   `precedent_temps_visionnage_s` et non `memoire.precedent.temps`. Cette
   contrainte rend la validation exhaustive : on verifie que toute variable citee
   existe dans le registre.
"""

from __future__ import annotations

import ast
import re
from collections.abc import Callable
from typing import Any

# Toute variable du registre est ALIMENTEE par le moteur ou par la perception
# simulee. Une variable declaree mais jamais alimentee vaudrait 0 en silence : une
# garde qui la cite passerait le chargement puis ne se declencherait jamais. Pour
# en ajouter une, l'alimenter d'abord.
VARIABLES_CONNUES: set[str] = {
    # --- programme et creneau ---
    "jour_protocole",
    "orientation",
    "creneau_horaire",
    # --- contenu affiche, ce qu'il est ---
    "duree_contenu_s",
    "contenu_dans_niche",
    "engagement_visible_eleve",
    "story_de_femme",
    "deja_abonne",
    # --- contenu affiche, ce que le compte en a fait ---
    "temps_visionnage_s",
    "ratio_visionnage",
    "video_bouclee",
    "profil_ouvert",
    "contenu_aime",
    "stories_a_la_une_vues",
    "posts_recents_vus",
    # --- memoire de la surface courante ---
    "memoire_taille",
    "precedent_temps_visionnage_s",
}

FONCTIONS_CONNUES: set[str] = {
    "quota_sature",
    "quota_restant",
    "capacite_active",
    "heure",
    "min",
    "max",
    "abs",
}

_MOTS_CLES_FR = {
    r"\bet\b": "and",
    r"\bou\b": "or",
    r"\bnon\b": "not",
    r"\bvrai\b": "True",
    r"\bfaux\b": "False",
}

_NOEUDS_AUTORISES = (
    ast.Expression,
    ast.BoolOp,
    ast.And,
    ast.Or,
    ast.UnaryOp,
    ast.Not,
    ast.USub,
    ast.BinOp,
    ast.Add,
    ast.Sub,
    ast.Mult,
    ast.Div,
    ast.Mod,
    ast.Pow,
    ast.FloorDiv,
    ast.Compare,
    ast.Lt,
    ast.LtE,
    ast.Gt,
    ast.GtE,
    ast.Eq,
    ast.NotEq,
    ast.In,
    ast.NotIn,
    ast.Constant,
    ast.Name,
    ast.Load,
    ast.Call,
    ast.List,
    ast.Tuple,
    ast.IfExp,
)


class ErreurExpression(ValueError):
    """Expression invalide, detectee au chargement du fichier de regles."""


class ExpressionCompilee:
    """Expression validee, prete a etre evaluee sur un contexte plat."""

    __slots__ = ("_code", "source", "variables")

    def __init__(self, source: str, variables: set[str], code: Any) -> None:
        self.source = source
        self.variables = variables
        self._code = code

    def evaluer(
        self, contexte: dict[str, Any], fonctions: dict[str, Callable[..., Any]] | None = None
    ) -> Any:
        """Evalue l'expression sur un contexte plat.

        Une variable absente du contexte vaut 0, donc faux. C'est volontaire :
        une garde qui cite une variable non encore alimentee ne doit pas faire
        planter une session en cours, elle doit simplement ne pas se declencher.
        """
        # Seules les variables de l'expression sont lues, et lues directement :
        # parcourir tout le contexte a chaque garde coutait un dixieme d'une
        # journee simulee (mesure le 2026-10-21). Memes valeurs, meme resultat.
        env: dict[str, Any] = {"__builtins__": {}}
        for variable in self.variables:
            env[variable] = contexte.get(variable, 0)
        env["min"], env["max"], env["abs"] = min, max, abs
        if fonctions:
            env.update(fonctions)
        return eval(self._code, env)

    def __repr__(self) -> str:
        return f"ExpressionCompilee({self.source!r})"


def compiler_expression(source: str) -> ExpressionCompilee:
    """Traduit, valide et compile une expression du fichier de regles.

    Leve `ErreurExpression` si la syntaxe, un noeud, une variable ou une fonction
    n'est pas autorise. Appelee pendant la validation du fichier, donc une faute
    de frappe est detectee avant le premier geste.
    """
    traduite = source
    for motif, remplacement in _MOTS_CLES_FR.items():
        traduite = re.sub(motif, remplacement, traduite)

    try:
        arbre = ast.parse(traduite, mode="eval")
    except SyntaxError as err:
        raise ErreurExpression(f"syntaxe invalide dans {source!r} : {err}") from err

    variables: set[str] = set()

    for noeud in ast.walk(arbre):
        if not isinstance(noeud, _NOEUDS_AUTORISES):
            raise ErreurExpression(
                f"construction interdite ({type(noeud).__name__}) dans {source!r}"
            )
        if isinstance(noeud, ast.Call):
            if not isinstance(noeud.func, ast.Name) or noeud.func.id not in FONCTIONS_CONNUES:
                raise ErreurExpression(f"appel de fonction non autorise dans {source!r}")
        elif isinstance(noeud, ast.Name):
            if noeud.id in FONCTIONS_CONNUES or noeud.id in {"True", "False"}:
                continue
            if noeud.id not in VARIABLES_CONNUES:
                raise ErreurExpression(
                    f"variable inconnue {noeud.id!r} dans {source!r} "
                    f"(voir VARIABLES_CONNUES dans expressions.py)"
                )
            variables.add(noeud.id)

    return ExpressionCompilee(source, variables, compile(arbre, "<regles>", "eval"))
