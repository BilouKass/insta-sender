"""La ligne de commande `insta`, pensee pour etre pilotee par un agent.

Trois regles, tirees de `specifications.md` section 4.

- Toute commande sort du JSON sur la sortie standard, dans une enveloppe unique
  `{"ok", "donnees", "erreurs"}`. Les journaux vont sur l'erreur standard. Un agent
  n'a jamais de prose a analyser.
- Toute erreur porte un code stable, `regles.structure`, `regles.semantique`,
  `compte.inconnu`, `parametres.invalides`, jamais un texte libre seul.
- Toute commande qui coute de l'argent ou consomme le forfait d'un iPhone accepte
  `--a-blanc`. Depuis le 2026-11-10, `insta appareil` touche un vrai telephone :
  `action --a-blanc` valide l'action sans l'envoyer ; `etat` et `capture` ne font
  que lire, deux et dix credits chez ALI.

Ecrit le 2026-10-20, chantier C1 : `regles valider`, `regles schema`, `compte lister`,
`compte etat`, puis `simuler` avec le rapport de simulation. Depuis le 2026-11-09, ce
fichier ne fait plus que lire les arguments et rendre l'enveloppe : le travail et la
traduction des erreurs vivent dans `operations`, que l'API HTTP appelle aussi.
"""

from __future__ import annotations

import json
import sys
from collections.abc import Callable
from datetime import date
from pathlib import Path
from typing import Annotated, Any, TypedDict

import typer

from insta_sender.interface import appareils, operations
from insta_sender.interface.actions import primitive_depuis
from insta_sender.interface.operations import (
    Contexte,
    DemandeSimulation,
    EchecOperation,
    construire_contexte,
    ouvrir_depot,
)
from insta_sender.interface.operations.regles import SchemaEcrit
from insta_sender.persistance.affectations import Affectation

__all__ = ["Contexte", "application", "ouvrir_depot"]

