"""Variabilite de la flotte : un compte se distingue des autres, et ses journees se suivent.

Deux familles de tests.

Les premiers verifient les mesures sur des donnees synthetiques dont on connait la
reponse. Sans eux, un ICC nul pourrait venir d'un calcul faux plutot que d'une
flotte de clones.

Les seconds mesurent la flotte simulee avec les regles du client, en maintien, ou
le regime est stable. Les cibles ont ete arbitrees avec Baptiste le 2026-09-17 :

- part de variance due au compte (ICC) entre 0,4 et 0,8 sur ce que le client ne
  borne pas : horaires, patience, part fil/reels, vitesse des gestes, curiosite
  pour les profils ;
- sur ce qu'il borne, le maximum que les bornes permettent : 0,3 a 0,6 sur le
  budget de minutes, 0,2 a 0,5 sur le nombre de sessions, que "plutot en 3 fois"
  plafonne vers 0,3 ; sur le like, lie a la patience par la garde "pas passe trop
  vite", Baptiste a choisi de garder la patience a sa cible et d'accepter un like
  vers 0,4, borne ici entre 0,2 et 0,5 ;
- correlation d'une journee avec la veille entre 0,1 et 0,3 sur ce que l'humeur
  porte ; jamais d'alternance ;
- aucune personnalite figee, et une flotte qui ne bouge pas en bloc une fois le
  rythme de semaine de chaque compte retire.

Avant la personnalite par compte, mesure le 2026-09-15 : ICC nul partout,
correlation de -0,3 d'un jour au suivant sur le budget, identification au hasard.

Pour lire les chiffres de la flotte : uv run python outils/mesure_variabilite.py
"""

from __future__ import annotations

import math
from datetime import date

import numpy as np
import pytest

from insta_sender.comportement.aleatoire import Aleatoire
from insta_sender.scenario.schema import ReglesWarmup
from insta_sender.simulation.variabilite import (
    METRIQUES,
    Flotte,
    LigneBilan,
    Tableau,
    autocorrelation,
    bilan,
    icc,
    identification,
    mesurer_flotte,
    synchronie,
)

NB_COMPTES = 30
JOURS = range(12, 41)
DEBUT = date(2026, 9, 12)

# Ce que le client ne borne pas : cible 0,4 a 0,8. Le nombre de sessions n'y est
# pas : "plutot en 3 fois" impose une majorite de journees a trois sessions, et
# sur trois valeurs possibles la part de variance due au compte plafonne vers 0,3.
_LIBRES = (
    "debut_premiere_session_h",
    "centre_horaire_h",
    "temps_median_reel_s",
    "part_reels",
    "taux_profil_ouvert",
    "part_gestes_rapides",
)
# Ce que l'humeur porte, par les facteurs : cible 0,1 a 0,3 d'un jour au suivant.
_HUMEUR = (
    "minutes_budget",
    "temps_median_reel_s",
    "taux_profil_ouvert",
    "part_gestes_rapides",
)


# ---------------------------------------------------------------------------
# Donnees synthetiques
# ---------------------------------------------------------------------------


def _effets_compte(graine: int, comptes: int, jours: int, part_compte: float) -> Tableau:
    """Effet fixe par compte plus bruit du jour, sans memoire. ICC vrai : part_compte."""
    generateur = Aleatoire(graine).generateur
    effets = generateur.normal(0.0, math.sqrt(part_compte), size=(comptes, 1))
    bruit = generateur.normal(0.0, math.sqrt(1.0 - part_compte), size=(comptes, jours))
    return effets + bruit


def _series_a_memoire(graine: int, comptes: int, jours: int, memoire: float) -> Tableau:
    """Series autoregressives d'ordre 1. Autocorrelation vraie au decalage 1 : memoire."""
    generateur = Aleatoire(graine).generateur
    series = np.empty((comptes, jours))
    series[:, 0] = generateur.normal(size=comptes)
    innovation = math.sqrt(1.0 - memoire**2)
    for jour in range(1, jours):
        series[:, jour] = memoire * series[:, jour - 1] + innovation * generateur.normal(
            size=comptes
        )
    return series


def _flotte_synthetique(graine: int, comptes: int, jours: int, part_compte: float) -> Flotte:
    """Une flotte dont chaque metrique a le meme ICC vrai."""
    cube = np.stack(
        [
            _effets_compte(graine + rang, comptes, jours, part_compte)
            for rang in range(len(METRIQUES))
        ],
        axis=2,
    )
    return Flotte(tuple(f"c{rang}" for rang in range(comptes)), tuple(range(jours)), cube)


# ---------------------------------------------------------------------------
# Les mesures retrouvent ce qu'on a mis dans les donnees
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("part_compte", [0.0, 0.3, 0.7])
def test_l_icc_retrouve_la_part_de_variance_due_au_compte(part_compte: float) -> None:
    """Sur 60 comptes et 30 jours, l'erreur d'estimation reste sous 0,08."""
    assert icc(_effets_compte(1, 60, 30, part_compte)) == pytest.approx(part_compte, abs=0.08)


