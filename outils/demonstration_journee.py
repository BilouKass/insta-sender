"""Demonstrateur : ce qu'un compte fait reellement, jour par jour et session par session.

Deroule plusieurs journees completes du protocole client sans aucun telephone,
sans compte GeeLark et sans cout. C'est la mise en oeuvre du principe "on doit
pouvoir reviser les regles sans bruler de comptes".

    uv run python outils/demonstration_journee.py
    uv run python outils/demonstration_journee.py --jours 2,3,4,5 --tout
    uv run python outils/demonstration_journee.py --compte compte_us_007 --profil prudent

Ce que la sortie montre, et qu'il faut lire dans cet ordre :

- le budget du jour, toujours entre 15 et 25 minutes, jamais deux fois proche ;
- son decoupage en deux a quatre sessions placees aux heures de forte
  frequentation, de durees inegales et d'au moins trois minutes ;
- a l'interieur de chaque session, l'enchainement reel des activites et des
  actions, avec la raison des actions non faites faute de capacite ou de quota.
  L'option --tout ajoute les gardes fausses, les delais non ecoules et les
  tirages defavorables ;
- la montee en capacites : aucun like, enregistrement ni abonnement avant le
  jour 3 ; repost et note musicale a partir du jour 4 ; reactions aux stories a
  partir du jour 5.

La simulation passe par `simuler_compte`, la meme fonction que les tests : ce
qu'on lit ici est exactement ce que les tests verifient.
"""

from __future__ import annotations

import argparse
from collections import Counter
from collections.abc import Sequence
from datetime import date
from pathlib import Path

from insta_sender.comportement.aleatoire import graine_compte
from insta_sender.scenario.chargeur import charger_regles
from insta_sender.scenario.programme import JourEffectif
from insta_sender.scenario.schema import ReglesWarmup
from insta_sender.simulation.moteur import Evenement, Issue
from insta_sender.simulation.parcours import simuler_compte

FICHIER_REGLES = Path(__file__).resolve().parent.parent / "regles" / "warmup_client.yaml"

LARGEUR = 92
_JOURS_FR = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]

# Issues affichees par defaut : capacite non debloquee et quota atteint. Gardes
# fausses, delais non ecoules et tirages defavorables attendent l'option --tout.
_ISSUES_UTILES = {Issue.FAITE, Issue.SANS_CAPACITE, Issue.QUOTA_SATURE}

_CAPACITES_ENGAGEANTES = {
    "aimer_contenu",
    "sauvegarder_contenu",
    "suivre_compte",
    "republier_contenu",
    "publier_note",
    "reagir_story",
    "aimer_commentaire",
}

# Libelle du bilan, et action comptee pour l'etablir.
_BILAN = {
    "reels vus": "regarder_reel",
    "photos vues": "regarder_photo",
    "slides carrousel": "regarder_slide_carrousel",
    "videos vues": "regarder_video",
    "likes": "aimer_contenu",
    "enregistrements": "sauvegarder_contenu",
    "profils ouverts": "ouvrir_profil_auteur",
    "abonnements": "suivre_compte",
    "reposts": "republier_contenu",
    "notes": "partager_note",
    "reactions story": "reagir_story",
    "likes de commentaire": "aimer_commentaire",
    "retours arriere": "scroller_reel_precedent",
}


def horloge(minutes: float) -> str:
    """Formate des minutes depuis minuit en hh:mm:ss."""
    minutes %= 1440
    heures, reste = divmod(minutes, 60)
    secondes = (reste - int(reste)) * 60
    return f"{int(heures):02d}:{int(reste):02d}:{int(secondes):02d}"


def titre(texte: str, caractere: str = "=") -> None:
    """Imprime un titre encadre."""
    print(caractere * LARGEUR)
    print(f" {texte}")
    print(caractere * LARGEUR)


def afficher_entete_jour(
    jour: JourEffectif, jour_calendaire: date, minutes: float, nb_sessions: int
) -> None:
    """Imprime le bandeau d'une journee : budget, actions uniques, capacites."""
    nom_jour = _JOURS_FR[jour_calendaire.weekday()]
    print()
    print("-" * LARGEUR)
    print(
        f" JOUR {jour.jour}   {nom_jour} {jour_calendaire.isoformat()}"
        f"   orientation : {jour.orientation or 'aucune'}"
    )
    print("-" * LARGEUR)
    if jour.repos:
        print("   REPOS. Compte cree, aucune interaction jusqu'au lendemain.")
        print(f"   actions uniques : {', '.join(jour.actions_uniques)}")
        if jour.contrainte_telephone:
            delai = jour.contrainte_telephone.delai_min_depuis_derniere_creation_h
            print(
                f"   contrainte      : {delai} h minimum avant"
                " une autre creation sur ce telephone"
            )
        return

    print(f"   budget          : {minutes:.1f} min reparties en {nb_sessions} sessions")
    print(f"   actions uniques : {', '.join(jour.actions_uniques) or '(aucune)'}")
    print(f"   publications    : {', '.join(jour.publications) or '(aucune)'}")
    engageantes = sorted(jour.capacites & _CAPACITES_ENGAGEANTES)
    print(
        f"   capacites       : {len(jour.capacites)} debloquees, "
        f"dont engageantes : {', '.join(engageantes) or 'aucune'}"
    )