application = typer.Typer(
    no_args_is_help=True,
    add_completion=False,
    help="Warmup Instagram sur iPhones physiques. JSON sur stdout, journaux sur stderr.",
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
appareil_app = typer.Typer(
    no_args_is_help=True,
    help="Les telephones de INSTA_PLATEFORME : liste, etat, capture, action (credits).",
)
application.add_typer(regles_app, name="regles")
application.add_typer(compte_app, name="compte")
application.add_typer(parametres_app, name="parametres")
application.add_typer(api_app, name="api")
application.add_typer(appareil_app, name="appareil")
media_app = typer.Typer(
    no_args_is_help=True,
    help="Les fichiers que nous deposons dans la galerie d'un telephone (credits).",
)
appareil_app.add_typer(media_app, name="media")
affectation_app = typer.Typer(
    no_args_is_help=True,
    help="Quel compte vit sur quel telephone, sous quel pseudo Instagram.",
)
application.add_typer(affectation_app, name="affectation")
utilisateur_app = typer.Typer(
    no_args_is_help=True,
    help="Les utilisateurs du mode distant : role, cles SSH, passkeys, invitations.",
)
application.add_typer(utilisateur_app, name="utilisateur")
flotte_app = typer.Typer(
    no_args_is_help=True, help="La flotte : le rapport du matin, tout au vert ou pas."
)
application.add_typer(flotte_app, name="flotte")
stats_app = typer.Typer(
    no_args_is_help=True,
    help="Les stats Instagram que le suivi d'ALI Remote lit chaque jour (gratuites).",
)
application.add_typer(stats_app, name="stats")
bibliotheque_app = typer.Typer(
    no_args_is_help=True,
    help="La bibliotheque de contenu (INSTA_BIBLIOTHEQUE) : sources, publications, stock.",
)
application.add_typer(bibliotheque_app, name="bibliotheque")


def _executer(ctx: typer.Context, commande: Callable[[Contexte], Any]) -> None:
    """Execute l'operation et ecrit l'enveloppe JSON ; code 1 en cas d'echec.

    Le contexte vient de la fabrique posee dans l'objet de contexte de typer,
    `ctx.obj`, sinon de `construire_contexte`, qui lit l'environnement. Un test la
    passe par `CliRunner().invoke(application, args, obj=fabrique)`, sans variable
    globale a remplacer.
    """
    fabrique: Callable[[], Contexte] = ctx.obj if ctx.obj is not None else construire_contexte
    try:
        donnees = operations.executer(fabrique, commande)
    except EchecOperation as echec:
        typer.echo(json.dumps(echec.echec.enveloppe(), ensure_ascii=False))
        raise typer.Exit(code=1) from None
    typer.echo(json.dumps(operations.reussite(donnees), ensure_ascii=False))


def _executer_sur_registre(
    ctx: typer.Context, action: Callable[[appareils.RegistreAppareils], Any]
) -> None:
    """Comme `_executer`, sur un registre de telephones ouvert le temps de la commande."""

    def commande(contexte: Contexte) -> Any:
        with appareils.registre_ponctuel(contexte) as registre:
            return action(registre)

    _executer(ctx, commande)


# ---------------------------------------------------------------------------
# regles
# ---------------------------------------------------------------------------


@regles_app.command("valider")
def regles_valider(
    ctx: typer.Context,
    fichier: Annotated[
        Path | None,
        typer.Argument(help="le fichier de regles ; par defaut celui des parametres"),
    ] = None,
    profil: Annotated[str | None, typer.Option(help="profil a appliquer")] = None,
    variante: Annotated[str | None, typer.Option(help="bras de variante a appliquer")] = None,
) -> None:
    """Valide structure, semantique et expressions ; resume ce qui a ete charge."""
    _executer(
        ctx,
        lambda contexte: operations.valider_regles(
            contexte, fichier=fichier, profil=profil, variante=variante
        ),
    )


@regles_app.command("schema")
def regles_schema(
    ctx: typer.Context,
    sortie: Annotated[
        Path | None, typer.Option(help="ecrit le schema JSON dans ce fichier")
    ] = None,
) -> None:
    """Emet le schema JSON du fichier de regles, pour l'editeur."""
    _executer(ctx, lambda _contexte: operations.schema_regles(sortie=sortie))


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
    ctx: typer.Context,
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
        ctx,
        lambda contexte: operations.lire_regles(
            contexte, fichier=fichier, chemin=chemin, texte=texte
        ),
    )


@regles_app.command("modifier")
def regles_modifier(
    ctx: typer.Context,
    source: Annotated[str, typer.Argument(help="fichier JSON des operations, ou - pour stdin")],
    si_version: OptionSiVersion = None,
    a_blanc: OptionABlanc = False,
    fichier: OptionFichier = None,
) -> None:
    """Applique un lot d'operations (definir, ajouter, supprimer), valide d'un bloc."""
    _executer(
        ctx,
        lambda contexte: operations.modifier_regles(
            contexte,
            operations=_lire_operations(source),
            si_version=si_version,
            a_blanc=a_blanc,
            fichier=fichier,
        ),
    )


@regles_app.command("remplacer")
def regles_remplacer(
    ctx: typer.Context,
    source: Annotated[str, typer.Argument(help="fichier YAML complet, ou - pour stdin")],
    si_version: OptionSiVersion = None,
    a_blanc: OptionABlanc = False,
    fichier: OptionFichier = None,
) -> None:
    """Remplace tout le fichier de regles par un texte YAML, apres validation."""
    _executer(
        ctx,
        lambda contexte: operations.remplacer_texte_regles(
            contexte,
            texte=_lire_source(source),
            si_version=si_version,
            a_blanc=a_blanc,
            fichier=fichier,
        ),
    )


@regles_app.command("historique")
def regles_historique(ctx: typer.Context) -> None:
    """Les ecritures du fichier de regles, la plus recente d'abord."""
    _executer(ctx, operations.historique_regles)


