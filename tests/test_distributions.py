"""Tests des lois.

Deux familles : les erreurs de configuration doivent sortir AU CHARGEMENT, et les
tirages doivent respecter leurs bornes et leurs statistiques.
"""

from __future__ import annotations

import pytest
from pydantic import TypeAdapter, ValidationError

from insta_sender.comportement.aleatoire import Aleatoire
from insta_sender.comportement.distributions import (
    Categorielle,
    Constante,
    Dirichlet,
    Loi,
    Melange,
    NegativeBinomiale,
    NormaleTronquee,
    Uniforme,
)

ADAPTATEUR = TypeAdapter(Loi)


def charger(donnees: dict) -> Loi:
    """Charge une loi comme le ferait le chargeur de regles."""
    return ADAPTATEUR.validate_python(donnees)


# --------------------------------------------------------------------------
# Discrimination et refus des cles inconnues
# --------------------------------------------------------------------------


def test_discrimination_par_le_champ_type() -> None:
    loi = charger({"type": "constante", "valeur": 3.0})
    assert isinstance(loi, Constante)


def test_cle_mal_orthographiee_est_une_erreur() -> None:
    """extra=forbid : une faute de frappe ne doit pas etre ignoree en silence."""
    with pytest.raises(ValidationError):
        charger({"type": "uniforme", "bas": 0, "haut": 1, "hut": 2})


def test_type_inconnu_est_une_erreur() -> None:
    with pytest.raises(ValidationError):
        charger({"type": "gaussienne", "moyenne": 0})


# --------------------------------------------------------------------------
# Validation des bornes
# --------------------------------------------------------------------------


def test_uniforme_refuse_des_bornes_inversees() -> None:
    with pytest.raises(ValidationError, match="depasser"):
        charger({"type": "uniforme", "bas": 10, "haut": 2})


def test_normale_tronquee_du_protocole_client_est_valide() -> None:
    """Les minutes quotidiennes : entre 15 et 25, moyenne 19.5."""
    loi = charger(
        {
            "type": "normale_tronquee",
            "moyenne": 19.5,
            "ecart_type": 3.2,
            "min": 15,
            "max": 25,
        }
    )
    assert isinstance(loi, NormaleTronquee)


def test_normale_tronquee_refuse_des_bornes_improbables() -> None:
    """Bornes qui ne contiennent presque aucune masse : faute de frappe typique."""
    with pytest.raises(ValidationError, match="masse"):
        charger(
            {
                "type": "normale_tronquee",
                "moyenne": 0.0,
                "ecart_type": 1.0,
                "min": 40,
                "max": 41,
            }
        )


def test_normale_tronquee_respecte_ses_bornes() -> None:
    loi = charger(
        {
            "type": "normale_tronquee",
            "moyenne": 19.5,
            "ecart_type": 3.2,
            "min": 15,
            "max": 25,
        }
    )
    alea = Aleatoire(1)
    tirages = [loi.tirer(alea) for _ in range(5_000)]
    assert all(15 <= valeur <= 25 for valeur in tirages)
    assert 19.0 < sum(tirages) / len(tirages) < 20.0


def test_lognormale_bornee_respecte_son_plancher() -> None:
    loi = charger({"type": "lognormale", "mu": 3.6, "sigma": 0.7, "min": 12})
    alea = Aleatoire(2)
    assert all(loi.tirer(alea) >= 12 for _ in range(2_000))


def test_lognormale_refuse_un_plancher_negatif() -> None:
    with pytest.raises(ValidationError, match="negatif"):
        charger({"type": "lognormale", "mu": 1.0, "sigma": 0.5, "min": -1})


# --------------------------------------------------------------------------
# Categorielle et melange : la somme des poids
# --------------------------------------------------------------------------


def test_categorielle_valide() -> None:
    loi = charger({"type": "categorielle", "valeurs": {1: 0.35, 2: 0.40, 3: 0.25}})
    assert isinstance(loi, Categorielle)


def test_categorielle_refuse_une_somme_fausse() -> None:
    """Une somme a 1.15, l'erreur exacte que le simulateur doit attraper."""
    with pytest.raises(ValidationError, match=r"1\.15"):
        charger({"type": "categorielle", "valeurs": {1: 0.5, 2: 0.65}})


def test_categorielle_ne_tire_que_ses_valeurs() -> None:
    loi = charger({"type": "categorielle", "valeurs": {1: 0.35, 2: 0.40, 3: 0.25}})
    alea = Aleatoire(3)
    assert {loi.tirer(alea) for _ in range(2_000)} == {1.0, 2.0, 3.0}


def test_categorielle_respecte_ses_proportions() -> None:
    loi = charger({"type": "categorielle", "valeurs": {1: 0.35, 2: 0.40, 3: 0.25}})
    alea = Aleatoire(4)
    tirages = [loi.tirer(alea) for _ in range(30_000)]
    assert 0.33 < tirages.count(1.0) / len(tirages) < 0.37


