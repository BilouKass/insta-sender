"""Conformite du fichier de regles au protocole ecrit par le client.

Ce fichier est le contrat. Chaque test porte le nom d'une phrase de
`documentation/reponde_client.md` et verifie qu'elle est tenue par simulation,
sans aucun telephone et sans aucun cout.

C'est le niveau de validation qui manque a la plupart des projets de ce type :
un fichier de regles qui CHARGE n'est pas un fichier qui DIT CE QU'ON VEUT.
Sans ces mesures, une probabilite mal reglee ne se voit qu'apres trois semaines
de warmup sur des comptes payants.

L'echantillon est volontairement modeste pour rester rapide. Les seuils sont
larges : ils attrapent une regle cassee, pas une derive de quelques pour cent.
"""

from __future__ import annotations

import statistics as st
from collections import Counter
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

import pytest

from insta_sender.comportement.aleatoire import Aleatoire, graine_compte, graine_session
from insta_sender.scenario.chargeur import charger_regles
from insta_sender.scenario.plan_journee import planifier_journee
from insta_sender.scenario.programme import resoudre_programme
from insta_sender.scenario.schema import ReglesWarmup
from insta_sender.simulation.moteur import CompteurQuotas, Issue, MoteurSession

FICHIER = Path(__file__).resolve().parent.parent / "regles" / "warmup_client.yaml"

NB_COMPTES = 40
PREMIER_JOUR = 1
DERNIER_JOUR = 11
DEBUT = date(2026, 9, 12)
CHRONOTYPES = ("standard", "couche_tard", "matinal")


@dataclass
class JourSimule:
    """Le resultat mesurable d'une journee simulee."""

    compte: str
    jour: int
    minutes: float
    nb_sessions: int
    durees_sessions: tuple[float, ...]
    actions: Counter
    publications: tuple[str, ...]


def _simuler_tout(regles: ReglesWarmup) -> list[JourSimule]:
    """Deroule NB_COMPTES comptes du jour 1 au jour 11."""
    resolus = resoudre_programme(regles)
    resultats: list[JourSimule] = []

    for index in range(NB_COMPTES):
        identifiant = f"compte_us_{index:04d}"
        graine = graine_compte(identifiant)
        chronotype = CHRONOTYPES[index % len(CHRONOTYPES)]
        historique: list[float] = []

        for numero in range(PREMIER_JOUR, DERNIER_JOUR + 1):
            jour = resolus[numero]
            jour_calendaire = DEBUT + timedelta(days=numero)
            alea_jour = Aleatoire(graine_session(graine, jour_calendaire.isoformat(), 0))
            plan = regles.plans_journee[jour.plan_journee]
            journee = planifier_journee(
                regles, plan, chronotype, alea_jour.derive("plan"), historique
            )
            historique.append(journee.minutes_totales)

            quotas = CompteurQuotas(regles, alea_jour.derive("quotas"))
            actions: Counter = Counter()
            for session in journee.sessions:
                moteur = MoteurSession(
                    regles,
                    jour,
                    Aleatoire(
                        graine_session(graine, jour_calendaire.isoformat(), session.index + 1)
                    ),
                    quotas,
                    {"age_compte_jours": numero, "profil_compte": chronotype},
                )
                for evenement in moteur.derouler(session, jour.plan_journee):
                    if evenement.issue is Issue.FAITE:
                        actions[evenement.libelle] += 1

            resultats.append(
                JourSimule(
                    compte=identifiant,
                    jour=numero,
                    minutes=journee.minutes_totales,
                    nb_sessions=len(journee.sessions),
                    durees_sessions=tuple(s.duree_minutes for s in journee.sessions),
                    actions=actions,
                    publications=jour.publications,
                )
            )
    return resultats


@pytest.fixture(scope="module")
def regles() -> ReglesWarmup:
    """Le jeu de regles du client."""
    modele, _ = charger_regles(FICHIER)
    return modele


@pytest.fixture(scope="module")
def journees(regles: ReglesWarmup) -> list[JourSimule]:
    """Toutes les journees simulees, partagees par les tests du module."""
    return _simuler_tout(regles)


