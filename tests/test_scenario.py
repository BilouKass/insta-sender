"""Tests de la couche scenario.

Deux familles. Les tests positifs verifient que le fichier de regles du client
charge et que le programme se resout comme le protocole le decrit. Les tests
negatifs verifient que les erreurs sont attrapees AU CHARGEMENT, ce qui est le
principe numero deux du projet.
"""

from __future__ import annotations

import copy
from pathlib import Path

import pytest
from pydantic import ValidationError
from ruamel.yaml import YAML

from insta_sender.comportement.aleatoire import Aleatoire
from insta_sender.scenario.chargeur import charger_regles, ligne_de, valider_semantique
from insta_sender.scenario.expressions import ErreurExpression, compiler_expression
from insta_sender.scenario.modeles import CategorielleConditionnelle
from insta_sender.scenario.plan_journee import planifier_journee
from insta_sender.scenario.programme import (
    resoudre_maintien,
    resoudre_programme,
)
from insta_sender.scenario.schema import ErreurRegles, ReglesWarmup

FICHIER = Path(__file__).resolve().parent.parent / "regles" / "warmup_client.yaml"


@pytest.fixture(scope="module")
def regles() -> ReglesWarmup:
    """Le jeu de regles du client, charge et valide."""
    modele, _ = charger_regles(FICHIER)
    return modele


@pytest.fixture(scope="module")
def brut() -> dict:
    """Le fichier de regles en dictionnaire brut, pour les tests negatifs."""
    return YAML(typ="rt").load(FICHIER.read_text(encoding="utf-8"))


def _valider(donnees: dict) -> list[str]:
    """Valide un dictionnaire mute et renvoie les erreurs semantiques."""
    return valider_semantique(ReglesWarmup.model_validate(donnees), donnees)


# ---------------------------------------------------------------------------
# Chargement
# ---------------------------------------------------------------------------


def test_le_fichier_du_client_charge(regles: ReglesWarmup) -> None:
    assert regles.meta.langue_interface == "en"
    assert len(regles.programme) == 12
    assert regles.activites
    assert regles.plans_journee


def test_les_interdictions_du_client_sont_declarees(regles: ReglesWarmup) -> None:
    """Client : ne jamais commenter, ne jamais sortir de la plateforme."""
    assert "commenter_publication_autrui" in regles.interdictions
    assert "publier_lien_externe" in regles.interdictions


# ---------------------------------------------------------------------------
# Programme : l'heritage entre jours
# ---------------------------------------------------------------------------


def test_le_jour_zero_est_un_repos_sans_capacite(regles: ReglesWarmup) -> None:
    """Client : creer le compte, ne pas mettre de pp, suivre personne."""
    jour = resoudre_programme(regles)[0]
    assert jour.repos is True
    assert jour.capacites == frozenset()
    assert "enregistrer_compte" in jour.actions_uniques
    assert jour.contrainte_telephone is not None
    assert jour.contrainte_telephone.delai_min_depuis_derniere_creation_h == 48


def test_aucun_engagement_avant_le_jour_trois(regles: ReglesWarmup) -> None:
    """Client : jours 1 et 2, aucun follow, aucun like, aucun commentaire."""
    resolus = resoudre_programme(regles)
    for numero in (1, 2):
        capacites = resolus[numero].capacites
        assert "suivre_compte" not in capacites
        assert "aimer_contenu" not in capacites
        assert "partager_reel" not in capacites
        assert "reagir_story" not in capacites


def test_les_capacites_s_accumulent(regles: ReglesWarmup) -> None:
    """Le jour 5 possede tout ce que le jour 3 possedait, et davantage."""
    resolus = resoudre_programme(regles)
    assert resolus[3].capacites < resolus[5].capacites
    assert "partager_reel" in resolus[4].capacites
    assert "partager_reel" not in resolus[3].capacites
    assert "reagir_story" in resolus[5].capacites
    assert "reagir_story" not in resolus[4].capacites