def test_melange_du_protocole_client() -> None:
    """Duree de visionnage : zapping, visionnage normal, visionnage long."""
    loi = charger(
        {
            "type": "melange",
            "composantes": [
                {"poids": 0.34, "loi": {"type": "lognormale", "mu": 0.35, "sigma": 0.55}},
                {"poids": 0.52, "loi": {"type": "lognormale", "mu": 2.45, "sigma": 0.48}},
                {"poids": 0.14, "loi": {"type": "lognormale", "mu": 3.40, "sigma": 0.40}},
            ],
        }
    )
    assert isinstance(loi, Melange)
    alea = Aleatoire(5)
    tirages = [loi.tirer(alea) for _ in range(5_000)]
    assert all(valeur > 0 for valeur in tirages)
    # La forme a plusieurs regimes doit produire des zappings ET des visionnages longs.
    assert sum(1 for v in tirages if v < 2.0) > 1_000
    assert sum(1 for v in tirages if v > 20.0) > 100


def test_melange_refuse_une_somme_fausse() -> None:
    with pytest.raises(ValidationError, match=r"au lieu de 1\.0"):
        charger(
            {
                "type": "melange",
                "composantes": [
                    {"poids": 0.5, "loi": {"type": "constante", "valeur": 1}},
                    {"poids": 0.9, "loi": {"type": "constante", "valeur": 2}},
                ],
            }
        )


def test_melange_exige_deux_composantes() -> None:
    with pytest.raises(ValidationError):
        charger(
            {
                "type": "melange",
                "composantes": [{"poids": 1.0, "loi": {"type": "constante", "valeur": 1}}],
            }
        )


# --------------------------------------------------------------------------
# Comptage surdisperse
# --------------------------------------------------------------------------


def test_negative_binomiale_est_surdispersee() -> None:
    """La variance doit depasser la moyenne, sinon autant utiliser Poisson."""
    loi = charger({"type": "negative_binomiale", "r": 3.5, "p": 0.22})
    assert isinstance(loi, NegativeBinomiale)
    alea = Aleatoire(6)
    tirages = [loi.tirer(alea) for _ in range(20_000)]
    moyenne = sum(tirages) / len(tirages)
    variance = sum((v - moyenne) ** 2 for v in tirages) / len(tirages)
    assert variance > moyenne
    assert abs(moyenne - loi.moyenne()) < 0.5


# --------------------------------------------------------------------------
# Repartition des minutes entre sessions
# --------------------------------------------------------------------------


def test_dirichlet_somme_a_un() -> None:
    alea = Aleatoire(7)
    parts = Dirichlet(concentration=2.4).tirer_parts(alea, 3)
    assert len(parts) == 3
    assert abs(sum(parts) - 1.0) < 1e-9


def test_dirichlet_produit_des_parts_inegales() -> None:
    """Une repartition egale serait une signature : personne ne fait 3 fois le meme temps."""
    alea = Aleatoire(8)
    ecarts = []
    for _ in range(500):
        parts = Dirichlet(concentration=2.4).tirer_parts(alea, 3)
        ecarts.append(max(parts) - min(parts))
    assert sum(ecarts) / len(ecarts) > 0.2


def test_dirichlet_cas_degenere() -> None:
    assert Dirichlet().tirer_parts(Aleatoire(9), 1) == [1.0]
    with pytest.raises(ValueError):
        Dirichlet().tirer_parts(Aleatoire(9), 0)


def test_dirichlet_sans_plancher_produit_des_sessions_absurdes() -> None:
    """Constat mesure : sans plancher, des sessions de vingt secondes apparaissent."""
    alea = Aleatoire(10)
    plus_courte = min(
        min(Dirichlet(concentration=2.4).tirer_parts(alea, 3)) * 19.5 for _ in range(2_000)
    )
    assert plus_courte < 1.0  # moins d'une minute, donc inacceptable


def test_dirichlet_avec_plancher_garantit_la_duree_minimale() -> None:
    """Trois minutes minimum par session, sur un budget de 15 minutes."""
    alea = Aleatoire(11)
    plancher = 3.0 / 15.0
    for _ in range(2_000):
        parts = Dirichlet(concentration=2.4).tirer_parts(alea, 3, part_minimale=plancher)
        assert abs(sum(parts) - 1.0) < 1e-9
        assert min(parts) * 15.0 >= 3.0 - 1e-9


def test_dirichlet_plancher_reste_inegal() -> None:
    """Le plancher ne doit pas ecraser la variabilite, sinon on retombe sur l'uniforme."""
    alea = Aleatoire(12)
    ecarts = [
        max(parts) - min(parts)
        for parts in (
            Dirichlet(concentration=2.4).tirer_parts(alea, 3, part_minimale=0.15)
            for _ in range(500)
        )
    ]
    assert sum(ecarts) / len(ecarts) > 0.12


def test_dirichlet_refuse_un_plancher_impossible() -> None:
    with pytest.raises(ValueError, match="plancher impossible"):
        Dirichlet().tirer_parts(Aleatoire(13), 4, part_minimale=0.30)


def test_dirichlet_refuse_un_plancher_negatif() -> None:
    with pytest.raises(ValueError, match="negative"):
        Dirichlet().tirer_parts(Aleatoire(14), 3, part_minimale=-0.1)


def test_reproductibilite_des_lois() -> None:
    """Meme graine, meme suite de tirages, quelle que soit la loi."""
    definition = {"type": "uniforme", "bas": 0, "haut": 100}
    loi = charger(definition)
    assert isinstance(loi, Uniforme)
    gauche = [loi.tirer(Aleatoire(50)) for _ in range(1)]
    droite = [loi.tirer(Aleatoire(50)) for _ in range(1)]
    assert gauche == droite