@regles_app.command("restaurer")
def regles_restaurer(
    ctx: typer.Context,
    version: Annotated[
        str, typer.Argument(help="la version a remettre, lue dans l'historique")
    ],
    si_version: OptionSiVersion = None,
    a_blanc: OptionABlanc = False,
    fichier: OptionFichier = None,
) -> None:
    """Remet le fichier de regles dans une version de l'historique."""
    _executer(
        ctx,
        lambda contexte: operations.restaurer_regles(
            contexte, version=version, si_version=si_version, a_blanc=a_blanc, fichier=fichier
        ),
    )


# ---------------------------------------------------------------------------
# simuler
# ---------------------------------------------------------------------------

_SIMULATION = DemandeSimulation()
"""La demande par defaut : les options de `insta simuler` y lisent leurs defauts."""


@application.command("simuler")
def simuler(
    ctx: typer.Context,
    comptes: Annotated[
        int, typer.Option(help="nombre de comptes simules", min=1)
    ] = _SIMULATION.comptes,
    jours: Annotated[
        str, typer.Option(help="jours du protocole, ex : 0-11")
    ] = _SIMULATION.jours,
    regles: Annotated[
        Path | None, typer.Option(help="fichier de regles ; par defaut celui des parametres")
    ] = None,
    profil: Annotated[
        str | None, typer.Option(help="profil de surcharge des regles")
    ] = _SIMULATION.profil,
    debut: Annotated[str, typer.Option(help="date du jour 0, AAAA-MM-JJ")] = _SIMULATION.debut,
    processus: Annotated[
        int | None, typer.Option(help="comptes simules en parallele ; 1 = dans ce processus")
    ] = _SIMULATION.processus,
    rapport: Annotated[
        Path | None, typer.Option(help="ecrit le rapport JSON ici, et sa version texte en .txt")
    ] = None,
) -> None:
    """Simule une flotte hors ligne et agrege : moyennes par jour, histogrammes, cout."""
    _executer(
        ctx,
        lambda contexte: operations.simuler(
            contexte,
            DemandeSimulation.lire(
                comptes=comptes, jours=jours, profil=profil, debut=debut, processus=processus
            ),
            regles=regles,
            rapport=rapport,
        ),
    )


# ---------------------------------------------------------------------------
# compte
# ---------------------------------------------------------------------------


@compte_app.command("lister")
def compte_lister(ctx: typer.Context) -> None:
    """Les comptes du depot, avec leur dernier jour vecu."""
    _executer(ctx, operations.lister_comptes)


@compte_app.command("etat")
def compte_etat(
    ctx: typer.Context,
    identifiant: Annotated[str, typer.Argument(help="identifiant du compte")],
) -> None:
    """L'etat complet d'un compte, tel que le depot l'enregistre."""
    _executer(ctx, lambda contexte: operations.etat_compte(contexte, identifiant))


quarantaine_app = typer.Typer(
    no_args_is_help=True,
    help="La quarantaine des comptes : un compte gele ne joue plus (D7).",
)
compte_app.add_typer(quarantaine_app, name="quarantaine")


@quarantaine_app.command("lister")
def quarantaine_lister(ctx: typer.Context) -> None:
    """Chaque compte affecte, son compteur d'incidents et sa quarantaine eventuelle."""
    from insta_sender.interface.operations import quarantaines

    _executer(ctx, quarantaines.lister_quarantaines)


@quarantaine_app.command("mettre")
def quarantaine_mettre(
    ctx: typer.Context,
    compte: Annotated[str, typer.Argument(help="identifiant du compte")],
    raison: Annotated[str, typer.Option(help="pourquoi le geler")],
) -> None:
    """Gele un compte a la main : plus aucune session tant qu'on ne l'a pas levee."""
    from insta_sender.interface.operations import quarantaines

    _executer(
        ctx, lambda contexte: quarantaines.mettre_en_quarantaine(contexte, compte, raison)
    )


@quarantaine_app.command("lever")
def quarantaine_lever(
    ctx: typer.Context,
    compte: Annotated[str, typer.Argument(help="identifiant du compte")],
    raison: Annotated[str, typer.Option(help="pourquoi le compte peut repartir")],
) -> None:
    """Leve la quarantaine d'un compte et remet son compteur d'incidents a zero."""
    from insta_sender.interface.operations import quarantaines

    _executer(ctx, lambda contexte: quarantaines.lever_quarantaine(contexte, compte, raison))