def test_les_actions_uniques_ne_sont_jamais_heritees(regles: ReglesWarmup) -> None:
    """Sinon le compte redemanderait un pseudo tous les jours jusqu'au jour 11."""
    resolus = resoudre_programme(regles)
    assert "definir_pseudo" in resolus[1].actions_uniques
    for numero in range(2, 12):
        assert "definir_pseudo" not in resolus[numero].actions_uniques


def test_chaque_action_unique_du_client_arrive_une_seule_fois(regles: ReglesWarmup) -> None:
    resolus = resoudre_programme(regles)
    attendues = {
        "enregistrer_compte": 0,
        "definir_pseudo": 1,
        "definir_nom_utilisateur": 1,
        "passer_en_compte_professionnel": 2,
        "definir_bio": 6,
        "creer_stories_a_la_une": 8,
    }
    for action, jour_attendu in attendues.items():
        jours = [n for n, j in resolus.items() if action in j.actions_uniques]
        assert jours == [jour_attendu], f"{action} sur les jours {jours}"


def test_les_publications_sont_heritees(regles: ReglesWarmup) -> None:
    """Client : jour 4 exactement la meme chose que le jour 3, donc post compris."""
    resolus = resoudre_programme(regles)
    assert resolus[3].publications == resolus[4].publications
    assert "post_du_jour" in resolus[7].publications
    assert "premier_reel" in resolus[11].publications


def test_neuf_publications_entre_j3_et_j11(regles: ReglesWarmup) -> None:
    """Recapitulatif du client : j3 a j11, un post par jour, soit 9 posts."""
    resolus = resoudre_programme(regles)
    jours_avec_post = [n for n in range(3, 12) if "post_du_jour" in resolus[n].publications]
    assert len(jours_avec_post) == 9


def test_le_jour_onze_marque_la_fin(regles: ReglesWarmup) -> None:
    assert resoudre_programme(regles)[11].marque_fin_warmup is True


def test_le_maintien_retire_les_capacites_annoncees(regles: ReglesWarmup) -> None:
    """Client : apres le warmup, arreter partage de reels et commentaires de stories."""
    resolus = resoudre_programme(regles)
    assert regles.maintien is not None
    maintien = resoudre_maintien(resolus, regles.maintien)
    assert "partager_reel" not in maintien.capacites
    assert "reagir_story" not in maintien.capacites
    assert "aimer_contenu" in maintien.capacites


# ---------------------------------------------------------------------------
# Tests negatifs : les erreurs doivent sortir au chargement
# ---------------------------------------------------------------------------


def test_une_activite_interdite_est_refusee(brut: dict) -> None:
    """LE controle le plus important du projet."""
    donnees = copy.deepcopy(brut)
    sequence = donnees["activites"]["defiler_reels"]["corps"]["boucle"]["iteration"]["sequence"]
    sequence.append({"action": "commenter_publication_autrui", "probabilite": 0.01})
    erreurs = _valider(donnees)
    assert any("interdictions" in e for e in erreurs), erreurs


def test_une_capacite_jamais_debloquee_est_refusee(brut: dict) -> None:
    donnees = copy.deepcopy(brut)
    donnees["activites"]["parcourir_reels"]["entree"][0]["requiert_capacite"] = (
        "voler_des_chats"
    )
    erreurs = _valider(donnees)
    assert any("jamais debloquee" in e for e in erreurs), erreurs


def test_une_somme_de_poids_fausse_est_refusee_avec_sa_ligne(brut: dict) -> None:
    donnees = copy.deepcopy(brut)
    donnees["chronotypes"]["standard"]["poids_creneaux"]["soir"] = 0.99
    erreurs = _valider(donnees)
    assert any("somme des poids" in e for e in erreurs), erreurs
    assert any("ligne" in e for e in erreurs), "le numero de ligne doit etre indique"