# ---------------------------------------------------------------------------
# Interdictions
# ---------------------------------------------------------------------------


def test_aucun_commentaire_jamais(journees: list[JourSimule]) -> None:
    """Client : "Aussi ne jamais mettre de commentaire"."""
    for journee in journees:
        assert journee.actions["commenter_publication_autrui"] == 0


# ---------------------------------------------------------------------------
# Montee en capacites
# ---------------------------------------------------------------------------


def test_aucun_engagement_les_deux_premiers_jours(journees: list[JourSimule]) -> None:
    """Client, jour 1 : "aucun follow, aucun like de commentaire, aucun like"."""
    interdites = (
        "suivre_compte",
        "aimer_contenu",
        "aimer_commentaire",
        "partager_reel",
        "reagir_story",
    )
    for journee in (j for j in journees if j.jour <= 2):
        for action in interdites:
            assert journee.actions[action] == 0, f"jour {journee.jour} : {action}"


def test_aucun_partage_avant_le_jour_quatre(journees: list[JourSimule]) -> None:
    """Client : le partage de reels apparait au jour 4."""
    for journee in (j for j in journees if j.jour <= 3):
        assert journee.actions["partager_reel"] == 0


def test_aucune_reaction_story_avant_le_jour_cinq(journees: list[JourSimule]) -> None:
    """Client : les reponses aux stories apparaissent au jour 5."""
    for journee in (j for j in journees if j.jour <= 4):
        assert journee.actions["reagir_story"] == 0


def test_l_engagement_demarre_bien_au_jour_trois(journees: list[JourSimule]) -> None:
    """Sans ce controle, une capacite pourrait etre debloquee sans jamais servir."""
    apres = [j for j in journees if j.jour >= 3]
    assert sum(j.actions["suivre_compte"] for j in apres) > 0
    assert sum(j.actions["aimer_contenu"] for j in apres) > 0


# ---------------------------------------------------------------------------
# Le budget quotidien
# ---------------------------------------------------------------------------


def test_entre_quinze_et_vingt_cinq_minutes(journees: list[JourSimule]) -> None:
    """Client : "chaque jour il faut faire entre 15 a 25 minutes de warm up"."""
    for journee in journees:
        assert 15.0 <= journee.minutes <= 25.0


def test_jamais_deux_fois_la_meme_duree(journees: list[JourSimule]) -> None:
    """Client : "jamais a chaque fois le meme nombre de minutes".

    On tolere un faible taux de relachement : la contrainte est appliquee par
    rejet borne, et un rejet impossible est signale plutot que boucle.
    """
    violations = total = 0
    par_compte: dict[str, list[float]] = {}
    for journee in journees:
        par_compte.setdefault(journee.compte, []).append(journee.minutes)
    for valeurs in par_compte.values():
        for index in range(1, len(valeurs)):
            for recul in range(1, min(4, index + 1)):
                total += 1
                if abs(valeurs[index] - valeurs[index - recul]) < 2.0:
                    violations += 1
    assert violations / total < 0.05, f"{violations}/{total} durees trop proches"


def test_jamais_une_seule_session_par_jour(journees: list[JourSimule]) -> None:
    """Client : "ne doit pas se faire en une seule fois le soir, mais en 3 fois"."""
    for journee in journees:
        assert 2 <= journee.nb_sessions <= 4


def test_trois_sessions_dans_la_majorite_des_cas(journees: list[JourSimule]) -> None:
    repartition = Counter(j.nb_sessions for j in journees)
    assert repartition[3] / len(journees) > 0.45


def test_aucune_session_minuscule(journees: list[JourSimule]) -> None:
    """Une session de vingt secondes est une signature, pas un comportement."""
    for journee in journees:
        assert min(journee.durees_sessions) >= 3.0 - 1e-6


def test_les_sessions_sont_de_durees_inegales(journees: list[JourSimule]) -> None:
    """Trois sessions rigoureusement egales seraient un motif."""
    ecarts = [max(j.durees_sessions) - min(j.durees_sessions) for j in journees]
    assert st.mean(ecarts) > 1.5


# ---------------------------------------------------------------------------
# Volumes d'actions
# ---------------------------------------------------------------------------


