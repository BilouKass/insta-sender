"""Les actions uniques du programme : pseudo, nom d'utilisateur, compte pro, bio.

Decide avec Baptiste le 2026-11-30 : `enregistrer_compte` est fait hors de l'outil ;
une action due tombe au hasard parmi les sessions du jour, jamais au tout debut ni a
la toute fin d'une session ; ratee, elle est retentee le lendemain, et journalisee.
"""

from __future__ import annotations

import copy
from collections import Counter
from datetime import date, timedelta
from pathlib import Path

import pytest

from insta_sender.action.executant import DemandeAction, IssueAction, ResultatAction
from insta_sender.action.simule import ExecutantSimule
from insta_sender.comportement.aleatoire import Aleatoire
from insta_sender.compte.etat import EtatCompte, nouvel_etat
from insta_sender.persistance.depot import DepotFichiers
from insta_sender.persistance.sqlite import DepotSqlite
from insta_sender.scenario.actions_uniques import (
    dues,
    faites_avant,
    placer_actions_uniques,
)
from insta_sender.scenario.chargeur import regles_depuis_donnees
from insta_sender.scenario.plan_journee import JourPlanifie, SessionPlanifiee
from insta_sender.scenario.programme import resoudre_programme
from insta_sender.scenario.schema import ErreurRegles, ReglesWarmup
from insta_sender.simulation.moteur import ACTIVITE_ACTION_UNIQUE, Issue
from insta_sender.simulation.parcours import JourneeSimulee, derouler_journee

DEBUT = date(2026, 12, 1)
EMISES = ("definir_pseudo", "definir_nom_utilisateur", "passer_en_compte_professionnel")


def _derouler(
    regles: ReglesWarmup, etat: EtatCompte, jours: range, executant: object = None
) -> list[JourneeSimulee]:
    return [
        derouler_journee(
            regles,
            etat,
            numero,
            DEBUT + timedelta(days=numero),
            executant=executant,  # type: ignore[arg-type]
        )
        for numero in jours
    ]


def _uniques(journee: JourneeSimulee) -> list[tuple[str, Issue]]:
    return [
        (e.libelle, e.issue)
        for s in journee.sessions
        for e in s.journal
        if e.activite == ACTIVITE_ACTION_UNIQUE
    ]


# -- ce qui est du ---------------------------------------------------------------


def test_le_compte_neuf_a_deja_fait_ce_qui_est_hors_de_l_outil(regles: ReglesWarmup) -> None:
    assert nouvel_etat(regles, "neuf").actions_uniques_faites == ["enregistrer_compte"]


def test_chaque_jour_doit_ce_que_le_programme_date(regles: ReglesWarmup) -> None:
    resolus = resoudre_programme(regles)
    faites = ["enregistrer_compte"]
    assert dues(regles, resolus, 0, faites) == []
    assert dues(regles, resolus, 1, faites) == ["definir_pseudo", "definir_nom_utilisateur"]
    assert dues(regles, resolus, 2, [*faites, "definir_pseudo", "definir_nom_utilisateur"]) == [
        "passer_en_compte_professionnel"
    ]
    # Un pseudo rate a J1 est encore du a J2, avant le passage en pro.
    assert dues(regles, resolus, 2, faites) == [
        "definir_pseudo",
        "definir_nom_utilisateur",
        "passer_en_compte_professionnel",
    ]


def test_un_etat_ancien_ne_refait_rien_du_passe(regles: ReglesWarmup) -> None:
    resolus = resoudre_programme(regles)
    avancee = faites_avant(regles, resolus, 37)
    assert set(avancee) >= {*EMISES, "definir_bio", "enregistrer_compte"}
    assert dues(regles, resolus, 37, avancee) == []
    # Au jour 2, ce qui etait du avant (J0, J1) est repute fait, pas le jour meme.
    assert dues(regles, resolus, 2, faites_avant(regles, resolus, 2)) == [
        "passer_en_compte_professionnel"
    ]


# -- ou elles tombent --------------------------------------------------------------


def _plan(*durees: float) -> JourPlanifie:
    sessions, debut = [], 420.0
    for index, duree in enumerate(durees):
        sessions.append(SessionPlanifiee(index, "matin", debut, duree))
        debut += duree + 120
    return JourPlanifie(sum(durees), tuple(sessions), False, False)


def test_une_action_tombe_loin_du_debut_et_de_la_fin_de_sa_session(
    regles: ReglesWarmup,
) -> None:
    plan = _plan(8.0, 12.0, 9.0)
    sessions_tirees: Counter[int] = Counter()
    for graine in range(200):
        (prevue,) = placer_actions_uniques(
            regles, plan, ["definir_bio"], Aleatoire(graine).derive("actions_uniques")
        )
        session = plan.sessions[prevue.session]
        sessions_tirees[prevue.session] += 1
        assert prevue.minute_visee >= session.debut_minutes + prevue.avant_min
        assert (
            prevue.minute_visee + prevue.duree_s / 60 + prevue.apres_min
            <= session.fin_minutes + 1e-9
        )
        assert prevue.avant_min >= 2.0 and prevue.apres_min >= 1.0
    assert set(sessions_tirees) == {0, 1, 2}  # au hasard parmi les sessions du jour


def test_le_placement_ne_depend_que_de_l_aleatoire_du_jour(regles: ReglesWarmup) -> None:
    plan = _plan(8.0, 12.0)
    une = placer_actions_uniques(regles, plan, list(EMISES), Aleatoire(7).derive("u"))
    autre = placer_actions_uniques(regles, plan, list(EMISES), Aleatoire(7).derive("u"))
    assert une == autre


