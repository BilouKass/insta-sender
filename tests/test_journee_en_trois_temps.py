"""Une journee en trois temps : la preparer, jouer ses sessions a leur heure, la clore.

Chantier du 2026-11-12 (sessions reelles par compte, etape B1). L'organisateur ne
peut pas derouler une journee d'une traite : chaque session se joue a son heure, sur
le telephone du compte, quand il est libre. `derouler_journee` reste l'enchainement
des trois temps, et doit rendre au bit pres la meme journee qu'avant le decoupage
(voir test_empreinte_simulation).
"""

from __future__ import annotations

import copy
from datetime import date, timedelta

import pytest

from insta_sender.compte.etat import EtatCompte, nouvel_etat
from insta_sender.scenario.schema import ReglesWarmup
from insta_sender.simulation.parcours import (
    JourneeSimulee,
    clore_journee,
    derouler_journee,
    jouer_session,
    preparer_journee,
)

DEBUT = date(2026, 11, 2)
COMPTE = "trois_temps"


def _lignes(journee: JourneeSimulee) -> list[tuple[str, str, float, float, str]]:
    return [
        (e.libelle, str(e.issue), e.minute, e.duree_s, e.detail) for e in journee.evenements()
    ]


def _etat_au_jour(regles: ReglesWarmup, numero: int) -> EtatCompte:
    """Un compte qui a deja vecu les jours precedents, pour sortir du demarrage."""
    etat = nouvel_etat(regles, COMPTE)
    for jour in range(numero):
        derouler_journee(regles, etat, jour, DEBUT + timedelta(days=jour))
    return etat


@pytest.mark.parametrize("numero", [3, 9, 15])
def test_les_trois_temps_rendent_la_journee_d_une_traite(
    regles: ReglesWarmup, numero: int
) -> None:
    jour = DEBUT + timedelta(days=numero)
    d_une_traite = _etat_au_jour(regles, numero)
    en_trois_temps = copy.deepcopy(d_une_traite)

    attendue = derouler_journee(regles, d_une_traite, numero, jour)

    en_cours = preparer_journee(regles, en_trois_temps, numero, jour)
    for session in en_cours.a_jouer():
        jouer_session(regles, en_trois_temps, en_cours, session)
    obtenue = clore_journee(regles, en_trois_temps, en_cours)

    assert _lignes(obtenue) == _lignes(attendue)
    assert obtenue.plan == attendue.plan
    assert en_trois_temps.vers_dict() == d_une_traite.vers_dict()


def test_preparer_ne_joue_rien_et_annonce_les_sessions(regles: ReglesWarmup) -> None:
    etat = _etat_au_jour(regles, 9)
    en_cours = preparer_journee(regles, etat, 9, DEBUT + timedelta(days=9))
    assert en_cours.plan is not None
    assert en_cours.a_jouer() == en_cours.plan.sessions
    assert en_cours.sessions == []


def test_une_session_ne_se_joue_qu_une_fois(regles: ReglesWarmup) -> None:
    etat = _etat_au_jour(regles, 9)
    en_cours = preparer_journee(regles, etat, 9, DEBUT + timedelta(days=9))
    premiere = en_cours.a_jouer()[0]
    jouer_session(regles, etat, en_cours, premiere)
    assert premiere not in en_cours.a_jouer()
    with pytest.raises(ValueError, match="deja jouee"):
        jouer_session(regles, etat, en_cours, premiere)


def test_une_session_sautee_ne_bloque_pas_la_cloture(regles: ReglesWarmup) -> None:
    etat = _etat_au_jour(regles, 9)
    en_cours = preparer_journee(regles, etat, 9, DEBUT + timedelta(days=9))
    sessions = en_cours.a_jouer()
    assert len(sessions) >= 2
    for session in sessions[1:]:
        jouer_session(regles, etat, en_cours, session)
    journee = clore_journee(regles, etat, en_cours)
    assert [s.session.index for s in journee.sessions] == [s.index for s in sessions[1:]]
    assert etat.derniere_date == DEBUT + timedelta(days=9)


def test_un_jour_de_repos_se_prepare_et_se_clot_sans_session(regles: ReglesWarmup) -> None:
    # Le premier jour de repos du protocole, s'il y en a un dans les quinze premiers.
    etat = nouvel_etat(regles, COMPTE)
    for numero in range(15):
        jour = DEBUT + timedelta(days=numero)
        en_cours = preparer_journee(regles, etat, numero, jour)
        if en_cours.plan is None:
            assert en_cours.a_jouer() == ()
            journee = clore_journee(regles, etat, en_cours)
            assert journee.sessions == () and journee.quotas is None
            return
        for session in en_cours.a_jouer():
            jouer_session(regles, etat, en_cours, session)
        clore_journee(regles, etat, en_cours)
    pytest.skip("aucun jour de repos du protocole dans les quinze premiers jours")
