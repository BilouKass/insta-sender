"""Tests de la couche scenario.

Deux familles. Les tests positifs verifient que le fichier de regles du client
charge et que le programme se resout comme le protocole le decrit. Les tests
negatifs verifient que les erreurs sont attrapees AU CHARGEMENT, ce qui est le
principe numero deux du projet.
"""

from __future__ import annotations

import copy
from collections import Counter
from pathlib import Path

import pytest
from pydantic import ValidationError
from ruamel.yaml import YAML

from insta_sender.comportement.aleatoire import Aleatoire
from insta_sender.compte.etat import HistoriqueQuotas
from insta_sender.scenario.chargeur import (
    charger_regles,
    ligne_de,
    noeuds_de,
    valider_semantique,
)
from insta_sender.scenario.expressions import ErreurExpression, compiler_expression
from insta_sender.scenario.modeles import CategorielleConditionnelle
from insta_sender.scenario.personnalite import (
    AjustementsJour,
    ProfilCompte,
    ajustements_du_jour,
)
from insta_sender.scenario.plan_journee import planifier_journee
from insta_sender.scenario.programme import (
    resoudre_maintien,
    resoudre_programme,
)
from insta_sender.scenario.schema import (
    ErreurRegles,
    Noeud,
    Quota,
    ReglesWarmup,
    TypePublication,
)
from insta_sender.simulation.moteur import CompteurQuotas

NEUTRE = AjustementsJour.neutre()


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


def test_les_prises_de_parole_sur_le_contenu_d_autrui_sont_interdites(
    regles: ReglesWarmup,
) -> None:
    """Client : "ne jamais mettre de commentaire".

    Deux formes qu'Instagram a ajoutees depuis, et qui en sont : le commentaire
    sur une note, et le texte attache a un repost.
    """
    assert "commenter_note_autrui" in regles.interdictions
    assert "republier_avec_texte" in regles.interdictions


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
        assert "sauvegarder_contenu" not in capacites
        assert "republier_contenu" not in capacites
        assert "publier_note" not in capacites
        assert "reagir_story" not in capacites


def test_les_capacites_s_accumulent(regles: ReglesWarmup) -> None:
    """Le jour 5 possede tout ce que le jour 3 possedait, et davantage."""
    resolus = resoudre_programme(regles)
    assert resolus[3].capacites < resolus[5].capacites
    assert "republier_contenu" in resolus[4].capacites
    assert "republier_contenu" not in resolus[3].capacites
    assert "reagir_story" in resolus[5].capacites
    assert "reagir_story" not in resolus[4].capacites


def test_le_jour_quatre_debloque_repost_et_note(regles: ReglesWarmup) -> None:
    """Client : partage de reels au jour 4. Le repost le porte, la note arrive avec lui."""
    resolus = resoudre_programme(regles)
    for capacite in ("republier_contenu", "publier_note"):
        assert capacite in resolus[4].capacites, capacite
        assert capacite not in resolus[3].capacites, capacite
    assert "sauvegarder_contenu" in resolus[3].capacites
    assert {"notes_24h", "notes_semaine", "reposts_jour"} <= resolus[4].quotas_actifs


def test_une_note_ne_contient_pas_de_texte(regles: ReglesWarmup) -> None:
    """V1 : note musicale seulement. Un texte suppose de la generation, hors perimetre."""
    actions = {n.action for n in noeuds_de(regles.activites["publier_note"]) if n.action}
    assert "choisir_musique_suggeree" in actions
    assert not any("texte" in a or "saisir" in a or "ecrire" in a for a in actions)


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
    }
    for action, jour_attendu in attendues.items():
        jours = [n for n, j in resolus.items() if action in j.actions_uniques]
        assert jours == [jour_attendu], f"{action} sur les jours {jours}"


def test_les_stories_a_la_une_sont_epinglees_le_jour_huit_seulement(
    regles: ReglesWarmup,
) -> None:
    """Client, jour 8 : "mise en place des stories a la une".

    Une story a la une est une story publiee puis epinglee sur le profil : les
    deux stories du jour 8, jamais heritees par les jours suivants.
    """
    resolus = resoudre_programme(regles)
    jours = [n for n, j in resolus.items() if j.stories_a_la_une]
    assert jours == [8]
    assert resolus[8].stories_a_la_une == (
        TypePublication.STORY_MODELE,
        TypePublication.STORY_LIFESTYLE,
    )
    assert set(resolus[8].stories_a_la_une) <= set(resolus[8].publications)


