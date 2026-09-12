"""Mini-langage des gardes du fichier de regles.

Porte depuis le prototype `conception/regles/expressions.py`, avec le registre de
variables etendu au protocole client.

Objectif : permettre d'ecrire des gardes lisibles par un non-developpeur

    "temps_visionnage_s >= 15 et bio_lue et non deja_abonne"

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
from collections.abc import Callable, Iterable
from typing import Any

VARIABLES_CONNUES: set[str] = {
    # --- temporel ---
    "heure_locale",
    "creneau_horaire",
    "jour_semaine",
    # --- programme, ajoute pour le protocole client ---
    "jour_protocole",
    "orientation",
    "age_compte_jours",
    # --- session et activite ---
    "duree_session_s",
    "duree_cible_session_s",
    "duree_activite_s",
    "duree_cible_activite_s",
    "index_session",
    "nb_activites_faites",
    "activite_courante",
    "ecran_courant",
    # --- element courant ---
    "temps_visionnage_s",
    "duree_contenu_s",
    "ratio_visionnage",
    "duree_action_s",
    "a_fait_replay",
    "video_bouclee",
    "contenu_dans_niche",
    "engagement_visible_eleve",
    "story_de_femme",
    # --- exploration ---
    "profil_ouvert",
    "bio_lue",
    "a_scrolle_grille",
    "deja_abonne",
    "commentaires_ouverts",
    "stories_a_la_une_vues",
    "posts_recents_vus",
    "abonnements_consultes",
    # --- memoire de session, contexte plat alimente par le moteur ---
    "memoire_taille",
    "precedent_temps_visionnage_s",
    "precedent_type",
    # --- compte ---
    "nb_abonnements_compte",
    "nb_abonnes_compte",
    "profil_compte",
    "variante",
    # --- compteurs de session ---
    "nb_likes_session",
    "nb_abonnements_session",
    "nb_elements_vus",
    "nb_partages_session",
    "nb_reactions_story_session",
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
        """Evalue l'expression sur un contexte plat.

        Une variable absente du contexte vaut 0, donc faux. C'est volontaire :
        une garde qui cite une variable non encore alimentee ne doit pas faire
        planter une session en cours, elle doit simplement ne pas se declencher.
        """
        env: dict[str, Any] = {"__builtins__": {}}
        env.update(dict.fromkeys(self.variables, 0))
        env.update({cle: valeur for cle, valeur in contexte.items() if cle in self.variables})
        env.update({"min": min, "max": max, "abs": abs})
        if fonctions:
            env.update(fonctions)
        return eval(self._code, env)

    def __repr__(self) -> str:
        return f"ExpressionCompilee({self.source!r})"


def compiler_expression(
    source: str, variables_connues: Iterable[str] | None = None
) -> ExpressionCompilee:
    """Traduit, valide et compile une expression du fichier de regles.

    Leve `ErreurExpression` si la syntaxe, un noeud, une variable ou une fonction
    n'est pas autorise. Appelee pendant la validation du fichier, donc une faute
    de frappe est detectee avant le premier geste.
    """
    connues = set(variables_connues) if variables_connues is not None else VARIABLES_CONNUES
    traduite = source
    for motif, remplacement in _MOTS_CLES_FR.items():
        traduite = re.sub(motif, remplacement, traduite)

    try:
        arbre = ast.parse(traduite, mode="eval")
    except SyntaxError as err:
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
                    f"(voir VARIABLES_CONNUES dans expressions.py)"
                )
            variables.add(noeud.id)

    return ExpressionCompilee(source, variables, fonctions, compile(arbre, "<regles>", "eval"))
