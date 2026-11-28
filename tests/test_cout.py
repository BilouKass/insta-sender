"""L'estimation du cout sur un iPhone ALI Remote loue au mois, en credits.

Revise le 2026-11-10 pour ALI Remote (decision Q1). Chaque journee paie sa part de
loyer, repos compris ; l'occupation reste rangee par origine (publier passe avant
la duree, mais les minutes ajoutees pour publier se voient a part du budget
prevu) ; les actions, la perception, les fichiers envoyes et les requetes se
comptent en credits contre la part incluse du compte.
"""

from __future__ import annotations

import math
from dataclasses import fields, replace
from datetime import date

import pytest

from insta_sender.scenario.schema import Facturation, ReglesWarmup
from insta_sender.simulation.cout import _ADDITIFS, CoutJournee, cumuler, estimer_cout
from insta_sender.simulation.parcours import JourneeSimulee, simuler_compte
from insta_sender.transport.consommation import Poste
from insta_sender.transport.profils import MODELE_COUT_ALIREMOTE

DEBUT = date(2026, 9, 12)
PALIERS = {1: 49.0, 10: 45.0, 30: 40.0, 100: 35.0}


@pytest.fixture(scope="module")
def journees(regles: ReglesWarmup) -> list[JourneeSimulee]:
    """Vingt comptes, du jour 0 au jour 13 : warmup et premiers jours de maintien."""
    return [
        journee
        for index in range(20)
        for journee in simuler_compte(regles, f"compte_cout_{index}", range(0, 14), DEBUT)
    ]


@pytest.fixture(scope="module")
def facturation(regles: ReglesWarmup) -> Facturation:
    assert regles.facturation is not None
    return regles.facturation


# -- le bareme du fichier de regles et celui du transport ------------------------


def test_le_bareme_des_regles_est_celui_du_transport(facturation: Facturation) -> None:
    """Deux sources pour les memes chiffres : ce test les empeche de diverger."""
    modele = MODELE_COUT_ALIREMOTE
    poids = {
        Poste.REQUETE: facturation.credits_par_requete,
        Poste.ACTION: facturation.credits_par_action,
        Poste.CAPTURE: facturation.credits_par_capture,
        Poste.MINUTE_FLUX: facturation.credits_par_minute_flux,
        Poste.ENVOI: facturation.credits_par_envoi,
    }
    for poste, credits in poids.items():
        assert modele.charge(poste) == {"credits": credits}, poste
    assert modele.inclus_par_appareil == {"credits": facturation.credits_inclus_par_iphone}
    assert modele.inclus_par_agence == {"credits": facturation.credits_inclus_par_agence}
    assert modele.prix_depassement["credits"] == pytest.approx(
        facturation.prix_mille_credits_usd / 1000
    )


# -- occupation et loyer ---------------------------------------------------------


def test_les_minutes_ajoutees_pour_publier_sont_comptees_a_part(
    journees: list[JourneeSimulee], facturation: Facturation
) -> None:
    for journee in journees:
        cout = estimer_cout(journee, facturation)
        assert math.isclose(
            cout.minutes_ajoutees_publication, journee.placement.minutes_ajoutees
        )
        assert math.isclose(
            cout.minutes_occupation,
            cout.minutes_prevues + cout.minutes_ajoutees_publication + cout.minutes_depassement,
        )


def test_un_jour_de_repos_paie_son_loyer_sans_rien_consommer(
    journees: list[JourneeSimulee], facturation: Facturation
) -> None:
    """Jour 0 : compte cree, aucune session, mais l'iPhone est loue quand meme."""
    repos = [j for j in journees if j.jour.repos]
    assert repos
    for journee in repos:
        cout = estimer_cout(journee, facturation)
        assert cout.minutes_occupation == 0 and cout.credits == 0
        assert cout.cout_usd == pytest.approx(facturation.prix_jour_par_compte_usd)


def test_le_loyer_est_le_meme_chaque_jour(
    journees: list[JourneeSimulee], facturation: Facturation
) -> None:
    """Le temps d'activite ne change pas le loyer : un jour charge vaut un jour de repos."""
    prix = {estimer_cout(j, facturation).cout_loyer_usd for j in journees}
    assert len(prix) == 1
    assert prix.pop() == pytest.approx(49.0 / 30.0)


def test_le_loyer_suit_le_palier_la_remise_la_connectivite_et_le_partage() -> None:
    """Dix iPhones a l'annee, une SIM, un routeur Wi-Fi pour vingt, deux comptes chacun."""
    facturation = Facturation(
        prix_iphone_mois_par_palier=PALIERS,
        remise_annuelle=0.20,
        taille_flotte=10,
        connectivite_iphone_mois_usd=11.0,
        sortie_wifi_mois_usd=90.0,
        iphones_par_sortie_wifi=20,
        comptes_par_iphone=2,
        jours_par_mois=30,
    )
    assert facturation.prix_iphone_mois_usd == 45.0
    assert facturation.prix_iphone_mois_remise_usd == pytest.approx(45 * 0.80)
    assert facturation.loyer_iphone_mois_usd == pytest.approx(36.0 + 11.0 + 4.5)
    assert facturation.prix_jour_par_compte_usd == pytest.approx(51.5 / 2 / 30)


