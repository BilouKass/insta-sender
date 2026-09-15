"""Tests de la source d'aleatoire.

Le test central est `test_derive_isole_les_sous_systemes` : c'est lui qui justifie
l'existence de `derive()`, et `test_sans_derive_tout_se_decale` montre le bug qu'on
evite en ne l'utilisant pas.
"""

from __future__ import annotations

import numpy as np
import pytest

from insta_sender.comportement.aleatoire import (
    Aleatoire,
    derive_graine,
    graine_compte,
    graine_session,
)


def test_meme_graine_meme_sequence() -> None:
    """Deux instances de meme graine produisent exactement la meme suite."""
    premier = Aleatoire(1234)
    second = Aleatoire(1234)
    assert [premier.uniforme() for _ in range(20)] == [second.uniforme() for _ in range(20)]


def test_graines_differentes_sequences_differentes() -> None:
    assert [Aleatoire(1).uniforme() for _ in range(5)] != [
        Aleatoire(2).uniforme() for _ in range(5)
    ]


def test_derive_est_deterministe_entre_instances() -> None:
    """Un sous-flux se reconstruit a l'identique depuis la graine parente.

    C'est ce qui permet a deux processus workers de rejouer la meme session.
    """
    gauche = Aleatoire(99).derive("gestes")
    droite = Aleatoire(99).derive("gestes")
    assert [gauche.uniforme() for _ in range(10)] == [droite.uniforme() for _ in range(10)]


def test_derive_renvoie_le_meme_objet() -> None:
    """Le meme nom rend la meme instance, donc les tirages se suivent."""
    alea = Aleatoire(7)
    assert alea.derive("gestes") is alea.derive("gestes")


def test_sous_flux_differents_sont_independants() -> None:
    alea = Aleatoire(42)
    assert [alea.derive("gestes").uniforme() for _ in range(5)] != [
        alea.derive("plan").uniforme() for _ in range(5)
    ]


def test_derive_isole_les_sous_systemes() -> None:
    """LE test qui justifie la conception.

    On simule l'ajout d'un tirage dans le placement des sessions. Les gestes ne
    doivent pas bouger d'un iota, sinon comparer deux executions serait impossible.
    """
    reference = Aleatoire(2026)
    gestes_avant = [reference.derive("gestes").uniforme() for _ in range(8)]

    apres_modification = Aleatoire(2026)
    # On ajoute trois tirages dans un autre sous-systeme, comme le ferait une
    # evolution du code de placement des sessions.
    for _ in range(3):
        apres_modification.derive("placement_sessions").uniforme()
    gestes_apres = [apres_modification.derive("gestes").uniforme() for _ in range(8)]

    assert gestes_avant == gestes_apres


def test_sans_derive_tout_se_decale() -> None:
    """Demonstration du bug evite : sur un flux unique, un tirage insere decale tout."""
    plat = Aleatoire(2026)
    avant = [plat.uniforme() for _ in range(8)]

    plat_modifie = Aleatoire(2026)
    for _ in range(3):
        plat_modifie.uniforme()
    apres = [plat_modifie.uniforme() for _ in range(8)]

    assert avant != apres


def test_derive_graine_stable_entre_executions() -> None:
    """La derivation ne doit pas dependre de PYTHONHASHSEED.

    Valeur figee volontairement : si elle change, c'est que l'algorithme de
    derivation a change, et toutes les personnalites de comptes existantes
    changeraient avec lui.
    """
    assert derive_graine(0, "gestes") == 16178740557398957794
    assert derive_graine(0, "gestes") != derive_graine(0, "plan")
    assert derive_graine(1, "gestes") != derive_graine(0, "gestes")


def test_graine_compte_reconstructible() -> None:
    """La personnalite d'un compte se retrouve depuis son identifiant seul."""
    assert graine_compte("modele_fr_042") == graine_compte("modele_fr_042")
    assert graine_compte("modele_fr_042") != graine_compte("modele_fr_043")


def test_graine_session_depend_du_jour_et_du_rang() -> None:
    base = graine_compte("compte_a")
    assert graine_session(base, "2026-09-12", 0) != graine_session(base, "2026-09-12", 1)
    assert graine_session(base, "2026-09-12", 0) != graine_session(base, "2026-09-13", 0)
    assert graine_session(base, "2026-09-12", 0) == graine_session(base, "2026-09-12", 0)


def test_entier_inclut_les_bornes() -> None:
    alea = Aleatoire(5)
    tirages = {alea.entier(1, 3) for _ in range(200)}
    assert tirages == {1, 2, 3}


def test_bernoulli_respecte_la_proportion() -> None:
    alea = Aleatoire(11)
    succes = sum(alea.bernoulli(0.3) for _ in range(20_000))
    assert 0.28 < succes / 20_000 < 0.32


def test_bernoulli_bornes_extremes() -> None:
    alea = Aleatoire(3)
    assert alea.bernoulli(0.0) is False
    assert alea.bernoulli(1.0) is True
    assert alea.bernoulli(-1.0) is False


def test_choisir_respecte_les_poids() -> None:
    alea = Aleatoire(17)
    comptes = {"a": 0, "b": 0}
    for _ in range(20_000):
        comptes[alea.choisir(["a", "b"], [0.8, 0.2])] += 1
    assert 0.78 < comptes["a"] / 20_000 < 0.82


def test_choisir_normalise_des_poids_non_normalises() -> None:
    """Des poids 8 et 2 donnent exactement les memes choix que 0.8 et 0.2."""
    normalises, bruts = Aleatoire(19), Aleatoire(19)
    for _ in range(2_000):
        assert normalises.choisir(["a", "b"], [0.8, 0.2]) == bruts.choisir(["a", "b"], [8, 2])


def test_choisir_refuse_les_entrees_invalides() -> None:
    alea = Aleatoire(1)
    with pytest.raises(ValueError, match="vide"):
        alea.choisir([])
    with pytest.raises(ValueError, match="poids"):
        alea.choisir(["a", "b"], [1.0])
    with pytest.raises(ValueError, match="negatif"):
        alea.choisir(["a", "b"], [1.0, -1.0])
    with pytest.raises(ValueError, match="nulle"):
        alea.choisir(["a", "b"], [0.0, 0.0])


def test_melanger_ne_modifie_pas_l_entree() -> None:
    alea = Aleatoire(23)
    origine = [1, 2, 3, 4, 5]
    melange = alea.melanger(origine)
    assert origine == [1, 2, 3, 4, 5]
    assert sorted(melange) == origine


def test_generateur_est_un_generator_numpy() -> None:
    assert isinstance(Aleatoire(1).generateur, np.random.Generator)
