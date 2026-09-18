"""Tests des contraintes de variabilite.

Ces tests verifient directement des phrases du protocole client, pas des
proprietes abstraites. Le nom de chaque test cite la phrase concernee.
"""

from __future__ import annotations

import pytest
from pydantic import TypeAdapter, ValidationError

from insta_sender.comportement.aleatoire import Aleatoire
from insta_sender.comportement.contraintes import (
    ContrainteDisjonction,
    ContrainteEcartMin,
    ContrainteEtendueMin,
    ContrainteProfilDifferent,
    tirer_sous_contrainte,
)
from insta_sender.comportement.distributions import Loi

ADAPTATEUR = TypeAdapter(Loi)

MINUTES_PAR_JOUR = ADAPTATEUR.validate_python(
    {
        "type": "normale_tronquee",
        "moyenne": 19.5,
        "ecart_type": 3.2,
        "min": 15,
        "max": 25,
    }
)

# La declaration du fichier de regles depuis le 2026-09-17 : les deux derniers jours
# et le candidat ne tiennent pas tous dans une minute.
CONTRAINTE_MINUTES = ContrainteEtendueMin(
    cle="minutes_par_jour", fenetre_jours=2, ecart_min=1.0
)

# L'ancienne declaration, toujours disponible pour nb_sessions_jour et follows_par_jour.
# Elle forcait une alternance jour haut, jour bas, mesuree a -0,30 d'un jour au suivant.
ECART_MIN = ContrainteEcartMin(cle="minutes_par_jour", fenetre_jours=3, ecart_min=2.0)


def test_historique_vide_ne_contraint_rien() -> None:
    resultat = tirer_sous_contrainte(MINUTES_PAR_JOUR, Aleatoire(1), CONTRAINTE_MINUTES, [])
    assert 15 <= resultat.valeur <= 25
    assert resultat.contrainte_relachee is False


def test_jamais_quinze_puis_quinze_puis_quinze() -> None:
    """Client : "jamais a chaque fois le meme nombre de minutes".

    On deroule trente jours et on verifie qu'aucune serie de trois budgets
    consecutifs ne tient dans une minute. Sur cette loi, la contrainte ne se
    relache jamais.
    """
    alea = Aleatoire(2026).derive("minutes")
    historique: list[float] = []
    for _ in range(30):
        resultat = tirer_sous_contrainte(MINUTES_PAR_JOUR, alea, CONTRAINTE_MINUTES, historique)
        assert resultat.contrainte_relachee is False
        if len(historique) >= 2:
            trio = [resultat.valeur, *historique[-2:]]
            assert max(trio) - min(trio) >= 1.0
        historique.append(resultat.valeur)

    assert len(historique) == 30
    assert all(15 <= valeur <= 25 for valeur in historique)


def test_l_etendue_refuse_la_serie_et_tolere_deux_jours_proches() -> None:
    """Deux jours a 19 min restent possibles ; un troisieme entre 18 et 20 ne l'est pas."""
    assert CONTRAINTE_MINUTES.respectee(19.2, [22.0, 19.0]) is True
    assert CONTRAINTE_MINUTES.respectee(19.4, [18.6, 19.0]) is False
    assert CONTRAINTE_MINUTES.respectee(20.5, [18.6, 19.0]) is True
    assert CONTRAINTE_MINUTES.respectee(19.0, [19.0]) is True, "fenetre incomplete"
    assert CONTRAINTE_MINUTES.distance(19.4, [18.6, 19.0]) == pytest.approx(0.8)
    assert CONTRAINTE_MINUTES.distance(19.0, []) == float("inf")


def test_l_etendue_ignore_les_jours_hors_fenetre() -> None:
    """Un budget vieux de trois jours ne compte plus."""
    assert CONTRAINTE_MINUTES.respectee(19.0, [19.1, 24.0, 18.5]) is True


def test_l_etendue_impossible_est_relachee_sans_boucler() -> None:
    impossible = ContrainteEtendueMin(cle="x", fenetre_jours=2, ecart_min=50.0)
    resultat = tirer_sous_contrainte(
        MINUTES_PAR_JOUR, Aleatoire(5), impossible, [20.0, 20.0], tentatives=10
    )
    assert resultat.contrainte_relachee is True
    assert resultat.tentatives == 10


def test_l_ancienne_regle_par_paires_reste_disponible() -> None:
    """Le mode ecart_min garde son sens pour les cles ou il est encore declare."""
    alea = Aleatoire(2026).derive("minutes")
    historique: list[float] = []
    for _ in range(30):
        resultat = tirer_sous_contrainte(MINUTES_PAR_JOUR, alea, ECART_MIN, historique)
        if not resultat.contrainte_relachee:
            recents = historique[-ECART_MIN.fenetre_jours :]
            assert all(abs(resultat.valeur - ancien) >= 2.0 for ancien in recents)
        historique.append(resultat.valeur)
    assert all(15 <= valeur <= 25 for valeur in historique)


