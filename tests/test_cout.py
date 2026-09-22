"""L'estimation du cout : chaque minute facturee est rangee avec son origine.

Tranche le 2026-09-22 : publier passe avant la duree de la session, mais les
minutes ajoutees pour publier doivent se voir dans le prix, a part du budget prevu.
"""

from __future__ import annotations

import math
from datetime import date

import pytest

from insta_sender.scenario.schema import ReglesWarmup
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


def test_les_minutes_ajoutees_pour_publier_sont_facturees_a_part(
    journees: list[JourneeSimulee], regles: ReglesWarmup
) -> None:
    assert regles.facturation is not None
    for journee in journees:
        cout = estimer_cout(journee, regles.facturation)
        assert math.isclose(
            cout.minutes_ajoutees_publication, journee.placement.minutes_ajoutees
        )
        assert math.isclose(
            cout.minutes_facturees,
            cout.minutes_prevues
            + cout.minutes_ajoutees_publication
            + cout.minutes_depassement
            + cout.minutes_allumage,
        )
        assert math.isclose(
            cout.cout_publication_usd,
            cout.minutes_ajoutees_publication * regles.facturation.prix_minute_usd,
        )


def test_un_jour_de_repos_ne_coute_rien(
    journees: list[JourneeSimulee], regles: ReglesWarmup
) -> None:
    """Jour 0 : compte cree, aucune session, aucune minute."""
    assert regles.facturation is not None
    for journee in (j for j in journees if j.jour.repos):
        assert estimer_cout(journee, regles.facturation).minutes_facturees == 0


def test_chaque_session_paie_son_allumage(
    journees: list[JourneeSimulee], regles: ReglesWarmup
) -> None:
    assert regles.facturation is not None
    for journee in journees:
        cout = estimer_cout(journee, regles.facturation)
        assert cout.minutes_allumage == pytest.approx(
            len(journee.sessions) * regles.facturation.minutes_allumage_par_session
        )


def test_publier_rend_le_warmup_plus_cher_que_la_consommation_seule(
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


def test_cumuler_additionne_chaque_origine() -> None:
    un = CoutJournee(3, 20.0, 2.0, 0.5, 3.0, 0.007)
    deux = CoutJournee(2, 16.0, 0.0, 0.2, 2.0, 0.007)
    total = cumuler([un, deux])
    assert total.sessions == 5
    assert total.minutes_facturees == pytest.approx(
        un.minutes_facturees + deux.minutes_facturees
    )
    assert total.cout_usd == pytest.approx(un.cout_usd + deux.cout_usd)