statut_app = typer.Typer(
    no_args_is_help=True,
    help="Le statut des comptes : warmup, daily, flagge ou deconnecte.",
)
compte_app.add_typer(statut_app, name="statut")


@statut_app.command("lister")
def statut_lister(ctx: typer.Context) -> None:
    """Le statut de chaque compte affecte : phase, sante, quarantaine."""
    from insta_sender.interface.operations import statuts

    _executer(ctx, statuts.lister_statuts)


@statut_app.command("voir")
def statut_voir(
    ctx: typer.Context,
    compte: Annotated[str, typer.Argument(help="identifiant du compte")],
) -> None:
    """Le statut d'un compte : phase, sante, quarantaine, derniers chiffres d'ALI."""
    from insta_sender.interface.operations import statuts

    _executer(ctx, lambda contexte: statuts.statut_compte(contexte, compte))


@statut_app.command("verifier")
def statut_verifier(
    ctx: typer.Context,
    compte: Annotated[
        str | None, typer.Argument(help="identifiant du compte ; tous sans lui")
    ] = None,
) -> None:
    """Lit le suivi d'ALI (gratuit) et met a jour la sante ; la verification journaliere."""
    from insta_sender.interface.operations import statuts

    _executer(ctx, lambda contexte: statuts.verifier_statuts(contexte, compte))


# ---------------------------------------------------------------------------
# organiser
# ---------------------------------------------------------------------------


@application.command("organiser")
def organiser(
    ctx: typer.Context,
    telephone: Annotated[
        str, typer.Option(help="le telephone dont on joue les comptes, ph_... chez ALI")
    ],
    a_blanc: Annotated[
        bool,
        typer.Option(
            "--a-blanc",
            help="jouer la journee sur une copie, horloge et sessions simulees :"
            " ni credit, ni ecriture",
        ),
    ] = False,
    depuis: Annotated[
        str | None,
        typer.Option(help="a blanc : partir de cette heure, HH:MM, au lieu de maintenant"),
    ] = None,
    plafond_credits: Annotated[
        float, typer.Option(help="credits que le telephone peut depenser par jour")
    ] = 6000.0,
    jours: Annotated[
        int,
        typer.Option(help="nombre de journees a jouer d'affilee ; 0 : sans fin (service)"),
    ] = 1,
    accelere: Annotated[
        bool,
        typer.Option(
            "--accelere",
            help="essai reel : sessions jouees pour de vrai, attentes entre elles sautees",
        ),
    ] = False,
) -> None:
    """Joue la journee des comptes d'un telephone, chaque session a son heure.

    En reel, le processus vit jusqu'a la fin de la journee ; un arret (Ctrl+C) se
    reprend au lancement suivant, sans rejouer une session.
    """
    from insta_sender.interface.operations.organisation import organiser as organiser_operation

    _executer(
        ctx,
        lambda contexte: organiser_operation(
            contexte, telephone, a_blanc, depuis, plafond_credits, jours, accelere
        ),
    )


# ---------------------------------------------------------------------------
# affectation
# ---------------------------------------------------------------------------


@affectation_app.command("lister")
def affectation_lister(ctx: typer.Context) -> None:
    """Toutes les affectations, par telephone puis par compte."""
    _executer(ctx, operations.lister_affectations)


