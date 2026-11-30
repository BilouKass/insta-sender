"""Demonstrateur : ce qu'un compte fait reellement, jour par jour et session par session.

Deroule plusieurs journees completes du protocole client sans aucun telephone,
sans compte GeeLark et sans cout. C'est la mise en oeuvre du principe "on doit
pouvoir reviser les regles sans bruler de comptes".

    uv run python outils/demonstration_journee.py
    uv run python outils/demonstration_journee.py --jours 2,3,4,5 --tout
    uv run python outils/demonstration_journee.py --compte compte_us_007 --profil prudent
    uv run python outils/demonstration_journee.py --jours 3,8,11
    uv run python outils/demonstration_journee.py --jours 11,12,13 --depot etats_demo
    uv run python outils/demonstration_journee.py --jours 14,15 --depot etats_demo
    uv run python outils/demonstration_journee.py --jours 3,4,5 --bibliotheque medias/
    uv run python outils/demonstration_journee.py --comptes 3 --jours 3,4,5,6,7,8,9,10,11

Ce que la sortie montre, et qu'il faut lire dans cet ordre :

- le profil du compte, tire une fois de sa graine et jamais retire : ses deux
  facteurs, ses traits, son jour de rupture ;
- pour chaque jour, l'humeur, qui garde une part de la veille, et le budget,
  entre 15 et 25 minutes sauf le jour de rupture, en maintien, ou il peut aller
  jusqu'au plafond declare ; trois budgets consecutifs ne tiennent jamais dans
  une minute ;
- son decoupage en deux a quatre sessions placees aux heures de forte
  frequentation, penchees par l'heure de pointe du compte, de durees inegales et
  d'au moins trois minutes ;
- les publications du jour, a partir du jour 3 : dans quelle session chacune
  tombe, a quelle minute elle est visee, combien de temps elle prend, et la
  repartition du jour, qui n'est jamais celle de la veille. Le post passe avant
  les stories ; au jour 8, les deux stories sont epinglees a la une ; au jour
  11 s'ajoute le premier reel ; en maintien, un carrousel et un reel ;
- a l'interieur de chaque session, l'enchainement reel des activites et des
  actions, avec la raison des actions non faites faute de capacite ou de quota.
  Dans un terminal, chaque action faite a sa couleur : vert pour une publication,
  rouge pour un like, bleu pour un abonnement, blanc pour une visite de profil,
  gris pour le scroll et les actions de base. --sans-couleur les coupe.
  Les publications y sont marquees `>>`, avec la source tiree dans la
  bibliotheque et sa legende, apres deux a quatre minutes de scroll et avant une
  a trois ; la visite du profil qui lit les stats de la session precedente aussi.
  L'option --tout ajoute les gardes fausses, les delais non ecoules et les
  tirages defavorables ;
- le cout de chaque journee en minutes GeeLark facturees, et a la fin le total,
  qui separe le budget prevu, les minutes ajoutees aux sessions pour que les
  publications tiennent, le depassement d'une action en cours et l'allumage ;
- la montee en capacites : aucun like, enregistrement ni abonnement avant le
  jour 3 ; repost et note musicale a partir du jour 4 ; reactions aux stories a
  partir du jour 5.

Les medias viennent d'une bibliotheque fictive en memoire, neuf sources par
type, sauf avec --bibliotheque DOSSIER, qui lit une bibliotheque rangee en
`<modele>/<type>/<source>/` avec un `legende.txt`. --sans-medias ne simule que le
temps passe a publier, sans choisir de source.

Avec --depot, l'etat du compte est relu dans le dossier avant de commencer et
enregistre apres chaque journee, et le registre des sources publiees est tenu
dans `<depot>/contenu/registre.json` : relancer la commande sur les jours
suivants reprend la ou le compte en etait, avec le meme profil, la meme humeur,
les memes quotas, et sans jamais republier une source. Un jour deja vecu n'est
pas rejoue.

Avec --comptes N, plusieurs comptes du meme modele avancent ensemble, date par
date, sur la meme bibliotheque. La sortie devient un tableau des sources
publiees par jour et par compte, suivi de la verification des deux regles :
jamais deux fois la meme source sur un compte, jamais la meme source le meme
jour sur deux comptes. --decalage J lance chaque compte J jours apres le
precedent.

La simulation passe par `derouler_journee`, la meme fonction que les tests : ce
qu'on lit ici est exactement ce que les tests verifient.
"""

from __future__ import annotations