def test_les_publications_sont_heritees(regles: ReglesWarmup) -> None:
    """Client : jour 4 exactement la meme chose que le jour 3, donc post compris."""
    resolus = resoudre_programme(regles)
    assert resolus[3].publications == resolus[4].publications == resolus[10].publications
    assert resolus[3].publications == (
        TypePublication.POST,
        TypePublication.STORY_MODELE,
        TypePublication.STORY_LIFESTYLE,
    )


def test_le_premier_reel_s_ajoute_au_jour_onze(regles: ReglesWarmup) -> None:
    """Client : "Jour 11 : Fin de warms up + post du premier reels"."""
    resolus = resoudre_programme(regles)
    assert Counter(resolus[11].publications) == {
        TypePublication.POST: 1,
        TypePublication.STORY_MODELE: 1,
        TypePublication.STORY_LIFESTYLE: 1,
        TypePublication.REEL: 1,
    }
    assert all(TypePublication.REEL not in resolus[n].publications for n in range(11))


def test_neuf_posts_entre_j3_et_j11_et_rien_avant(regles: ReglesWarmup) -> None:
    """Recapitulatif du client : j3 a j11, un post par jour, soit 9 posts."""
    resolus = resoudre_programme(regles)
    posts = Counter(t for jour in resolus.values() for t in jour.publications)
    assert posts[TypePublication.POST] == 9
    assert posts[TypePublication.STORY_MODELE] == posts[TypePublication.STORY_LIFESTYLE] == 9
    assert all(not resolus[n].publications for n in range(3))


def test_le_maintien_publie_un_carrousel_et_un_reel(regles: ReglesWarmup) -> None:
    """Client, 1.3 : "un carrousel + un reels pour commencer", lu par jour."""
    assert regles.maintien is not None
    maintien = resoudre_maintien(resoudre_programme(regles), regles.maintien)
    assert maintien.publications == (TypePublication.REEL, TypePublication.CARROUSEL)
    assert not maintien.stories_a_la_une


def test_une_story_a_la_une_sans_story_du_jour_est_refusee(brut: dict) -> None:
    donnees = copy.deepcopy(brut)
    jour_deux = next(j for j in donnees["programme"] if j["jour"] == 2)
    jour_deux["stories_a_la_une"] = {"story_modele": 1}
    erreurs = _valider(donnees)
    assert any("publiee(s) ce jour-la" in e for e in erreurs), erreurs


def test_on_n_epingle_pas_plus_de_stories_qu_on_n_en_publie(brut: dict) -> None:
    """Un nombre, plus un type : deux stories modele a epingler pour une seule publiee."""
    donnees = copy.deepcopy(brut)
    jour_huit = next(j for j in donnees["programme"] if j["jour"] == 8)
    jour_huit["stories_a_la_une"] = {"story_modele": 2}
    erreurs = _valider(donnees)
    assert any("2 story(s) a la une" in e for e in erreurs), erreurs


def test_seul_un_type_epinglable_s_epingle_a_la_une(brut: dict) -> None:
    donnees = copy.deepcopy(brut)
    jour_huit = next(j for j in donnees["programme"] if j["jour"] == 8)
    jour_huit["stories_a_la_une"] = {"post": 1}
    erreurs = _valider(donnees)
    assert any("n'est pas epinglable" in e for e in erreurs), erreurs


def test_un_type_publie_mais_non_declare_est_refuse(brut: dict) -> None:
    """Tout ce qui distingue un type vit dans publication.types : il doit y etre."""
    donnees = copy.deepcopy(brut)
    del donnees["publication"]["types"]["carrousel"]
    erreurs = _valider(donnees)
    assert any("type publie mais non declare 'carrousel'" in e for e in erreurs), erreurs


def test_un_cycle_dans_precede_est_refuse(brut: dict) -> None:
    donnees = copy.deepcopy(brut)
    donnees["publication"]["types"]["story_modele"]["precede"] = ["post"]
    erreurs = _valider(donnees)
    assert any("precede forme un cycle" in e for e in erreurs), erreurs