@affectation_app.command("ajouter")
def affectation_ajouter(
    ctx: typer.Context,
    compte: Annotated[str, typer.Argument(help="identifiant du compte dans le moteur")],
    telephone: Annotated[
        str, typer.Option(help="identifiant du telephone chez la plateforme, ph_... chez ALI")
    ],
    pseudo: Annotated[str, typer.Option(help="pseudo Instagram, avec ou sans @")],
    fuseau: Annotated[
        str, typer.Option(help="fuseau IANA de la journee du compte")
    ] = "Europe/Paris",
    debut: Annotated[
        str | None, typer.Option(help="date du jour 0, AAAA-MM-JJ ; aujourd'hui par defaut")
    ] = None,
    remplacer: Annotated[
        bool, typer.Option(help="remplacer l'affectation du compte s'il en a deja une")
    ] = False,
    niche: Annotated[
        str | None,
        typer.Option(help="niche du compte, une cle de regles/niches.yaml : ses recherches"),
    ] = None,
    modele: Annotated[
        str | None,
        typer.Option(help="modele du compte dans INSTA_BIBLIOTHEQUE : ce qu'il publie"),
    ] = None,
) -> None:
    """Place un compte sur un telephone : cinq comptes au plus par telephone."""

    def commande(contexte: Contexte) -> Any:
        jour_0 = _lire_date(debut) if debut is not None else date.today()
        affectation = Affectation(compte, telephone, pseudo, fuseau, jour_0, niche, modele)
        return operations.affecter_compte(contexte, affectation, remplacer)

    _executer(ctx, commande)


@affectation_app.command("retirer")
def affectation_retirer(
    ctx: typer.Context,
    compte: Annotated[str, typer.Argument(help="identifiant du compte dans le moteur")],
) -> None:
    """Retire un compte de son telephone ; son etat au depot reste intact."""
    _executer(ctx, lambda contexte: operations.retirer_affectation(contexte, compte))


# ---------------------------------------------------------------------------
# utilisateur, audit, connexion (mode distant, 2026-11-15)
# ---------------------------------------------------------------------------


def _texte_de_cle(valeur: str) -> str:
    """Le contenu d'un fichier `.pub` si `valeur` en nomme un, sinon `valeur` telle quelle."""
    chemin = Path(valeur).expanduser()
    if len(valeur) < 400 and chemin.is_file():
        if chemin.suffix != ".pub":
            raise operations.ErreurOperation(
                "utilisateur.invalide",
                f"{chemin.name} n'est pas un .pub : seule la cle PUBLIQUE s'enregistre",
            )
        return chemin.read_text(encoding="utf-8")
    return valeur


@utilisateur_app.command("lister")
def utilisateur_lister(ctx: typer.Context) -> None:
    """Les utilisateurs : role, empreintes des cles SSH, passkeys, invitation en cours."""
    from insta_sender.interface.operations import utilisateurs

    _executer(ctx, utilisateurs.lister_utilisateurs)


@utilisateur_app.command("ajouter")
def utilisateur_ajouter(
    ctx: typer.Context,
    nom: Annotated[str, typer.Argument(help="nom court : minuscules, chiffres, . _ -")],
    role: Annotated[str, typer.Option(help="lecture, operateur ou admin")],
    cle: Annotated[
        list[str] | None,
        typer.Option(help="cle SSH publique : chemin du .pub ou son contenu ; repetable"),
    ] = None,
    remplacer: Annotated[
        bool, typer.Option(help="changer le role d'un utilisateur existant, ajouter ses cles")
    ] = False,
) -> None:
    """Cree un utilisateur du mode distant ; un changement de role revoque ses jetons."""
    from insta_sender.interface.operations import utilisateurs

    def commande(contexte: Contexte) -> Any:
        cles = [_texte_de_cle(c) for c in cle or []]
        return utilisateurs.ajouter_utilisateur(contexte, nom, role, cles, remplacer)

    _executer(ctx, commande)


@utilisateur_app.command("retirer")
def utilisateur_retirer(
    ctx: typer.Context, nom: Annotated[str, typer.Argument(help="nom de l'utilisateur")]
) -> None:
    """Supprime un utilisateur : ses jetons tombent aussitot. Le dernier admin reste."""
    from insta_sender.interface.operations import utilisateurs

    _executer(ctx, lambda contexte: utilisateurs.retirer_utilisateur(contexte, nom))


@utilisateur_app.command("cle")
def utilisateur_cle(
    ctx: typer.Context,
    nom: Annotated[str, typer.Argument(help="nom de l'utilisateur")],
    cle: Annotated[
        str, typer.Argument(help="cle SSH publique : chemin du .pub ou son contenu")
    ],
) -> None:
    """Ajoute une cle SSH publique a un utilisateur, pour `insta connexion`."""
    from insta_sender.interface.operations import utilisateurs

    _executer(
        ctx,
        lambda contexte: utilisateurs.ajouter_cle_utilisateur(
            contexte, nom, _texte_de_cle(cle)
        ),
    )


