"""La ligne de commande `insta`, pensee pour etre pilotee par un agent.

Trois regles, tirees de `specifications.md` section 4.

- Toute commande sort du JSON sur la sortie standard, dans une enveloppe unique
  `{"ok", "donnees", "erreurs"}`. Les journaux vont sur l'erreur standard. Un agent
  n'a jamais de prose a analyser.
- Toute erreur porte un code stable, `regles.structure`, `regles.semantique`,
  `compte.inconnu`, `parametres.invalides`, jamais un texte libre seul.
- Toute commande qui coute de l'argent ou consomme le forfait d'un iPhone accepte
  `--a-blanc`. Aucune commande de ce fichier n'en est encore la : tout tourne hors
  ligne, sur le fichier de regles et le depot des comptes.

Ecrit le 2026-10-20, chantier C1 : `regles valider`, `regles schema`, `compte lister`,
`compte etat`, puis `simuler` avec le rapport de simulation. Depuis le 2026-11-09, ce
fichier ne fait plus que lire les arguments et rendre l'enveloppe : le travail et la
traduction des erreurs vivent dans `operations.py`, que l'API HTTP appelle aussi.
"""

from __future__ import annotations

import json
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Annotated, Any

import typer

from insta_sender.interface import operations
from insta_sender.interface.operations import (
    Contexte,
    EchecOperation,
    construire_contexte,
    ouvrir_depot,
)

__all__ = ["FABRIQUE_CONTEXTE", "Contexte", "application", "ouvrir_depot"]

application = typer.Typer(
    no_args_is_help=True,
    add_completion=False,
    help="Warmup Instagram sur iPhones iRemotech. JSON sur stdout, journaux sur stderr.",
)
regles_app = typer.Typer(
    no_args_is_help=True,
    help="Le fichier de regles : validation, schema, lecture, edition, historique.",
)
compte_app = typer.Typer(no_args_is_help=True, help="Les comptes du depot.")
parametres_app = typer.Typer(
    no_args_is_help=True, help="Les parametres d'execution : lecture, ecriture dans .env."
)
api_app = typer.Typer(no_args_is_help=True, help="L'API HTTP qu'un site web pilote.")
application.add_typer(regles_app, name="regles")
application.add_typer(compte_app, name="compte")
application.add_typer(parametres_app, name="parametres")
application.add_typer(api_app, name="api")


FABRIQUE_CONTEXTE: Callable[[], Contexte] = construire_contexte
"""Remplacee par les tests pour injecter un depot temporaire."""


def _executer(commande: Callable[[Contexte], Any]) -> None:
    """Execute l'operation et ecrit l'enveloppe JSON ; code 1 en cas d'echec."""
    try:
        donnees = operations.executer(FABRIQUE_CONTEXTE, commande)
    except EchecOperation as echec:
        typer.echo(json.dumps(echec.echec.enveloppe(), ensure_ascii=False))
        raise typer.Exit(code=1) from None
    typer.echo(json.dumps(operations.reussite(donnees), ensure_ascii=False))


# ---------------------------------------------------------------------------
# regles
# ---------------------------------------------------------------------------


@regles_app.command("valider")
def regles_valider(
    fichier: Annotated[
        Path | None,
        typer.Argument(help="le fichier de regles ; par defaut celui des parametres"),
    ] = None,
    profil: Annotated[str | None, typer.Option(help="profil a appliquer")] = None,
    variante: Annotated[str | None, typer.Option(help="bras de variante a appliquer")] = None,
) -> None:
    """Valide structure, semantique et expressions ; resume ce qui a ete charge."""
    _executer(
        lambda contexte: operations.valider_regles(
            contexte, fichier=fichier, profil=profil, variante=variante
        )
    )


@regles_app.command("schema")
def regles_schema(
    sortie: Annotated[
        Path | None, typer.Option(help="ecrit le schema JSON dans ce fichier")
    ] = None,
) -> None:
    """Emet le schema JSON du fichier de regles, pour l'editeur."""
    _executer(lambda _contexte: operations.schema_regles(sortie=sortie))


def _lire_source(source: str) -> str:
    """Le contenu d'un fichier, ou de l'entree standard si `source` vaut `-`."""
    if source == "-":
        return sys.stdin.read()
    chemin = Path(source)
    if not chemin.exists():
        raise FileNotFoundError(source)
    return chemin.read_text(encoding="utf-8")