def test_un_maintien_sans_publications_declarees_est_refuse(brut: dict) -> None:
    """Oublier la cle ne doit pas faire publier rien en silence : {} le dit explicitement."""
    donnees = copy.deepcopy(brut)
    del donnees["maintien"]["publications"]
    erreurs = _valider(donnees)
    assert any("maintien : publications non declarees" in e for e in erreurs), erreurs
    donnees["maintien"]["publications"] = {}
    assert not _valider(donnees)


def test_un_profil_peut_changer_un_jour_du_programme(tmp_path: Path, brut: dict) -> None:
    """`programme.8.x` vise le jour 8, pas la position 8 de la liste.

    Un ajout au jour 9 est herite par le jour 10, comme une capacite ajoutee.
    """
    donnees = copy.deepcopy(brut)
    donnees["profils"]["sans_une"] = {
        "surcharges": {
            "programme.8.stories_a_la_une": {"story_modele": 1},
            "programme.9.publications_ajoutees": {"reel": 1},
        }
    }
    chemin = tmp_path / "regles.yaml"
    YAML(typ="rt").dump(donnees, chemin)
    resolus = resoudre_programme(charger_regles(chemin, profil="sans_une"))
    assert resolus[8].stories_a_la_une == (TypePublication.STORY_MODELE,)
    assert TypePublication.REEL in resolus[9].publications
    assert TypePublication.REEL in resolus[10].publications
    assert TypePublication.REEL not in resolus[8].publications


def test_une_surcharge_vers_un_chemin_faux_nomme_le_profil(tmp_path: Path, brut: dict) -> None:
    donnees = copy.deepcopy(brut)
    donnees["profils"]["faux"] = {"surcharges": {"programme.42.publications": {}}}
    chemin = tmp_path / "regles.yaml"
    YAML(typ="rt").dump(donnees, chemin)
    with pytest.raises(ErreurRegles, match=r"profil 'faux' : chemin programme\.42"):
        charger_regles(chemin, profil="faux")


def test_un_type_de_publication_inconnu_est_refuse(brut: dict) -> None:
    donnees = copy.deepcopy(brut)
    jour_trois = next(j for j in donnees["programme"] if j["jour"] == 3)
    jour_trois["publications"] = {"post_du_jour": 1}
    with pytest.raises(ValidationError):
        ReglesWarmup.model_validate(donnees)


def test_la_disjonction_des_medias_a_disparu(brut: dict) -> None:
    """La reutilisation des sources vit dans publication.sources, plus dans les contraintes."""
    donnees = copy.deepcopy(brut)
    donnees["contraintes"]["decorrelation_flotte"].append(
        {"cle": "media_publie", "mode": "disjoint", "fenetre_jours": 30}
    )
    erreurs = _valider(donnees)
    assert any("media_publie" in e for e in erreurs), erreurs


def test_le_jour_onze_marque_la_fin(regles: ReglesWarmup) -> None:
    assert resoudre_programme(regles)[11].marque_fin_warmup is True


def test_le_maintien_retire_les_capacites_annoncees(regles: ReglesWarmup) -> None:
    """Client : apres le warmup, arreter partage de reels et commentaires de stories."""
    resolus = resoudre_programme(regles)
    assert regles.maintien is not None
    maintien = resoudre_maintien(resolus, regles.maintien)
    assert "republier_contenu" not in maintien.capacites
    assert "reagir_story" not in maintien.capacites
    assert "aimer_contenu" in maintien.capacites
    assert "publier_note" in maintien.capacites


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
    donnees["rupture"]["ancrage_week_end"]["samedi"] = 0.99
    erreurs = _valider(donnees)
    assert any("somme des poids" in e for e in erreurs), erreurs
    assert any("ligne" in e for e in erreurs), "le numero de ligne doit etre indique"


def test_un_trait_sur_un_facteur_inconnu_est_refuse(brut: dict) -> None:
    donnees = copy.deepcopy(brut)
    donnees["personnalite"]["traits"]["curiosite"]["facteurs"] = {"charisme": 0.5}
    erreurs = _valider(donnees)
    assert any("facteur inconnu 'charisme'" in e for e in erreurs), erreurs


def test_un_trait_vers_un_modele_inconnu_est_refuse(brut: dict) -> None:
    donnees = copy.deepcopy(brut)
    donnees["personnalite"]["traits"]["curiosite"]["cible"]["modeles"] = ["p_inexistant"]
    erreurs = _valider(donnees)
    assert any("modele de probabilite inconnu 'p_inexistant'" in e for e in erreurs), erreurs


