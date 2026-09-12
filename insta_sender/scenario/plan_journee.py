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
"""

from __future__ import annotations

from dataclasses import dataclass

from insta_sender.comportement.aleatoire import Aleatoire
from insta_sender.comportement.contraintes import (
    ContrainteEcartMin,
    ResultatTirage,
    tirer_sous_contrainte,
)
from insta_sender.comportement.distributions import Loi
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
    placement_relache: bool


def _en_minutes(horloge: str) -> float:
    heures, minutes = horloge.split(":")
    return int(heures) * 60 + int(minutes)


def _en_horloge(minutes: float) -> str:
    minutes = max(0.0, minutes) % 1440
    return f"{int(minutes // 60):02d}:{int(minutes % 60):02d}"


def resoudre_loi(regles: ReglesWarmup, valeur) -> Loi:
    """Resout une loi ecrite sur place ou un renvoi vers `distributions`."""
    if hasattr(valeur, "ref"):
        _, _, nom = valeur.ref.partition(".")
        return regles.distributions[nom]
    return valeur


def _creneaux_par_nom(regles: ReglesWarmup) -> dict[str, Creneau]:
    return {creneau.nom: creneau for creneau in regles.creneaux_horaires}


def planifier_journee(
    regles: ReglesWarmup,
    plan: PlanJournee,
    chronotype: str,
    alea: Aleatoire,
    historique_minutes: list[float],
) -> JourPlanifie:
    """Construit le decoupage d'une journee pour un compte donne.

    Args:
        regles: le jeu de regles charge.
        plan: le plan de journee designe par le jour du programme.
        chronotype: la personnalite horaire du compte, qui pondere les creneaux.
        alea: le sous-flux dedie a la planification.
        historique_minutes: les budgets des jours precedents, du plus ancien au
            plus recent, pour la contrainte de non-repetition.

    Returns:
        Un `JourPlanifie`. Les deux drapeaux de relachement signalent qu'une
        contrainte n'a pas pu etre tenue, ce qui doit etre journalise : releve
        souvent, c'est le signe d'un reglage incompatible avec la loi.
    """
    contrainte = _contrainte_minutes(regles)
    loi_minutes = resoudre_loi(regles, plan.minutes_totales)

    if contrainte is not None:
        tirage: ResultatTirage = tirer_sous_contrainte(
            loi_minutes, alea.derive("minutes"), contrainte, historique_minutes
        )
        minutes, relachee = tirage.valeur, tirage.contrainte_relachee
    else:
        minutes, relachee = loi_minutes.tirer(alea.derive("minutes")), False

    nombre = max(1, resoudre_loi(regles, plan.nb_sessions).tirer_entier(alea.derive("nombre")))
    plancher = min(plan.duree_minimale_session_min / minutes, 0.95 / nombre)
    parts = plan.repartition.tirer_parts(alea.derive("parts"), nombre, part_minimale=plancher)
    durees = [minutes * part for part in parts]

    sessions, placement_relache = _placer(
        regles, plan, chronotype, alea.derive("placement"), durees
    )

    return JourPlanifie(
        minutes_totales=minutes,
        sessions=tuple(sessions),
        contrainte_relachee=relachee,
        placement_relache=placement_relache,
    )


def _contrainte_minutes(regles: ReglesWarmup) -> ContrainteEcartMin | None:
    """Retrouve la contrainte de non-repetition portant sur le budget quotidien."""
    for declaration in regles.contraintes.non_repetition:
        if declaration.cle == "minutes_par_jour" and declaration.mode == "ecart_min":
            return ContrainteEcartMin(
                cle=declaration.cle,
                fenetre_jours=declaration.fenetre_jours,
                ecart_min=declaration.ecart_min,
            )
    return None


def _placer(
    regles: ReglesWarmup,
    plan: PlanJournee,
    chronotype: str,
    alea: Aleatoire,
    durees: list[float],
) -> tuple[list[SessionPlanifiee], bool]:
    """Place les sessions dans les creneaux, du matin vers le soir.

    Les creneaux sont tires sans remise tant qu'il en reste, pour eviter de
    concentrer toutes les sessions au meme moment de la journee. Un ecart minimal
    est impose entre deux sessions ; s'il ne peut pas etre tenu, on le relache et
    on le signale plutot que de boucler.
    """
    creneaux = _creneaux_par_nom(regles)
    poids_chronotype = regles.chronotypes[chronotype].poids_creneaux

    disponibles = [nom for nom in plan.creneaux_autorises if nom in creneaux]
    choisis: list[str] = []
    restants = list(disponibles)
    for _ in durees:
        if not restants:
            restants = list(disponibles)
        poids = [poids_chronotype.get(nom, 0.0) * creneaux[nom].poids for nom in restants]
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
                alea.uniforme(ouverture, dernier_depart)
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
