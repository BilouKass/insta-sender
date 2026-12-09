"""Le plan du jour persiste : l'organisateur s'arrete et reprend la meme journee.

Chantier du 2026-11-12 (sessions reelles par compte, etape B3). Une journee se joue
sur plusieurs heures ; l'organisateur peut s'arreter entre deux sessions, ou pendant
une. Au redemarrage, il retrouve le meme plan, ne rejoue rien, et les quotas
consommes avant l'arret comptent toujours.
"""

from __future__ import annotations

import copy
from datetime import date, timedelta
from pathlib import Path

import pytest

from insta_sender.compte.etat import nouvel_etat
from insta_sender.orchestration.journee import (
    clore_journee_notee,
    jouer_session_notee,
    manquer_session,
    ouvrir_journee,
)
from insta_sender.persistance.affectations import Affectation
from insta_sender.persistance.depot import DepotFichiers
from insta_sender.persistance.journees import (
    JournalJournee,
    RegistreJournees,
    StatutSession,
)
from insta_sender.scenario.schema import ReglesWarmup
from insta_sender.session.parcours import SessionSimulee, derouler_journee

DEBUT = date(2026, 11, 2)
COMPTE = "compte_persiste"
NUMERO = 9
JOUR = DEBUT + timedelta(days=NUMERO)
AFFECTATION = Affectation(COMPTE, "ph_test", "compte.persiste", "Europe/Paris", DEBUT)


def _lignes(sessions: list[SessionSimulee]) -> list[tuple[int, str, str, float, str]]:
    return [
        (s.session.index, e.libelle, str(e.issue), e.minute, e.detail)
        for s in sessions
        for e in s.journal
    ]


@pytest.fixture
def depot(tmp_path: Path, regles: ReglesWarmup) -> DepotFichiers:
    """Un depot ou le compte a deja vecu ses neuf premiers jours."""
    depot = DepotFichiers(tmp_path / "comptes")
    etat = nouvel_etat(regles, COMPTE)
    for numero in range(NUMERO):
        derouler_journee(regles, etat, numero, DEBUT + timedelta(days=numero))
    depot.enregistrer(etat)
    return depot


@pytest.fixture
def journees(tmp_path: Path) -> RegistreJournees:
    return RegistreJournees(tmp_path / "journees")


def test_ouvrir_prepare_une_fois_et_persiste_le_plan(
    regles: ReglesWarmup, depot: DepotFichiers, journees: RegistreJournees
) -> None:
    avant = depot.charger(COMPTE)
    assert avant is not None
    ouverte = ouvrir_journee(regles, depot, journees, AFFECTATION, JOUR)
    assert ouverte is not None and ouverte.en_cours.plan is not None

    journal = journees.charger(COMPTE, JOUR)
    assert journal is not None
    assert journal.etat_avant == avant.vers_dict()
    assert [s.planifiee for s in journal.sessions] == list(ouverte.en_cours.plan.sessions)
    assert all(s.statut == StatutSession.PREVUE for s in journal.sessions)

    prepare = depot.charger(COMPTE)
    assert prepare is not None and prepare.derniere_date == JOUR

    # Rouvrir ne prepare pas une seconde fois : l'humeur n'avance pas deux fois.
    encore = ouvrir_journee(regles, depot, journees, AFFECTATION, JOUR)
    assert encore is not None
    assert encore.en_cours.plan == ouverte.en_cours.plan
    relu = depot.charger(COMPTE)
    assert relu is not None and relu.vers_dict() == prepare.vers_dict()


def test_reprendre_apres_un_arret_rend_la_meme_journee(
    regles: ReglesWarmup, depot: DepotFichiers, journees: RegistreJournees
) -> None:
    # La journee d'une traite, sur une copie de l'etat.
    temoin = copy.deepcopy(depot.charger(COMPTE))
    assert temoin is not None
    attendue = derouler_journee(regles, temoin, NUMERO, JOUR)
    assert len(attendue.sessions) >= 2

    # La meme, coupee apres la premiere session : rien ne survit que le disque.
    ouverte = ouvrir_journee(regles, depot, journees, AFFECTATION, JOUR)
    assert ouverte is not None
    premiere = jouer_session_notee(regles, depot, journees, ouverte, 0)
    del ouverte

    reprise = ouvrir_journee(regles, depot, journees, AFFECTATION, JOUR)
    assert reprise is not None
    assert [s.index for s in reprise.en_cours.a_jouer()] == [
        s.session.index for s in attendue.sessions[1:]
    ]
    suite = [
        jouer_session_notee(regles, depot, journees, reprise, s.index)
        for s in reprise.en_cours.a_jouer()
    ]
    clore_journee_notee(regles, depot, journees, reprise)

    assert _lignes([premiere, *suite]) == _lignes(list(attendue.sessions))
    final = depot.charger(COMPTE)
    assert final is not None
    assert final.quotas.vers_dict() == temoin.quotas.vers_dict()
    assert final.humeur == temoin.humeur
    assert final.stats_a_consulter == temoin.stats_a_consulter
    journal = journees.charger(COMPTE, JOUR)
    assert journal is not None and journal.close
    assert all(s.statut == StatutSession.FAITE for s in journal.sessions)
    assert [s.duree_jouee_minutes for s in journal.sessions] == [
        s.session.duree_minutes for s in attendue.sessions
    ]


