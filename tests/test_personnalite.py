"""Personnalite statistique par compte : profil, humeur, jour de rupture, ajustements.

Chaque test verifie une propriete que la flotte doit tenir pour ne pas etre une
seule personne repetee, ou une garantie que la personnalite ne casse pas : les
bornes du client tiennent, un `sinon: 0.0` reste a zero, un profil se relit tel
quel, la rupture n'existe qu'apres le warmup.
"""

from __future__ import annotations

import statistics as st
from datetime import date, timedelta

import numpy as np
import pytest

from insta_sender.comportement.aleatoire import Aleatoire, graine_compte
from insta_sender.comportement.distributions import Categorielle, NormaleTronquee, ajuster_loi
from insta_sender.scenario.modeles import Reference, decaler_logit
from insta_sender.scenario.personnalite import (
    AjustementsJour,
    ProfilCompte,
    ajustements_du_jour,
    avancer_humeur,
    humeur_initiale,
    intensite_rupture,
    tirer_profil,
    valeurs_traits,
)
from insta_sender.scenario.schema import CibleBranches, ReglesWarmup, Trait
from insta_sender.simulation.parcours import JourneeSimulee, simuler_compte

DEBUT = date(2026, 9, 12)


def _profils(regles: ReglesWarmup, nombre: int) -> list[ProfilCompte]:
    return [tirer_profil(regles, graine_compte(f"compte_us_{i:04d}")) for i in range(nombre)]


# ---------------------------------------------------------------------------
# Le profil
# ---------------------------------------------------------------------------


def test_le_profil_est_reproductible_et_propre_au_compte(regles: ReglesWarmup) -> None:
    """Meme graine, meme profil ; deux comptes, deux profils."""
    graine = graine_compte("compte_us_0001")
    assert tirer_profil(regles, graine) == tirer_profil(regles, graine)
    assert tirer_profil(regles, graine) != tirer_profil(regles, graine + 1)


def test_ajouter_un_trait_ne_change_pas_les_autres(regles: ReglesWarmup) -> None:
    """Chaque trait a son sous-flux nomme : un profil deja tire ne bouge pas."""
    traits = dict(regles.personnalite.traits)
    traits["flegme"] = Trait(ecart_type_propre=1.0, cible=CibleBranches(type="branches"))
    etendues = regles.model_copy(
        update={"personnalite": regles.personnalite.model_copy(update={"traits": traits})}
    )
    graine = graine_compte("compte_us_0002")
    avant, apres = tirer_profil(regles, graine), tirer_profil(etendues, graine)
    assert apres.facteurs == avant.facteurs
    assert apres.jour_rupture == avant.jour_rupture
    assert all(apres.bruits[nom] == valeur for nom, valeur in avant.bruits.items())
    assert "flegme" in apres.bruits


def test_les_traits_sont_correles_par_les_facteurs(regles: ReglesWarmup) -> None:
    """Un compte engage aime plus ET ouvre plus de profils ; l'heure de pointe est a part."""
    humeur = dict.fromkeys(regles.personnalite.facteurs, 0.0)
    traits = [valeurs_traits(regles, profil, humeur) for profil in _profils(regles, 400)]

    def correlation(gauche: str, droite: str) -> float:
        return float(
            np.corrcoef([t[gauche] for t in traits], [t[droite] for t in traits])[0, 1]
        )

    assert correlation("curiosite", "enthousiasme") > 0.3
    assert correlation("assiduite", "vitesse") > 0.2
    assert abs(correlation("heure_de_pointe", "assiduite")) < 0.15


def test_les_traits_restent_bornes(regles: ReglesWarmup) -> None:
    """Un trait extreme ferait d'un compte une anomalie a lui seul."""
    for profil in _profils(regles, 200):
        humeur = {nom: 3.0 for nom in regles.personnalite.facteurs}
        for nom, valeur in valeurs_traits(regles, profil, humeur).items():
            assert abs(valeur) <= regles.personnalite.traits[nom].borne


def test_une_grosse_part_des_comptes_se_repose_le_week_end(regles: ReglesWarmup) -> None:
    """Tranche le 2026-09-17 : une grosse part le week-end, les autres un jour de semaine."""
    profils = _profils(regles, 400)
    assert all(profil.jour_rupture for profil in profils), "rupture declaree, jour absent"
    au_week_end = sum(set(profil.jour_rupture) <= {5, 6} for profil in profils) / len(profils)
    assert regles.rupture is not None
    assert au_week_end == pytest.approx(regles.rupture.part_week_end, abs=0.07)
    en_semaine = [profil for profil in profils if not set(profil.jour_rupture) <= {5, 6}]
    assert all(
        len(profil.jour_rupture) == 1 and profil.jour_rupture[0] < 5 for profil in en_semaine
    )


# ---------------------------------------------------------------------------
# L'humeur
# ---------------------------------------------------------------------------


