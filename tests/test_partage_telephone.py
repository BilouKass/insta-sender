"""Plusieurs comptes sur un iPhone : leurs sessions ne se chevauchent jamais.

Chantier du 2026-11-12 (sessions reelles par compte, etape A2). Chaque compte tire
sa journee seul ; le telephone les fait passer une par une. Une session qui tombe
sur le telephone occupe attend la fin de la precedente, plus un ecart tire par
compte, par jour et par session : jamais un decalage fixe, qui synchroniserait les
comptes. Au-dela de la fin de son creneau, plus un debordement, elle est abandonnee.
"""

from __future__ import annotations

from datetime import date, timedelta
from itertools import pairwise

import pytest

from insta_sender.scenario.partage_telephone import SessionSurTelephone, ordonner_sur_telephone
from insta_sender.scenario.plan_journee import JourPlanifie, SessionPlanifiee
from insta_sender.scenario.schema import ReglesWarmup
from insta_sender.simulation.variabilite import BilanTelephone, mesurer_partage_telephone

JOUR = "2026-11-13"


def _plan(*sessions: tuple[str, float, float]) -> JourPlanifie:
    """Un plan de journee : (creneau, debut en minutes, duree en minutes) par session."""
    return JourPlanifie(
        minutes_totales=sum(duree for _, _, duree in sessions),
        sessions=tuple(
            SessionPlanifiee(index=i, creneau=creneau, debut_minutes=debut, duree_minutes=duree)
            for i, (creneau, debut, duree) in enumerate(sessions)
        ),
        contrainte_relachee=False,
        placement_relache=False,
    )


def _sans_chevauchement(ordre: tuple[SessionSurTelephone, ...]) -> None:
    jouees = sorted((s for s in ordre if not s.abandonnee), key=lambda s: s.debut_minutes)
    for avant, apres in pairwise(jouees):
        assert apres.debut_minutes >= avant.fin_minutes


def test_les_regles_portent_l_ecart_et_le_debordement(regles: ReglesWarmup) -> None:
    assert "ecart_entre_comptes_min" in regles.distributions
    assert "debordement_creneau_max_min" in regles.distributions


def test_sans_chevauchement_chaque_session_garde_son_heure(regles: ReglesWarmup) -> None:
    plans = {
        "a": (11, _plan(("matin", 480, 7), ("soir", 1200, 8))),
        "b": (22, _plan(("midi", 720, 6))),
    }
    ordre = ordonner_sur_telephone(regles, plans, JOUR)
    assert {(s.compte, s.debut_minutes) for s in ordre} == {
        ("a", 480),
        ("a", 1200),
        ("b", 720),
    }
    assert not any(s.abandonnee or s.decalage_minutes for s in ordre)


def test_une_session_qui_tombe_sur_le_telephone_occupe_attend_et_un_ecart(
    regles: ReglesWarmup,
) -> None:
    plans = {"a": (11, _plan(("soir", 1200, 10))), "b": (22, _plan(("soir", 1203, 6)))}
    ordre = ordonner_sur_telephone(regles, plans, JOUR)
    a, b = sorted(ordre, key=lambda s: s.compte)
    assert a.debut_minutes == 1200 and not a.decalage_minutes
    ecart = b.debut_minutes - a.fin_minutes
    assert 1.0 <= ecart <= 20.0
    assert b.decalage_minutes == pytest.approx(b.debut_minutes - 1203)
    _sans_chevauchement(ordre)


def test_l_ecart_est_propre_au_compte_et_se_rejoue(regles: ReglesWarmup) -> None:
    def ecart(graine: int) -> float:
        plans = {"a": (11, _plan(("soir", 1200, 10))), "b": (graine, _plan(("soir", 1203, 6)))}
        ordre = ordonner_sur_telephone(regles, plans, JOUR)
        a, b = sorted(ordre, key=lambda s: s.compte)
        return b.debut_minutes - a.fin_minutes

    assert ecart(22) == ecart(22)
    assert len({round(ecart(g), 3) for g in range(20)}) >= 15


def test_cinq_comptes_le_meme_soir_ne_se_chevauchent_jamais(regles: ReglesWarmup) -> None:
    plans = {
        f"c{n}": (100 + n, _plan(("matin", 470 + 3 * n, 8), ("soir", 1180 + 4 * n, 9)))
        for n in range(5)
    }
    ordre = ordonner_sur_telephone(regles, plans, JOUR)
    _sans_chevauchement(ordre)
    # L'ordre propre a chaque compte est garde.
    for compte in plans:
        les_siennes = [s for s in ordre if s.compte == compte and not s.abandonnee]
        assert [s.session.index for s in les_siennes] == sorted(
            s.session.index for s in les_siennes
        )


def test_une_session_repoussee_trop_loin_est_abandonnee(regles: ReglesWarmup) -> None:
    # Le soir finit a 22:45 (1365) ; une session de 60 min a 1350 occupe le telephone.
    plans = {"a": (11, _plan(("soir", 1350, 60))), "b": (22, _plan(("soir", 1355, 6)))}
    ordre = ordonner_sur_telephone(regles, plans, JOUR)
    b = next(s for s in ordre if s.compte == "b")
    assert b.abandonnee


@pytest.fixture(scope="module")
def bilan_cinq_comptes(regles: ReglesWarmup) -> BilanTelephone:
    """Cinq comptes sur un iPhone, soixante jours de maintien."""
    comptes = [f"compte_tel_{n}" for n in range(5)]
    return mesurer_partage_telephone(regles, comptes, range(12, 72), date(2026, 11, 2))


def test_partager_un_telephone_ne_synchronise_pas_les_comptes(
    bilan_cinq_comptes: BilanTelephone,
) -> None:
    bilan = bilan_cinq_comptes
    assert abs(bilan.synchronie_jouee) < 0.1
    assert bilan.synchronie_jouee - bilan.synchronie_tiree < 0.05


def test_partager_un_telephone_garde_la_marque_de_chaque_compte(
    bilan_cinq_comptes: BilanTelephone,
) -> None:
    # L'heure de la premiere session reste propre au compte (son chronotype).
    assert bilan_cinq_comptes.icc_jouee > bilan_cinq_comptes.icc_tiree - 0.05


def test_cinq_comptes_tiennent_sur_un_telephone(bilan_cinq_comptes: BilanTelephone) -> None:
    assert bilan_cinq_comptes.part_abandonnees < 0.02
    assert bilan_cinq_comptes.decalage_moyen_min < 15.0


def test_a_heure_egale_aucun_compte_ne_passe_toujours_le_premier(regles: ReglesWarmup) -> None:
    premiers = 0
    for decalage in range(60):
        jour = (date(2026, 12, 1) + timedelta(days=decalage)).isoformat()
        plans = {"a": (11, _plan(("soir", 1200, 6))), "b": (22, _plan(("soir", 1200, 6)))}
        ordre = ordonner_sur_telephone(regles, plans, jour)
        premier = min(ordre, key=lambda s: s.debut_minutes)
        premiers += premier.compte == "a"
    assert 15 <= premiers <= 45, "l'ordre alphabetique ne doit pas decider"