import argparse
import os
import sys
from collections import Counter
from collections.abc import Iterator, Sequence
from datetime import date, timedelta
from pathlib import Path

from insta_sender.compte.etat import EtatCompte, nouvel_etat
from insta_sender.contenu.bibliotheque import (
    Bibliotheque,
    bibliotheque_fictive,
    lire_bibliotheque,
)
from insta_sender.contenu.moulinette import MoulinetteSimulee
from insta_sender.contenu.publicateur import PublicateurSimule
from insta_sender.contenu.registre import RegistreDerivation, RegistreFichier, RegistreMemoire
from insta_sender.contenu.source import SourceBibliotheque
from insta_sender.interface.operations.simulation import DemandeSimulation
from insta_sender.persistance.depot import DepotComptes, DepotFichiers, charger_ou_creer
from insta_sender.scenario.chargeur import charger_regles
from insta_sender.scenario.personnalite import AjustementsJour, valeurs_traits
from insta_sender.scenario.programme import JourEffectif
from insta_sender.scenario.schema import ReglesWarmup
from insta_sender.simulation.cout import CoutJournee, cumuler, estimer_cout
from insta_sender.simulation.flotte import simuler_modele
from insta_sender.simulation.moteur import (
    ACTIVITE_PUBLICATION,
    ACTIVITE_STATS,
    Evenement,
    Issue,
)
from insta_sender.simulation.parcours import (
    ChaineContenu,
    JourneeSimulee,
    PublicationSimulee,
    derouler_journee,
)

FICHIER_REGLES = Path(__file__).resolve().parent.parent / "regles" / "warmup_client.yaml"
REGISTRE_DANS_LE_DEPOT = Path("contenu") / "registre.json"
"""Dans un sous-dossier : le depot liste les `*.json` de sa racine comme des comptes."""

LARGEUR = 92
_JOURS_FR = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]

# Issues affichees par defaut : capacite non debloquee, quota atteint et
# publication sans source. Gardes fausses, delais non ecoules et tirages
# defavorables attendent l'option --tout.
_ISSUES_UTILES = {
    Issue.FAITE,
    Issue.SANS_CAPACITE,
    Issue.QUOTA_SATURE,
    Issue.SANS_SOURCE,
    Issue.NON_EMISE,
    Issue.RIEN_A_CONSULTER,
}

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


def _signes(valeurs: dict[str, float]) -> str:
    return ", ".join(f"{nom} {valeur:+.2f}" for nom, valeur in valeurs.items())


# ---------------------------------------------------------------------------
# Couleurs
# ---------------------------------------------------------------------------

# Codes ANSI, en version claire : lisibles sur un fond sombre comme sur un clair.
_CODES = {
    "vert": "\033[92m",
    "gris": "\033[90m",
    "rouge": "\033[91m",
    "bleu": "\033[94m",
    "blanc": "\033[97m",
}
_REINITIALISER = "\033[0m"

# Couleur de chaque action faite. Ce qui n'y figure pas est gris : scroll et
# actions de base. Les publications sont vertes par leur activite, voir `couleur_de`.
_COULEUR_DES_ACTIONS = {
    "aimer_contenu": "rouge",
    "aimer_commentaire": "rouge",
    "suivre_compte": "bleu",
    # La visite de profil : l'ouvrir, puis ce qu'on y regarde.
    "ouvrir_profil_auteur": "blanc",
    "regarder_stories_a_la_une": "blanc",
    "parcourir_posts_recents": "blanc",
    "consulter_abonnements": "blanc",
}

_LEGENDE = (
    ("vert", "publication"),
    ("rouge", "like"),
    ("bleu", "abonnement"),
    ("blanc", "visite de profil, le sien compris pour les stats"),
    ("gris", "scroll et actions de base"),
)

_couleurs_actives = False


def activer_couleurs(actives: bool) -> None:
    """Active ou coupe les couleurs. Coupees par defaut : les tests lisent du texte brut.

    Sous Windows, active aussi l'interpretation des codes ANSI par la console.
    """
    global _couleurs_actives
    _couleurs_actives = actives
    if actives and sys.platform == "win32":
        _activer_ansi_windows()


def _activer_ansi_windows() -> None:
    """Demande a la console Windows d'interpreter les codes ANSI. Sans effet si elle refuse."""
    try:
        import ctypes

        noyau = ctypes.windll.kernel32  # type: ignore[attr-defined]
        sortie = noyau.GetStdHandle(-11)
        mode = ctypes.c_uint32()
        if noyau.GetConsoleMode(sortie, ctypes.byref(mode)):
            noyau.SetConsoleMode(sortie, mode.value | 0x0004)
    except (AttributeError, OSError):
        return


