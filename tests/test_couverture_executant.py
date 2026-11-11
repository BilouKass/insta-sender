"""Couverture de l'executant reel : chaque ordre du moteur est joue, ou attendu a une date.

Le moteur emet les actions des arbres du fichier de regles, les publications
(`publier_<type>`) et la consultation des stats. L'executant reel ne les joue pas
toutes ; celles qu'il refuse sont listees ici avec la tranche qui doit les apporter.
Le test echoue dans les deux sens : une action nouvelle des regles que personne ne
joue ni n'attend, et une action listee comme manquante que l'executant joue deja.
Plan du 2026-11-11 : T0 contrat de noms, T1 branchement, puis T2 a T9.
"""

from __future__ import annotations

from insta_sender.action.reel import ExecutantReel
from insta_sender.scenario.chargeur import noeuds_de
from insta_sender.scenario.schema import ReglesWarmup, TypePublication
from insta_sender.simulation.moteur import LIBELLE_CONSULTATION
from insta_sender.transport.profils import CAPACITES_ALIREMOTE, MODELE_COUT_ALIREMOTE
from insta_sender.transport.rejeu import AppareilRejeu

NON_SUPPORTEES: dict[str, str] = {
    # T1 : l'entree de l'onglet Reels.
    "aller_onglet_reels": "T1",
    # T2 : les Reels complets et la pile d'ecrans.
    "scroller_reel_precedent": "T2",
    "repasser_reel_deja_vu": "T2",
    "ouvrir_profil_auteur": "T2",
    "revenir_en_arriere": "T2",
    # T3 : le profil en lecture.
    "regarder_stories_a_la_une": "T3",
    "parcourir_posts_recents": "T3",
    "consulter_abonnements": "T3",
    # T4 : enregistrer, prive.
    "sauvegarder_contenu": "T4",
    # T5 : le fil.
    "aller_onglet_fil": "T5",
    "afficher_photo": "T5",
    "regarder_photo": "T5",
    "afficher_carrousel": "T5",
    "regarder_slide_carrousel": "T5",
    "charger_video": "T5",
    "regarder_video": "T5",
    "scroller_fil_suivant": "T5",
    # T6 : la recherche.
    "aller_onglet_recherche": "T6",
    "saisir_terme_recherche": "T6",
    "parcourir_resultats": "T6",
    "ouvrir_reel_depuis_resultats": "T6",
    # T7 : les messages et la note.
    "aller_onglet_messages": "T7",
    "parcourir_notes": "T7",
    "ouvrir_creation_note": "T7",
    "ouvrir_selecteur_musique": "T7",
    "ecouter_extrait_suggere": "T7",
    "choisir_musique_suggeree": "T7",
    "partager_note": "T7",
    # T8 : l'engagement public, apres accord de Baptiste.
    "suivre_compte": "T8",
    "republier_contenu": "T8",
    "reagir_story": "T8",
    "aimer_commentaire": "T8",
    # T9 : les publications et les stats.
    **{f"publier_{type_.value}": "T9" for type_ in TypePublication},
    LIBELLE_CONSULTATION: "T9",
}


def _ordres_du_moteur(regles: ReglesWarmup) -> set[str]:
    actions = {
        noeud.action
        for activite in regles.activites.values()
        for noeud in noeuds_de(activite)
        if noeud.action is not None
    }
    publications = {f"publier_{type_.value}" for type_ in TypePublication}
    return actions | publications | {LIBELLE_CONSULTATION}


def _supportees() -> frozenset[str]:
    appareil = AppareilRejeu("rejeu-01", CAPACITES_ALIREMOTE, MODELE_COUT_ALIREMOTE)
    return ExecutantReel(appareil).actions_supportees


def test_chaque_ordre_du_moteur_est_joue_ou_attendu(regles: ReglesWarmup) -> None:
    orphelins = _ordres_du_moteur(regles) - _supportees() - set(NON_SUPPORTEES)
    assert not orphelins, f"ni jouees ni attendues : {sorted(orphelins)}"


def test_une_action_jouee_ne_reste_pas_dans_les_manquantes() -> None:
    perimees = _supportees() & set(NON_SUPPORTEES)
    assert not perimees, f"jouees, a retirer de NON_SUPPORTEES : {sorted(perimees)}"


def test_l_executant_ne_joue_que_des_ordres_du_moteur(regles: ReglesWarmup) -> None:
    inconnues = _supportees() - _ordres_du_moteur(regles)
    assert not inconnues, f"jouees mais jamais emises : {sorted(inconnues)}"


def test_les_manquantes_sont_toutes_des_ordres_du_moteur(regles: ReglesWarmup) -> None:
    fantomes = set(NON_SUPPORTEES) - _ordres_du_moteur(regles)
    assert not fantomes, f"listees mais jamais emises : {sorted(fantomes)}"