def test_un_a_trois_abonnements_par_jour(journees: list[JourSimule]) -> None:
    """Client : "follow entre 1 a 3 personnes".

    C'est la mesure qui a fait corriger p_suivre_apres_profil : la premiere
    redaction produisait 0.59 abonnement par jour avec 51 % de journees a zero.
    """
    apres = [j for j in journees if j.jour >= 3]
    valeurs = [j.actions["suivre_compte"] for j in apres]
    assert max(valeurs) <= 3, "plus de 3 abonnements sur une journee"
    assert 1.0 <= st.mean(valeurs) <= 2.2, f"moyenne {st.mean(valeurs):.2f} hors cible"
    zero = sum(1 for v in valeurs if v == 0) / len(valeurs)
    assert zero < 0.30, f"{zero:.0%} de journees sans aucun abonnement"


def test_le_like_reste_rare(journees: list[JourSimule]) -> None:
    """Client : "liker peu de videos, cela doit rester une mecanique rare"."""
    apres = [j for j in journees if j.jour >= 3]
    likes = [j.actions["aimer_contenu"] for j in apres]
    reels = [j.actions["regarder_reel"] for j in apres]
    taux = sum(likes) / sum(reels)
    assert taux < 0.06, f"{taux:.1%} des reels likes, ce n'est plus rare"
    assert max(likes) <= 6


def test_au_plus_deux_partages_par_jour(journees: list[JourSimule]) -> None:
    """Client : "Partager 1 a 2 reels grand max"."""
    for journee in journees:
        assert journee.actions["partager_reel"] <= 2


def test_le_partage_reste_occasionnel(journees: list[JourSimule]) -> None:
    """Client : "cela de temps en temps et pas chaque jour, ca doit rester rare"."""
    apres = [j for j in journees if j.jour >= 4]
    avec_partage = sum(1 for j in apres if j.actions["partager_reel"] > 0)
    assert avec_partage / len(apres) < 0.55


def test_au_plus_trois_likes_de_commentaire_par_semaine(journees: list[JourSimule]) -> None:
    """Client : "2 a 3 fois par semaine grand maximum"."""
    par_compte: dict[str, int] = {}
    for journee in journees:
        par_compte[journee.compte] = (
            par_compte.get(journee.compte, 0) + journee.actions["aimer_commentaire"]
        )
    for compte, total in par_compte.items():
        # 11 jours simules, soit environ une semaine et demie.
        assert total <= 5, f"{compte} : {total} likes de commentaire sur 11 jours"


# ---------------------------------------------------------------------------
# Publications
# ---------------------------------------------------------------------------


def test_neuf_publications_prevues_entre_j3_et_j11(journees: list[JourSimule]) -> None:
    """Recapitulatif du client : j3 a j11, un post par jour, total 9 posts."""
    par_compte: dict[str, int] = {}
    for journee in journees:
        if "post_du_jour" in journee.publications:
            par_compte[journee.compte] = par_compte.get(journee.compte, 0) + 1
    assert set(par_compte.values()) == {9}


# ---------------------------------------------------------------------------
# Variabilite entre comptes
# ---------------------------------------------------------------------------


def test_deux_comptes_ne_vivent_pas_la_meme_journee(journees: list[JourSimule]) -> None:
    """Client : "jamais similaire entre les comptes et les jours"."""
    du_jour = [j for j in journees if j.jour == 5]
    minutes = {round(j.minutes, 3) for j in du_jour}
    assert len(minutes) > 0.8 * len(du_jour), "trop de comptes avec le meme budget"


def test_les_horaires_ne_sont_pas_tous_identiques(regles: ReglesWarmup) -> None:
    """La decorrelation de flotte commence par des heures de demarrage distinctes."""
    plan = regles.plans_journee["standard"]
    debuts = set()
    for index in range(60):
        graine = graine_compte(f"compte_us_{index:04d}")
        journee = planifier_journee(
            regles, plan, "standard", Aleatoire(graine).derive("plan"), []
        )
        debuts.add(round(journee.sessions[0].debut_minutes))
    assert len(debuts) > 45
