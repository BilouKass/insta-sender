"""Persistance de l'etat du compte : un compte repris depuis le depot est le meme compte.

La propriete centrale : simuler vingt jours d'une traite, ou dix jours, enregistrer,
relire et simuler les dix suivants, produit exactement les memes journees. Sans
elle, un redemarrage de l'organisateur changerait le comportement des comptes.
"""

from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path

import pytest

from insta_sender.compte.etat import EtatCompte, nouvel_etat
from insta_sender.persistance.depot import DepotFichiers, charger_ou_creer
from insta_sender.scenario.schema import ReglesWarmup
from insta_sender.simulation.parcours import JourneeSimulee, derouler_journee

DEBUT = date(2026, 9, 12)
COMPTE = "compte_us_0042"


def _empreinte(journee: JourneeSimulee) -> tuple[object, ...]:
    """Ce qui doit etre identique entre deux deroules du meme jour."""
    plan = None
    if journee.plan is not None:
        plan = (
            round(journee.plan.minutes_totales, 9),
            tuple((s.creneau, round(s.debut_minutes, 9)) for s in journee.plan.sessions),
        )
    evenements = tuple(
        (e.libelle, e.issue, round(e.minute, 9), round(e.duree_s, 9), e.detail)
        for e in journee.evenements()
    )
    return journee.date, plan, round(journee.ajustements.intensite_rupture, 9), evenements


def _derouler(regles: ReglesWarmup, etat: EtatCompte, jours: range) -> list[tuple[object, ...]]:
    return [
        _empreinte(derouler_journee(regles, etat, numero, DEBUT + timedelta(days=numero)))
        for numero in jours
    ]


def test_un_compte_repris_depuis_le_depot_deroule_la_meme_suite(
    regles: ReglesWarmup, tmp_path: Path
) -> None:
    """Dix jours, enregistrement, relecture, dix jours : identique a vingt jours de suite."""
    continu = _derouler(regles, nouvel_etat(regles, COMPTE), range(1, 21))

    depot = DepotFichiers(tmp_path)
    etat = nouvel_etat(regles, COMPTE)
    premiere_moitie = _derouler(regles, etat, range(1, 11))
    depot.enregistrer(etat)
    repris = depot.charger(COMPTE)
    assert repris is not None
    assert repris is not etat
    seconde_moitie = _derouler(regles, repris, range(11, 21))

    assert premiere_moitie + seconde_moitie == continu


def test_l_etat_fait_l_aller_retour_json_sans_perte(regles: ReglesWarmup) -> None:
    """Tout ce qui est dans l'etat survit a json.dumps puis json.loads."""
    etat = nouvel_etat(regles, COMPTE)
    _derouler(regles, etat, range(1, 15))
    assert etat.quotas.plafonds, "le test doit couvrir des plafonds de fenetre deja tires"
    assert etat.quotas.reprises, "le test doit couvrir un delai en cours"
    texte = json.dumps(etat.vers_dict())
    relu = EtatCompte.depuis_dict(json.loads(texte))
    assert relu.vers_dict() == etat.vers_dict()
    assert relu.profil == etat.profil
    assert relu.quotas.plafonds == etat.quotas.plafonds
    assert relu.dernier_jour == 14
    assert relu.derniere_date == DEBUT + timedelta(days=14)


STYLE = {
    "doigt": "pouce_droit",
    "biais_mm": [-0.5, 0.3],
    "precision": 0.97,
    "depart_x": 0.64,
    "depart_y": 0.68,
    "longueur_mm": 22.2,
    "angle_degres": 8.5,
}
"""Le style de la main d'un compte, tel qu'il est persiste (2026-11-12)."""


def test_le_style_de_la_main_passe_la_nuit(regles: ReglesWarmup) -> None:
    etat = nouvel_etat(regles, COMPTE)
    assert etat.style_geste is None, "un compte neuf n'a pas encore tire sa main"
    etat.style_geste = dict(STYLE)
    relu = EtatCompte.depuis_dict(json.loads(json.dumps(etat.vers_dict())))
    assert relu.style_geste == STYLE