def test_une_sensibilite_a_un_trait_inconnu_est_refusee(brut: dict) -> None:
    """Une branche qui cite un trait absent ne pencherait jamais, en silence."""
    donnees = copy.deepcopy(brut)
    branches = donnees["activites"]["visionner_reel"]["corps"]["sequence"][1]["choix_pondere"][
        "branches"
    ]
    branches[0]["sensibilites"] = {"flegme": -0.5}
    erreurs = _valider(donnees)
    assert any("trait inconnu 'flegme'" in e for e in erreurs), erreurs

    donnees = copy.deepcopy(brut)
    donnees["plans_journee"]["standard"]["enchainement"]["sensibilites"]["parcourir_fil"] = {
        "flegme": 1.0
    }
    erreurs = _valider(donnees)
    assert any("trait inconnu 'flegme'" in e for e in erreurs), erreurs


def test_une_rupture_vers_un_trait_inconnu_est_refusee(brut: dict) -> None:
    donnees = copy.deepcopy(brut)
    donnees["rupture"]["decalages_traits"] = {"flegme": 1.0}
    erreurs = _valider(donnees)
    assert any("rupture.decalages_traits : trait inconnu 'flegme'" in e for e in erreurs)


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
    with pytest.raises(ValidationError, match="exactement une forme"):
        Noeud(action="aimer_contenu", sous_activite="explorer_profil")


def test_une_garde_avec_variable_inconnue_est_refusee() -> None:
    with pytest.raises(ErreurExpression, match="variable inconnue"):
        compiler_expression("temps_visionage_s >= 15")


def test_une_garde_avec_construction_interdite_est_refusee() -> None:
    with pytest.raises(ErreurExpression):
        compiler_expression("__import__('os').system('ls')")


def test_une_variable_jamais_alimentee_est_refusee() -> None:
    """Revue du 2026-09-15 : le registre listait des variables que rien n'alimente.

    Une garde qui en citait une passait le chargement, puis valait faux a jamais.
    """
    with pytest.raises(ErreurExpression, match="variable inconnue"):
        compiler_expression("bio_lue et non deja_abonne")


def test_une_action_interdite_ne_peut_pas_etre_debloquee_le_meme_jour(brut: dict) -> None:
    """Client, jour 0 : "ne pas mettre de pp, suivre personne"."""
    donnees = copy.deepcopy(brut)
    jour_zero = next(j for j in donnees["programme"] if j["jour"] == 0)
    jour_zero["capacites"] = ["suivre_compte"]
    erreurs = _valider(donnees)
    assert any("a la fois interdit et debloque" in e for e in erreurs), erreurs


def test_un_bras_de_variante_inconnu_est_refuse(chemin_regles: Path) -> None:
    """Une variante mal nommee doit echouer clairement, pas en StopIteration."""
    with pytest.raises(ErreurRegles, match="variante inconnu"):
        charger_regles(chemin_regles, variante="bras_fantome")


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


def test_le_like_n_est_jamais_certain(regles: ReglesWarmup) -> None:
    """Meme le contenu le plus interessant n'est pas aime a coup sur.

    Revu le 2026-09-15 : la cible est passee de "rare" a 20 a 30 % des reels. La
    borne reste, parce qu'un compte qui aime systematiquement ce qu'il revisionne
    est aussi reconnaissable qu'un compte qui n'aime rien.
    """
    modele = regles.modeles_probabilite["p_aimer_contenu"]
    maximum = modele.evaluer(
        {
            "temps_visionnage_s": 300,
            "ratio_visionnage": 5,
            "video_bouclee": 1,
            "profil_ouvert": 1,
            "contenu_dans_niche": 1,
            "jour_protocole": 30,
        }
    )
    assert maximum <= 0.85


def test_ouvrir_le_profil_augmente_la_probabilite_de_like(regles: ReglesWarmup) -> None:
    """Baptiste : un like est plus probable sur un contenu dont on va verifier le profil."""
    modele = regles.modeles_probabilite["p_aimer_contenu"]
    base = {"temps_visionnage_s": 9, "ratio_visionnage": 0.9, "jour_protocole": 9}
    assert modele.evaluer({**base, "profil_ouvert": 1}) > 1.5 * modele.evaluer(base)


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
    assert quota.en_jours() == 7
    assert regles.quotas["follows_jour"].en_jours() == 1
    assert regles.quotas["notes_24h"].en_jours() is None


