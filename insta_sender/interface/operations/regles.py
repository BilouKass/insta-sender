"""Le fichier de regles : validation, schema, lecture, edition, historique."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Literal, NotRequired, TypedDict

from insta_sender.configuration.journalisation import journal
from insta_sender.interface.operations.contexte import Contexte
from insta_sender.scenario import edition
from insta_sender.scenario.chargeur import charger_regles, ligne_de, regles_depuis_donnees
from insta_sender.scenario.edition import ResultatEdition
from insta_sender.scenario.schema import ReglesWarmup

_journal = journal("interface.operations")


class ResumeRegles(TypedDict):
    """Ce qu'un fichier de regles charge contient, en une ligne par section."""

    version_schema: Literal["2.0"]
    jours: list[int]
    maintien: bool
    activites: list[str]
    plans_journee: list[str]
    profils: list[str]
    publication: bool
    facturation: bool


class ReglesValidees(ResumeRegles):
    """Un fichier de regles valide, avec le profil et la variante appliques."""

    fichier: str
    profil: str | None
    variante: str | None


class TexteValide(ResumeRegles):
    """Un texte de regles valide sans etre ecrit, et la version qu'il aurait."""

    version: str
    profil: str | None
    variante: str | None


class EditionRendue(ResumeRegles):
    """Une edition du fichier de regles, ecrite ou a blanc, et son diff."""

    fichier: str
    version_avant: str
    version: str
    ecrit: bool
    diff: str


def _chemin_regles(contexte: Contexte, fichier: Path | None) -> Path:
    chemin = fichier if fichier is not None else contexte.parametres.regles
    if not chemin.exists():
        raise FileNotFoundError(str(chemin))
    return chemin


def resumer_regles(regles: ReglesWarmup) -> ResumeRegles:
    """Ce qu'un fichier de regles charge contient, en une ligne par section."""
    return {
        "version_schema": regles.version_schema,
        "jours": [jour.jour for jour in regles.programme],
        "maintien": regles.maintien is not None,
        "activites": sorted(regles.activites),
        "plans_journee": sorted(regles.plans_journee),
        "profils": sorted(regles.profils),
        "publication": regles.publication is not None,
        "facturation": regles.facturation is not None,
    }


def valider_regles(
    contexte: Contexte,
    *,
    fichier: Path | None = None,
    profil: str | None = None,
    variante: str | None = None,
) -> ReglesValidees:
    """Valide structure, semantique et expressions ; resume ce qui a ete charge."""
    chemin = _chemin_regles(contexte, fichier)
    regles = charger_regles(chemin, profil=profil, variante=variante)
    _journal.info(
        "operation.regles_validees", fichier=str(chemin), profil=profil, variante=variante
    )
    return {
        "fichier": str(chemin),
        "profil": profil,
        "variante": variante,
        **resumer_regles(regles),
    }


class SchemaRegles(TypedDict):
    """Le schema JSON du fichier de regles, tel que pydantic le produit."""

    schema: dict[str, Any]


class SchemaEcrit(TypedDict):
    """Le schema JSON ecrit dans un fichier : ou, et combien d'octets."""

    sortie: str
    octets: int


def schema_regles(*, sortie: Path | None = None) -> SchemaRegles | SchemaEcrit:
    """Le schema JSON du fichier de regles, ou sa taille s'il est ecrit dans `sortie`."""
    schema = ReglesWarmup.model_json_schema()
    if sortie is None:
        return {"schema": schema}
    texte = json.dumps(schema, indent=2, ensure_ascii=False) + "\n"
    sortie.parent.mkdir(parents=True, exist_ok=True)
    sortie.write_text(texte, encoding="utf-8")
    return {"sortie": str(sortie), "octets": len(texte.encode("utf-8"))}


# ---------------------------------------------------------------------------
# regles : lecture et edition
# ---------------------------------------------------------------------------


def dossier_historique(contexte: Contexte) -> Path:
    """Ou vivent les versions remplacees du fichier de regles et le journal des ecritures."""
    return contexte.parametres.dossier_donnees / "regles_historique"


def _rendre_edition(chemin: Path, resultat: ResultatEdition) -> EditionRendue:
    return {
        "fichier": str(chemin),
        "version_avant": resultat.version_avant,
        "version": resultat.version,
        "ecrit": resultat.ecrit,
        "diff": resultat.diff,
        **resumer_regles(resultat.regles),
    }


