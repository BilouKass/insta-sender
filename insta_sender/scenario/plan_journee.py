"""Plan de journee : l'etage que le prototype n'avait pas.

Le prototype decrivait une session isolee. Le client, lui, raisonne en journees :

    "un warm up de 17 minutes ne doit pas se faire en une seule fois le soir,
     mais plutot en 3 fois, matin, apres-midi et soir, en utilisant les heures
     les plus frequentees sur Instagram"

    "entre 15 a 25 minutes de warm up, jamais a chaque fois le meme nombre de
     minutes, genre jamais 15min, re 15min, re 15min"

Ce module traduit ces deux phrases en quatre etapes.

1. Tirer le budget de minutes du jour, SOUS CONTRAINTE de non-repetition.
2. Tirer le nombre de sessions.
3. Decouper le budget en parts inegales, avec un plancher par session.
4. Placer chaque session dans un creneau de forte frequentation, en respectant
   un ecart minimal entre deux sessions.

Le plancher de l'etape 3 n'est pas cosmetique : sans lui, une loi de Dirichlet
produit regulierement des sessions de vingt secondes, ce qui est une signature
plutot qu'un comportement.

La personnalite du compte entre par les `AjustementsJour` : la loi du budget et
celle du nombre de sessions peuvent etre deplacees, et le poids de chaque creneau
multiplie par l'heure de pointe du compte. Un jour de repos eleve le plafond du
budget, et lui seul.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

from insta_sender.comportement.aleatoire import Aleatoire
from insta_sender.comportement.contraintes import (
    ContrainteEcartMin,
    ContrainteEtendueMin,
    ContrainteProfilDifferent,
    ContrainteScalaire,
    ResultatTirage,
    tirer_sous_contrainte,
)
from insta_sender.scenario.personnalite import AjustementsJour
from insta_sender.scenario.schema import Creneau, PlanJournee, ReglesWarmup

_TENTATIVES_PLACEMENT = 40


@dataclass(frozen=True)
class SessionPlanifiee:
    """Une session placee dans la journee."""

    index: int
    creneau: str
    debut_minutes: float
    duree_minutes: float

    @property
    def fin_minutes(self) -> float:
        """Minute de fin, comptee depuis minuit en heure locale du compte."""
        return self.debut_minutes + self.duree_minutes

    def horaire(self) -> str:
        """Plage horaire lisible, par exemple `08:12 - 08:19`."""
        return f"{_en_horloge(self.debut_minutes)} - {_en_horloge(self.fin_minutes)}"


@dataclass(frozen=True)
class JourPlanifie:
    """Le decoupage complet d'une journee."""

    minutes_totales: float
    sessions: tuple[SessionPlanifiee, ...]
    contrainte_relachee: bool
    """La non-repetition du budget de minutes n'a pas pu etre tenue."""
    placement_relache: bool
    contrainte_sessions_relachee: bool = False
    """La non-repetition du nombre de sessions n'a pas pu etre tenue."""


def _en_minutes(horloge: str) -> float:
    heures, minutes = horloge.split(":")
    return int(heures) * 60 + int(minutes)


def _en_horloge(minutes: float) -> str:
    minutes = max(0.0, minutes) % 1440
    return f"{int(minutes // 60):02d}:{int(minutes % 60):02d}"


def _creneaux_par_nom(regles: ReglesWarmup) -> dict[str, Creneau]:
    return {creneau.nom: creneau for creneau in regles.creneaux_horaires}


def planifier_journee(
    regles: ReglesWarmup,
    plan: PlanJournee,
    ajustements: AjustementsJour,
    alea: Aleatoire,
    historique_minutes: list[float],
    historique_sessions: Sequence[int] = (),
) -> JourPlanifie:
    """Construit le decoupage d'une journee pour un compte donne.

    Args:
        regles: le jeu de regles charge.
        plan: le plan de journee designe par le jour du programme.
        ajustements: ce que la personnalite du compte change aujourd'hui.
            `AjustementsJour.neutre()` planifie pour la population telle quelle.
        alea: le sous-flux dedie a la planification.
        historique_minutes: les budgets des jours precedents, du plus ancien au
            plus recent, pour la contrainte de non-repetition.

    Returns:
        Un `JourPlanifie`. Les deux drapeaux de relachement signalent qu'une
        contrainte n'a pas pu etre tenue, ce qui doit etre journalise : releve
        souvent, c'est le signe d'un reglage incompatible avec la loi.
    """
    contrainte = _contrainte_minutes(regles)
    loi_minutes = ajustements.loi(regles, plan.minutes_totales)

    if contrainte is not None:
        tirage: ResultatTirage = tirer_sous_contrainte(
            loi_minutes, alea.derive("minutes"), contrainte, historique_minutes
        )
        minutes, relachee = tirage.valeur, tirage.contrainte_relachee
    else:
        minutes, relachee = loi_minutes.tirer(alea.derive("minutes")), False

    loi_nombre = ajustements.loi(regles, plan.nb_sessions)
    contrainte_sessions = contrainte_scalaire(regles, "nb_sessions_jour")
    sessions_relachee = False
    if contrainte_sessions is not None:
        tirage_nombre = tirer_sous_contrainte(
            loi_nombre,
            alea.derive("nombre"),
            contrainte_sessions,
            [float(n) for n in historique_sessions],
            entier=True,
        )
        nombre, sessions_relachee = int(tirage_nombre.valeur), tirage_nombre.contrainte_relachee
    else:
        nombre = loi_nombre.tirer_entier(alea.derive("nombre"))
    nombre = max(1, nombre)
    plancher = min(plan.duree_minimale_session_min / minutes, 0.95 / nombre)
    parts = plan.repartition.tirer_parts(alea.derive("parts"), nombre, part_minimale=plancher)
    durees = [minutes * part for part in parts]

    sessions, placement_relache = _placer(
        regles,
        plan,
        ajustements.poids_creneaux,
        ajustements.inclinaison_horaire,
        alea.derive("placement"),
        durees,
    )

    return JourPlanifie(
        minutes_totales=minutes,
        sessions=tuple(sessions),
        contrainte_relachee=relachee,
        placement_relache=placement_relache,
        contrainte_sessions_relachee=sessions_relachee,
    )