def afficher_session(
    index: int,
    total: int,
    creneau: str,
    horaire: str,
    duree: float,
    journal: Sequence[Evenement],
    tout: bool,
) -> None:
    """Imprime le deroule d'une session."""
    print()
    print(f"  SESSION {index + 1}/{total}   {creneau:<11} {horaire}   ({duree:.1f} min)")

    reportes: Counter[tuple[str, str, Issue]] = Counter()

    for evenement in (e for e in journal if tout or e.issue in _ISSUES_UTILES):
        marge = "  " * evenement.profondeur
        if evenement.issue is Issue.FAITE:
            if not evenement.temps_consomme:
                # La valeur decrit le contenu, pas le temps passe dessus.
                duree_txt = "      "
                detail = f"  [contenu de {evenement.duree_s:.1f} s]"
            else:
                duree_txt = f"{evenement.duree_s:5.1f}s" if evenement.duree_s else "      "
                detail = f"  [{evenement.detail}]" if evenement.detail else ""
            print(
                f"    {horloge(evenement.minute)}  {evenement.activite:<20}"
                f" {marge}{evenement.libelle:<26} {duree_txt}{detail}"
            )
        elif evenement.issue in (Issue.SANS_CAPACITE, Issue.QUOTA_SATURE):
            # Une capacite non debloquee, ou un quota atteint, se represente a
            # chaque iteration de la boucle. Un plafond de repost a zero le jour
            # meme en produisait une ligne par reel. On les reporte en fin de
            # session, avec leur nombre, plutot que de noyer le fil.
            libelle = evenement.libelle
            if evenement.issue is Issue.QUOTA_SATURE:
                libelle = f"{libelle} ({evenement.detail})"
            reportes[(evenement.activite, libelle, evenement.issue)] += 1
        else:
            print(
                f"    {horloge(evenement.minute)}  {evenement.activite:<20}"
                f" {marge}{evenement.libelle:<26}   . {evenement.issue.value}"
                f"{' : ' + evenement.detail if evenement.detail else ''}"
            )

    for (activite, libelle, issue), nombre in sorted(reportes.items()):
        print(f"    {'':8}  {activite:<20} {libelle:<26}   . {issue.value}, {nombre} fois")

    faites = Counter(e.libelle for e in journal if e.issue is Issue.FAITE)
    bilan = ", ".join(
        f"{faites[action]} {nom}" for nom, action in _BILAN.items() if faites[action]
    )
    print(f"    ---- bilan : {bilan}")


def simuler(
    regles: ReglesWarmup,
    identifiant: str,
    chronotype: str,
    jours_voulus: list[int],
    debut: date,
    tout: bool,
) -> None:
    """Deroule les journees demandees pour un compte et imprime tout."""
    titre(
        f"COMPTE {identifiant}   chronotype {chronotype}   graine {graine_compte(identifiant)}"
    )
    print(
        f" regles : {regles.meta.nom} v{regles.meta.version},"
        f" interface {regles.meta.langue_interface}"
    )

    totaux: Counter[str] = Counter()
    minutes_cumulees = 0.0

    for journee in simuler_compte(regles, identifiant, jours_voulus, debut, chronotype):
        if journee.plan is None or journee.quotas is None:
            afficher_entete_jour(journee.jour, journee.date, 0.0, 0)
            continue

        minutes_cumulees += journee.plan.minutes_totales
        afficher_entete_jour(
            journee.jour, journee.date, journee.plan.minutes_totales, len(journee.sessions)
        )
        if journee.plan.contrainte_relachee:
            print("   ATTENTION : contrainte de non-repetition relachee sur le budget")
        if journee.plan.placement_relache:
            print("   ATTENTION : ecart minimal entre sessions relache au placement")
        actifs = sorted(journee.jour.quotas_actifs)
        if actifs:
            plafonds = ", ".join(f"{nom} <= {journee.quotas.plafond(nom)}" for nom in actifs)
            print(f"   quotas du jour  : {plafonds}")

        for simulee in journee.sessions:
            session = simulee.session
            afficher_session(
                session.index,
                len(journee.sessions),
                session.creneau,
                session.horaire(),
                session.duree_minutes,
                simulee.journal,
                tout,
            )
        totaux.update(e.libelle for e in journee.evenements() if e.issue is Issue.FAITE)

    print()
    titre("TOTAL SUR LA PERIODE", "=")
    for action in _BILAN.values():
        if totaux[action]:
            print(f"   {action:<26} {totaux[action]:>5}")
    print(f"   {'minutes cumulees':<26} {minutes_cumulees:>5.0f}")


def principal() -> None:
    """Point d'entree en ligne de commande."""
    analyseur = argparse.ArgumentParser(description=__doc__)
    analyseur.add_argument("--compte", default="compte_us_001")
    analyseur.add_argument("--chronotype", default="couche_tard")
    analyseur.add_argument("--profil", default=None, help="profil de surcharge des regles")
    analyseur.add_argument("--jours", default="0,3,4", help="liste de jours, ex : 2,3,4")
    analyseur.add_argument("--debut", default="2026-09-12")
    analyseur.add_argument(
        "--tout",
        action="store_true",
        help=(
            "afficher aussi les gardes fausses, les delais non ecoules"
            " et les tirages defavorables"
        ),
    )
    arguments = analyseur.parse_args()

    regles = charger_regles(FICHIER_REGLES, profil=arguments.profil)
    simuler(
        regles=regles,
        identifiant=arguments.compte,
        chronotype=arguments.chronotype,
        jours_voulus=[int(j) for j in arguments.jours.split(",")],
        debut=date.fromisoformat(arguments.debut),
        tout=arguments.tout,
    )


if __name__ == "__main__":
    principal()
