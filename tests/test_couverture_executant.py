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
    # T4, enregistrer : joue depuis le 2026-11-15.
    # T5, le fil : joue depuis le chantier F du 2026-11-13.
    # T6, la recherche : jouee depuis le 2026-11-14.
    # T7, les messages et la note : joues depuis le chantier M du 2026-11-16.
    # T8 : l'engagement public, apres accord de Baptiste.
    "suivre_compte": "T8",
    "republier_contenu": "T8",
    "reagir_story": "T8",
    "aimer_commentaire": "T8",
    # Les actions uniques du programme, emises depuis le 2026-11-30 (A1) : leurs
    # ecrans (Edit profile, compte professionnel) restent a relever et a jouer (A2).
    "definir_pseudo": "A2",
    "definir_nom_utilisateur": "A2",
    "passer_en_compte_professionnel": "A2",
    "definir_bio": "A2",
    # T9, les publications : les stories, les stats et le post sont joues depuis le
    # 2026-11-30 (AssistiveTouch ecarte le temps du post), le carrousel depuis le
    # 2026-12-01. Le reel attend une video.
    **{
        f"publier_{type_.value}": "T9"
        for type_ in TypePublication
        if type_
        not in (
            TypePublication.STORY_MODELE,
            TypePublication.STORY_LIFESTYLE,
            TypePublication.POST,
            TypePublication.CARROUSEL,
        )
    },
}


def _ordres_du_moteur(regles: ReglesWarmup) -> set[str]:
    actions = {
        noeud.action
        for activite in regles.activites.values()
        for noeud in noeuds_de(activite)
        if noeud.action is not None
    }
    publications = {f"publier_{type_.value}" for type_ in TypePublication}
    uniques = set(regles.actions_uniques.duree_s) if regles.actions_uniques else set()
    return actions | publications | uniques | {LIBELLE_CONSULTATION}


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