def contrainte_scalaire(
    regles: ReglesWarmup, cle: str
) -> ContrainteEtendueMin | ContrainteEcartMin | None:
    """La contrainte de non-repetition scalaire declaree pour cette cle, s'il y en a une."""
    for declaration in regles.contraintes.non_repetition:
        if declaration.cle == cle and isinstance(
            declaration, ContrainteEtendueMin | ContrainteEcartMin
        ):
            return declaration
    return None


def contrainte_profil(regles: ReglesWarmup, cle: str) -> ContrainteProfilDifferent | None:
    """La contrainte de repartition declaree pour cette cle, s'il y en a une."""
    for declaration in regles.contraintes.non_repetition:
        if declaration.cle == cle and isinstance(declaration, ContrainteProfilDifferent):
            return declaration
    return None


def _contrainte_minutes(regles: ReglesWarmup) -> ContrainteScalaire | None:
    """Retrouve la contrainte de non-repetition portant sur le budget quotidien."""
    return contrainte_scalaire(regles, "minutes_par_jour")


def _placer(
    regles: ReglesWarmup,
    plan: PlanJournee,
    poids_personnalite: dict[str, float],
    inclinaison_horaire: float,
    alea: Aleatoire,
    durees: list[float],
) -> tuple[list[SessionPlanifiee], bool]:
    """Place les sessions dans les creneaux, du matin vers le soir.

    Les creneaux sont tires sans remise tant qu'il en reste, pour eviter de
    concentrer toutes les sessions au meme moment de la journee. Le poids de
    chaque creneau est celui des regles, multiplie par l'heure de pointe du
    compte, qui penche aussi l'heure de depart dans le creneau : un tirage
    uniforme eleve a la puissance exp(-inclinaison), donc plus tard pour un
    compte du soir, plus tot pour un compte du matin. Un ecart minimal est impose
    entre deux sessions ; s'il ne peut pas etre tenu, on le relache et on le
    signale plutot que de boucler.
    """
    creneaux = _creneaux_par_nom(regles)
    exposant = math.exp(-inclinaison_horaire)

    disponibles = [nom for nom in plan.creneaux_autorises if nom in creneaux]
    choisis: list[str] = []
    restants = list(disponibles)
    for _ in durees:
        if not restants:
            restants = list(disponibles)
        poids = [poids_personnalite.get(nom, 1.0) * creneaux[nom].poids for nom in restants]
        if sum(poids) <= 0:
            poids = [1.0] * len(restants)
        nom = alea.choisir(restants, poids)
        choisis.append(nom)
        restants.remove(nom)

    choisis.sort(key=lambda nom: _en_minutes(creneaux[nom].debut))

    sessions: list[SessionPlanifiee] = []
    relache = False
    fin_precedente = -1e9

    for index, (nom, duree) in enumerate(zip(choisis, durees, strict=True)):
        creneau = creneaux[nom]
        ouverture = _en_minutes(creneau.debut)
        fermeture = _en_minutes(creneau.fin)
        dernier_depart = max(ouverture, fermeture - duree)

        debut = None
        for _ in range(_TENTATIVES_PLACEMENT):
            candidat = (
                ouverture + (dernier_depart - ouverture) * alea.uniforme() ** exposant
                if dernier_depart > ouverture
                else ouverture
            )
            if candidat >= fin_precedente + plan.ecart_min_entre_sessions_min:
                debut = candidat
                break
        if debut is None:
            debut = max(ouverture, fin_precedente + plan.ecart_min_entre_sessions_min)
            if debut > dernier_depart:
                debut = dernier_depart
                relache = True

        sessions.append(
            SessionPlanifiee(index=index, creneau=nom, debut_minutes=debut, duree_minutes=duree)
        )
        fin_precedente = debut + duree

    return sessions, relache