def couleur_de(evenement: Evenement) -> str:
    """La couleur d'une action faite : vert, rouge, bleu, blanc, ou gris par defaut."""
    if _est_publication(evenement):
        return "vert"
    if evenement.activite == ACTIVITE_STATS:
        return "blanc"
    return _COULEUR_DES_ACTIONS.get(evenement.libelle, "gris")


def colorer(texte: str, couleur: str) -> str:
    """Le texte dans sa couleur, ou tel quel si les couleurs sont coupees."""
    if not _couleurs_actives:
        return texte
    return f"{_CODES[couleur]}{texte}{_REINITIALISER}"


def _est_publication(evenement: Evenement) -> bool:
    return evenement.activite == ACTIVITE_PUBLICATION


def _est_intercale(evenement: Evenement) -> bool:
    """Une publication ou une visite du profil pour les stats : marquees `>>`."""
    return evenement.activite in (ACTIVITE_PUBLICATION, ACTIVITE_STATS)


# ---------------------------------------------------------------------------
# Chaine de contenu
# ---------------------------------------------------------------------------


def construire_chaine(
    regles: ReglesWarmup,
    modele: str,
    bibliotheque: Bibliotheque,
    registre: RegistreDerivation,
) -> ChaineContenu:
    """Assemble la source, la moulinette et le publicateur simules autour d'un registre."""
    if regles.publication is None:
        raise SystemExit("les regles n'ont pas de section publication")
    return ChaineContenu(
        modele=modele,
        source=SourceBibliotheque(
            bibliotheque,
            registre,
            MoulinetteSimulee(),
            regles.publication.sources,
        ),
        publicateur=PublicateurSimule(),
    )


def _decrire_media(publication: PublicationSimulee) -> str:
    """La source d'une publication, sa legende et le nombre de photos d'un carrousel."""
    source = publication.media.source
    texte = source.identifiant
    if source.legende:
        texte += f' "{source.legende}"'
    if len(publication.media.fichiers) > 1:
        texte += f" ({len(publication.media.fichiers)} photos)"
    return texte


# ---------------------------------------------------------------------------
# Affichage d'un compte
# ---------------------------------------------------------------------------


def afficher_profil(regles: ReglesWarmup, etat: EtatCompte) -> None:
    """Imprime le profil du compte : ce qui ne changera jamais."""
    profil = etat.profil
    print(" PROFIL, tire une fois de la graine et jamais retire")
    print(f"   facteurs        : {_signes(profil.facteurs)}")
    traits = valeurs_traits(regles, profil, dict.fromkeys(profil.facteurs, 0.0))
    print(f"   traits          : {_signes(traits)}")
    print(
        f"   jour de rupture : {profil.noms_jour_rupture()}"
        "   (repos de la personne, actif apres le warmup seulement)"
    )
    print(f"   regles du tirage: v{profil.version_regles}")
    if etat.dernier_jour is not None:
        print(
            f"   repris du depot : dernier jour vecu {etat.dernier_jour}"
            f" ({etat.derniere_date}), budgets retenus {len(etat.historique_minutes)}"
        )


def afficher_entete_jour(
    numero: int,
    en_maintien: bool,
    jour: JourEffectif,
    jour_calendaire: date,
    minutes: float,
    nb_sessions: int,
    humeur: dict[str, float],
    ajustements: AjustementsJour,
    minutes_max: float | None,
) -> None:
    """Imprime le bandeau d'une journee : budget, humeur, rupture, capacites.

    `numero` est le jour reel du protocole ; `jour.jour` vaut le meme numero pendant
    le warmup, mais celui du jour type pour toutes les journees de maintien.
    """
    nom_jour = _JOURS_FR[jour_calendaire.weekday()]
    regime = "   (maintien)" if en_maintien else ""
    print()
    print("-" * LARGEUR)
    print(
        f" JOUR {numero}{regime}   {nom_jour} {jour_calendaire.isoformat()}"
        f"   orientation : {jour.orientation or 'aucune'}"
    )
    print("-" * LARGEUR)
    print(f"   humeur          : {_signes(humeur)}")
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

    if ajustements.jour_de_rupture:
        plafond = f", budget jusqu'a {minutes_max:.0f} min" if minutes_max else ""
        print(
            f"   JOUR DE RUPTURE : intensite {ajustements.intensite_rupture:.2f}{plafond},"
            " plus tard dans la journee, en moins de sessions"
        )
    print(f"   budget          : {minutes:.1f} min reparties en {nb_sessions} sessions")
    print(f"   actions uniques : {', '.join(jour.actions_uniques) or '(aucune)'}")
    engageantes = sorted(jour.capacites & _CAPACITES_ENGAGEANTES)
    print(
        f"   capacites       : {len(jour.capacites)} debloquees, "
        f"dont engageantes : {', '.join(engageantes) or 'aucune'}"
    )


