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
  actions, avec la raison de chaque action NON faite ;
- la montee en capacites : aucun like ni abonnement avant le jour 3, partage a
  partir du jour 4, reactions aux stories a partir du jour 5.
"""

from __future__ import annotations

import argparse
from datetime import date, timedelta
from pathlib import Path

from insta_sender.comportement.aleatoire import Aleatoire, graine_compte, graine_session
from insta_sender.scenario.chargeur import charger_regles
from insta_sender.scenario.plan_journee import planifier_journee
from insta_sender.scenario.programme import (
    JourEffectif,
    resoudre_maintien,
    resoudre_programme,
)
from insta_sender.scenario.schema import ReglesWarmup
from insta_sender.simulation.moteur import (
    CompteurQuotas,
    Evenement,
    Issue,
    MoteurSession,
)

FICHIER_REGLES = Path(__file__).resolve().parent.parent / "regles" / "warmup_client.yaml"

LARGEUR = 92
_JOURS_FR = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]

# Issues affichees par defaut : celles qui apprennent quelque chose. Les tirages
# defavorables sont trop nombreux pour etre lisibles sans l'option --tout.
_ISSUES_UTILES = {Issue.FAITE, Issue.SANS_CAPACITE, Issue.QUOTA_SATURE}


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
    engageantes = sorted(
        c
        for c in jour.capacites
        if c
        in {
            "aimer_contenu",
            "suivre_compte",
            "partager_reel",
            "reagir_story",
            "aimer_commentaire",
        }
    )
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
    journal: list[Evenement],
    tout: bool,
) -> None:
    """Imprime le deroule d'une session."""
    print()
    print(f"  SESSION {index + 1}/{total}   {creneau:<11} {horaire}   ({duree:.1f} min)")

    affiches = [e for e in journal if tout or e.issue in _ISSUES_UTILES]
    reportes: dict[tuple[str, str, Issue], int] = {}

    for evenement in affiches:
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
        elif evenement.issue is Issue.SANS_CAPACITE:
            # Une capacite non debloquee se represente a chaque iteration de la
            # boucle. On la reporte en fin de session plutot que de noyer le fil.
            cle = (evenement.activite, evenement.libelle, evenement.issue)
            reportes[cle] = reportes.get(cle, 0) + 1
        else:
            print(
                f"    {horloge(evenement.minute)}  {evenement.activite:<20}"
                f" {marge}{evenement.libelle:<26}   . {evenement.issue.value}"
                f"{' : ' + evenement.detail if evenement.detail else ''}"
            )

    for (activite, libelle, issue), nombre in sorted(reportes.items()):
        print(f"    {'':8}  {activite:<20} {libelle:<26}   . {issue.value}, {nombre} fois")

    faites = [e for e in journal if e.issue is Issue.FAITE]
    compte = {}
    for evenement in faites:
        compte[evenement.libelle] = compte.get(evenement.libelle, 0) + 1
    resume = {
        "reels vus": compte.get("regarder_reel", 0),
        "photos vues": compte.get("regarder_photo", 0),
        "slides carrousel": compte.get("regarder_slide_carrousel", 0),
        "likes": compte.get("aimer_contenu", 0),
        "profils ouverts": compte.get("ouvrir_profil_auteur", 0),
        "abonnements": compte.get("suivre_compte", 0),
        "partages": compte.get("partager_reel", 0),
        "reactions story": compte.get("reagir_story", 0),
        "retours arriere": compte.get("scroller_reel_precedent", 0),
    }
    print(
        "    "
        + "-" * 4
        + " bilan : "
        + ", ".join(f"{valeur} {cle}" for cle, valeur in resume.items() if valeur)
    )