def test_une_sous_activite_inconnue_est_refusee(brut: dict) -> None:
    donnees = copy.deepcopy(brut)
    iteration = donnees["activites"]["defiler_reels"]["corps"]["boucle"]["iteration"]
    noeud = next(n for n in iteration["sequence"] if "sous_activite" in n)
    noeud["sous_activite"] = "explorer_le_neant"
    erreurs = _valider(donnees)
    assert any("sous-activite inconnue" in e for e in erreurs), erreurs


def test_une_distribution_inconnue_est_refusee(brut: dict) -> None:
    donnees = copy.deepcopy(brut)
    corps = donnees["activites"]["defiler_reels"]["corps"]
    corps["boucle"]["nb_iterations"] = {"ref": "distributions.inexistante"}
    erreurs = _valider(donnees)
    assert any("distribution inconnue" in e for e in erreurs), erreurs


def test_un_quota_inconnu_est_refuse(brut: dict) -> None:
    donnees = copy.deepcopy(brut)
    iteration = donnees["activites"]["defiler_reels"]["corps"]["boucle"]["iteration"]
    noeud = next(n for n in iteration["sequence"] if n.get("action") == "aimer_contenu")
    noeud["quotas"] = ["likes_heures"]
    erreurs = _valider(donnees)
    assert any("quota inconnu" in e for e in erreurs), erreurs


def test_une_cle_mal_orthographiee_est_refusee(brut: dict) -> None:
    """extra=forbid partout : une faute de frappe n'est pas un champ ignore."""
    donnees = copy.deepcopy(brut)
    donnees["plans_journee"]["standard"]["duree_minimal_session_min"] = 3
    with pytest.raises(ValidationError):
        ReglesWarmup.model_validate(donnees)


def test_un_heritage_vers_un_jour_posterieur_est_refuse(brut: dict) -> None:
    donnees = copy.deepcopy(brut)
    donnees["programme"][3]["herite_de"] = 9
    with pytest.raises(ErreurRegles, match="herite_de"):
        resoudre_programme(ReglesWarmup.model_validate(donnees))


def test_un_noeud_a_deux_formes_est_refuse() -> None:
    from insta_sender.scenario.schema import Noeud

    with pytest.raises(ValidationError, match="exactement une forme"):
        Noeud(action="aimer_contenu", sous_activite="explorer_profil")


def test_une_garde_avec_variable_inconnue_est_refusee() -> None:
    with pytest.raises(ErreurExpression, match="variable inconnue"):
        compiler_expression("temps_visionage_s >= 15")


def test_une_garde_avec_construction_interdite_est_refusee() -> None:
    with pytest.raises(ErreurExpression):
        compiler_expression("__import__('os').system('ls')")


# ---------------------------------------------------------------------------
# Expressions et modeles
# ---------------------------------------------------------------------------


def test_les_mots_cles_francais_fonctionnent() -> None:
    compilee = compiler_expression("temps_visionnage_s >= 15 et non deja_abonne")
    assert compilee.evaluer({"temps_visionnage_s": 20, "deja_abonne": False}) is True
    assert compilee.evaluer({"temps_visionnage_s": 20, "deja_abonne": True}) is False


def test_une_variable_absente_vaut_faux() -> None:
    """Une garde qui cite une variable non alimentee ne doit pas casser la session."""
    compilee = compiler_expression("video_bouclee")
    assert not compilee.evaluer({})


def test_le_like_est_impossible_avant_le_jour_trois(regles: ReglesWarmup) -> None:
    """Le modulateur par paliers met le facteur a zero avant le jour 3."""
    modele = regles.modeles_probabilite["p_aimer_contenu"]
    contexte = {"temps_visionnage_s": 60, "video_bouclee": 1}
    assert modele.evaluer({**contexte, "jour_protocole": 2}) == 0.0
    assert modele.evaluer({**contexte, "jour_protocole": 9}) > 0.0