def test_une_fenetre_nulle_est_refusee() -> None:
    """Une fenetre de zero jour bloquerait tout, ou rien, selon l'arrondi."""
    with pytest.raises(ValidationError):
        Quota.model_validate({"fenetre": "0d", "maximum": 1})


def test_le_plafond_de_quota_peut_etre_tire(regles: ReglesWarmup) -> None:
    """Un plafond toujours identique est un motif reconnaissable."""
    maximum = regles.quotas["likes_commentaire_semaine"].maximum
    assert not isinstance(maximum, int)


def _compteur(regles: ReglesWarmup, jour: int, historique: HistoriqueQuotas) -> CompteurQuotas:
    """Un compteur du jour demande, rattache a l'historique du compte."""
    return CompteurQuotas(regles, Aleatoire(1000 + jour), jour=jour, historique=historique)


def _historique() -> HistoriqueQuotas:
    """L'historique de quotas d'un compte fictif."""
    return HistoriqueQuotas(Aleatoire(7))


def test_un_quota_hebdomadaire_survit_au_changement_de_jour(regles: ReglesWarmup) -> None:
    """Sans historique, "trois notes par semaine" repartait de zero chaque matin."""
    historique = _historique()
    historique.plafonds[("notes_semaine", 0)] = 3
    historique.plafonds[("notes_semaine", 1)] = 3
    for jour in (4, 5, 6):
        _compteur(regles, jour, historique).consommer("notes_semaine")
    assert _compteur(regles, 7, historique).sature("notes_semaine")
    assert _compteur(regles, 10, historique).sature("notes_semaine")


def test_la_fenetre_hebdomadaire_est_glissante(regles: ReglesWarmup) -> None:
    """Trois notes les jours 4, 5 et 6 liberent une place le jour 11, pas avant."""
    historique = _historique()
    historique.plafonds[("notes_semaine", 0)] = 3
    historique.plafonds[("notes_semaine", 1)] = 3
    for jour in (4, 5, 6):
        _compteur(regles, jour, historique).consommer("notes_semaine")
    assert _compteur(regles, 10, historique).restant("notes_semaine") == 0
    assert _compteur(regles, 11, historique).restant("notes_semaine") == 1
    assert _compteur(regles, 13, historique).restant("notes_semaine") == 3


def test_le_plafond_hebdomadaire_est_tire_une_fois_par_semaine(regles: ReglesWarmup) -> None:
    """Retire chaque jour, le plafond finirait par tomber sur sa valeur la plus haute."""
    historique = _historique()
    plafonds = {
        _compteur(regles, jour, historique).plafond("notes_semaine") for jour in range(7, 14)
    }
    assert len(plafonds) == 1
    assert len(historique.plafonds) == 1


def test_le_plafond_ne_depend_pas_du_jour_qui_le_demande(regles: ReglesWarmup) -> None:
    """Revue du 2026-09-15 : un simple affichage des plafonds changeait la simulation.

    Le plafond d'une semaine etait tire avec l'aleatoire du premier jour qui le
    demandait. Deux comptes identiques, l'un interroge en debut de semaine et
    l'autre en fin, doivent pourtant avoir les memes plafonds.
    """
    tot, tard = _historique(), _historique()
    for semaine in range(1, 30):
        debut = _compteur(regles, 7 * semaine, tot).plafond("notes_semaine")
        fin = _compteur(regles, 7 * semaine + 6, tard).plafond("notes_semaine")
        assert debut == fin, f"semaine {semaine}"


def test_un_quota_quotidien_ne_passe_pas_au_lendemain(regles: ReglesWarmup) -> None:
    """Une fenetre "1d" est la journee du compte : le lendemain repart a zero."""
    historique = _historique()
    veille = _compteur(regles, 5, historique)
    for _ in range(veille.plafond("sauvegardes_jour")):
        veille.consommer("sauvegardes_jour", minute=20 * 60)
    assert veille.sature("sauvegardes_jour")
    assert not _compteur(regles, 6, historique).sature("sauvegardes_jour", minute=8 * 60)


