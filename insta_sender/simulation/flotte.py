"""Derouler plusieurs comptes d'un meme modele, date par date.

`simuler_compte` deroule un compte d'une traite. C'est insuffisant des que les
comptes partagent quelque chose : la regle "jamais la meme source le meme jour
sur deux comptes du meme modele" ne se verifie qu'en faisant avancer tous les
comptes ensemble, jour apres jour, sur le meme registre. C'est ce que fera
l'organisateur.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator, Mapping
from datetime import date, timedelta

from insta_sender.compte.etat import nouvel_etat
from insta_sender.scenario.schema import ReglesWarmup
from insta_sender.simulation.parcours import ChaineContenu, JourneeSimulee, derouler_journee


def simuler_modele(
    regles: ReglesWarmup,
    debuts: Mapping[str, date],
    jours: Iterable[int],
    contenu: ChaineContenu,
) -> Iterator[JourneeSimulee]:
    """Deroule des comptes neufs d'un meme modele, dans l'ordre du calendrier.

    Args:
        regles: le jeu de regles.
        debuts: pour chaque compte, la date de son jour 0. Des dates differentes
            simulent des warmups decales.
        jours: les jours du protocole a derouler pour chaque compte.
        contenu: la chaine de contenu partagee, dont le registre.

    Le meme jour de calendrier, les comptes passent dans l'ordre de leur
    identifiant.

    Raises:
        ErreurRegles: si un jour demande depasse le programme et qu'il n'existe
            pas de section maintien.
    """
    etats = {identifiant: nouvel_etat(regles, identifiant) for identifiant in debuts}
    numeros = sorted(set(jours))
    calendrier = sorted(
        (debut + timedelta(days=numero), identifiant, numero)
        for identifiant, debut in debuts.items()
        for numero in numeros
    )
    for date_jour, identifiant, numero in calendrier:
        yield derouler_journee(regles, etats[identifiant], numero, date_jour, contenu)