@pytest.mark.parametrize(
    ("flotte", "prix"), [(1, 49.0), (9, 49.0), (10, 45.0), (29, 45.0), (30, 40.0), (150, 35.0)]
)
def test_le_prix_de_l_iphone_suit_le_palier_atteint(flotte: int, prix: float) -> None:
    facturation = Facturation(prix_iphone_mois_par_palier=PALIERS, taille_flotte=flotte)
    assert facturation.prix_iphone_mois_usd == prix


def test_un_bareme_sans_prix_a_partir_d_un_iphone_est_refuse() -> None:
    with pytest.raises(ValueError, match="a partir de 1 iPhone"):
        Facturation(prix_iphone_mois_par_palier={10: 45.0})


# -- credits ---------------------------------------------------------------------


def test_les_credits_sont_la_somme_des_postes(
    journees: list[JourneeSimulee], facturation: Facturation
) -> None:
    for journee in journees:
        cout = estimer_cout(journee, facturation)
        assert cout.credits == (
            cout.requetes * 1
            + cout.actions * 2
            + cout.captures * 10
            + cout.minutes_flux * 20
            + cout.fichiers_envoyes * 50
        )
        assert cout.requetes == 2 * cout.sessions
        if journee.sessions:
            assert cout.actions > 0 and cout.captures == 0
            assert cout.minutes_flux >= math.floor(cout.minutes_occupation)


def test_une_journee_qui_publie_envoie_des_fichiers(
    journees: list[JourneeSimulee], facturation: Facturation
) -> None:
    for journee in journees:
        cout = estimer_cout(journee, facturation)
        if journee.jour.publications and journee.sessions:
            assert cout.fichiers_envoyes > 0
        if not journee.jour.publications:
            assert cout.fichiers_envoyes == 0


def test_en_perception_par_capture_chaque_action_paie_sa_capture(
    journees: list[JourneeSimulee], facturation: Facturation
) -> None:
    par_capture = facturation.model_copy(update={"perception": "capture"})
    for journee in journees:
        cout = estimer_cout(journee, par_capture)
        assert cout.captures == cout.actions and cout.minutes_flux == 0


def test_un_compte_par_iphone_tient_dans_les_credits_inclus(
    journees: list[JourneeSimulee], facturation: Facturation
) -> None:
    """Le protocole tient dans la part incluse du compte : rien n'est facture a l'usage."""
    assert facturation.credits_inclus_par_compte == 8_500
    for journee in journees:
        cout = estimer_cout(journee, facturation)
        assert cout.credits <= facturation.credits_inclus_par_compte
        assert not cout.forfait_depasse


def test_dix_comptes_par_iphone_depassent_et_paient_au_millier(
    journees: list[JourneeSimulee], facturation: Facturation
) -> None:
    dix = facturation.model_copy(update={"comptes_par_iphone": 10})
    assert dix.credits_inclus_par_compte == pytest.approx(850)
    actives = [estimer_cout(j, dix) for j in journees if j.sessions]
    assert any(c.forfait_depasse for c in actives)
    for cout in actives:
        assert cout.credits_hors_forfait == pytest.approx(max(0.0, cout.credits - 850))
        assert cout.cout_depassement_usd == pytest.approx(cout.credits_hors_forfait * 0.45e-3)


def test_publier_occupe_plus_que_la_consommation_seule(
    journees: list[JourneeSimulee], facturation: Facturation
) -> None:
    """Les jours qui publient ajoutent des minutes ; ceux qui ne publient pas, jamais."""
    for journee in journees:
        if not journee.jour.publications:
            assert journee.placement.minutes_ajoutees == 0
    total = cumuler(estimer_cout(j, facturation) for j in journees)
    assert total.minutes_ajoutees_publication > 0
    assert total.minutes_ajoutees_publication < 0.25 * total.minutes_prevues


# -- cumul -----------------------------------------------------------------------


def test_chaque_champ_est_additif_ou_un_prix() -> None:
    noms = {champ.name for champ in fields(CoutJournee)}
    assert set(_ADDITIFS) | {"prix_jour_usd", "prix_mille_credits_usd"} == noms


def test_cumuler_additionne_chaque_poste_et_les_jours() -> None:
    un = CoutJournee(
        jours=1,
        sessions=3,
        minutes_prevues=20.0,
        minutes_ajoutees_publication=2.0,
        minutes_depassement=0.5,
        requetes=6,
        actions=300,
        minutes_flux=24,
        fichiers_envoyes=3,
        credits=1236,
        prix_jour_usd=1.6,
        prix_mille_credits_usd=0.45,
    )
    deux = replace(un, sessions=2, credits=9000, credits_hors_forfait=500.0)
    total = cumuler([un, deux])
    assert total.jours == 2 and total.sessions == 5 and total.actions == 600
    assert total.minutes_occupation == pytest.approx(
        un.minutes_occupation + deux.minutes_occupation
    )
    assert total.credits == 10_236 and total.credits_hors_forfait == 500.0
    assert total.forfait_depasse
    assert total.cout_usd == pytest.approx(un.cout_usd + deux.cout_usd)
    assert deux.cout_depassement_usd == pytest.approx(0.225)