def simuler(
    regles: ReglesWarmup,
    identifiant: str,
    chronotype: str,
    jours_voulus: list[int],
    debut: date,
    tout: bool,
) -> None:
    """Deroule les journees demandees pour un compte et imprime tout."""
    resolus = resoudre_programme(regles)
    maintien = resoudre_maintien(resolus, regles.maintien) if regles.maintien else None
    graine = graine_compte(identifiant)

    titre(
        f"COMPTE {identifiant}   chronotype {chronotype}   graine {graine}",
    )
    print(
        f" regles : {regles.meta.nom} v{regles.meta.version},"
        f" interface {regles.meta.langue_interface}"
    )

    historique_minutes: list[float] = []
    consommes_semaine: dict[str, int] = {}
    totaux: dict[str, int] = {}

    for numero in sorted(set(jours_voulus)):
        jour = resolus.get(numero) or maintien
        if jour is None:
            continue
        jour_calendaire = debut + timedelta(days=numero)
        alea_jour = Aleatoire(graine_session(graine, jour_calendaire.isoformat(), 0))

        if jour.repos or not jour.plan_journee:
            afficher_entete_jour(jour, jour_calendaire, 0.0, 0)
            continue

        plan = regles.plans_journee[jour.plan_journee]
        journee = planifier_journee(
            regles, plan, chronotype, alea_jour.derive("plan"), historique_minutes
        )
        historique_minutes.append(journee.minutes_totales)

        afficher_entete_jour(
            jour, jour_calendaire, journee.minutes_totales, len(journee.sessions)
        )
        if journee.contrainte_relachee:
            print("   ATTENTION : contrainte de non-repetition relachee sur le budget")

        quotas = CompteurQuotas(regles, alea_jour.derive("quotas"))
        for nom, valeur in consommes_semaine.items():
            if regles.quotas[nom].fenetre.endswith("w"):
                quotas.consommes[nom] = valeur

        actifs = sorted(jour.quotas_actifs)
        if actifs:
            print(
                "   quotas du jour  : "
                + ", ".join(f"{nom} <= {quotas.plafond(nom)}" for nom in actifs)
            )

        for session in journee.sessions:
            moteur = MoteurSession(
                regles=regles,
                jour=jour,
                alea=Aleatoire(
                    graine_session(graine, jour_calendaire.isoformat(), session.index + 1)
                ),
                quotas=quotas,
                contexte_compte={"age_compte_jours": numero, "profil_compte": chronotype},
            )
            journal = moteur.derouler(session, jour.plan_journee)
            afficher_session(
                session.index,
                len(journee.sessions),
                session.creneau,
                session.horaire(),
                session.duree_minutes,
                journal,
                tout,
            )
            for evenement in journal:
                if evenement.issue is Issue.FAITE:
                    totaux[evenement.libelle] = totaux.get(evenement.libelle, 0) + 1

        for nom, valeur in quotas.consommes.items():
            if regles.quotas[nom].fenetre.endswith("w"):
                consommes_semaine[nom] = valeur

    print()
    titre("TOTAL SUR LA PERIODE", "=")
    interessantes = [
        "regarder_reel",
        "regarder_photo",
        "regarder_slide_carrousel",
        "regarder_video",
        "aimer_contenu",
        "ouvrir_profil_auteur",
        "suivre_compte",
        "partager_reel",
        "reagir_story",
        "aimer_commentaire",
        "scroller_reel_precedent",
    ]
    for action in interessantes:
        if totaux.get(action):
            print(f"   {action:<26} {totaux[action]:>5}")
    print(f"   {'minutes cumulees':<26} {sum(historique_minutes):>5.0f}")


def principal() -> None:
    """Point d'entree en ligne de commande."""
    analyseur = argparse.ArgumentParser(description=__doc__)
    analyseur.add_argument("--compte", default="compte_us_001")
    analyseur.add_argument("--chronotype", default="couche_tard")
    analyseur.add_argument("--profil", default=None, help="profil de surcharge des regles")
    analyseur.add_argument("--jours", default="0,3,4", help="liste de jours, ex : 2,3,4")
    analyseur.add_argument("--debut", default="2026-09-12")
    analyseur.add_argument(
        "--tout", action="store_true", help="afficher aussi les tirages defavorables"
    )
    arguments = analyseur.parse_args()

    regles, _ = charger_regles(FICHIER_REGLES, profil=arguments.profil)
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