def test_une_journee_trop_courte_garde_l_action_dans_la_plus_longue(
    regles: ReglesWarmup,
) -> None:
    (prevue,) = placer_actions_uniques(
        regles, _plan(2.0, 3.0), ["definir_bio"], Aleatoire(1).derive("u")
    )
    assert prevue.session == 1


# -- en simulation --------------------------------------------------------------------


@pytest.mark.parametrize("compte", ["unique_a", "unique_b", "unique_c"])
def test_chaque_action_part_une_fois_le_jour_prevu_jamais_en_bord_de_session(
    regles: ReglesWarmup, compte: str
) -> None:
    etat = nouvel_etat(regles, compte)
    journees = _derouler(regles, etat, range(0, 9))
    par_jour = {j.jour.jour: [libelle for libelle, _ in _uniques(j)] for j in journees}
    assert par_jour[0] == []
    assert sorted(par_jour[1]) == ["definir_nom_utilisateur", "definir_pseudo"]
    assert par_jour[2] == ["passer_en_compte_professionnel"]
    assert par_jour[6] == ["definir_bio"]
    assert sum(len(v) for v in par_jour.values()) == 4
    assert "enregistrer_compte" not in str(par_jour)
    for journee in journees:
        for session in journee.sessions:
            journal = session.journal
            for rang, evenement in enumerate(journal):
                if evenement.activite == ACTIVITE_ACTION_UNIQUE:
                    assert rang > 0 and rang < len(journal) - 1  # jamais en bord
                    assert any(
                        e.activite != ACTIVITE_ACTION_UNIQUE for e in journal[rang + 1 :]
                    )
    assert set(etat.actions_uniques_faites or []) == {
        *EMISES,
        "definir_bio",
        "enregistrer_compte",
    }


class PseudoRateUneFois(ExecutantSimule):
    """Le simulateur, sauf `definir_pseudo` qui echoue la premiere fois."""

    def __init__(self) -> None:
        self.tentatives = 0

    def executer(self, demande: DemandeAction) -> ResultatAction:
        if demande.nom == "definir_pseudo":
            self.tentatives += 1
            if self.tentatives == 1:
                return ResultatAction(IssueAction.ECHOUEE, 3.0, "non supportee")
        return super().executer(demande)


def test_une_action_ratee_est_journalisee_puis_retentee_le_lendemain(
    regles: ReglesWarmup,
) -> None:
    etat = nouvel_etat(regles, "rate_une_fois")
    executant = PseudoRateUneFois()
    _j0, j1, j2, j3 = _derouler(regles, etat, range(0, 4), executant)
    assert ("definir_pseudo", Issue.ECHOUEE) in _uniques(j1)
    assert ("definir_nom_utilisateur", Issue.FAITE) in _uniques(j1)
    assert sorted(_uniques(j2)) == [
        ("definir_pseudo", Issue.FAITE),
        ("passer_en_compte_professionnel", Issue.FAITE),
    ]
    assert _uniques(j3) == []
    assert executant.tentatives == 2


def test_un_compte_enregistre_avant_ne_se_voit_rien_redemander(regles: ReglesWarmup) -> None:
    ancien = nouvel_etat(regles, "ancien").vers_dict()
    del ancien["actions_uniques_faites"]
    etat = EtatCompte.depuis_dict(ancien)
    assert etat.actions_uniques_faites is None
    (journee,) = _derouler(regles, etat, range(37, 38))
    assert _uniques(journee) == []
    assert "definir_pseudo" in (etat.actions_uniques_faites or [])


def test_sans_section_aucune_action_unique_n_est_emise(brut: dict) -> None:
    donnees = copy.deepcopy(brut)
    del donnees["actions_uniques"]
    sans = regles_depuis_donnees(donnees)
    etat = nouvel_etat(sans, "sans_section")
    assert etat.actions_uniques_faites == []
    assert all(_uniques(j) == [] for j in _derouler(sans, etat, range(0, 3)))


# -- persistance et regles ------------------------------------------------------------


@pytest.mark.parametrize("faites", [None, [], ["enregistrer_compte", "definir_pseudo"]])
def test_les_actions_faites_survivent_au_depot(
    regles: ReglesWarmup, tmp_path: Path, faites: list[str] | None
) -> None:
    etat = nouvel_etat(regles, "persiste")
    etat.actions_uniques_faites = faites
    for depot in (DepotFichiers(tmp_path / "json"), DepotSqlite(tmp_path / "base.sqlite")):
        depot.enregistrer(etat)
        relu = depot.charger("persiste")
        assert relu is not None and relu.actions_uniques_faites == faites


def test_une_action_unique_sans_duree_est_refusee(brut: dict) -> None:
    donnees = copy.deepcopy(brut)
    del donnees["actions_uniques"]["duree_s"]["definir_bio"]
    with pytest.raises(ErreurRegles, match="definir_bio"):
        regles_depuis_donnees(donnees)


def test_une_action_a_la_fois_hors_outil_et_emise_est_refusee(brut: dict) -> None:
    donnees = copy.deepcopy(brut)
    donnees["actions_uniques"]["hors_outil"].append("definir_bio")
    with pytest.raises(ErreurRegles, match="a la fois hors de l'outil et emise"):
        regles_depuis_donnees(donnees)


def test_un_compte_qui_commence_apres_j0_a_vecu_les_jours_d_avant_ailleurs(
    regles: ReglesWarmup,
) -> None:
    # La flotte de test_variabilite commence au jour 12 : sans cette regle, tous les
    # comptes changeaient de pseudo et de bio le meme jour, en bloc.
    etat = nouvel_etat(regles, "commence_a_j2")
    j2, j3 = _derouler(regles, etat, range(2, 4))
    assert _uniques(j2) == [("passer_en_compte_professionnel", Issue.FAITE)]
    assert _uniques(j3) == []