def test_le_like_reste_rare_meme_au_mieux(regles: ReglesWarmup) -> None:
    """Client : liker peu de videos, cela doit rester une mecanique rare."""
    modele = regles.modeles_probabilite["p_aimer_contenu"]
    maximum = modele.evaluer(
        {"temps_visionnage_s": 300, "video_bouclee": 1, "jour_protocole": 30}
    )
    assert maximum <= 0.11


def test_la_probabilite_de_like_croit_avec_le_temps(regles: ReglesWarmup) -> None:
    modele = regles.modeles_probabilite["p_aimer_contenu"]
    valeurs = [
        modele.evaluer({"temps_visionnage_s": t, "jour_protocole": 9}) for t in (1, 5, 15, 40)
    ]
    assert valeurs == sorted(valeurs)


def test_la_persistance_conserve_la_categorie() -> None:
    loi = CategorielleConditionnelle.model_validate(
        {
            "type": "categorielle_conditionnelle",
            "condition": "creneau_horaire",
            "tables": {"soir": {"lent": 0.5, "rapide": 0.5}},
            "persistance": {"cle": "vitesse", "p_conserver": 1.0},
        }
    )
    alea = Aleatoire(1)
    memoire: dict[str, str] = {}
    premiere = loi.tirer(alea, {"creneau_horaire": "soir"}, memoire)
    for _ in range(50):
        assert loi.tirer(alea, {"creneau_horaire": "soir"}, memoire) == premiere


def test_une_table_de_vitesse_incomplete_est_refusee() -> None:
    with pytest.raises(ValidationError, match="categories manquantes"):
        CategorielleConditionnelle.model_validate(
            {
                "type": "categorielle_conditionnelle",
                "condition": "creneau_horaire",
                "tables": {
                    "matin": {"lent": 0.5, "rapide": 0.5},
                    "soir": {"lent": 1.0},
                },
            }
        )


def test_le_soir_scrolle_plus_lentement_que_le_midi(regles: ReglesWarmup) -> None:
    """Client : un scroll allonge dans le lit n'a pas la meme cinematique qu'a 9h."""
    tables = regles.gestes.categorie_vitesse.tables
    assert tables["soir"]["tres_lent"] > tables["midi"]["tres_lent"]
    assert tables["soir"]["frenetique"] < tables["midi"]["frenetique"]


# ---------------------------------------------------------------------------
# Quotas
# ---------------------------------------------------------------------------


def test_les_fenetres_longues_sont_exprimables(regles: ReglesWarmup) -> None:
    """Client : 2 a 3 likes de commentaire par semaine. Le prototype ne savait pas."""
    quota = regles.quotas["likes_commentaire_semaine"]
    assert quota.duree_minutes() == 7 * 24 * 60
    assert regles.quotas["follows_jour"].duree_minutes() == 24 * 60


def test_le_plafond_de_quota_peut_etre_tire(regles: ReglesWarmup) -> None:
    """Un plafond toujours identique est un motif reconnaissable."""
    maximum = regles.quotas["likes_commentaire_semaine"].maximum
    assert not isinstance(maximum, int)


# ---------------------------------------------------------------------------
# Plan de journee
# ---------------------------------------------------------------------------


def test_la_journee_respecte_le_budget_et_le_plancher(regles: ReglesWarmup) -> None:
    """Client : 15 a 25 minutes, reparties, jamais de session minuscule."""
    plan = regles.plans_journee["standard"]
    historique: list[float] = []
    for jour in range(1, 30):
        journee = planifier_journee(
            regles, plan, "standard", Aleatoire(1000 + jour), historique
        )
        historique.append(journee.minutes_totales)
        assert 15 <= journee.minutes_totales <= 25
        assert 2 <= len(journee.sessions) <= 4
        assert all(s.duree_minutes >= 3.0 - 1e-6 for s in journee.sessions)
        total = sum(s.duree_minutes for s in journee.sessions)
        assert abs(total - journee.minutes_totales) < 1e-6