def test_une_session_coupee_n_est_jamais_rejouee(
    regles: ReglesWarmup, depot: DepotFichiers, journees: RegistreJournees
) -> None:
    ouverte = ouvrir_journee(regles, depot, journees, AFFECTATION, JOUR)
    assert ouverte is not None
    # Un arret pendant la session 0 : le journal la dit en cours.
    ouverte.journal.marquer(0, StatutSession.EN_COURS)
    journees.enregistrer(ouverte.journal)

    reprise = ouvrir_journee(regles, depot, journees, AFFECTATION, JOUR)
    assert reprise is not None
    assert reprise.journal.session(0).statut == StatutSession.MANQUEE
    assert 0 not in [s.index for s in reprise.en_cours.a_jouer()]
    relu = journees.charger(COMPTE, JOUR)
    assert relu is not None and relu.session(0).statut == StatutSession.MANQUEE


def test_un_arret_entre_le_journal_et_le_depot_ne_prepare_pas_deux_fois(
    regles: ReglesWarmup, depot: DepotFichiers, journees: RegistreJournees
) -> None:
    avant = depot.charger(COMPTE)
    assert avant is not None
    normal = copy.deepcopy(avant)
    derouler_journee(regles, normal, NUMERO, JOUR)

    ouvrir_journee(regles, depot, journees, AFFECTATION, JOUR)
    depot.enregistrer(avant)  # le depot n'a pas recu l'etat prepare
    reprise = ouvrir_journee(regles, depot, journees, AFFECTATION, JOUR)
    assert reprise is not None
    prepare = depot.charger(COMPTE)
    assert prepare is not None
    assert prepare.derniere_date == JOUR
    assert prepare.humeur == normal.humeur


def test_clore_marque_les_sessions_restantes_manquees(
    regles: ReglesWarmup, depot: DepotFichiers, journees: RegistreJournees
) -> None:
    ouverte = ouvrir_journee(regles, depot, journees, AFFECTATION, JOUR)
    assert ouverte is not None
    manquer_session(journees, ouverte, 0, "telephone occupe")
    assert 0 not in [s.index for s in ouverte.en_cours.a_jouer()]
    clore_journee_notee(regles, depot, journees, ouverte)

    journal = journees.charger(COMPTE, JOUR)
    assert journal is not None and journal.close
    assert journal.session(0).detail == "telephone occupe"
    assert all(s.statut == StatutSession.MANQUEE for s in journal.sessions)
    assert ouvrir_journee(regles, depot, journees, AFFECTATION, JOUR) is None


def test_avant_le_jour_0_rien_ne_s_ouvre(
    regles: ReglesWarmup, depot: DepotFichiers, journees: RegistreJournees
) -> None:
    veille = DEBUT - timedelta(days=1)
    assert ouvrir_journee(regles, depot, journees, AFFECTATION, veille) is None


def test_un_compte_neuf_s_ouvre_depuis_un_etat_neuf(
    regles: ReglesWarmup, tmp_path: Path, journees: RegistreJournees
) -> None:
    depot = DepotFichiers(tmp_path / "vide")
    ouverte = ouvrir_journee(regles, depot, journees, AFFECTATION, DEBUT)
    assert ouverte is not None
    assert depot.charger(COMPTE) is not None


def test_un_statut_ne_revient_pas_en_arriere() -> None:
    journal = JournalJournee.depuis_dict(
        {
            "compte": COMPTE,
            "telephone": "ph",
            "date": JOUR.isoformat(),
            "numero": NUMERO,
            "etat_avant": {},
            "sessions": [
                {
                    "index": 0,
                    "creneau": "matin",
                    "debut_minutes": 480.0,
                    "duree_minutes": 6.0,
                    "statut": StatutSession.FAITE,
                }
            ],
        }
    )
    with pytest.raises(ValueError, match="ne peut pas devenir"):
        journal.marquer(0, StatutSession.EN_COURS)
