"""L'empreinte du simulateur : un changement de code ne change pas un seul tirage sans le dire.

Une refonte du moteur (port `Executant`, perception typee) doit laisser les journees
simulees identiques au bit pres. Ce test les resume en une empreinte sha256 : quatre
comptes, jours 0 a 13, chaque evenement avec son libelle, son issue, sa minute, sa
duree et son detail. Une empreinte qui change est soit un bug, soit un changement de
modele voulu : dans ce cas, on la remplace ici en le disant dans le commit.

Figee le 2026-11-10, avant le chantier du port `Executant`.
"""

from __future__ import annotations

import hashlib
from datetime import date, timedelta

from insta_sender.compte.etat import nouvel_etat
from insta_sender.scenario.schema import ReglesWarmup
from insta_sender.simulation.parcours import derouler_journee

DEBUT = date(2026, 9, 12)
COMPTES = tuple(f"empreinte_{rang}" for rang in range(4))
JOURS = range(0, 14)
# Refigee le 2026-11-11 (T3) : les actions regarder_stories_a_la_une,
# parcourir_posts_recents et consulter_abonnements ont recu une loi de duree.
# Refigee le 2026-11-14 (recherche thematique) : la recherche tape de 1 a 3 termes par
# visite (nb_termes_par_recherche) et gagne sa sortie, quitter_recherche.
# Refigee le 2026-11-30 sans changement de modele : minutes et durees sont hachees au
# millionieme (`_arrondi`), l'ancienne valeur ne passait que sous Windows.
# Refigee le 2026-11-30 (A1) : les actions uniques du programme sont emises, pseudo et
# nom d'utilisateur a J1, compte professionnel a J2, bio a J6 ; seuls ces trois jours
# changent, verifie journee par journee.
EMPREINTE = "97d0b514b6eb577b882e13049031b3591382708303d1d8a1883eea6a00902a61"
"""sha256 des journees simulees de reference ; a ne changer que pour un changement de modele."""


def _arrondi(valeur: float) -> str:
    """Une minute ou une duree au millionieme, sans le bruit du dernier bit.

    `exp`, `log` et `pow`, sous les tirages lognormal, beta, gamma et binomial negatif
    de numpy, viennent de la libm de la plateforme : Windows et macOS arm64 different
    parfois d'une unite sur le dernier bit. Hacher le `repr` complet faisait donc
    changer l'empreinte d'une machine a l'autre sans qu'aucun tirage n'ait bouge.
    """
    return f"{valeur:.6f}"


def empreinte_simulation(regles: ReglesWarmup) -> str:
    """Le sha256 des journees de reference, evenement par evenement."""
    condense = hashlib.sha256()
    for compte in COMPTES:
        etat = nouvel_etat(regles, compte)
        for numero in JOURS:
            journee = derouler_journee(regles, etat, numero, DEBUT + timedelta(days=numero))
            condense.update(f"{compte}|{numero}|{journee.date}\n".encode())
            for evenement in journee.evenements():
                ligne = (
                    f"{evenement.libelle}|{evenement.issue}|{_arrondi(evenement.minute)}|"
                    f"{_arrondi(evenement.duree_s)}|{evenement.detail}\n"
                )
                condense.update(ligne.encode())
    return condense.hexdigest()


def test_les_journees_simulees_n_ont_pas_bouge(regles: ReglesWarmup) -> None:
    assert empreinte_simulation(regles) == EMPREINTE