def test_une_fenetre_en_heures_se_compte_a_la_minute(regles: ReglesWarmup) -> None:
    """Revue du 2026-09-15 : une note du soir doit encore bloquer le lendemain matin."""
    historique = _historique()
    _compteur(regles, 5, historique).consommer("notes_24h", minute=21 * 60)
    lendemain = _compteur(regles, 6, historique)
    assert lendemain.sature("notes_24h", minute=8 * 60)
    assert not lendemain.sature("notes_24h", minute=21 * 60 + 1)


# ---------------------------------------------------------------------------
# Structure des actions d'interet
# ---------------------------------------------------------------------------

_GARDE_PASSE_VITE = (
    "temps_visionnage_s >= 3 et (ratio_visionnage >= 0.5 ou temps_visionnage_s >= 10)"
)
_QUOTA_PAR_ACTION = {
    "aimer_contenu": "likes_jour",
    "sauvegarder_contenu": "sauvegardes_jour",
    "republier_contenu": "reposts_jour",
}


def test_chaque_action_d_interet_porte_sa_garde_son_quota_et_sa_capacite(
    regles: ReglesWarmup,
) -> None:
    """Garantie structurelle, en plus de la mesure par simulation.

    Revue du 2026-09-15 : la garde du like apres un retour arriere pouvait etre
    retiree sans qu'aucune simulation ne le voie, parce que ce noeud agit
    rarement sur un contenu survole. Idem pour le quota de likes, jamais atteint.
    """
    trouves: Counter[str] = Counter()
    for nom, activite in regles.activites.items():
        for noeud in noeuds_de(activite):
            if noeud.action not in _QUOTA_PAR_ACTION:
                continue
            trouves[noeud.action] += 1
            lieu = f"{nom} : {noeud.action}"
            assert noeud.si == _GARDE_PASSE_VITE, lieu
            assert _QUOTA_PAR_ACTION[noeud.action] in noeud.quotas, lieu
            assert noeud.requiert_capacite == noeud.action, lieu
    assert trouves["aimer_contenu"] >= 3
    assert trouves["sauvegarder_contenu"] >= 2
    assert trouves["republier_contenu"] >= 2


def test_la_note_est_bornee_par_ses_deux_quotas(regles: ReglesWarmup) -> None:
    """L'entree dans l'editeur ET le partage portent la capacite et les deux quotas.

    Sur l'entree seule, un editeur pourrait s'ouvrir puis etre abandonne. Sur le
    partage seul, le quota hebdomadaire pourrait etre detache sans qu'aucune
    simulation ne le voie, le volume naturel restant sous le plafond.
    """
    entree = next(
        n for n in noeuds_de(regles.activites["consulter_messages"]) if n.sous_activite
    )
    partage = next(
        n for n in noeuds_de(regles.activites["publier_note"]) if n.action == "partager_note"
    )
    for noeud in (entree, partage):
        assert noeud.requiert_capacite == "publier_note"
        assert {"notes_24h", "notes_semaine"} <= set(noeud.quotas)


def test_on_ne_suit_jamais_un_compte_deja_suivi(regles: ReglesWarmup) -> None:
    """Suivre un compte deja suivi le desabonnerait : c'est le meme bouton.

    Le delai entre deux abonnements, demande par le client, est verifie au meme
    endroit : son effet est mesure dans test_conformite_protocole.
    """
    suivis = [
        noeud
        for activite in regles.activites.values()
        for noeud in noeuds_de(activite)
        if noeud.action == "suivre_compte"
    ]
    assert suivis
    for noeud in suivis:
        assert noeud.si is not None
        assert "non deja_abonne" in noeud.si
        assert noeud.delai_depuis_precedent_min is not None


# ---------------------------------------------------------------------------
# Plan de journee
# ---------------------------------------------------------------------------


def test_la_journee_respecte_le_budget_et_le_plancher(regles: ReglesWarmup) -> None:
    """Client : 15 a 25 minutes, reparties, jamais de session minuscule."""
    plan = regles.plans_journee["standard"]
    historique: list[float] = []
    for jour in range(1, 30):
        journee = planifier_journee(regles, plan, NEUTRE, Aleatoire(1000 + jour), historique)
        historique.append(journee.minutes_totales)
        assert 15 <= journee.minutes_totales <= 25
        assert 2 <= len(journee.sessions) <= 4
        assert all(s.duree_minutes >= 3.0 - 1e-6 for s in journee.sessions)
        total = sum(s.duree_minutes for s in journee.sessions)
        assert abs(total - journee.minutes_totales) < 1e-6