def test_l_icc_ignore_les_valeurs_manquantes() -> None:
    """Un jour de repos ou un jour sans reel ne fausse pas la mesure."""
    serie = _effets_compte(2, 60, 30, 0.5)
    serie[::3, ::4] = np.nan
    assert icc(serie) == pytest.approx(0.5, abs=0.1)


def test_l_autocorrelation_retrouve_la_memoire_d_une_serie() -> None:
    """Une memoire de 0,6 se lit 0,6. Sans memoire, on lit le biais de centrage."""
    assert autocorrelation(_series_a_memoire(3, 60, 60, 0.6)) == pytest.approx(0.6, abs=0.08)
    assert autocorrelation(_series_a_memoire(4, 60, 60, 0.0)) == pytest.approx(
        -1 / 60, abs=0.05
    )


def test_l_autocorrelation_voit_une_alternance() -> None:
    """Jour haut, jour bas : c'est la signature d'un rejet par paires."""
    alternance = np.tile([1.0, -1.0], (40, 15)) + _effets_compte(5, 40, 30, 0.0)
    assert autocorrelation(alternance) < -0.3


def test_l_autocorrelation_ne_confond_pas_niveau_du_compte_et_memoire() -> None:
    """Des comptes tres differents les uns des autres, mais sans memoire, n'ont aucune
    autocorrelation : chaque serie est centree sur son propre compte."""
    assert abs(autocorrelation(_effets_compte(6, 60, 30, 0.9))) < 0.08


def test_le_decalage_de_sept_jours_voit_un_rythme_de_semaine() -> None:
    """Deux jours forts par semaine se retrouvent d'une semaine a l'autre."""
    semaine = np.tile([0.0, 0.0, 0.0, 0.0, 0.0, 3.0, 3.0], (40, 5))
    serie = semaine + _effets_compte(7, 40, 35, 0.0)
    assert autocorrelation(serie, decalage=7) > 0.4


def test_la_synchronie_voit_une_flotte_qui_bouge_en_bloc() -> None:
    """Un choc commun a tous les comptes, de meme variance que le bruit : environ 0,5."""
    choc = Aleatoire(8).generateur.normal(size=(1, 30))
    assert synchronie(choc + _effets_compte(9, 30, 30, 0.0)) == pytest.approx(0.5, abs=0.15)


def test_des_comptes_ressemblants_ne_sont_pas_synchrones() -> None:
    """Ressembler aux autres comptes et bouger avec eux sont deux choses differentes."""
    assert abs(synchronie(_effets_compte(10, 30, 30, 0.9))) < 0.05


def test_la_synchronie_residuelle_ignore_un_rythme_de_semaine_partage() -> None:
    """Tous les comptes forts le week-end : synchrones en brut, plus une fois le rythme retire.

    Un choc commun un jour quelconque, lui, reste visible dans les deux mesures.
    """
    jours_semaine = tuple(jour % 7 for jour in range(35))
    week_end = np.array([[3.0 if jour in (5, 6) else 0.0 for jour in jours_semaine]])
    serie = week_end + _effets_compte(11, 30, 35, 0.0)
    assert synchronie(serie) > 0.4
    assert abs(synchronie(serie, jours_semaine)) < 0.1

    choc = Aleatoire(12).generateur.normal(size=(1, 35))
    assert synchronie(choc + _effets_compte(13, 30, 35, 0.0), jours_semaine) > 0.3


def test_l_identification_reconnait_des_comptes_distincts() -> None:
    """Quand le compte explique l'essentiel de la variance, on le retrouve presque toujours."""
    assert identification(_flotte_synthetique(20, 30, 20, 0.8)) > 0.9


def test_des_clones_ne_sont_pas_identifiables() -> None:
    """Sans effet du compte, on ne fait pas mieux que le hasard, qui vaut ici 1 sur 30."""
    assert identification(_flotte_synthetique(40, 30, 20, 0.0)) < 3 / 30


# ---------------------------------------------------------------------------
# La flotte du client
# ---------------------------------------------------------------------------


@pytest.fixture(scope="module")
def flotte(regles: ReglesWarmup) -> Flotte:
    """La flotte du client en maintien, sur des jours consecutifs."""
    identifiants = [f"compte_us_{rang:04d}" for rang in range(NB_COMPTES)]
    return mesurer_flotte(regles, identifiants, JOURS, DEBUT)


@pytest.fixture(scope="module")
def mesures(flotte: Flotte) -> dict[str, LigneBilan]:
    """Le bilan de la flotte, par metrique."""
    return {ligne.metrique: ligne for ligne in bilan(flotte)}