@utilisateur_app.command("inviter")
def utilisateur_inviter(
    ctx: typer.Context, nom: Annotated[str, typer.Argument(help="nom de l'utilisateur")]
) -> None:
    """Un lien a usage unique (24 h) pour inscrire une passkey ; affiche une seule fois."""
    from insta_sender.interface.operations import utilisateurs

    _executer(ctx, lambda contexte: utilisateurs.inviter_utilisateur(contexte, nom))


@utilisateur_app.command("reinitialiser")
def utilisateur_reinitialiser(
    ctx: typer.Context, nom: Annotated[str, typer.Argument(help="nom de l'utilisateur")]
) -> None:
    """Retire cles SSH, passkeys et invitation, et revoque les jetons (cle perdue, vol)."""
    from insta_sender.interface.operations import utilisateurs

    _executer(ctx, lambda contexte: utilisateurs.reinitialiser_utilisateur(contexte, nom))


@application.command("audit")
def audit(
    ctx: typer.Context,
    limite: Annotated[int, typer.Option(help="nombre de lignes, les plus recentes")] = 100,
    qui: Annotated[
        str | None, typer.Option(help="seulement les actions de cette personne")
    ] = None,
) -> None:
    """Le journal d'audit : connexions, ecritures et refus, qui, quoi, quand."""
    from insta_sender.interface.operations import utilisateurs

    _executer(ctx, lambda contexte: utilisateurs.lire_audit(contexte, limite, qui))


@application.command("connexion")
def connexion(
    ctx: typer.Context,
    serveur: Annotated[str, typer.Option(help="adresse du serveur : https://insta.exemple.fr")],
    nom: Annotated[str, typer.Option(help="votre nom d'utilisateur")],
    cle: Annotated[
        Path,
        typer.Option(help="votre cle SSH privee (ou son .pub si elle est dans l'agent)"),
    ] = Path("~/.ssh/id_ed25519"),
) -> None:
    """Se connecter a un serveur distant avec sa cle SSH ; rend un jeton de 30 minutes.

    La cle privee ne quitte pas la machine : `ssh-keygen -Y sign` signe le defi du
    serveur ici. Le jeton s'utilise ensuite en en-tete `Authorization: Bearer <jeton>`.
    """
    from insta_sender.acces.client import se_connecter

    _executer(ctx, lambda _contexte: se_connecter(serveur, nom, cle.expanduser()))


def _lire_date(texte: str) -> date:
    """Une date AAAA-MM-JJ, ou une erreur `argument`."""
    try:
        return date.fromisoformat(texte)
    except ValueError:
        raise operations.ErreurOperation(
            "argument", f"date impropre : {texte!r} (AAAA-MM-JJ)"
        ) from None


# ---------------------------------------------------------------------------
# parametres
# ---------------------------------------------------------------------------


@parametres_app.command("lire")
def parametres_lire(ctx: typer.Context) -> None:
    """Les parametres en vigueur et leur variable ; un secret ne dit que s'il est defini."""
    _executer(ctx, operations.lire_parametres)


@parametres_app.command("modifier")
def parametres_modifier(
    ctx: typer.Context,
    source: Annotated[
        str, typer.Argument(help='JSON {"valeurs": {...}} ou {...}, fichier ou - pour stdin')
    ],
    a_blanc: OptionABlanc = False,
) -> None:
    """Ecrit des parametres dans `.env` ; `null` retire la ligne."""

    def commande(contexte: Contexte) -> operations.ParametresEcrits:
        lot = json.loads(_lire_source(source))
        valeurs = lot.get("valeurs", lot) if isinstance(lot, dict) else None
        if not isinstance(valeurs, dict):
            raise ValueError('attendu {"valeurs": {"nom": valeur}} ou {"nom": valeur}')
        return operations.modifier_parametres(contexte, valeurs=valeurs, a_blanc=a_blanc)

    _executer(ctx, commande)


