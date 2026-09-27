"""Regenere regles/schema_regles.json depuis le schema pydantic du projet.

    uv run python outils/maj_schema.py              # reecrit le fichier
    uv run python outils/maj_schema.py --verifier   # sort en echec s'il a derive

Le fichier de regles porte en tete `# yaml-language-server: $schema=./schema_regles.json`.
C'est ce qui donne l'autocompletion et les erreurs en direct dans l'editeur. Comme le
schema a `additionalProperties: false`, une section ajoutee a `insta_sender/scenario/schema.py`
mais absente du JSON fait apparaitre une vraie section du YAML comme une faute. Le JSON
est donc un artefact genere, jamais edite a la main : il se regenere ici.

Constate le 2026-09-23 : le fichier commite datait du 2026-09-18 et ignorait les sept
modeles de publication et de facturation ajoutes depuis, ainsi que les champs ajoutes a
JourProgramme et Maintien.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from insta_sender.scenario.schema import ReglesWarmup

DESTINATION = Path(__file__).resolve().parent.parent / "regles" / "schema_regles.json"


def rendre_schema() -> str:
    """Le schema JSON du fichier de regles, tel qu'il doit etre ecrit sur disque."""
    schema = ReglesWarmup.model_json_schema()
    return json.dumps(schema, indent=2, ensure_ascii=False) + "\n"


def principal() -> None:
    """Point d'entree en ligne de commande."""
    analyseur = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    analyseur.add_argument(
        "--verifier",
        action="store_true",
        help="ne rien ecrire, sortir en echec si le fichier commite a derive du schema",
    )
    arguments = analyseur.parse_args()
    attendu = rendre_schema()
    actuel = DESTINATION.read_text(encoding="utf-8") if DESTINATION.exists() else None

    if arguments.verifier:
        if actuel == attendu:
            print(f"{DESTINATION.name} est a jour.")
            return
        print(
            f"{DESTINATION.name} a derive du schema pydantic."
            " Lance : uv run python outils/maj_schema.py",
            file=sys.stderr,
        )
        raise SystemExit(1)

    if actuel == attendu:
        print(f"{DESTINATION.name} etait deja a jour.")
        return
    DESTINATION.write_text(attendu, encoding="utf-8")
    print(f"{DESTINATION.name} regenere depuis insta_sender/scenario/schema.py.")


if __name__ == "__main__":
    principal()