def test_l_humeur_est_stationnaire_et_garde_une_part_de_la_veille(regles: ReglesWarmup) -> None:
    """Ecart-type declare, moyenne nulle, memoire d'un jour au suivant."""
    parametres = regles.personnalite.humeur
    graine = graine_compte("compte_us_0003")
    humeur = humeur_initiale(regles, graine)
    serie: list[float] = []
    for decalage in range(600):
        humeur = avancer_humeur(regles, humeur, graine, DEBUT + timedelta(days=decalage))
        serie.append(humeur["energie"])
    assert abs(st.mean(serie)) < 0.15
    assert st.pstdev(serie) == pytest.approx(parametres.ecart_type, rel=0.25)
    memoire = float(np.corrcoef(serie[:-1], serie[1:])[0, 1])
    assert memoire == pytest.approx(parametres.memoire, abs=0.1)


def test_l_humeur_derive_de_la_date(regles: ReglesWarmup) -> None:
    """Un compte repris depuis le depot retrouve l'humeur qu'il aurait eue."""
    graine = graine_compte("compte_us_0004")
    depart = humeur_initiale(regles, graine)
    jour = DEBUT + timedelta(days=20)
    assert avancer_humeur(regles, depart, graine, jour) == avancer_humeur(
        regles, depart, graine, jour
    )
    assert avancer_humeur(regles, depart, graine, jour) != avancer_humeur(
        regles, depart, graine, jour + timedelta(days=1)
    )


# ---------------------------------------------------------------------------
# Le jour de rupture
# ---------------------------------------------------------------------------


@pytest.fixture(scope="module")
def journees(regles: ReglesWarmup) -> list[JourneeSimulee]:
    """Vingt comptes du jour 1 au jour 40 : warmup puis quatre semaines de maintien."""
    return [
        journee
        for rang in range(20)
        for journee in simuler_compte(regles, f"compte_us_{rang:04d}", range(1, 41), DEBUT)
    ]


def test_la_rupture_n_existe_qu_apres_le_warmup(
    regles: ReglesWarmup, journees: list[JourneeSimulee]
) -> None:
    """Jamais du jour 0 au jour 11, ou le programme du client est prescriptif."""
    resolus = {jour.jour for jour in regles.programme}
    for journee in journees:
        numero = (journee.date - DEBUT).days
        if numero in resolus:
            assert journee.ajustements.intensite_rupture == 0.0, journee.date


def test_le_jour_de_rupture_est_stable(
    regles: ReglesWarmup, journees: list[JourneeSimulee]
) -> None:
    """Il ne tombe que le jour tire a la creation, jamais un autre."""
    par_compte: dict[str, set[int]] = {}
    for journee in journees:
        if journee.ajustements.jour_de_rupture:
            par_compte.setdefault(journee.compte, set()).add(journee.date.weekday())
    assert par_compte, "aucune rupture sur vingt comptes et quatre semaines"
    for compte, jours in par_compte.items():
        profil = tirer_profil(regles, graine_compte(compte))
        assert jours <= set(profil.jour_rupture), (compte, jours, profil.jour_rupture)


def test_le_budget_ne_depasse_25_que_le_jour_de_rupture_et_jamais_le_plafond(
    regles: ReglesWarmup, journees: list[JourneeSimulee]
) -> None:
    """Journee normale : 15 a 25. Rupture : au plus le plafond declare, parfois plus de 25."""
    assert regles.rupture is not None
    depassements = 0
    for journee in journees:
        if journee.plan is None:
            continue
        minutes = journee.plan.minutes_totales
        if journee.ajustements.jour_de_rupture:
            assert 15.0 <= minutes <= regles.rupture.minutes_max, journee.date
            depassements += minutes > 25.0
        else:
            assert 15.0 <= minutes <= 25.0, journee.date
    assert depassements > 0, "aucun jour de rupture ne depasse 25 minutes"


def test_la_rupture_penche_vers_le_soir_et_vers_moins_de_sessions(
    journees: list[JourneeSimulee],
) -> None:
    """Le plus gros de la rupture ne coute rien : plus tard, en moins de sessions."""
    en_rupture = [j for j in journees if j.plan and j.ajustements.jour_de_rupture]
    ordinaires = [
        j
        for j in journees
        if j.plan and not j.ajustements.jour_de_rupture and j.jour.jour >= 12
    ]
    assert en_rupture and ordinaires

    def centre_horaire(journee: JourneeSimulee) -> float:
        assert journee.plan is not None
        return st.mean(s.debut_minutes + s.duree_minutes / 2 for s in journee.plan.sessions)

    def sessions(journee: JourneeSimulee) -> float:
        assert journee.plan is not None
        return len(journee.plan.sessions)

    assert st.mean(map(centre_horaire, en_rupture)) > st.mean(map(centre_horaire, ordinaires))
    assert st.mean(map(sessions, en_rupture)) < st.mean(map(sessions, ordinaires))