def afficher_publications(journee: JourneeSimulee, signature_veille: str | None) -> None:
    """Imprime le placement du jour : publications, consultations des stats, allongements.

    Pour chaque publication, la session, la minute visee, sa duree, et la
    consommation exigee avant et apres. Pour chaque consultation, ce qu'elle va
    lire. Puis ce que publier a coute en minutes, et ce qui n'a pas pu etre place.
    """
    placement = journee.placement
    if not placement.publications:
        print("   publications    : (aucune)")
    else:
        print(
            f"   publications    : {len(placement.publications)} prevues,"
            f" repartition {placement.signature}"
        )
    for prevue in placement.publications:
        epinglee = "   epinglee a la une" if prevue.a_la_une else ""
        print(
            f"     rang {prevue.rang}  {prevue.type.value:<16}"
            f" session {prevue.session + 1}  vise {horloge(prevue.minute_visee)[:5]}"
            f"  ~{prevue.duree_s:3.0f} s  scroll {prevue.avant_min:.1f} min avant,"
            f" {prevue.apres_min:.1f} apres{epinglee}"
        )
    if signature_veille and placement.publications:
        print(f"     la veille     : {signature_veille}")
    for consultation in placement.consultations:
        cibles = [f"rang {r}" for r in consultation.cibles_du_jour]
        cibles += [f"{r.type.value} du {r.date.isoformat()}" for r in consultation.reportees]
        print(
            f"   stats           : session {consultation.session + 1}"
            f"  vise {horloge(consultation.minute_visee)[:5]}  ~{consultation.duree_s:3.0f} s"
            f"  lit {', '.join(cibles)}"
        )
    for expiree in placement.expirees:
        print(
            f"   stats expirees  : {expiree.type.value} du {expiree.date.isoformat()},"
            " ses vues ne se lisent plus"
        )
    if placement.minutes_ajoutees > 0:
        par_session = ", ".join(
            f"session {index + 1} +{minutes:.1f}"
            for index, minutes in sorted(placement.allongements.items())
            if minutes > 0
        )
        print(
            f"   ALLONGEMENT     : +{placement.minutes_ajoutees:.1f} min pour publier"
            f" ({par_session}), facturees"
        )
    elif placement.minutes_deplacees > 0:
        print(
            f"   redistribution  : {placement.minutes_deplacees:.1f} min deplacees vers les"
            " sessions qui publient, budget inchange"
        )
    for non_placee in placement.non_placees:
        print(f"   NON PLACEE      : {non_placee.type.value}, n'aura pas lieu aujourd'hui")
    if placement.repetition_relachee:
        print("   ATTENTION : repartition de la veille reprise, faute d'autre tirage possible")