# ---------------------------------------------------------------------------
# appareil
# ---------------------------------------------------------------------------


@appareil_app.command("lister")
def appareil_lister(ctx: typer.Context) -> None:
    """Les telephones de la plateforme : en ligne, diffuse, version d'iOS."""

    _executer_sur_registre(ctx, lambda registre: registre.lister())


@appareil_app.command("etat")
def appareil_etat(
    ctx: typer.Context,
    identifiant: Annotated[str, typer.Argument(help="identifiant du telephone")],
) -> None:
    """Etat, qui le tient, capacites et credits du jour (2 lectures chez ALI)."""

    _executer_sur_registre(ctx, lambda registre: registre.decrire(identifiant))


@appareil_app.command("capture")
def appareil_capture(
    ctx: typer.Context,
    identifiant: Annotated[str, typer.Argument(help="identifiant du telephone")],
    sortie: Annotated[
        Path | None,
        typer.Option(help="fichier JPEG ; par defaut donnees/captures/<telephone>.jpg"),
    ] = None,
) -> None:
    """Une capture de l'ecran, ecrite dans un fichier (10 credits chez ALI)."""

    def commande(contexte: Contexte) -> Any:
        fichier = (
            sortie or contexte.parametres.dossier_donnees / "captures" / f"{identifiant}.jpg"
        )
        with appareils.registre_ponctuel(contexte) as registre:
            capture = registre.capturer(identifiant)
        fichier.parent.mkdir(parents=True, exist_ok=True)
        fichier.write_bytes(capture.donnees)
        return {
            "fichier": str(fichier),
            "octets": len(capture.donnees),
            "largeur": capture.largeur,
            "hauteur": capture.hauteur,
        }

    _executer(ctx, commande)


@appareil_app.command("action")
def appareil_action(
    ctx: typer.Context,
    identifiant: Annotated[str, typer.Argument(help="identifiant du telephone")],
    action: Annotated[
        str,
        typer.Argument(help='action en JSON, par exemple {"type": "touche", "nom": "accueil"}'),
    ],
    a_blanc: Annotated[
        bool, typer.Option("--a-blanc", help="valide l'action sans rien envoyer")
    ] = False,
) -> None:
    """Une action dans une session prise puis rendue ; refusee si le telephone est tenu."""

    def commande(contexte: Contexte) -> Any:
        try:
            donnees = json.loads(action)
        except json.JSONDecodeError as erreur:
            raise operations.ErreurOperation(
                "argument", f"action : JSON illisible, {erreur}"
            ) from None
        if not isinstance(donnees, dict):
            raise operations.ErreurOperation("argument", "action : un objet JSON est attendu")
        primitive = primitive_depuis(donnees)
        if a_blanc:
            return {"a_blanc": True, "primitive": repr(primitive)}
        with appareils.registre_ponctuel(contexte) as registre:
            return registre.executer_dans_une_session(
                identifiant, primitive, "insta-sender ligne de commande"
            )

    _executer(ctx, commande)


@media_app.command("lister")
def media_lister(
    ctx: typer.Context,
    identifiant: Annotated[str, typer.Argument(help="identifiant du telephone")],
) -> None:
    """Les fichiers que nous avons deposes sur le telephone, et ou en est chacun."""

    _executer_sur_registre(ctx, lambda registre: registre.lister_medias(identifiant))


@media_app.command("envoyer")
def media_envoyer(
    ctx: typer.Context,
    identifiant: Annotated[str, typer.Argument(help="identifiant du telephone")],
    fichier: Annotated[Path, typer.Argument(help="image ou video a deposer dans la galerie")],
) -> None:
    """Depose un fichier dans la galerie du telephone (50 credits chez ALI, des minutes)."""

    _executer_sur_registre(ctx, lambda registre: registre.envoyer_media(identifiant, fichier))


