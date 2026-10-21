"""L'estimation du cout sur un iPhone iRemotech loue au mois.

Revise le 2026-10-15 : plus de minute facturee. Chaque journee paie sa part de
loyer, repos compris ; l'occupation reste rangee par origine (tranche le
2026-09-22 : publier passe avant la duree, mais les minutes ajoutees pour publier
doivent se voir a part du budget prevu) ; les actions et les trames se comptent
contre le forfait du jour.
"""

from __future__ import annotations

import math
from datetime import date

import pytest

from insta_sender.scenario.schema import Facturation, ReglesWarmup
from insta_sender.simulation.cout import CoutJournee, cumuler, estimer_cout
from insta_sender.simulation.parcours import JourneeSimulee, simuler_compte

DEBUT = date(2026, 9, 12)


@pytest.fixture(scope="module")
def journees(regles: ReglesWarmup) -> list[JourneeSimulee]:
    """Vingt comptes, du jour 0 au jour 13 : warmup et premiers jours de maintien."""
    return [
        journee
        for index in range(20)
        for journee in simuler_compte(regles, f"compte_cout_{index}", range(0, 14), DEBUT)
    ]


def test_les_minutes_ajoutees_pour_publier_sont_comptees_a_part(
    journees: list[JourneeSimulee], regles: ReglesWarmup
) -> None:
    assert regles.facturation is not None
    for journee in journees:
        cout = estimer_cout(journee, regles.facturation)
        assert math.isclose(
            cout.minutes_ajoutees_publication, journee.placement.minutes_ajoutees
        )
        assert math.isclose(
            cout.minutes_occupation,
            cout.minutes_prevues + cout.minutes_ajoutees_publication + cout.minutes_depassement,
        )


def test_un_jour_de_repos_paie_son_loyer_sans_rien_occuper(
    journees: list[JourneeSimulee], regles: ReglesWarmup
) -> None:
    """Jour 0 : compte cree, aucune session, mais l'iPhone est loue quand meme."""
    assert regles.facturation is not None
    repos = [j for j in journees if j.jour.repos]
    assert repos
    for journee in repos:
        cout = estimer_cout(journee, regles.facturation)
        assert cout.minutes_occupation == 0
        assert cout.actions == 0 and cout.trames == 0
        assert cout.cout_usd == pytest.approx(regles.facturation.prix_jour_par_compte_usd)


def test_le_loyer_est_le_meme_chaque_jour(
    journees: list[JourneeSimulee], regles: ReglesWarmup
) -> None:
    """Le temps d'activite ne coute rien de plus : un jour charge vaut un jour de repos."""
    assert regles.facturation is not None
    prix = {estimer_cout(j, regles.facturation).cout_loyer_usd for j in journees}
    assert len(prix) == 1
    assert prix.pop() == pytest.approx(50.0 / 30.0)


def test_le_depassement_se_paie_au_millier_d_actions() -> None:
    journee = CoutJournee(1, 3, 20.0, 0.0, 0.0, 640, 2700, 140, 0, 50.0 / 30.0, 0.10)
    assert journee.cout_depassement_usd == pytest.approx(0.014)
    assert journee.cout_usd == pytest.approx(50.0 / 30.0 + 0.014)
    sans = CoutJournee(1, 3, 20.0, 0.0, 0.0, 300, 2700, 0, 0, 50.0 / 30.0, 0.10)
    assert sans.cout_usd == pytest.approx(sans.cout_loyer_usd)


def test_une_journee_consomme_des_actions_et_des_trames_dans_le_forfait(
    journees: list[JourneeSimulee], regles: ReglesWarmup
) -> None:
    """Le protocole tient dans le forfait du jour : rien n'est facture a l'usage."""
    assert regles.facturation is not None
    for journee in journees:
        cout = estimer_cout(journee, regles.facturation)
        if journee.sessions:
            assert cout.actions > 0
            assert cout.trames == round(
                cout.minutes_occupation * 60 * regles.facturation.trames_par_seconde
            )
        assert cout.actions <= regles.facturation.actions_incluses_par_jour
        assert cout.trames <= regles.facturation.trames_incluses_par_jour
        assert not cout.forfait_depasse


def test_publier_occupe_plus_que_la_consommation_seule(
    journees: list[JourneeSimulee], regles: ReglesWarmup
) -> None:
    """Les jours qui publient ajoutent des minutes ; ceux qui ne publient pas, jamais."""
    assert regles.facturation is not None
    for journee in journees:
        if not journee.jour.publications:
            assert journee.placement.minutes_ajoutees == 0
    total = cumuler(estimer_cout(j, regles.facturation) for j in journees)
    assert total.minutes_ajoutees_publication > 0
    assert total.minutes_ajoutees_publication < 0.25 * total.minutes_prevues


def test_cumuler_additionne_chaque_origine_et_les_jours() -> None:
    un = CoutJournee(1, 3, 20.0, 2.0, 0.5, 40, 2700, 0, 0, 1.6)
    deux = CoutJournee(1, 2, 16.0, 0.0, 0.2, 600, 80_000, 100, 8_000, 1.6)
    total = cumuler([un, deux])
    assert total.jours == 2 and total.sessions == 5
    assert total.minutes_occupation == pytest.approx(
        un.minutes_occupation + deux.minutes_occupation
    )
    assert total.actions == 640 and total.trames == 82_700
    assert total.actions_hors_forfait == 100 and total.trames_hors_forfait == 8_000
    assert total.forfait_depasse
    assert total.cout_usd == pytest.approx(un.cout_usd + deux.cout_usd)


def test_le_loyer_suit_les_remises_la_connectivite_et_le_partage() -> None:
    """Dix iPhones a l'annee, SIM 50 Go, une sortie Wi-Fi US pour cinq, deux comptes chacun."""
    facturation = Facturation(
        prix_iphone_mois_usd=50.0,
        remises_volume={10: 0.05, 25: 0.10},
        remise_annuelle=0.20,
        taille_flotte=10,
        connectivite_iphone_mois_usd=15.0,
        sortie_wifi_mois_usd=40.0,
        iphones_par_sortie_wifi=5,
        comptes_par_iphone=2,
        jours_par_mois=30,
    )
    assert facturation.remise_volume == 0.05
    assert facturation.prix_iphone_mois_remise_usd == pytest.approx(50 * 0.95 * 0.80)
    assert facturation.loyer_iphone_mois_usd == pytest.approx(38.0 + 15.0 + 8.0)
    assert facturation.prix_jour_par_compte_usd == pytest.approx(61.0 / 2 / 30)


def test_sans_remise_atteinte_le_prix_est_le_prix_de_base() -> None:
    facturation = Facturation(
        prix_iphone_mois_usd=50.0, remises_volume={10: 0.05}, taille_flotte=9
    )
    assert facturation.remise_volume == 0.0
    assert facturation.prix_jour_par_compte_usd == pytest.approx(50.0 / 30.0)