def afficher_session(
    index: int,
    total: int,
    creneau: str,
    horaire: str,
    duree: float,
    journal: Sequence[Evenement],
    tout: bool,
    medias: Iterator[PublicationSimulee] | None = None,
) -> None:
    """Imprime le deroule d'une session.

    `medias` rend, dans l'ordre, les publications emises de la journee avec leur
    source : il avance a chaque publication faite, d'une session a la suivante.
    """
    print()
    print(f"  SESSION {index + 1}/{total}   {creneau:<11} {horaire}   ({duree:.1f} min)")

    reportes: Counter[tuple[str, str, Issue]] = Counter()

    for evenement in (e for e in journal if tout or e.issue in _ISSUES_UTILES):
        marge = "  " * evenement.profondeur
        libelle = evenement.libelle
        if _est_intercale(evenement):
            libelle = f">> {libelle}"
        if evenement.issue is Issue.FAITE:
            if not evenement.temps_consomme:
                # La valeur decrit le contenu, pas le temps passe dessus.
                duree_txt = "      "
                detail = f"  [contenu de {evenement.duree_s:.1f} s]"
            else:
                duree_txt = f"{evenement.duree_s:5.1f}s" if evenement.duree_s else "      "
                detail = f"  [{evenement.detail}]" if evenement.detail else ""
            if _est_publication(evenement) and medias is not None:
                publication = next(medias, None)
                if publication is not None:
                    detail += f"  {_decrire_media(publication)}"
            print(
                colorer(
                    f"    {horloge(evenement.minute)}  {evenement.activite:<20}"
                    f" {marge}{libelle:<26} {duree_txt}{detail}",
                    couleur_de(evenement),
                )
            )
        elif evenement.issue in (Issue.SANS_CAPACITE, Issue.QUOTA_SATURE):
            # Une capacite non debloquee, ou un quota atteint, se represente a
            # chaque iteration de la boucle. Un plafond de repost a zero le jour
            # meme en produisait une ligne par reel. On les reporte en fin de
            # session, avec leur nombre, plutot que de noyer le fil.
            if evenement.issue is Issue.QUOTA_SATURE:
                libelle = f"{libelle} ({evenement.detail})"
            reportes[(evenement.activite, libelle, evenement.issue)] += 1
        else:
            print(
                f"    {horloge(evenement.minute)}  {evenement.activite:<20}"
                f" {marge}{libelle:<26}   . {evenement.issue.value}"
                f"{' : ' + evenement.detail if evenement.detail else ''}"
            )

    for (activite, libelle, issue), nombre in sorted(reportes.items()):
        print(f"    {'':8}  {activite:<20} {libelle:<26}   . {issue.value}, {nombre} fois")

    faites = Counter(e.libelle for e in journal if e.issue is Issue.FAITE)
    morceaux = [f"{faites[action]} {nom}" for nom, action in _BILAN.items() if faites[action]]
    publiees = sum(1 for e in journal if _est_publication(e) and e.issue is Issue.FAITE)
    if publiees:
        morceaux.append(f"{publiees} publication{'s' if publiees > 1 else ''}")
    if any(e.activite == ACTIVITE_STATS and e.issue is Issue.FAITE for e in journal):
        morceaux.append("stats consultees")
    print(f"    ---- bilan : {', '.join(morceaux)}")


def afficher_cout(cout: CoutJournee) -> None:
    """Imprime l'occupation de l'iPhone, les credits du jour et le prix de revient."""
    ajout = (
        f", dont +{cout.minutes_ajoutees_publication:.1f} pour publier"
        if cout.minutes_ajoutees_publication > 0
        else ""
    )
    depasse = " FORFAIT DEPASSE" if cout.forfait_depasse else ""
    print()
    print(
        f"  ---- cout : {cout.minutes_occupation:.1f} min d'occupation{ajout},"
        f" {cout.credits} credits ({cout.actions} actions, {cout.minutes_flux} min de flux,"
        f" {cout.fichiers_envoyes} fichiers){depasse}, {cout.cout_usd:.3f} $"
    )