def test_une_contrainte_trop_serree_est_signalee_et_ne_boucle_pas() -> None:
    """Contrainte impossible : la plage fait 10 minutes, on exige 50 d'ecart.

    Le systeme doit rendre la main en signalant le relachement, pas tourner
    indefiniment sur un telephone facture a la minute.
    """
    impossible = ContrainteEcartMin(cle="x", fenetre_jours=4, ecart_min=50.0)
    resultat = tirer_sous_contrainte(
        MINUTES_PAR_JOUR, Aleatoire(3), impossible, [20.0], tentatives=10
    )
    assert resultat.contrainte_relachee is True
    assert resultat.tentatives == 10
    assert 15 <= resultat.valeur <= 25


def test_le_repli_choisit_le_candidat_le_plus_eloigne() -> None:
    """Quand la contrainte est relachee, on garde le moins mauvais candidat."""
    impossible = ContrainteEcartMin(cle="x", fenetre_jours=1, ecart_min=100.0)
    resultat = tirer_sous_contrainte(
        MINUTES_PAR_JOUR, Aleatoire(4), impossible, [15.0], tentatives=200
    )
    # L'historique est au plancher, donc le repli doit tendre vers le plafond.
    assert resultat.valeur > 23.0


def test_la_fenetre_glisse() -> None:
    """Une valeur sortie il y a longtemps redevient tirable."""
    contrainte = ContrainteEcartMin(cle="x", fenetre_jours=2, ecart_min=5.0)
    assert contrainte.respectee(20.0, [20.0, 30.0, 40.0]) is True
    assert contrainte.respectee(20.0, [30.0, 40.0, 20.0]) is False


# --------------------------------------------------------------------------
# Profil different
# --------------------------------------------------------------------------


def test_jamais_trois_abonnements_juste_le_matin_deux_jours_de_suite() -> None:
    """Client : "jamais 3 abonnements juste sur la session du matin, ou alors
    possible mais pas avoir la meme chose le lendemain"."""
    contrainte = ContrainteProfilDifferent(
        cle="repartition_follows", fenetre_jours=2, ecart_min=0.35
    )
    tout_le_matin = [1.0, 0.0, 0.0]
    assert contrainte.respectee(tout_le_matin, [tout_le_matin]) is False
    assert contrainte.respectee([0.0, 0.4, 0.6], [tout_le_matin]) is True


def test_profil_different_ignore_les_tailles_incompatibles() -> None:
    """Un jour a deux sessions et un jour a trois ne sont pas comparables."""
    contrainte = ContrainteProfilDifferent(cle="x", fenetre_jours=3, ecart_min=0.35)
    assert contrainte.respectee([1.0, 0.0, 0.0], [[1.0, 0.0]]) is True


def test_profil_different_distance_infinie_sans_historique() -> None:
    contrainte = ContrainteProfilDifferent(cle="x", fenetre_jours=3, ecart_min=0.35)
    assert contrainte.distance([1.0, 0.0], []) == float("inf")


# --------------------------------------------------------------------------
# Disjonction entre comptes freres
# --------------------------------------------------------------------------


def test_jamais_similaire_entre_les_comptes() -> None:
    """Client : "jamais similaire entre les comptes et les jours".

    Une cible deja suivie par un compte frere est retiree des candidats.
    """
    contrainte = ContrainteDisjonction(cle="cibles_abonnement", fenetre_jours=7)
    candidats = ["alice", "bob", "carol", "dave"]
    deja_prises = {"bob", "dave"}
    assert contrainte.filtrer(candidats, deja_prises) == ["alice", "carol"]


def test_disjonction_peut_ne_rien_laisser() -> None:
    """Liste vide : c'est a l'appelant de ne pas agir plutot que de violer la regle."""
    contrainte = ContrainteDisjonction(cle="x", fenetre_jours=7)
    assert contrainte.filtrer(["alice"], {"alice"}) == []


def test_disjonction_preserve_l_ordre() -> None:
    contrainte = ContrainteDisjonction(cle="x", fenetre_jours=7)
    assert contrainte.filtrer(["c", "a", "b"], set()) == ["c", "a", "b"]


# --------------------------------------------------------------------------
# Reproductibilite
# --------------------------------------------------------------------------


def test_meme_graine_meme_serie_de_minutes() -> None:
    """Un incident doit etre rejouable a l'identique depuis la graine stockee."""

    def serie(graine: int) -> list[float]:
        alea = Aleatoire(graine).derive("minutes")
        historique: list[float] = []
        for _ in range(12):
            historique.append(
                tirer_sous_contrainte(
                    MINUTES_PAR_JOUR, alea, CONTRAINTE_MINUTES, historique
                ).valeur
            )
        return historique

    assert serie(777) == serie(777)
    assert serie(777) != serie(778)


def test_contraintes_refusent_les_cles_inconnues() -> None:
    with pytest.raises(ValidationError):
        ContrainteEcartMin(cle="x", fenetre_jours=4, ecart_min=2.0, ecart_max=9.0)
    with pytest.raises(ValidationError):
        ContrainteEtendueMin(cle="x", fenetre_jours=2, ecart_min=1.0, largeur=9.0)
