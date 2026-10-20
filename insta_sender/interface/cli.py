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
`compte etat`, puis `simuler` avec le rapport de simulation. Les commandes d'appareil
viendront avec le paquet `transport`.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Annotated, Any, NoReturn

import typer
from pydantic import ValidationError

from insta_sender.configuration.journalisation import configurer_journal, journal
from insta_sender.configuration.parametres import Parametres, charger_parametres
from insta_sender.persistance.depot import DepotComptes, DepotFichiers
from insta_sender.scenario.chargeur import charger_regles
from insta_sender.scenario.schema import ErreurRegles, ReglesWarmup

_journal = journal("interface.cli")

application = typer.Typer(
    no_args_is_help=True,
    add_completion=False,
    help="Warmup Instagram sur iPhones iRemotech. JSON sur stdout, journaux sur stderr.",
)
regles_app = typer.Typer(
    no_args_is_help=True, help="Le fichier de regles : validation, schema."
)
compte_app = typer.Typer(no_args_is_help=True, help="Les comptes du depot.")
application.add_typer(regles_app, name="regles")
application.add_typer(compte_app, name="compte")


@dataclass
class Contexte:
    """Ce dont une commande dispose : les parametres et le depot des comptes."""

    parametres: Parametres
    depot: DepotComptes


def ouvrir_depot(parametres: Parametres) -> DepotComptes:
    """Le depot que les parametres designent : un JSON par compte, ou SQLite."""
    if parametres.depot == "sqlite":
        from insta_sender.persistance.sqlite import DepotSqlite

        return DepotSqlite(parametres.base_sqlite)
    return DepotFichiers(parametres.dossier_comptes)


def construire_contexte() -> Contexte:
    """Lit l'environnement, configure le journal, ouvre le depot."""
    parametres = charger_parametres()
    configurer_journal(parametres.niveau_journal)
    depot = ouvrir_depot(parametres)
    _journal.info(
        "cli.contexte", depot=parametres.depot, donnees=str(parametres.dossier_donnees)
    )
    return Contexte(parametres, depot)


FABRIQUE_CONTEXTE: Callable[[], Contexte] = construire_contexte
"""Remplacee par les tests pour injecter un depot temporaire."""


def _repondre(donnees: Any) -> None:
    typer.echo(json.dumps({"ok": True, "donnees": donnees, "erreurs": []}, ensure_ascii=False))


def _echouer(erreurs: list[dict[str, Any]], donnees: Any = None) -> NoReturn:
    enveloppe = {"ok": False, "donnees": donnees or {}, "erreurs": erreurs}
    typer.echo(json.dumps(enveloppe, ensure_ascii=False))
    raise typer.Exit(code=1)


def _une_erreur(code: str, message: str, donnees: Any = None) -> NoReturn:
    _echouer([{"code": code, "message": message}], donnees)


def _champs_fautifs(erreur: ValidationError) -> list[dict[str, str]]:
    """Nomme les champs fautifs sans jamais recopier une valeur lue.

    Le texte d'une `ValidationError` porte le dictionnaire d'entree complet, et
    pydantic-settings y met toutes les variables du `.env` : un secret pose a cote
    sortirait en clair.
    """
    return [
        {"champ": ".".join(str(p) for p in e["loc"]), "type": e["type"], "message": e["msg"]}
        for e in erreur.errors(include_input=False, include_url=False)
    ]


def _executer(commande: Callable[[Contexte], Any]) -> None:
    """Construit le contexte, execute, traduit chaque erreur en code stable."""
    try:
        contexte = FABRIQUE_CONTEXTE()
    except ValidationError as erreur:
        champs = _champs_fautifs(erreur)
        _une_erreur(
            "parametres.invalides",
            "; ".join(f"{c['champ']} : {c['message']}" for c in champs),
            {"champs": champs},
        )
    try:
        donnees = commande(contexte)
    except ErreurRegles as erreur:
        lignes = [ligne.strip(" -") for ligne in str(erreur).splitlines() if ligne.strip(" -")]
        if lignes and lignes[0].startswith("Validation semantique"):
            lignes = lignes[1:]
        _echouer([{"code": "regles.semantique", "message": ligne} for ligne in lignes or ["?"]])
    except ValidationError as erreur:
        champs = _champs_fautifs(erreur)
        _echouer(
            [
                {"code": "regles.structure", "message": f"{c['champ']} : {c['message']}"}
                for c in champs
            ],
            {"champs": champs},
        )
    except FileNotFoundError as erreur:
        _une_erreur("fichier.introuvable", str(erreur.filename or erreur))
    except NotImplementedError as erreur:
        _une_erreur("non_ecrit", str(erreur))
    except ValueError as erreur:
        _une_erreur("argument", str(erreur))
    except KeyboardInterrupt as erreur:
        _une_erreur("interrompu", str(erreur) or "interruption")
    except typer.Exit:
        raise
    except Exception as erreur:
        # Une erreur non prevue sort quand meme en JSON : un agent qui pilote la
        # commande doit toujours avoir quelque chose a lire. Le detail va au journal.
        _journal.exception("cli.erreur_interne")
        _une_erreur("interne", f"{type(erreur).__name__}: {erreur}"[:500])
    _repondre(donnees)