def simuler(
    regles: ReglesWarmup,
    etat: EtatCompte,
    jours_voulus: list[int],
    debut: date,
    tout: bool,
    depot: DepotComptes | None,
    contenu: ChaineContenu | None = None,
) -> None:
    """Deroule les journees demandees pour un compte et imprime tout."""
    titre(f"COMPTE {etat.identifiant}   graine {etat.graine}")
    print(
        f" regles : {regles.meta.nom} v{regles.meta.version},"
        f" interface {regles.meta.langue_interface}"
    )
    if contenu is None:
        print(" medias : aucun, seul le temps passe a publier est simule")
    else:
        print(f" medias : modele {contenu.modele}, sources tirees dans la bibliotheque")
    if _couleurs_actives:
        legende = ", ".join(colorer(nom, couleur) for couleur, nom in _LEGENDE)
        print(f" couleurs : {legende}")
    afficher_profil(regles, etat)
    minutes_max = regles.rupture.minutes_max if regles.rupture else None
    fin_warmup = max(jour.jour for jour in regles.programme)

    totaux: Counter[str] = Counter()
    publications: Counter[str] = Counter()
    epinglees = 0
    sans_source = 0
    sources: set[str] = set()
    releves = 0
    minutes_cumulees = 0.0
    couts: list[CoutJournee] = []

    for numero in sorted(set(jours_voulus)):
        if etat.dernier_jour is not None and numero <= etat.dernier_jour:
            print(f"\n JOUR {numero} deja vecu selon le depot : non rejoue.")
            continue
        signature_veille = etat.signature_publications
        journee = derouler_journee(
            regles, etat, numero, debut + timedelta(days=numero), contenu
        )
        if depot is not None:
            depot.enregistrer(etat)

        if journee.plan is None or journee.quotas is None:
            afficher_entete_jour(
                numero,
                numero > fin_warmup,
                journee.jour,
                journee.date,
                0.0,
                0,
                etat.humeur,
                journee.ajustements,
                None,
            )
            continue

        minutes_cumulees += journee.plan.minutes_totales
        afficher_entete_jour(
            numero,
            numero > fin_warmup,
            journee.jour,
            journee.date,
            journee.plan.minutes_totales,
            len(journee.sessions),
            etat.humeur,
            journee.ajustements,
            minutes_max,
        )
        if journee.plan.contrainte_relachee:
            print("   ATTENTION : contrainte de non-repetition relachee sur le budget")
        if journee.plan.contrainte_sessions_relachee:
            print(
                "   ATTENTION : contrainte de non-repetition relachee sur le nombre de sessions"
            )
        if journee.plan.placement_relache:
            print("   ATTENTION : ecart minimal entre sessions relache au placement")
        if journee.quotas is not None and journee.quotas.contraintes_relachees:
            quotas_relaches = ", ".join(journee.quotas.contraintes_relachees)
            print(f"   ATTENTION : non-repetition du plafond relachee sur {quotas_relaches}")
        if journee.repartition_follows_repetee:
            print("   ATTENTION : repartition des abonnements par creneau deja vue recemment")
        actifs = sorted(journee.jour.quotas_actifs)
        if actifs:
            plafonds = ", ".join(f"{nom} <= {journee.quotas.plafond(nom)}" for nom in actifs)
            print(f"   quotas du jour  : {plafonds}")
        afficher_publications(journee, signature_veille)

        medias = iter(journee.publications) if contenu is not None else None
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
                medias,
            )
        evenements = list(journee.evenements())
        totaux.update(e.libelle for e in evenements if e.issue is Issue.FAITE)
        for evenement in (e for e in evenements if _est_publication(e)):
            if evenement.issue is Issue.SANS_SOURCE:
                sans_source += 1
            elif evenement.issue is Issue.FAITE:
                publications[evenement.libelle] += 1
                epinglees += "a la une" in evenement.detail
        sources.update(p.media.source.identifiant for p in journee.publications)
        releves += sum(len(c.rangs_du_jour) + len(c.reportees) for c in journee.consultations)
        if regles.facturation is not None:
            cout = estimer_cout(journee, regles.facturation)
            couts.append(cout)
            afficher_cout(cout)

    print()
    titre("TOTAL SUR LA PERIODE", "=")
    for action in _BILAN.values():
        if totaux[action]:
            print(f"   {action:<26} {totaux[action]:>5}")
    print(f"   {'minutes cumulees':<26} {minutes_cumulees:>5.0f}")
    for libelle, nombre in sorted(publications.items()):
        print(f"   {libelle:<26} {nombre:>5}")
    if epinglees:
        print(f"   {'stories epinglees a la une':<26} {epinglees:>5}")
    if sans_source:
        print(f"   {'publications sans source':<26} {sans_source:>5}")
    if contenu is not None and publications:
        print(f"   {'sources distinctes':<26} {len(sources):>5}")
    if releves:
        print(f"   {'stats consultees':<26} {releves:>5}")
    if couts:
        total = cumuler(couts)
        print()
        print("   COUT ESTIME, iPhone ALI Remote loue au mois")
        print("   occupation en minutes, sans effet sur le loyer")
        print(f"   {'budget prevu':<34} {total.minutes_prevues:>7.1f}")
        print(f"   {'ajoutees pour publier':<34} {total.minutes_ajoutees_publication:>7.1f}")
        print(f"   {'depassement d une action en cours':<34} {total.minutes_depassement:>7.1f}")
        occupation = f"total, {total.sessions} sessions"
        print(f"   {occupation:<34} {total.minutes_occupation:>7.1f}")
        print("   credits, compares chaque jour a la part incluse du compte")
        print(f"   {'actions envoyees':<34} {total.actions:>7}")
        print(f"   {'minutes de flux':<34} {total.minutes_flux:>7}")
        print(f"   {'captures':<34} {total.captures:>7}")
        print(f"   {'fichiers envoyes':<34} {total.fichiers_envoyes:>7}")
        print(f"   {'requetes':<34} {total.requetes:>7}")
        print(f"   {'credits':<34} {total.credits:>7}")
        if total.forfait_depasse:
            hors = f"hors forfait, a {total.prix_mille_credits_usd:.2f} $ / 1000"
            print(f"   {hors:<34} {total.credits_hors_forfait:>7.0f}")
        else:
            print(f"   {'hors forfait':<34} {'aucun':>7}")
        loyer = f"loyer, {total.jours} jours a {total.prix_jour_usd:.3f} $"
        print(f"   {loyer:<34} {total.cout_loyer_usd:>7.2f} $")
        print(f"   {'prix de revient':<34} {total.cout_usd:>7.2f} $")
    if depot is not None:
        print(f"   etat enregistre dans le depot, dernier jour vecu : {etat.dernier_jour}")