def test_les_sessions_sont_ordonnees_et_espacees(regles: ReglesWarmup) -> None:
    """Client : matin, apres-midi et soir, pas trois fois d'affilee."""
    plan = regles.plans_journee["standard"]
    journee = planifier_journee(regles, plan, NEUTRE, Aleatoire(7), [])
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
        journee = planifier_journee(regles, plan, NEUTRE, Aleatoire(graine), [])
        for session in journee.sessions:
            debut_creneau, fin_creneau = fenetres[session.creneau]
            minutes_debut = int(debut_creneau[:2]) * 60 + int(debut_creneau[3:])
            minutes_fin = int(fin_creneau[:2]) * 60 + int(fin_creneau[3:])
            assert minutes_debut <= session.debut_minutes <= minutes_fin


def test_la_non_repetition_du_budget_est_appliquee(regles: ReglesWarmup) -> None:
    """Client : jamais 15min, re 15min, re 15min.

    Lu comme : trois budgets consecutifs ne tiennent jamais tous dans une minute.
    """
    plan = regles.plans_journee["standard"]
    historique: list[float] = []
    relachements = 0
    for jour in range(1, 40):
        journee = planifier_journee(regles, plan, NEUTRE, Aleatoire(500 + jour), historique)
        if journee.contrainte_relachee:
            relachements += 1
        elif len(historique) >= 2:
            trio = [journee.minutes_totales, *historique[-2:]]
            assert max(trio) - min(trio) >= 1.0, trio
        historique.append(journee.minutes_totales)
    assert relachements / 39 < 0.05, "contrainte trop serree pour la loi"


def _profil_pour(regles: ReglesWarmup, **bruits: float) -> ProfilCompte:
    """Un profil aux facteurs nuls, dont seuls les bruits cites sont non nuls."""
    return ProfilCompte(
        facteurs=dict.fromkeys(regles.personnalite.facteurs, 0.0),
        bruits=bruits,
        jour_rupture=(),
        version_regles=regles.meta.version,
    )


def test_l_heure_de_pointe_change_la_repartition_horaire(regles: ReglesWarmup) -> None:
    """Un couche-tard doit tomber plus souvent le soir qu'un matinal.

    L'heure de pointe est continue : +2 penche vers le soir, -2 vers le matin.
    """
    plan = regles.plans_journee["standard"]

    def part_du_soir(heure_de_pointe: float) -> float:
        profil = _profil_pour(regles, heure_de_pointe=heure_de_pointe)
        ajustements = ajustements_du_jour(regles, profil, {})
        total = soir = 0
        for graine in range(120):
            journee = planifier_journee(regles, plan, ajustements, Aleatoire(graine), [])
            for session in journee.sessions:
                total += 1
                soir += session.creneau == "soir"
        return soir / total

    assert part_du_soir(2.0) > part_du_soir(0.0) > part_du_soir(-2.0)


def test_l_assiduite_deplace_le_budget_sans_sortir_des_bornes(regles: ReglesWarmup) -> None:
    """Un compte assidu passe plus de temps, jamais plus de 25 minutes un jour ordinaire."""
    plan = regles.plans_journee["standard"]

    def budget_moyen(assiduite: float) -> float:
        ajustements = ajustements_du_jour(regles, _profil_pour(regles, assiduite=assiduite), {})
        budgets = [
            planifier_journee(regles, plan, ajustements, Aleatoire(g), []).minutes_totales
            for g in range(150)
        ]
        assert all(15 <= b <= 25 for b in budgets)
        return sum(budgets) / len(budgets)

    assert budget_moyen(2.0) > budget_moyen(0.0) + 1.5
    assert budget_moyen(-2.0) < budget_moyen(0.0) - 1.5


def test_la_journee_est_reproductible(regles: ReglesWarmup) -> None:
    plan = regles.plans_journee["standard"]
    gauche = planifier_journee(regles, plan, NEUTRE, Aleatoire(42), [])
    droite = planifier_journee(regles, plan, NEUTRE, Aleatoire(42), [])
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