def _lire_operations(source: str) -> list[Any]:
    """Un lot d'operations JSON : une liste, ou un objet `{"operations": [...]}`."""
    lot = json.loads(_lire_source(source))
    if isinstance(lot, dict):
        lot = lot.get("operations")
    if not isinstance(lot, list):
        raise ValueError('attendu une liste d\'operations, ou {"operations": [...]}')
    return lot


OptionFichier = Annotated[
    Path | None, typer.Option(help="le fichier de regles ; par defaut celui des parametres")
]
OptionSiVersion = Annotated[
    str | None,
    typer.Option("--si-version", help="refuse si le fichier n'est plus dans cette version"),
]
OptionABlanc = Annotated[
    bool, typer.Option("--a-blanc", help="valide et rend le diff, sans rien ecrire")
]


@regles_app.command("lire")
def regles_lire(
    chemin: Annotated[
        str | None, typer.Option(help="un seul element, ex : creneaux_horaires.soir.poids")
    ] = None,
    texte: Annotated[
        bool, typer.Option("--texte", help="le YAML brut, commentaires compris")
    ] = False,
    fichier: OptionFichier = None,
) -> None:
    """Le fichier de regles et sa version : en JSON, un element, ou le texte brut."""
    _executer(
        lambda contexte: operations.lire_regles(
            contexte, fichier=fichier, chemin=chemin, texte=texte
        )
    )


@regles_app.command("modifier")
def regles_modifier(
    source: Annotated[str, typer.Argument(help="fichier JSON des operations, ou - pour stdin")],
    si_version: OptionSiVersion = None,
    a_blanc: OptionABlanc = False,
    fichier: OptionFichier = None,
) -> None:
    """Applique un lot d'operations (definir, ajouter, supprimer), valide d'un bloc."""
    _executer(
        lambda contexte: operations.modifier_regles(
            contexte,
            operations=_lire_operations(source),
            si_version=si_version,
            a_blanc=a_blanc,
            fichier=fichier,
        )
    )


@regles_app.command("remplacer")
def regles_remplacer(
    source: Annotated[str, typer.Argument(help="fichier YAML complet, ou - pour stdin")],
    si_version: OptionSiVersion = None,
    a_blanc: OptionABlanc = False,
    fichier: OptionFichier = None,
) -> None:
    """Remplace tout le fichier de regles par un texte YAML, apres validation."""
    _executer(
        lambda contexte: operations.remplacer_texte_regles(
            contexte,
            texte=_lire_source(source),
            si_version=si_version,
            a_blanc=a_blanc,
            fichier=fichier,
        )
    )


@regles_app.command("historique")
def regles_historique() -> None:
    """Les ecritures du fichier de regles, la plus recente d'abord."""
    _executer(operations.historique_regles)


@regles_app.command("restaurer")
def regles_restaurer(
    version: Annotated[
        str, typer.Argument(help="la version a remettre, lue dans l'historique")
    ],
    si_version: OptionSiVersion = None,
    a_blanc: OptionABlanc = False,
    fichier: OptionFichier = None,
) -> None:
    """Remet le fichier de regles dans une version de l'historique."""
    _executer(
        lambda contexte: operations.restaurer_regles(
            contexte, version=version, si_version=si_version, a_blanc=a_blanc, fichier=fichier
        )
    )


# ---------------------------------------------------------------------------
# simuler
# ---------------------------------------------------------------------------


@application.command("simuler")
def simuler(
    comptes: Annotated[int, typer.Option(help="nombre de comptes simules", min=1)] = 100,
    jours: Annotated[str, typer.Option(help="jours du protocole, ex : 0-11")] = "0-11",
    regles: Annotated[
        Path | None, typer.Option(help="fichier de regles ; par defaut celui des parametres")
    ] = None,
    profil: Annotated[str | None, typer.Option(help="profil de surcharge des regles")] = None,
    debut: Annotated[str, typer.Option(help="date du jour 0, AAAA-MM-JJ")] = "2026-09-12",
    processus: Annotated[
        int | None, typer.Option(help="comptes simules en parallele ; 1 = dans ce processus")
    ] = None,
    rapport: Annotated[
        Path | None, typer.Option(help="ecrit le rapport JSON ici, et sa version texte en .txt")
    ] = None,
) -> None:
    """Simule une flotte hors ligne et agrege : moyennes par jour, histogrammes, cout."""
    _executer(
        lambda contexte: operations.simuler(
            contexte,
            comptes=comptes,
            jours=jours,
            regles=regles,
            profil=profil,
            debut=debut,
            processus=processus,
            rapport=rapport,
        )
    )