# ---------------------------------------------------------------------------
# Plusieurs comptes d'un modele
# ---------------------------------------------------------------------------


def simuler_flotte(
    regles: ReglesWarmup,
    identifiants: list[str],
    jours_voulus: list[int],
    debut: date,
    decalage: int,
    contenu: ChaineContenu,
) -> None:
    """Deroule plusieurs comptes d'un modele ensemble et imprime les sources publiees.

    Une ligne par date, une colonne par compte. Chaque publication s'ecrit avec la
    lettre de son type, P, M, L, R ou C, et le rang de sa source dans la
    bibliotheque ; un tiret signale une publication restee sans source.
    """
    debuts = {
        identifiant: debut + timedelta(days=rang * decalage)
        for rang, identifiant in enumerate(identifiants)
    }
    assert regles.publication is not None
    titre(f"FLOTTE DU MODELE {contenu.modele}   {len(identifiants)} comptes")
    for identifiant in identifiants:
        print(f"   {identifiant:<20} jour 0 le {debuts[identifiant].isoformat()}")
    print()
    print(
        "   "
        + ", ".join(f"{p.lettre} {t.value}" for t, p in regles.publication.types.items())
        + ","
    )
    print("   suivi du rang de la source dans la bibliotheque ; * epinglee a la une")

    lettres = {t: p.lettre for t, p in regles.publication.types.items()}
    par_date: dict[date, dict[str, str]] = {}
    publiees: list[tuple[str, date, str]] = []
    sans_source: Counter[str] = Counter()
    for journee in simuler_modele(regles, debuts, jours_voulus, contenu):
        morceaux = []
        for publication in journee.publications:
            rang = publication.media.source.identifiant.rsplit("/", 1)[-1]
            etoile = "*" if publication.prevue.a_la_une else ""
            morceaux.append(f"{lettres[publication.prevue.type]}{rang}{etoile}")
            publiees.append(
                (journee.compte, journee.date, publication.media.source.identifiant)
            )
        manques = sum(1 for e in journee.evenements() if e.issue is Issue.SANS_SOURCE)
        sans_source[journee.compte] += manques
        morceaux.extend("-" * manques)
        par_date.setdefault(journee.date, {})[journee.compte] = " ".join(morceaux)

    largeur = max(18, *(len(c) for ligne in par_date.values() for c in ligne.values()))
    print()
    print(f"   {'date':<11}" + "".join(f" {i[-largeur:]:<{largeur}}" for i in identifiants))
    for jour_calendaire in sorted(par_date):
        ligne = par_date[jour_calendaire]
        print(
            f"   {jour_calendaire.isoformat():<11}"
            + "".join(f" {ligne.get(i, ''):<{largeur}}" for i in identifiants)
        )

    deux_fois = sum(n - 1 for n in Counter((c, s) for c, _, s in publiees).values() if n > 1)
    meme_jour = sum(n - 1 for n in Counter((j, s) for _, j, s in publiees).values() if n > 1)
    print()
    titre("VERIFICATION", "=")
    print(f"   {'publications':<44} {len(publiees):>5}")
    print(f"   {'sources distinctes':<44} {len({s for _, _, s in publiees}):>5}")
    print(f"   {'meme source deux fois sur un compte':<44} {deux_fois:>5}")
    print(f"   {'meme source le meme jour sur deux comptes':<44} {meme_jour:>5}")
    print(f"   {'publications sans source':<44} {sum(sans_source.values()):>5}")


# ---------------------------------------------------------------------------
# Point d'entree
# ---------------------------------------------------------------------------