def test_les_sessions_sont_ordonnees_et_espacees(regles: ReglesWarmup) -> None:
    """Client : matin, apres-midi et soir, pas trois fois d'affilee."""
    plan = regles.plans_journee["standard"]
    journee = planifier_journee(regles, plan, "standard", Aleatoire(7), [])
    debuts = [s.debut_minutes for s in journee.sessions]
    assert debuts == sorted(debuts)
    if not journee.placement_relache:
        paires = zip(journee.sessions, journee.sessions[1:], strict=False)
        for precedente, suivante in paires:
            assert suivante.debut_minutes >= precedente.fin_minutes


def test_les_sessions_tombent_dans_leur_creneau(regles: ReglesWarmup) -> None:
    plan = regles.plans_journee["standard"]
    fenetres = {c.nom: (c.debut, c.fin) for c in regles.creneaux_horaires}
    for graine in range(30):
        journee = planifier_journee(regles, plan, "standard", Aleatoire(graine), [])
        for session in journee.sessions:
            debut_creneau, fin_creneau = fenetres[session.creneau]
            minutes_debut = int(debut_creneau[:2]) * 60 + int(debut_creneau[3:])
            minutes_fin = int(fin_creneau[:2]) * 60 + int(fin_creneau[3:])
            assert minutes_debut <= session.debut_minutes <= minutes_fin


def test_la_non_repetition_du_budget_est_appliquee(regles: ReglesWarmup) -> None:
    """Client : jamais 15min, re 15min, re 15min."""
    plan = regles.plans_journee["standard"]
    historique: list[float] = []
    relachements = 0
    for jour in range(1, 40):
        journee = planifier_journee(regles, plan, "standard", Aleatoire(500 + jour), historique)
        if not journee.contrainte_relachee:
            for ancienne in historique[-3:]:
                assert abs(journee.minutes_totales - ancienne) >= 2.0
        else:
            relachements += 1
        historique.append(journee.minutes_totales)
    assert relachements / 39 < 0.15, "contrainte trop serree pour la loi"


def test_le_chronotype_change_la_repartition_horaire(regles: ReglesWarmup) -> None:
    """Un couche-tard doit tomber plus souvent le soir qu'un matinal."""
    plan = regles.plans_journee["standard"]

    def part_du_soir(chronotype: str) -> float:
        total = soir = 0
        for graine in range(120):
            journee = planifier_journee(regles, plan, chronotype, Aleatoire(graine), [])
            for session in journee.sessions:
                total += 1
                soir += session.creneau == "soir"
        return soir / total

    assert part_du_soir("couche_tard") > part_du_soir("matinal")


def test_deux_comptes_ne_font_pas_la_meme_journee(regles: ReglesWarmup) -> None:
    plan = regles.plans_journee["standard"]
    gauche = planifier_journee(regles, plan, "standard", Aleatoire(11), [])
    droite = planifier_journee(regles, plan, "standard", Aleatoire(12), [])
    assert gauche.minutes_totales != droite.minutes_totales


def test_la_journee_est_reproductible(regles: ReglesWarmup) -> None:
    plan = regles.plans_journee["standard"]
    gauche = planifier_journee(regles, plan, "standard", Aleatoire(42), [])
    droite = planifier_journee(regles, plan, "standard", Aleatoire(42), [])
    assert gauche == droite


# ---------------------------------------------------------------------------
# Numeros de ligne
# ---------------------------------------------------------------------------


def test_les_numeros_de_ligne_sont_resolus(brut: dict) -> None:
    """C'est ce qui permet de dire "erreur ligne 47" a qui edite le fichier."""
    ligne = ligne_de(brut, "distributions.minutes_par_jour")
    assert ligne is not None
    assert ligne > 1
    assert ligne_de(brut, "distributions.inexistante") is not None
