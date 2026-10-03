"""La ligne de commande `insta`, pensee pour etre pilotee par un agent.

Trois regles, tirees de `specifications.md` section 4.

- Toute commande sort du JSON sur la sortie standard, dans une enveloppe unique
  `{"ok", "donnees", "erreurs"}`. Les journaux vont sur l'erreur standard. Un agent
  n'a jamais de prose a analyser.
- Toute erreur porte un code stable, `geelark.42001`, `appareil`, `adb`,
  `parametres.invalides`, jamais un texte libre seul.
- Toute commande qui coute de l'argent accepte `--a-blanc` et decrit alors ce
  qu'elle ferait.

Chaque commande commence par le balayage des baux orphelins : un telephone laisse
allume par un processus mort est eteint avant toute autre chose. Le secret ne se
passe jamais en argument : le mot de passe d'un compte se lit dans une variable
d'environnement dont on donne le nom, et une erreur de parametres ne recopie jamais
les valeurs lues, qui peuvent contenir d'autres secrets du `.env`.

SIGTERM, et SIGBREAK sous Windows, sont traduits en interruption : les `finally` et
les `with` s'executent, et le telephone allume par la commande est eteint.
"""

from __future__ import annotations

import json
import os
import signal
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import timedelta
from types import FrameType
from typing import Annotated, Any, NoReturn

import typer
from pydantic import ValidationError

from insta_sender.configuration.journalisation import configurer_journal, journal
from insta_sender.configuration.parametres import Parametres, charger_parametres
from insta_sender.persistance.baux import DepotBaux
from insta_sender.transport.appareil_geelark import (
    AppareilGeelark,
    ErreurAppareil,
    FabriqueSession,
    fabrique_session_adbutils,
)
from insta_sender.transport.balayage import eteindre_orphelins, eteindre_tout, eteindre_un
from insta_sender.transport.client_geelark import (
    AuthCle,
    Authentification,
    AuthJeton,
    ClientGeelark,
    ErreurGeelark,
    ErreurIncertaine,
    ErreurQuota,
)
from insta_sender.transport.connexion import connexion_par_nom
from insta_sender.transport.session_adb import ErreurAdb, demarrer_serveur_adb

_journal = journal("interface.cli")

application = typer.Typer(
    no_args_is_help=True,
    add_completion=False,
    help="Warmup Instagram sur cloud phones GeeLark. JSON sur stdout, journaux sur stderr.",
)
telephone = typer.Typer(no_args_is_help=True, help="Cycle de vie des telephones.")
compte = typer.Typer(no_args_is_help=True, help="Comptes Instagram.")
application.add_typer(telephone, name="telephone")
application.add_typer(compte, name="compte")


@dataclass
class Contexte:
    """Ce dont une commande dispose : parametres, client, baux, et le resultat du balayage.

    Les deux fabriques sont la pour les tests, qui remplacent le vrai lien ADB par un faux.
    """

    parametres: Parametres
    client: ClientGeelark
    baux: DepotBaux
    balayes: list[str] = field(default_factory=list)
    fabrique_session: FabriqueSession | None = None
    preparer_serveur_adb: Callable[[], None] | None = None
    dormir: Callable[[float], None] = time.sleep


def authentification(parametres: Parametres) -> Authentification:
    """Le mode jeton si `GEELARK_TOKEN` est pose, sinon la paire `appId` et cle.

    `Parametres` garantit qu'un des deux modes est complet ; le cas restant est une
    incoherence interne, pas une erreur de configuration.
    """
    if parametres.geelark_token is not None:
        return AuthJeton(parametres.geelark_token.get_secret_value())
    if parametres.geelark_app_id and parametres.geelark_api_key is not None:
        return AuthCle(parametres.geelark_app_id, parametres.geelark_api_key.get_secret_value())
    raise RuntimeError("Parametres valides sans mode d'authentification complet")