def _registre(depot_dossier: str | None, identifiants: list[str]) -> RegistreDerivation:
    """Le registre du depot s'il y en a un, sinon un registre en memoire."""
    if depot_dossier is None:
        return RegistreMemoire()
    registre = RegistreFichier(Path(depot_dossier) / REGISTRE_DANS_LE_DEPOT)
    connus = set(DepotFichiers(depot_dossier).identifiants()) | set(identifiants)
    orphelins = sorted({e.compte for e in registre.entrees()} - connus)
    if orphelins:
        print(
            " ATTENTION : le registre cite des comptes absents du depot :"
            f" {', '.join(orphelins)}. Les sources qu'ils ont recues restent comptees."
        )
    return registre


DEBUT_DEFAUT: str = DemandeSimulation.model_fields["debut"].default
"""La date du jour 0 par defaut, celle de `insta simuler` : une seule source."""


def principal() -> None:
    """Point d'entree en ligne de commande."""
    analyseur = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    analyseur.add_argument(
        "--compte", default="compte_us_001", help="identifiant du compte, d'ou vient sa graine"
    )
    analyseur.add_argument("--profil", default=None, help="profil de surcharge des regles")
    analyseur.add_argument("--jours", default="0,3,4", help="liste de jours, ex : 2,3,4")
    analyseur.add_argument("--debut", default=DEBUT_DEFAUT, help="date du jour 0")
    analyseur.add_argument(
        "--depot",
        default=None,
        help="dossier ou relire et enregistrer l'etat du compte et le registre des sources",
    )
    analyseur.add_argument(
        "--tout",
        action="store_true",
        help=(
            "afficher aussi les gardes fausses, les delais non ecoules"
            " et les tirages defavorables"
        ),
    )
    analyseur.add_argument("--modele", default="modele_a", help="modele du compte")
    analyseur.add_argument(
        "--sans-couleur",
        action="store_true",
        help="texte brut, sans couleur ; implicite hors terminal ou si NO_COLOR est defini",
    )
    analyseur.add_argument(
        "--bibliotheque",
        default=None,
        help="dossier <modele>/<type>/<source>/ ; par defaut, une bibliotheque fictive",
    )
    analyseur.add_argument(
        "--sans-medias",
        action="store_true",
        help="ne choisir aucune source, simuler seulement le temps passe a publier",
    )
    analyseur.add_argument(
        "--comptes",
        type=int,
        default=1,
        help="nombre de comptes du meme modele a derouler ensemble",
    )
    analyseur.add_argument(
        "--decalage",
        type=int,
        default=0,
        help="avec --comptes, jours entre le lancement de deux comptes",
    )
    arguments = analyseur.parse_args()
    activer_couleurs(
        not arguments.sans_couleur and sys.stdout.isatty() and "NO_COLOR" not in os.environ
    )
    if arguments.comptes > 1 and (arguments.depot or arguments.sans_medias):
        analyseur.error("--comptes ne se combine ni avec --depot ni avec --sans-medias")
    if arguments.comptes < 1:
        analyseur.error("--comptes doit valoir au moins 1")

    regles = charger_regles(FICHIER_REGLES, profil=arguments.profil)
    if regles.publication is None:
        analyseur.error("les regles n'ont pas de section publication")
    jours = [int(j) for j in arguments.jours.split(",")]
    debut = date.fromisoformat(arguments.debut)
    bibliotheque = (
        lire_bibliotheque(arguments.bibliotheque, regles.publication.types)
        if arguments.bibliotheque
        else bibliotheque_fictive(arguments.modele, regles.publication.types)
    )

    if arguments.comptes > 1:
        identifiants = [f"{arguments.compte}_{k + 1}" for k in range(arguments.comptes)]
        contenu = construire_chaine(regles, arguments.modele, bibliotheque, RegistreMemoire())
        simuler_flotte(regles, identifiants, jours, debut, arguments.decalage, contenu)
        return

    depot = DepotFichiers(arguments.depot) if arguments.depot else None
    etat = (
        charger_ou_creer(depot, regles, arguments.compte)
        if depot is not None
        else nouvel_etat(regles, arguments.compte)
    )
    contenu = (
        None
        if arguments.sans_medias
        else construire_chaine(
            regles,
            arguments.modele,
            bibliotheque,
            _registre(arguments.depot, [etat.identifiant]),
        )
    )
    simuler(
        regles=regles,
        etat=etat,
        jours_voulus=jours,
        debut=debut,
        tout=arguments.tout,
        depot=depot,
        contenu=contenu,
    )


if __name__ == "__main__":
    principal()