# ---------------------------------------------------------------------------
# Les ajustements
# ---------------------------------------------------------------------------


def test_les_ajustements_neutres_ne_changent_rien(regles: ReglesWarmup) -> None:
    neutre = AjustementsJour.neutre()
    reference = Reference(ref="distributions.minutes_par_jour")
    assert neutre.loi(regles, reference) is regles.distributions["minutes_par_jour"]
    assert neutre.sensibilite({"patience": 0.7}) == 1.0
    assert not neutre.jour_de_rupture


def test_le_decalage_logit_garde_zero_et_un() -> None:
    """Un trait ne rend jamais possible une action que le modele interdit."""
    assert decaler_logit(0.0, 5.0) == 0.0
    assert decaler_logit(1.0, -5.0) == 1.0
    assert decaler_logit(0.5, 0.0) == 0.5
    assert 0.5 < decaler_logit(0.5, 1.0) < 1.0
    assert decaler_logit(0.2, 1.0) == pytest.approx(0.4046, abs=1e-3)


def test_une_loi_deplacee_garde_ses_bornes() -> None:
    """La personnalite ne fait jamais sortir un budget ordinaire de 15 a 25."""
    loi = NormaleTronquee(type="normale_tronquee", moyenne=19.5, ecart_type=3.2, min=15, max=25)
    haute = ajuster_loi(loi, +40.0)
    assert isinstance(haute, NormaleTronquee)
    assert haute.moyenne == 25.0 and haute.max == 25.0
    tirages = [haute.tirer(Aleatoire(7)) for _ in range(50)]
    assert all(15 <= t <= 25 for t in tirages)
    repos = ajuster_loi(loi, 8.0, plafond=30.0)
    assert isinstance(repos, NormaleTronquee)
    assert repos.max == 30.0 and repos.moyenne == pytest.approx(27.5)
    assert ajuster_loi(loi, 0.0) is loi


def test_une_categorielle_penchee_reste_une_loi(regles: ReglesWarmup) -> None:
    """Les poids penches somment a un et la moyenne suit le sens du decalage."""
    loi = regles.distributions["nb_sessions_jour"]
    assert isinstance(loi, Categorielle)

    def moyenne(penchee: object) -> float:
        assert isinstance(penchee, Categorielle)
        assert sum(penchee.valeurs.values()) == pytest.approx(1.0)
        return sum(v * p for v, p in penchee.valeurs.items())

    assert moyenne(ajuster_loi(loi, +1.0)) > moyenne(loi) > moyenne(ajuster_loi(loi, -1.0))


def test_la_table_de_vitesse_penchee_reste_une_table(regles: ReglesWarmup) -> None:
    """Un compte vif tire plus de gestes rapides ; chaque table somme toujours a un."""
    table = regles.gestes.categorie_vitesse
    vif, pose = table.inclinee(+1.0), table.inclinee(-1.0)
    for creneau in table.tables:
        assert sum(vif.tables[creneau].values()) == pytest.approx(1.0)
        rapides = ("rapide", "frenetique")
        assert (
            sum(vif.tables[creneau][c] for c in rapides)
            > sum(table.tables[creneau][c] for c in rapides)
            > sum(pose.tables[creneau][c] for c in rapides)
        )
    assert table.inclinee(0.0) is table


def test_la_rupture_decale_les_traits_et_le_budget(regles: ReglesWarmup) -> None:
    """A intensite pleine : heure de pointe vers le soir, moins de sessions, budget elargi."""
    assert regles.rupture is not None
    profil = tirer_profil(regles, graine_compte("compte_us_0005"))
    humeur = dict.fromkeys(regles.personnalite.facteurs, 0.0)
    calme = ajustements_du_jour(regles, profil, humeur, 0.0)
    plein = ajustements_du_jour(regles, profil, humeur, 1.0)
    assert plein.traits["heure_de_pointe"] > calme.traits["heure_de_pointe"]
    assert plein.traits["fractionnement"] < calme.traits["fractionnement"]
    loi = plein.lois["minutes_par_jour"]
    assert isinstance(loi, NormaleTronquee)
    assert loi.max == regles.rupture.minutes_max
    assert "minutes_par_jour" not in calme.lois or isinstance(
        calme.lois["minutes_par_jour"], NormaleTronquee
    )


def test_l_intensite_est_nulle_hors_du_jour_de_rupture(regles: ReglesWarmup) -> None:
    graine = graine_compte("compte_us_0006")
    profil = tirer_profil(regles, graine)
    jour = DEBUT + timedelta(days=30)
    while jour.weekday() in profil.jour_rupture:
        jour += timedelta(days=1)
    assert intensite_rupture(regles, profil, graine, jour, en_maintien=True) == 0.0
    while jour.weekday() not in profil.jour_rupture:
        jour += timedelta(days=1)
    assert intensite_rupture(regles, profil, graine, jour, en_maintien=False) == 0.0