def construire_contexte(balayer: bool = True) -> Contexte:
    """Lit l'environnement, construit le client, balaie les baux orphelins."""
    parametres = charger_parametres()
    configurer_journal()
    client = ClientGeelark(
        authentification(parametres),
        url=parametres.geelark_url,
        delai_s=parametres.delai_http_s,
    )
    baux = DepotBaux(parametres.dossier_baux)
    _journal.info(
        "cli.contexte",
        dossier_baux=str(baux.dossier),
        balayage=balayer,
        authentification=parametres.mode_authentification,
    )
    balayes = (
        eteindre_orphelins(
            client, baux, age_max=timedelta(minutes=parametres.duree_max_bail_min)
        )
        if balayer
        else []
    )
    if balayes:
        _journal.warning("cli.orphelins_eteints", telephones=balayes)
    return Contexte(parametres, client, baux, balayes)


def _interrompre(numero: int, _cadre: FrameType | None) -> None:
    raise KeyboardInterrupt(f"signal {numero}")


def installer_signaux() -> None:
    """SIGTERM, et SIGBREAK sous Windows, deviennent une interruption comme Ctrl+C.

    Par defaut, SIGTERM tue le processus sans executer les `finally` : le telephone
    resterait allume jusqu'au balayage suivant. Sans effet hors du fil principal.
    """
    for nom in ("SIGTERM", "SIGBREAK"):
        numero = getattr(signal, nom, None)
        if numero is None:
            continue
        try:
            signal.signal(numero, _interrompre)
        except ValueError:
            return


FABRIQUE_CONTEXTE: Callable[[bool], Contexte] = construire_contexte
"""Remplacee par les tests pour injecter un faux client."""


def _repondre(donnees: Any, balayes: list[str]) -> None:
    enveloppe: dict[str, Any] = {"ok": True, "donnees": donnees, "erreurs": []}
    if balayes:
        enveloppe["balayage"] = {"telephones_orphelins_eteints": balayes}
    typer.echo(json.dumps(enveloppe, ensure_ascii=False))


def _echouer(code: str, message: str, donnees: Any = None) -> NoReturn:
    enveloppe = {
        "ok": False,
        "donnees": donnees or {},
        "erreurs": [{"code": code, "message": message}],
    }
    typer.echo(json.dumps(enveloppe, ensure_ascii=False))
    raise typer.Exit(code=1)


def _parametres_invalides(erreur: ValidationError) -> NoReturn:
    """Nomme les champs fautifs sans jamais recopier une valeur lue.

    Le texte d'une `ValidationError` porte le dictionnaire d'entree complet, et
    pydantic-settings y met toutes les variables du `.env`, y compris celles qu'il
    ignorera ensuite : un mot de passe pose a cote du jeton sortirait en clair.
    """
    champs = [
        {"champ": ".".join(str(p) for p in e["loc"]), "type": e["type"], "message": e["msg"]}
        for e in erreur.errors(include_input=False, include_url=False)
    ]
    _echouer(
        "parametres.invalides",
        "; ".join(f"{c['champ']} : {c['message']}" for c in champs),
        {"champs": champs},
    )


def _executer(commande: Callable[[Contexte], Any], balayer: bool = True) -> None:
    """Construit le contexte, execute, traduit chaque erreur en code stable, ferme le client."""
    installer_signaux()
    try:
        contexte = FABRIQUE_CONTEXTE(balayer)
    except ValidationError as erreur:
        _parametres_invalides(erreur)
    try:
        donnees = commande(contexte)
    except ErreurQuota as erreur:
        _echouer(f"geelark.quota.{erreur.code}", str(erreur))
    except ErreurIncertaine as erreur:
        _echouer("geelark.incertaine", str(erreur))
    except ErreurGeelark as erreur:
        _echouer(f"geelark.{erreur.code}", str(erreur))
    except ErreurAppareil as erreur:
        _echouer("appareil", str(erreur))
    except ErreurAdb as erreur:
        _echouer("adb", str(erreur))
    except NotImplementedError as erreur:
        _echouer("non_ecrit", str(erreur))
    except ValueError as erreur:
        _echouer("argument", str(erreur))
    except KeyboardInterrupt as erreur:
        _echouer("interrompu", str(erreur) or "interruption")
    except typer.Exit:
        raise
    except Exception as erreur:
        # Une erreur non prevue sort quand meme en JSON : un agent qui pilote la
        # commande doit toujours avoir quelque chose a lire. Le detail va au journal.
        _journal.exception("cli.erreur_interne")
        _echouer("interne", f"{type(erreur).__name__}: {erreur}"[:500])
    finally:
        contexte.client.fermer()
    _repondre(donnees, contexte.balayes)


