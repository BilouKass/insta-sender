"""
Mini-langage d'expressions du fichier de regles.

Objectif : permettre d'ecrire des gardes lisibles par un non-developpeur
  "temps_visionnage_s >= 15 et bio_lue et non deja_abonne"
sans jamais exposer un `eval` Python complet.

Principes de conception
-----------------------
1. Mots-cles en francais : `et`, `ou`, `non` sont traduits en `and`, `or`,
   `not` avant analyse syntaxique.
2. Liste blanche de noeuds AST : tout ce qui n'est pas une comparaison,
   une operation arithmetique simple ou un appel de fonction autorisee est
   refuse AU CHARGEMENT du fichier (pas a l'execution).
3. Contexte PLAT : seules des variables scalaires, pas d'attributs
   (`memoire.precedent.x` est interdit, on ecrit `precedent_temps_visionnage_s`).
   Cette contrainte rend la validation exhaustive : on peut verifier que
   toutes les variables citees existent dans le registre du moteur.
"""

from __future__ import annotations

import ast
import re
from collections.abc import Callable, Iterable
from typing import Any

# ---------------------------------------------------------------------------
# Registre des variables de contexte connues du moteur.
# Toute variable citee dans le fichier de regles doit figurer ici, sinon le
# chargement echoue. C'est le garde-fou contre les fautes de frappe.
# ---------------------------------------------------------------------------
VARIABLES_CONNUES: set[str] = {
    # temporel
    "heure_locale",
    "creneau_horaire",
    "jour_semaine",
    # session / activite
    "duree_session_s",
    "duree_cible_session_s",
    "duree_activite_s",
    "duree_cible_activite_s",
    "nb_activites_faites",
    "activite_courante",
    "ecran_courant",
    # element courant
    "temps_visionnage_s",
    "duree_reel_s",
    "ratio_visionnage",
    "duree_action_s",
    "a_fait_replay",
    # exploration
    "profil_ouvert",
    "bio_lue",
    "a_scrolle_grille",
    "deja_abonne",
    "commentaires_ouverts",
    # memoire (contexte plat, alimente par le moteur)
    "memoire_taille",
    "precedent_temps_visionnage_s",
    "precedent_type",
    # compte
    "age_compte_jours",
    "nb_abonnements_compte",
    "profil_compte",
    "variante",
    # compteurs de session
    "nb_likes_session",
    "nb_abonnements_session",
    "nb_elements_vus",
}

# Fonctions autorisees dans les expressions. Signature : (contexte, *args).
FONCTIONS_CONNUES: set[str] = {"quota_sature", "quota_restant", "heure", "min", "max", "abs"}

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
    """Expression invalide detectee au chargement du fichier de regles."""


class ExpressionCompilee:
    """Expression validee et prete a etre evaluee sur un contexte plat."""

    __slots__ = ("_code", "fonctions", "source", "variables")

    def __init__(
        self, source: str, variables: set[str], fonctions: set[str], code: Any
    ) -> None:
        self.source = source
        self.variables = variables
        self.fonctions = fonctions
        self._code = code

    def evaluer(
        self, contexte: dict[str, Any], fonctions: dict[str, Callable] | None = None
    ) -> Any:
        """Evalue l'expression. Les variables absentes valent 0 (faux)."""
        env: dict[str, Any] = {"__builtins__": {}}
        env.update({nom: 0 for nom in self.variables})
        env.update({k: v for k, v in contexte.items() if k in self.variables})
        env.update({"min": min, "max": max, "abs": abs})
        if fonctions:
            env.update(fonctions)
        return eval(self._code, env)

    def __repr__(self) -> str:  # pragma: no cover
        return f"ExpressionCompilee({self.source!r})"


def compiler_expression(
    source: str, variables_connues: Iterable[str] | None = None
) -> ExpressionCompilee:
    """Traduit, valide et compile une expression du fichier de regles.

    Leve ErreurExpression si la syntaxe, un noeud, une variable ou une
    fonction n'est pas autorise. Appele pendant la validation du fichier,
    donc une faute de frappe est detectee avant le premier geste envoye.
    """
    connues = set(variables_connues) if variables_connues is not None else VARIABLES_CONNUES
    traduite = source
    for motif, remplacement in _MOTS_CLES_FR.items():
        traduite = re.sub(motif, remplacement, traduite)

    try:
        arbre = ast.parse(traduite, mode="eval")
    except SyntaxError as err:  # pragma: no cover - message utilisateur
        raise ErreurExpression(f"syntaxe invalide dans {source!r} : {err}") from err

    variables: set[str] = set()
    fonctions: set[str] = set()

    for noeud in ast.walk(arbre):
        if not isinstance(noeud, _NOEUDS_AUTORISES):
            raise ErreurExpression(
                f"construction interdite ({type(noeud).__name__}) dans {source!r}"
            )
        if isinstance(noeud, ast.Call):
            if not isinstance(noeud.func, ast.Name) or noeud.func.id not in FONCTIONS_CONNUES:
                raise ErreurExpression(f"appel de fonction non autorise dans {source!r}")
            fonctions.add(noeud.func.id)
        elif isinstance(noeud, ast.Name):
            if noeud.id in FONCTIONS_CONNUES or noeud.id in {"True", "False"}:
                continue
            if noeud.id not in connues:
                raise ErreurExpression(
                    f"variable inconnue {noeud.id!r} dans {source!r} "
                    f"(variables valides : voir VARIABLES_CONNUES)"
                )
            variables.add(noeud.id)

    return ExpressionCompilee(source, variables, fonctions, compile(arbre, "<regles>", "eval"))
