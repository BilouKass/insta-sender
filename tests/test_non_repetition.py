"""Les contraintes de non-repetition autres que le budget, appliquees depuis le 2026-10-20.

Client : "jamais 15min, re 15min, re 15min" vaut aussi pour le nombre de sessions et
les abonnements du jour ; "jamais 3 abonnements juste sur la session du matin" est
une contrainte de repartition, mesuree jour apres jour.
"""

from __future__ import annotations

from datetime import date

import pytest

from insta_sender.comportement.aleatoire import Aleatoire
from insta_sender.comportement.contraintes import ContrainteEcartMin, tirer_sous_contrainte
from insta_sender.compte.etat import EtatCompte, nouvel_etat
from insta_sender.scenario.personnalite import AjustementsJour
from insta_sender.scenario.plan_journee import (
    contrainte_profil,
    contrainte_scalaire,
    planifier_journee,
)
from insta_sender.scenario.schema import ReglesWarmup
from insta_sender.simulation.parcours import derouler_journee, simuler_compte

DEBUT = date(2026, 9, 12)


def test_le_tirage_entier_rend_des_entiers_qui_respectent_l_ecart(regles: ReglesWarmup) -> None:
    loi = regles.distributions["follows_par_jour"]
    contrainte = ContrainteEcartMin(cle="x", fenetre_jours=3, ecart_min=1.0)
    historique: list[float] = []
    for graine in range(60):
        resultat = tirer_sous_contrainte(
            loi, Aleatoire(graine), contrainte, historique, entier=True
        )
        assert resultat.valeur == int(resultat.valeur)
        if not resultat.contrainte_relachee:
            assert all(abs(resultat.valeur - ancien) >= 1.0 for ancien in historique[-3:])
        historique.append(resultat.valeur)


def test_les_declarations_sont_retrouvees_par_cle(regles: ReglesWarmup) -> None:
    assert contrainte_scalaire(regles, "nb_sessions_jour") is not None
    assert contrainte_scalaire(regles, "follows_par_jour") is not None
    assert contrainte_profil(regles, "repartition_follows_par_creneau") is not None
    assert contrainte_scalaire(regles, "inconnue") is None
    assert contrainte_profil(regles, "nb_sessions_jour") is None


def test_le_nombre_de_sessions_ne_se_repete_pas(regles: ReglesWarmup) -> None:
    """ecart_min 1 sur trois jours : jamais deux fois le meme nombre de sessions de suite."""
    contrainte = contrainte_scalaire(regles, "nb_sessions_jour")
    assert contrainte is not None
    plan = regles.plans_journee["standard"]
    neutre = AjustementsJour.neutre()
    historique: list[int] = []
    relachements = 0
    for jour in range(1, 60):
        journee = planifier_journee(
            regles, plan, neutre, Aleatoire(900 + jour), [], historique_sessions=historique
        )
        nombre = len(journee.sessions)
        if journee.contrainte_sessions_relachee:
            relachements += 1
        else:
            assert contrainte.respectee(nombre, [float(n) for n in historique]), (
                nombre,
                historique[-3:],
            )
        historique.append(nombre)
    assert relachements / 59 < 0.5, "la loi des sessions est trop etroite pour l'ecart demande"


def test_le_plafond_d_abonnements_ne_se_repete_pas_d_un_jour_a_l_autre(
    regles: ReglesWarmup,
) -> None:
    """Les plafonds quotidiens de `follows_jour` sont retenus par le compte et contraints."""
    contrainte = contrainte_scalaire(regles, "follows_par_jour")
    assert contrainte is not None
    plafonds: list[int] = []
    relachements = 0
    for journee in simuler_compte(regles, "compte_follows", range(3, 40), DEBUT):
        if journee.quotas is None or "follows_jour" not in journee.jour.quotas_actifs:
            continue
        plafond = journee.quotas.plafond("follows_jour")
        if "follows_jour" in journee.quotas.contraintes_relachees:
            relachements += 1
        elif plafonds:
            assert contrainte.respectee(plafond, [float(p) for p in plafonds]), (
                plafond,
                plafonds[-3:],
                journee.date,
            )
        plafonds.append(plafond)
    assert len(plafonds) > 20
    assert relachements / len(plafonds) < 0.5


def test_les_plafonds_du_jour_sont_persistes_dans_l_etat(regles: ReglesWarmup) -> None:
    etat = nouvel_etat(regles, "compte_plafonds")
    for numero in range(3, 8):
        derouler_journee(regles, etat, numero, DEBUT)
    cles = {cle for cle in etat.quotas.plafonds if cle[0] == "follows_jour"}
    assert cles == {("follows_jour", numero) for numero in range(3, 8)}
    relu = EtatCompte.depuis_dict(etat.vers_dict())
    assert relu.quotas.plafonds == etat.quotas.plafonds
    assert relu.historique_sessions == etat.historique_sessions
    assert relu.historique_repartition_follows == etat.historique_repartition_follows


def test_la_repartition_des_abonnements_est_mesuree(regles: ReglesWarmup) -> None:
    """Un vecteur par jour avec abonnements, normalise, et le drapeau quand il se repete."""
    contrainte = contrainte_profil(regles, "repartition_follows_par_creneau")
    assert contrainte is not None
    etat = nouvel_etat(regles, "compte_repartition")
    repetitions = 0
    for numero in range(3, 30):
        journee = derouler_journee(regles, etat, numero, DEBUT)
        repetitions += journee.repartition_follows_repetee
    assert etat.historique_repartition_follows, "aucun jour avec abonnement sur 27 jours"
    for parts in etat.historique_repartition_follows:
        assert len(parts) == len(regles.creneaux_horaires)
        assert sum(parts) == pytest.approx(1.0)
    assert 0 <= repetitions < 27