def test_un_etat_enregistre_avant_la_main_se_relit_sans_style(regles: ReglesWarmup) -> None:
    ancien = nouvel_etat(regles, COMPTE).vers_dict()
    del ancien["style_geste"]
    assert EtatCompte.depuis_dict(ancien).style_geste is None


def test_un_etat_enregistre_avant_la_publication_se_relit(regles: ReglesWarmup) -> None:
    """Les etats ecrits avant le 2026-09-21 n'ont pas de signature de publications."""
    etat = nouvel_etat(regles, COMPTE)
    _derouler(regles, etat, range(1, 5))
    assert etat.signature_publications is not None
    ancien = etat.vers_dict()
    del ancien["signature_publications"]
    assert EtatCompte.depuis_dict(ancien).signature_publications is None


def test_les_stats_a_consulter_passent_la_nuit(regles: ReglesWarmup) -> None:
    """Les publications de la derniere session sont consultees le lendemain : l'etat
    les garde, et un etat ecrit avant le 2026-09-22 se relit sans elles."""
    etat = nouvel_etat(regles, COMPTE)
    for numero in range(1, 12):
        _derouler(regles, etat, range(numero, numero + 1))
        if etat.stats_a_consulter:
            break
    assert etat.stats_a_consulter, "le test doit couvrir une consultation reportee"
    relu = EtatCompte.depuis_dict(json.loads(json.dumps(etat.vers_dict())))
    assert relu.stats_a_consulter == etat.stats_a_consulter
    ancien = etat.vers_dict()
    del ancien["stats_a_consulter"]
    assert EtatCompte.depuis_dict(ancien).stats_a_consulter == []


def test_l_etat_ne_garde_qu_une_fenetre_de_budgets(regles: ReglesWarmup) -> None:
    """L'historique des minutes ne grossit pas sans fin : les plus anciens sont oublies."""
    etat = nouvel_etat(regles, COMPTE)
    _derouler(regles, etat, range(1, 40))
    assert len(etat.historique_minutes) == 14


def test_le_depot_liste_charge_et_ignore_les_inconnus(
    regles: ReglesWarmup, tmp_path: Path
) -> None:
    depot = DepotFichiers(tmp_path / "etats")
    assert depot.identifiants() == []
    assert depot.charger("compte_inconnu") is None
    for identifiant in ("compte_b", "compte_a"):
        depot.enregistrer(nouvel_etat(regles, identifiant))
    assert depot.identifiants() == ["compte_a", "compte_b"]
    assert not list((tmp_path / "etats").glob("*.tmp")), "fichier temporaire oublie"


def test_charger_ou_creer_ne_cree_qu_en_memoire(regles: ReglesWarmup, tmp_path: Path) -> None:
    """Un etat neuf n'est pas enregistre tant qu'on ne l'a pas demande."""
    depot = DepotFichiers(tmp_path)
    etat = charger_ou_creer(depot, regles, COMPTE)
    assert etat.dernier_jour is None
    assert depot.charger(COMPTE) is None
    depot.enregistrer(etat)
    assert charger_ou_creer(depot, regles, COMPTE).profil == etat.profil


def test_un_identifiant_impropre_est_refuse(tmp_path: Path) -> None:
    depot = DepotFichiers(tmp_path)
    with pytest.raises(ValueError):
        depot.charger("../ailleurs")


def test_enregistrer_deux_fois_le_meme_jour_ne_double_rien(
    regles: ReglesWarmup, tmp_path: Path
) -> None:
    """L'enregistrement remplace le document : rejouer une sauvegarde est sans effet."""
    depot = DepotFichiers(tmp_path)
    etat = nouvel_etat(regles, COMPTE)
    _derouler(regles, etat, range(1, 6))
    depot.enregistrer(etat)
    depot.enregistrer(etat)
    relu = depot.charger(COMPTE)
    assert relu is not None
    assert relu.historique_minutes == etat.historique_minutes
    assert relu.quotas.horodatages == etat.quotas.horodatages