# ---------------------------------------------------------------------------
# regles
# ---------------------------------------------------------------------------


def _resume_regles(regles: ReglesWarmup) -> dict[str, Any]:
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

    def commande(contexte: Contexte) -> dict[str, Any]:
        chemin = fichier if fichier is not None else contexte.parametres.regles
        if not chemin.exists():
            raise FileNotFoundError(str(chemin))
        regles = charger_regles(chemin, profil=profil, variante=variante)
        _journal.info(
            "cli.regles_validees", fichier=str(chemin), profil=profil, variante=variante
        )
        return {
            "fichier": str(chemin),
            "profil": profil,
            "variante": variante,
        } | _resume_regles(regles)

    _executer(commande)


@regles_app.command("schema")
def regles_schema(
    sortie: Annotated[
        Path | None, typer.Option(help="ecrit le schema JSON dans ce fichier")
    ] = None,
) -> None:
    """Emet le schema JSON du fichier de regles, pour l'editeur."""

    def commande(_contexte: Contexte) -> dict[str, Any]:
        schema = ReglesWarmup.model_json_schema()
        if sortie is None:
            return {"schema": schema}
        texte = json.dumps(schema, indent=2, ensure_ascii=False) + "\n"
        sortie.parent.mkdir(parents=True, exist_ok=True)
        sortie.write_text(texte, encoding="utf-8")
        return {"sortie": str(sortie), "octets": len(texte.encode("utf-8"))}

    _executer(commande)


# ---------------------------------------------------------------------------
# simuler
# ---------------------------------------------------------------------------


def _lire_jours(texte: str) -> range:
    """Lit `0-11` ou `3` : une plage de jours du protocole, bornes comprises."""
    premier, _, dernier = texte.partition("-")
    try:
        debut = int(premier)
        fin = int(dernier) if dernier else debut
    except ValueError as erreur:
        raise ValueError(f"plage de jours illisible : {texte!r}, attendu 0-11") from erreur
    if fin < debut or debut < 0:
        raise ValueError(f"plage de jours invalide : {texte!r}")
    return range(debut, fin + 1)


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

    def commande(contexte: Contexte) -> dict[str, Any]:
        from insta_sender.simulation.rapport_simulation import rendre_texte, simuler_rapport

        chemin = regles if regles is not None else contexte.parametres.regles
        if not chemin.exists():
            raise FileNotFoundError(str(chemin))
        resultat = simuler_rapport(
            chemin,
            comptes=comptes,
            jours=_lire_jours(jours),
            debut=date.fromisoformat(debut),
            profil=profil,
            processus=processus,
        )
        donnees = resultat.vers_dict()
        if rapport is not None:
            rapport.parent.mkdir(parents=True, exist_ok=True)
            rapport.write_text(
                json.dumps(donnees, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
            )
            texte = rapport.with_suffix(".txt")
            texte.write_text(rendre_texte(resultat), encoding="utf-8")
            donnees["rapport"] = str(rapport)
            donnees["rapport_texte"] = str(texte)
            del donnees["histogrammes"]
        _journal.info(
            "cli.simulation",
            comptes=comptes,
            journees=resultat.journees,
            duree_s=round(resultat.duree_s, 1),
        )
        return donnees

    _executer(commande)


# ---------------------------------------------------------------------------
# compte
# ---------------------------------------------------------------------------


@compte_app.command("lister")
def compte_lister() -> None:
    """Les comptes du depot, avec leur dernier jour vecu."""

    def commande(contexte: Contexte) -> list[dict[str, Any]]:
        lignes: list[dict[str, Any]] = []
        for identifiant in contexte.depot.identifiants():
            etat = contexte.depot.charger(identifiant)
            if etat is None:
                continue
            lignes.append(
                {
                    "identifiant": identifiant,
                    "dernier_jour": etat.dernier_jour,
                    "derniere_date": etat.derniere_date.isoformat()
                    if etat.derniere_date
                    else None,
                    "jour_rupture": list(etat.profil.jour_rupture),
                }
            )
        return lignes

    _executer(commande)


@compte_app.command("etat")
def compte_etat(
    identifiant: Annotated[str, typer.Argument(help="identifiant du compte")],
) -> None:
    """L'etat complet d'un compte, tel que le depot l'enregistre."""

    def commande(contexte: Contexte) -> dict[str, Any]:
        etat = contexte.depot.charger(identifiant)
        if etat is None:
            _une_erreur("compte.inconnu", f"aucun compte {identifiant!r} dans le depot")
        return etat.vers_dict()

    _executer(commande)


if __name__ == "__main__":
    application()
