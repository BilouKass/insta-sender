"""Le port `Executant` et la perception typee : ce que le moteur demande au monde reel.

Chantier du 2026-11-10. Le moteur de session decide ; un `Executant` joue l'action
et dit ce qui s'est passe ; une `Perception` dit ce que l'ecran montre. En
simulation, les deux sont simules et l'empreinte du simulateur ne bouge pas.
"""

from __future__ import annotations

import inspect
from dataclasses import fields

from insta_sender.action.executant import (
    DemandeAction,
    IssueAction,
    ResultatAction,
)
from insta_sender.action.simule import ExecutantSimule
from insta_sender.comportement.aleatoire import Aleatoire
from insta_sender.perception.perception import CaracteristiquesContenu, Perception
from insta_sender.scenario.expressions import VARIABLES_CONNUES
from insta_sender.simulation.moteur import PerceptionSimulee

# -- le port ---------------------------------------------------------------------


def test_l_executant_simule_rend_la_duree_prevue_au_bit_pres() -> None:
    executant = ExecutantSimule()
    duree = 0.1 + 0.2  # un flottant qui ne s'ecrit pas exactement
    resultat = executant.executer(DemandeAction("aimer_contenu", duree, "tap"))
    assert resultat == ResultatAction(IssueAction.FAITE, duree)
    assert executant.attendre(duree) == duree


# -- perception typee ------------------------------------------------------------


def test_le_contrat_de_perception_ne_recoit_aucun_aleatoire() -> None:
    parametres = list(inspect.signature(Perception.nouveau_contenu).parameters)
    assert parametres == ["self", "orientation"]


def test_chaque_caracteristique_est_une_variable_des_gardes() -> None:
    noms = {champ.name for champ in fields(CaracteristiquesContenu)}
    assert noms <= VARIABLES_CONNUES, noms - VARIABLES_CONNUES


def test_la_perception_simulee_tire_dans_son_propre_flux() -> None:
    premiere = PerceptionSimulee(Aleatoire(7).derive("perception"))
    seconde = PerceptionSimulee(Aleatoire(7).derive("perception"))
    vues = [premiere.nouveau_contenu("niche_modele") for _ in range(20)]
    assert vues == [seconde.nouveau_contenu("niche_modele") for _ in range(20)]
    assert all(isinstance(vue, CaracteristiquesContenu) for vue in vues)
    assert list(vues[0].vers_contexte()) == [champ.name for champ in fields(vues[0])]