# ---------------------------------------------------------------------------
# compte
# ---------------------------------------------------------------------------


@compte_app.command("lister")
def compte_lister() -> None:
    """Les comptes du depot, avec leur dernier jour vecu."""
    _executer(operations.lister_comptes)


@compte_app.command("etat")
def compte_etat(
    identifiant: Annotated[str, typer.Argument(help="identifiant du compte")],
) -> None:
    """L'etat complet d'un compte, tel que le depot l'enregistre."""
    _executer(lambda contexte: operations.etat_compte(contexte, identifiant))


# ---------------------------------------------------------------------------
# parametres
# ---------------------------------------------------------------------------


@parametres_app.command("lire")
def parametres_lire() -> None:
    """Les parametres en vigueur et leur variable ; un secret ne dit que s'il est defini."""
    _executer(operations.lire_parametres)


@parametres_app.command("modifier")
def parametres_modifier(
    source: Annotated[
        str, typer.Argument(help='JSON {"valeurs": {...}} ou {...}, fichier ou - pour stdin')
    ],
    a_blanc: OptionABlanc = False,
) -> None:
    """Ecrit des parametres dans `.env` ; `null` retire la ligne."""

    def commande(contexte: Contexte) -> dict[str, Any]:
        lot = json.loads(_lire_source(source))
        valeurs = lot.get("valeurs", lot) if isinstance(lot, dict) else None
        if not isinstance(valeurs, dict):
            raise ValueError('attendu {"valeurs": {"nom": valeur}} ou {"nom": valeur}')
        return operations.modifier_parametres(contexte, valeurs=valeurs, a_blanc=a_blanc)

    _executer(commande)


# ---------------------------------------------------------------------------
# api
# ---------------------------------------------------------------------------


@api_app.command("servir")
def api_servir(
    hote: Annotated[
        str | None, typer.Option(help="adresse d'ecoute ; par defaut INSTA_API_HOTE")
    ] = None,
    port: Annotated[int | None, typer.Option(help="port ; par defaut INSTA_API_PORT")] = None,
    bac_a_sable: Annotated[
        bool,
        typer.Option(
            "--bac-a-sable", help="copie jetable des regles, comptes et .env, pour la demo"
        ),
    ] = False,
) -> None:
    """Lance l'API HTTP et sa page de demo (/demo) ; Ctrl+C l'arrete. Journaux sur stderr."""

    def commande(contexte: Contexte) -> dict[str, Any]:
        try:
            from insta_sender.interface.api import servir
        except ModuleNotFoundError as erreur:
            raise operations.ErreurOperation(
                "dependance.manquante",
                f"{erreur.name} absent : uv sync --extra api",
            ) from erreur
        servir(contexte.parametres, hote=hote, port=port, bac_a_sable=bac_a_sable)
        return {"arrete": True}

    _executer(commande)


@api_app.command("schema")
def api_schema(
    sortie: Annotated[
        Path | None, typer.Option(help="ecrit le schema OpenAPI dans ce fichier")
    ] = None,
) -> None:
    """Le schema OpenAPI de l'API, celui que le serveur sert a /openapi.json."""

    def commande(_contexte: Contexte) -> dict[str, Any]:
        try:
            from insta_sender.interface.api import schema_openapi
        except ModuleNotFoundError as erreur:
            raise operations.ErreurOperation(
                "dependance.manquante",
                f"{erreur.name} absent : uv sync --extra api",
            ) from erreur
        schema = schema_openapi()
        if sortie is None:
            return {"schema": schema}
        texte = json.dumps(schema, indent=2, ensure_ascii=False) + "\n"
        sortie.parent.mkdir(parents=True, exist_ok=True)
        sortie.write_text(texte, encoding="utf-8", newline="\n")
        return {"sortie": str(sortie), "octets": len(texte.encode("utf-8"))}

    _executer(commande)


if __name__ == "__main__":
    application()