def _appareil(
    contexte: Contexte, identifiant: str, avec_adb: bool, avec_root: bool
) -> AppareilGeelark:
    parametres = contexte.parametres
    return AppareilGeelark(
        identifiant,
        contexte.client,
        contexte.baux,
        fabrique_session=contexte.fabrique_session or fabrique_session_adbutils(),
        delai_demarrage_s=parametres.delai_demarrage_s,
        delai_adb_s=parametres.delai_adb_s,
        avec_root=avec_root,
        avec_adb=avec_adb,
        dormir=contexte.dormir,
        preparer_serveur_adb=contexte.preparer_serveur_adb
        or (lambda: demarrer_serveur_adb(parametres.adb)),
    )


Identifiant = Annotated[str, typer.Option("--id", help="Identifiant GeeLark du telephone.")]
ABlanc = Annotated[bool, typer.Option("--a-blanc", help="Decrit sans rien allumer ni appeler.")]
SansAdb = Annotated[bool, typer.Option("--sans-adb", help="Ne pas ouvrir l'ADB.")]
SansRoot = Annotated[bool, typer.Option("--sans-root", help="Ne pas demander le root.")]


# ---------------------------------------------------------------------------
# telephone
# ---------------------------------------------------------------------------


@telephone.command("lister")
def telephone_lister(
    allumes: Annotated[bool, typer.Option("--allumes", help="Seulement les allumes.")] = False,
) -> None:
    """Les telephones du compte, avec version d'Android et pays."""

    def faire(contexte: Contexte) -> Any:
        telephones = contexte.client.lister_telephones(allumes=True if allumes else None)
        return {
            "telephones": [
                {
                    "identifiant": t.identifiant,
                    "nom": t.nom,
                    "statut": t.statut.name.lower() if t.statut is not None else None,
                    "version_android": t.version_android,
                    "pays": t.pays,
                }
                for t in telephones
            ]
        }

    _executer(faire)


@telephone.command("statut")
def telephone_statut(identifiant: Identifiant) -> None:
    """Le statut d'un telephone : demarre, en_demarrage, eteint, expire."""

    def faire(contexte: Contexte) -> Any:
        statut = contexte.client.statuts([identifiant]).get(identifiant)
        if statut is None:
            raise ValueError(f"telephone inconnu : {identifiant}")
        return {"telephone": identifiant, "statut": statut.name.lower()}

    _executer(faire)


@telephone.command("cycle")
def telephone_cycle(
    identifiant: Identifiant,
    sans_adb: SansAdb = False,
    sans_root: SansRoot = False,
    a_blanc: ABlanc = False,
) -> None:
    """Allume, root, ADB, un `id` dans le shell, eteint. La validation de la phase 1."""

    def faire(contexte: Contexte) -> Any:
        if a_blanc:
            return {
                "a_blanc": True,
                "telephone": identifiant,
                "etapes": [
                    "phone/start",
                    "phone/status",
                    "root/setStatus",
                    "adb/setStatus",
                    "adb/getData",
                    "adb connect + glogin",
                    "shell id",
                    "phone/stop",
                ],
            }
        appareil = _appareil(
            contexte, identifiant, avec_adb=not sans_adb, avec_root=not sans_root
        )
        with appareil:
            sortie = appareil.shell("id")
            adb = appareil.session is not None
        return {
            "telephone": identifiant,
            "shell_id": sortie.strip(),
            "adb": adb,
            "root_refuse": appareil.root_refuse,
            "minutes_facturees": round(appareil.minutes_facturees(), 2),
        }

    _executer(faire)