@media_app.command("retirer")
def media_retirer(
    ctx: typer.Context,
    identifiant: Annotated[str, typer.Argument(help="identifiant du telephone")],
    reference: Annotated[str, typer.Argument(help="reference rendue par l'envoi")],
) -> None:
    """Retire de la galerie un fichier que nous y avons depose, et attend la confirmation."""

    _executer_sur_registre(ctx, lambda registre: registre.retirer_media(identifiant, reference))


# ---------------------------------------------------------------------------
# flotte
# ---------------------------------------------------------------------------


@flotte_app.command("rapport")
def flotte_rapport(
    ctx: typer.Context,
    jour: Annotated[
        str | None, typer.Option(help="la journee, AAAA-MM-JJ ; hier par defaut")
    ] = None,
    sans_reseau: Annotated[
        bool, typer.Option("--sans-reseau", help="ne rien demander a ALI (credits, stats)")
    ] = False,
) -> None:
    """Le rapport de flotte : sessions, publications, echecs, credits, abonnes, alertes."""

    def commande(contexte: Contexte) -> Any:
        date_jour = _lire_date(jour) if jour is not None else None
        return operations.rapport_flotte(contexte, date_jour, reseau=not sans_reseau)

    _executer(ctx, commande)


# ---------------------------------------------------------------------------
# stats
# ---------------------------------------------------------------------------

FENETRE = Annotated[
    str, typer.Option(help="ou les variations commencent : 24h, 7d, 30d, 90d ou all")
]


@stats_app.command("comptes")
def stats_comptes(ctx: typer.Context, fenetre: FENETRE = "7d") -> None:
    """Les comptes suivis : abonnes et leur variation, vues, posts, derniere lecture."""
    _executer(ctx, lambda contexte: appareils.stats_comptes(contexte, fenetre))


@stats_app.command("publications")
def stats_publications(
    ctx: typer.Context,
    pseudo: Annotated[
        str | None, typer.Option(help="un seul compte, par son pseudo ; tous sinon")
    ] = None,
    fenetre: FENETRE = "7d",
    tri: Annotated[str, typer.Option(help="newest, views, new_views ou engagement")] = "newest",
    limite: Annotated[int, typer.Option(help="200 au plus")] = 20,
) -> None:
    """Les posts et reels suivis, avec leurs vues, likes et commentaires."""
    _executer(
        ctx,
        lambda contexte: appareils.stats_publications(contexte, pseudo, fenetre, tri, limite),
    )


# ---------------------------------------------------------------------------
# bibliotheque
# ---------------------------------------------------------------------------


@bibliotheque_app.command("lister")
def bibliotheque_lister(ctx: typer.Context) -> None:
    """Les sources par modele et par type, leurs publications, le stock de chaque compte."""
    _executer(ctx, operations.lister_bibliotheque)


# ---------------------------------------------------------------------------
# api
# ---------------------------------------------------------------------------


class ArretServeur(TypedDict):
    """Le serveur s'est arrete."""

    arrete: bool


@api_app.command("servir")
def api_servir(
    ctx: typer.Context,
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

    def commande(contexte: Contexte) -> ArretServeur:
        try:
            from insta_sender.interface.api import servir
        except ModuleNotFoundError as erreur:
            raise operations.ErreurOperation(
                "dependance.manquante",
                f"{erreur.name} absent : uv sync --extra api",
            ) from erreur
        servir(contexte.parametres, hote=hote, port=port, bac_a_sable=bac_a_sable)
        return {"arrete": True}

    _executer(ctx, commande)


class SchemaOpenApi(TypedDict):
    """Le schema OpenAPI, rendu tel quel."""

    schema: dict[str, Any]


@api_app.command("schema")
def api_schema(
    ctx: typer.Context,
    sortie: Annotated[
        Path | None, typer.Option(help="ecrit le schema OpenAPI dans ce fichier")
    ] = None,
) -> None:
    """Le schema OpenAPI de l'API, celui que le serveur sert a /openapi.json."""

    def commande(_contexte: Contexte) -> SchemaOpenApi | SchemaEcrit:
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

    _executer(ctx, commande)


if __name__ == "__main__":
    application()