class ReglesLues(TypedDict):
    """Le fichier de regles et sa version, avec le texte brut, le document ou un element."""

    fichier: str
    version: str
    texte: NotRequired[str]
    document: NotRequired[Any]
    """Le document YAML en types JSON simples : sa forme est celle du fichier."""
    chemin: NotRequired[str | list[str]]
    valeur: NotRequired[Any]
    ligne: NotRequired[int | None]


def lire_regles(
    contexte: Contexte,
    *,
    fichier: Path | None = None,
    chemin: str | list[str] | None = None,
    texte: bool = False,
) -> ReglesLues:
    """Le fichier de regles et sa version : en JSON, un seul element, ou le texte brut.

    La version est celle qu'une modification doit rappeler pour ne pas ecraser
    un changement fait entre-temps.
    """
    source = _chemin_regles(contexte, fichier)
    document = edition.lire_fichier(source)
    donnees: ReglesLues = {"fichier": str(source), "version": document.version}
    # `{**donnees, ...}` plutot que `donnees | {...}` : meme dict, mais une valeur
    # `Any` dans le litteral rend `|` ambigu pour mypy, qui le type alors `Any`.
    if texte:
        return {**donnees, "texte": document.texte}
    arbre = edition.charger_texte(document.texte)
    if chemin is None:
        return {**donnees, "document": edition.vers_json(arbre)}
    return {
        **donnees,
        "chemin": chemin,
        "valeur": edition.vers_json(edition.element(arbre, chemin)),
        "ligne": ligne_de(arbre, chemin),
    }


def modifier_regles(
    contexte: Contexte,
    *,
    operations: list[Any],
    si_version: str | None = None,
    a_blanc: bool = False,
    fichier: Path | None = None,
) -> EditionRendue:
    """Applique un lot d'operations au fichier de regles, valide d'un bloc, puis ecrit.

    `si_version` refuse l'ecriture si le fichier a change depuis cette version ;
    `a_blanc` valide et rend le diff sans rien ecrire.
    """
    source = _chemin_regles(contexte, fichier)
    resultat = edition.modifier(
        source,
        edition.lire_operations(operations),
        version_attendue=si_version,
        a_blanc=a_blanc,
        historique=dossier_historique(contexte),
    )
    return _rendre_edition(source, resultat)


def remplacer_texte_regles(
    contexte: Contexte,
    *,
    texte: str,
    si_version: str | None = None,
    a_blanc: bool = False,
    fichier: Path | None = None,
) -> EditionRendue:
    """Remplace tout le fichier de regles par un texte YAML, apres validation."""
    source = _chemin_regles(contexte, fichier)
    resultat = edition.remplacer_texte(
        source,
        texte,
        version_attendue=si_version,
        a_blanc=a_blanc,
        historique=dossier_historique(contexte),
    )
    return _rendre_edition(source, resultat)


def historique_regles(contexte: Contexte) -> list[dict[str, Any]]:
    """Les ecritures du fichier de regles, la plus recente d'abord."""
    return edition.lister_historique(dossier_historique(contexte))


def restaurer_regles(
    contexte: Contexte,
    *,
    version: str,
    si_version: str | None = None,
    a_blanc: bool = False,
    fichier: Path | None = None,
) -> EditionRendue:
    """Remet le fichier de regles dans une version de l'historique."""
    source = _chemin_regles(contexte, fichier)
    resultat = edition.restaurer(
        source,
        version,
        version_attendue=si_version,
        a_blanc=a_blanc,
        historique=dossier_historique(contexte),
    )
    return _rendre_edition(source, resultat)


def valider_texte_regles(
    contexte: Contexte,
    *,
    texte: str | None = None,
    profil: str | None = None,
    variante: str | None = None,
) -> ReglesValidees | TexteValide:
    """Valide un texte de regles sans l'ecrire, ou le fichier courant si `texte` manque.

    Le texte passe la meme validation qu'une ecriture : sans profil, puis avec
    chaque profil et chaque bras ; `profil` et `variante` en ajoutent une.
    """
    if texte is None:
        return valider_regles(contexte, profil=profil, variante=variante)
    regles = edition.valider_texte(texte)
    if profil or variante:
        regles = regles_depuis_donnees(edition.charger_brut(texte), profil, variante)
    return {
        "version": edition.version_de(texte),
        "profil": profil,
        "variante": variante,
        **resumer_regles(regles),
    }