@telephone.command("shell")
def telephone_shell(
    identifiant: Identifiant,
    commande: Annotated[str, typer.Option("--cmd", help="Commande shell a executer.")],
    sans_adb: SansAdb = False,
    a_blanc: ABlanc = False,
) -> None:
    """Allume, execute une commande, eteint. Par ADB, ou par l'API avec --sans-adb."""

    def faire(contexte: Contexte) -> Any:
        if a_blanc:
            return {"a_blanc": True, "telephone": identifiant, "commande": commande}
        appareil = _appareil(contexte, identifiant, avec_adb=not sans_adb, avec_root=True)
        with appareil:
            sortie = appareil.shell(commande, delai_s=120.0)
        return {
            "telephone": identifiant,
            "sortie": sortie,
            "minutes_facturees": round(appareil.minutes_facturees(), 2),
        }

    _executer(faire)


@telephone.command("eteindre")
def telephone_eteindre(identifiant: Identifiant, a_blanc: ABlanc = False) -> None:
    """Eteint un telephone, meme allume depuis l'interface GeeLark, et rend son bail."""

    def faire(contexte: Contexte) -> Any:
        if a_blanc:
            return {"a_blanc": True, "telephone": identifiant}
        if not eteindre_un(contexte.client, contexte.baux, identifiant):
            raise ErreurAppareil(
                f"arret refuse pour {identifiant} ; bail conserve, voir le journal"
            )
        return {"telephone": identifiant, "eteint": True}

    _executer(faire)


@telephone.command("eteindre-tout")
def telephone_eteindre_tout(a_blanc: ABlanc = False) -> None:
    """Eteint tout telephone allume du compte, bail ou pas. La commande de secours."""

    def faire(contexte: Contexte) -> Any:
        if a_blanc:
            cibles = {b.telephone for b in contexte.baux.actifs()}
            cibles |= {t.identifiant for t in contexte.client.lister_telephones(allumes=True)}
            return {"a_blanc": True, "cibles": sorted(cibles)}
        return {"eteints": eteindre_tout(contexte.client, contexte.baux)}

    _executer(faire, balayer=False)


# ---------------------------------------------------------------------------
# compte
# ---------------------------------------------------------------------------


@compte.command("connecter")
def compte_connecter(
    telephone_id: Annotated[str, typer.Option("--telephone", help="Telephone GeeLark.")],
    compte_id: Annotated[str, typer.Option("--compte", help="Identifiant ou email Instagram.")],
    variable_mot_de_passe: Annotated[
        str,
        typer.Option("--mot-de-passe-env", help="Variable d'environnement du mot de passe."),
    ] = "INSTAGRAM_MOT_DE_PASSE",
    implementation: Annotated[
        str, typer.Option("--par", help="geelark (tache RPA) ou maison (pas encore ecrit).")
    ] = "geelark",
    delai_s: Annotated[float, typer.Option("--delai-s", help="Attente maximale.")] = 600.0,
    a_blanc: ABlanc = False,
) -> None:
    """Connecte un compte sur un telephone, que nous ne devons pas tenir pendant ce temps."""

    def faire(contexte: Contexte) -> Any:
        mot_de_passe = os.environ.get(variable_mot_de_passe, "")
        if not mot_de_passe:
            raise ValueError(
                f"variable d'environnement {variable_mot_de_passe} vide : "
                "le mot de passe ne se passe jamais en argument"
            )
        if a_blanc:
            return {
                "a_blanc": True,
                "implementation": implementation,
                "telephone": telephone_id,
                "compte": compte_id,
            }
        connexion = connexion_par_nom(implementation, contexte.client)
        resultat = connexion.connecter(telephone_id, compte_id, mot_de_passe, delai_s)
        donnees = {
            "implementation": connexion.nom,
            "telephone": telephone_id,
            "compte": compte_id,
            "issue": resultat.issue.value,
            "tache": resultat.tache,
            "code_echec": resultat.code_echec,
            "description": resultat.description,
            "duree_s": resultat.duree_s,
        }
        if not resultat.reussie:
            _echouer(
                f"connexion.{resultat.issue.value}",
                resultat.description or "connexion non aboutie",
                donnees,
            )
        return donnees

    _executer(faire)


if __name__ == "__main__":
    application()