def _hors(
    mesures: dict[str, LigneBilan], noms: tuple[str, ...], champ: str, bas: float, haut: float
) -> dict[str, float]:
    """Les metriques dont la mesure sort de [bas, haut], avec leur valeur."""
    return {
        nom: round(getattr(mesures[nom], champ), 3)
        for nom in noms
        if not bas <= getattr(mesures[nom], champ) <= haut
    }


def test_toutes_les_metriques_sont_mesurees(mesures: dict[str, LigneBilan]) -> None:
    """Une mesure a NaN signalerait un journal que la mesure ne sait plus lire.

    part_gestes_rapides lit la categorie de vitesse que le moteur ecrit dans le
    detail des gestes : si ce format change, elle tombe a NaN ici.
    """
    for ligne in mesures.values():
        valeurs = (
            ligne.moyenne,
            ligne.icc,
            ligne.autocorrelation_jour,
            ligne.autocorrelation_semaine,
            ligne.synchronie,
            ligne.synchronie_brute,
        )
        assert all(math.isfinite(valeur) for valeur in valeurs), ligne
    assert 0 < mesures["part_gestes_rapides"].moyenne < 1


def test_la_flotte_ne_bouge_pas_en_bloc(mesures: dict[str, LigneBilan]) -> None:
    """Les comptes ne levent pas le pied, ni ne forcent, les memes jours.

    Mesure une fois retire a chaque compte son propre rythme de semaine : un jour
    de rupture partage le week-end par la majorite des comptes est legitime, un
    changement de regles applique a tous le meme jour ne le serait pas.
    """
    en_bloc = _hors(mesures, METRIQUES, "synchronie", -0.15, 0.15)
    assert not en_bloc


def test_une_personnalite_n_est_pas_figee(mesures: dict[str, LigneBilan]) -> None:
    """Aucune metrique n'est presque entierement fixee par le compte.

    Un compte qui refait la meme journee est un robot, meme s'il est different
    des autres.
    """
    figees = _hors(mesures, METRIQUES, "icc", -1.0, 0.8)
    assert not figees


def test_un_compte_se_distingue_des_autres(mesures: dict[str, LigneBilan]) -> None:
    """Cible : 0,4 a 0,8 de variance due au compte sur ce que le client ne borne pas."""
    hors_cible = _hors(mesures, _LIBRES, "icc", 0.4, 0.8)
    assert not hors_cible


def test_le_budget_et_le_like_prennent_le_maximum_permis_par_les_bornes(
    mesures: dict[str, LigneBilan],
) -> None:
    """Le budget reste entre 15 et 25 minutes par compte, le like suit l'interet.

    Budget : au plus 0,6 sous ces bornes. Nombre de sessions : "plutot en 3 fois"
    plafonne vers 0,3. Like : arbitre le 2026-09-17, on garde la patience a sa
    cible et on accepte que le like la suive, par la garde "pas passe trop vite"
    et le modele de like, tous deux valides avec le client. Mesure entre 0,35 et
    0,45 selon l'echantillon : les moyennes par compte s'etalent d'environ 18 a
    36 % de reels aimes, la flotte reste a 27 %.
    """
    assert 0.3 <= mesures["minutes_budget"].icc <= 0.6, mesures["minutes_budget"]
    assert 0.2 <= mesures["taux_like_reels"].icc <= 0.5, mesures["taux_like_reels"]
    assert 0.2 <= mesures["nb_sessions"].icc <= 0.5, mesures["nb_sessions"]


def test_une_journee_ressemble_a_la_veille(mesures: dict[str, LigneBilan]) -> None:
    """Cible : 0,1 a 0,3 de correlation d'un jour au suivant sur ce que l'humeur porte.

    Les bornes du test laissent 0,02 de marge de chaque cote pour le bruit
    d'estimation, la cible reste 0,1 a 0,3.
    """
    hors_cible = _hors(mesures, _HUMEUR, "autocorrelation_jour", 0.08, 0.32)
    assert not hors_cible


def test_aucune_alternance_d_un_jour_a_l_autre(mesures: dict[str, LigneBilan]) -> None:
    """Un humain n'alterne pas jour haut, jour bas.

    Le biais de centrage d'une serie sans memoire vaut environ -1/29 sur cet
    echantillon, bien au-dessus du seuil.
    """
    alternees = _hors(mesures, METRIQUES, "autocorrelation_jour", -0.1, 1.0)
    assert not alternees


def test_on_reconnait_un_compte_a_ses_journees(flotte: Flotte) -> None:
    """Profil appris sur la premiere moitie des jours, reconnu sur la seconde.

    Le hasard vaut 1 sur 30. Avec 0,4 a 0,8 de variance due au compte sur six
    metriques, un compte se reconnait bien plus d'une fois sur cinq.
    """
    assert identification(flotte) >= 0.2
