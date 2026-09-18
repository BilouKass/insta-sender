"""Chargement, surcharge et validation semantique du fichier de regles.

Porte depuis le prototype, avec deux ameliorations.

PyYAML est remplace par ruamel, qui attache les numeros de ligne aux noeuds. Une
erreur peut donc dire "ligne 47" au lieu de "quelque part dans
activites.parcourir_reels.corps", ce qui change tout pour qui edite le fichier a
la main.

La validation gagne le controle le plus important du projet : **aucune activite
ne peut declencher une action figurant dans `interdictions`**. Le client demande
de ne jamais commenter une publication tierce. Sans ce controle, cette exigence
ne serait qu'une probabilite basse, donc un evenement rare mais possible.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Iterator
from pathlib import Path
from typing import Any

from ruamel.yaml import YAML

from insta_sender.scenario.programme import resoudre_programme
from insta_sender.scenario.schema import Activite, ErreurRegles, Noeud, ReglesWarmup

_TOLERANCE = 1e-6


# ---------------------------------------------------------------------------
# Chemins pointes et surcharges de profil
# ---------------------------------------------------------------------------


def resoudre_chemin(donnees: Any, chemin: str) -> Any:
    """Resout un chemin pointe dans le dictionnaire brut.

    Exemple : `plans_journee.standard.duree_minimale_session_min`.
    """
    courant = donnees
    for morceau in chemin.split("."):
        courant = courant[morceau]
    return courant


def appliquer_surcharge(donnees: dict[str, Any], chemin: str, valeur: Any) -> None:
    """Ecrit une valeur a l'emplacement designe par un chemin pointe.

    Refuse d'ecrire vers un chemin inexistant : une surcharge qui cree une cle
    est presque toujours une faute de frappe dans le nom du chemin.
    """
    *debut, dernier = chemin.split(".")
    parent = resoudre_chemin(donnees, ".".join(debut)) if debut else donnees
    if dernier not in parent:
        raise ErreurRegles(f"surcharge vers un chemin inexistant : {chemin}")
    parent[dernier] = valeur


def ligne_de(donnees: Any, chemin: str) -> int | None:
    """Numero de ligne, en base 1, de la cle designee par un chemin pointe.

    Si la fin du chemin n'existe pas, renvoie la ligne du dernier morceau trouve :
    une erreur sur une reference inconnue pointe ainsi vers la section concernee.
    Renvoie None si rien n'est resolvable, ou si le document n'a pas ete charge
    par ruamel en mode conservation.
    """
    courant = donnees
    ligne: int | None = None
    for morceau in chemin.split("."):
        marques = getattr(courant, "lc", None)
        if marques is None:
            return ligne
        try:
            if isinstance(courant, dict) and morceau in courant:
                ligne = marques.key(morceau)[0] + 1
                courant = courant[morceau]
            elif isinstance(courant, list) and morceau.isdigit():
                index = int(morceau)
                ligne = marques.item(index)[0] + 1
                courant = courant[index]
            else:
                return ligne
        except (KeyError, IndexError, TypeError):
            return ligne
    return ligne


# ---------------------------------------------------------------------------
# Parcours des arbres de comportement
# ---------------------------------------------------------------------------


def _noeuds(noeud: Noeud) -> Iterator[Noeud]:
    """Parcours recursif d'un noeud et de toute sa descendance."""
    yield noeud
    if noeud.sequence:
        for enfant in noeud.sequence:
            yield from _noeuds(enfant)
    if noeud.boucle:
        yield from _noeuds(noeud.boucle.iteration)
    if noeud.choix_pondere:
        for branche in noeud.choix_pondere.branches:
            for enfant in branche.sequence:
                yield from _noeuds(enfant)
    for enfant in noeud.enchainer:
        yield from _noeuds(enfant)


def noeuds_de(activite: Activite) -> Iterator[Noeud]:
    """Tous les noeuds d'une activite, entree, corps et sortie compris."""
    for noeud in activite.entree:
        yield from _noeuds(noeud)
    if activite.corps:
        yield from _noeuds(activite.corps)
    for noeud in activite.sortie:
        yield from _noeuds(noeud)


# ---------------------------------------------------------------------------
# Validation semantique
# ---------------------------------------------------------------------------


def _somme_vaut_un(
    valeurs: Iterable[float], chemin: str, erreurs: list[str], donnees: Any
) -> None:
    total = sum(valeurs)
    if not math.isclose(total, 1.0, abs_tol=_TOLERANCE):
        ligne = ligne_de(donnees, chemin)
        position = f" (ligne {ligne})" if ligne else ""
        erreurs.append(f"{chemin}{position} : somme des poids {total:.6f} au lieu de 1.0")


def valider_semantique(regles: ReglesWarmup, donnees: Any) -> list[str]:
    """Retourne la liste des erreurs semantiques. Vide si le fichier est sain."""
    erreurs: list[str] = []

    noms_creneaux = {creneau.nom for creneau in regles.creneaux_horaires}
    noms_activites = set(regles.activites)
    noms_quotas = set(regles.quotas)
    noms_plans_journee = set(regles.plans_journee)
    noms_distributions = set(regles.distributions)
    noms_modeles = set(regles.modeles_probabilite)
    interdites = set(regles.interdictions)

    # --- 1. Le controle le plus important : les interdictions absolues ---
    for nom_activite, activite in regles.activites.items():
        for noeud in noeuds_de(activite):
            if noeud.action and noeud.action in interdites:
                ligne = ligne_de(donnees, f"activites.{nom_activite}")
                position = f" (ligne {ligne})" if ligne else ""
                erreurs.append(
                    f"activites.{nom_activite}{position} : declenche l'action "
                    f"{noeud.action!r}, qui figure dans interdictions"
                )

    # --- 2. References resolvables ---
    def verifier_reference(ref: str, contexte: str) -> None:
        tete, _, queue = ref.partition(".")
        if tete == "distributions" and queue not in noms_distributions:
            erreurs.append(f"{contexte} : distribution inconnue {queue!r}")
        elif tete == "modeles_probabilite" and queue not in noms_modeles:
            erreurs.append(f"{contexte} : modele de probabilite inconnu {queue!r}")
        elif tete not in {"distributions", "modeles_probabilite"}:
            erreurs.append(f"{contexte} : reference vers une section inconnue {tete!r}")

    for nom_activite, activite in regles.activites.items():
        for noeud in noeuds_de(activite):
            contexte = f"activites.{nom_activite}"
            for champ in ("repetitions", "duree", "pause_apres", "delai_depuis_precedent_min"):
                valeur = getattr(noeud, champ)
                if valeur is not None and hasattr(valeur, "ref"):
                    verifier_reference(valeur.ref, f"{contexte}.{champ}")
            if noeud.probabilite is not None and hasattr(noeud.probabilite, "ref"):
                verifier_reference(noeud.probabilite.ref, f"{contexte}.probabilite")
            if noeud.boucle is not None and hasattr(noeud.boucle.nb_iterations, "ref"):
                verifier_reference(noeud.boucle.nb_iterations.ref, f"{contexte}.boucle")
            if noeud.sous_activite and noeud.sous_activite not in noms_activites:
                erreurs.append(f"{contexte} : sous-activite inconnue {noeud.sous_activite!r}")
            for quota in noeud.quotas:
                if quota not in noms_quotas:
                    erreurs.append(f"{contexte} : quota inconnu {quota!r}")

    # --- 3. Personnalite : chaque trait vise quelque chose qui existe ---
    noms_facteurs = set(regles.personnalite.facteurs)
    noms_traits = set(regles.personnalite.traits)
    for nom, trait in regles.personnalite.traits.items():
        contexte = f"personnalite.traits.{nom}"
        for facteur in trait.facteurs:
            if facteur not in noms_facteurs:
                erreurs.append(f"{contexte} : facteur inconnu {facteur!r}")
        cible = trait.cible
        if cible.type == "loi" and cible.distribution not in noms_distributions:
            erreurs.append(f"{contexte} : distribution inconnue {cible.distribution!r}")
        elif cible.type == "modeles":
            for modele in cible.modeles:
                if modele not in noms_modeles:
                    erreurs.append(f"{contexte} : modele de probabilite inconnu {modele!r}")
        elif cible.type == "creneaux":
            for creneau in cible.sensibilites:
                if creneau not in noms_creneaux:
                    erreurs.append(f"{contexte} : creneau inconnu {creneau!r}")

    for nom_activite, activite in regles.activites.items():
        for noeud in noeuds_de(activite):
            if noeud.choix_pondere is None:
                continue
            for branche in noeud.choix_pondere.branches:
                for nom_trait in branche.sensibilites:
                    if nom_trait not in noms_traits:
                        erreurs.append(
                            f"activites.{nom_activite}, branche {branche.nom!r} : "
                            f"sensibilite a un trait inconnu {nom_trait!r}"
                        )

    rupture = regles.rupture
    if rupture is not None:
        _somme_vaut_un(
            rupture.ancrage_week_end.values(), "rupture.ancrage_week_end", erreurs, donnees
        )
        if rupture.distribution_minutes not in noms_distributions:
            erreurs.append(
                f"rupture.distribution_minutes : distribution inconnue "
                f"{rupture.distribution_minutes!r}"
            )
        for nom_trait in rupture.decalages_traits:
            if nom_trait not in noms_traits:
                erreurs.append(f"rupture.decalages_traits : trait inconnu {nom_trait!r}")
        if hasattr(rupture.intensite, "ref"):
            verifier_reference(rupture.intensite.ref, "rupture.intensite")

    # --- 4. Sommes de poids et enchainements ---
    for nom, plan in regles.plans_journee.items():
        _somme_vaut_un(
            plan.enchainement.etat_initial.values(),
            f"plans_journee.{nom}.enchainement.etat_initial",
            erreurs,
            donnees,
        )
        for depart, arrivees in plan.enchainement.transitions.items():
            _somme_vaut_un(
                arrivees.values(),
                f"plans_journee.{nom}.enchainement.transitions.{depart}",
                erreurs,
                donnees,
            )
            for arrivee in arrivees:
                if arrivee not in noms_activites:
                    erreurs.append(
                        f"plans_journee.{nom}.transitions : activite inconnue {arrivee!r}"
                    )
        for etat in plan.enchainement.etat_initial:
            if etat not in noms_activites:
                erreurs.append(f"plans_journee.{nom}.etat_initial : activite inconnue {etat!r}")
        for arrivee, sensibilites in plan.enchainement.sensibilites.items():
            if arrivee not in noms_activites:
                erreurs.append(
                    f"plans_journee.{nom}.enchainement.sensibilites : "
                    f"activite inconnue {arrivee!r}"
                )
            for nom_trait in sensibilites:
                if nom_trait not in noms_traits:
                    erreurs.append(
                        f"plans_journee.{nom}.enchainement.sensibilites.{arrivee} : "
                        f"trait inconnu {nom_trait!r}"
                    )
        for creneau in plan.creneaux_autorises:
            if creneau not in noms_creneaux:
                erreurs.append(f"plans_journee.{nom} : creneau inconnu {creneau!r}")

    if regles.variantes.actives and regles.variantes.bras:
        _somme_vaut_un(
            [bras.poids for bras in regles.variantes.bras], "variantes.bras", erreurs, donnees
        )

    # --- 5. Coherence du programme ---
    try:
        resolus = resoudre_programme(regles)
    except ErreurRegles as err:
        erreurs.append(str(err))
        resolus = {}

    capacites_declarees = {c for jour in resolus.values() for c in jour.capacites}
    for nom_activite, activite in regles.activites.items():
        for noeud in noeuds_de(activite):
            if noeud.requiert_capacite and noeud.requiert_capacite not in capacites_declarees:
                erreurs.append(
                    f"activites.{nom_activite} : capacite {noeud.requiert_capacite!r} "
                    "jamais debloquee par le programme"
                )

    for jour in resolus.values():
        if jour.plan_journee and jour.plan_journee not in noms_plans_journee:
            erreurs.append(f"jour {jour.jour} : plan de journee inconnu {jour.plan_journee!r}")
        for action in sorted(jour.interdits_explicites & jour.capacites):
            erreurs.append(
                f"jour {jour.jour} : {action!r} est a la fois interdit et debloque ce jour-la"
            )
        for quota in jour.quotas_actifs:
            if quota not in noms_quotas:
                erreurs.append(f"jour {jour.jour} : quota inconnu {quota!r}")

    # --- 6. Contraintes et gestes ---
    declarees = regles.contraintes.non_repetition + regles.contraintes.decorrelation_flotte
    for contrainte in declarees:
        if contrainte.mode == "disjoint" and contrainte.cle not in {
            "cibles_abonnement",
            "media_publie",
        }:
            erreurs.append(
                f"contraintes : mode disjoint sur une cle non prevue {contrainte.cle!r}"
            )

    for creneau in regles.gestes.categorie_vitesse.tables:
        if creneau not in noms_creneaux:
            erreurs.append(f"gestes.categorie_vitesse : creneau inconnu {creneau!r}")

    return erreurs


# ---------------------------------------------------------------------------
# Point d'entree
# ---------------------------------------------------------------------------


def charger_regles(
    chemin_fichier: str | Path,
    profil: str | None = None,
    variante: str | None = None,
) -> ReglesWarmup:
    """Charge, patche, valide et retourne les regles.

    Les surcharges de profil sont appliquees dans l'ordre de la chaine
    d'heritage, du plus general au plus specifique, puis le bras de variante.

    Raises:
        pydantic.ValidationError: si la structure est invalide, garde fautive
            comprise, puisque les expressions sont compilees par les validateurs.
        ErreurRegles: si la semantique est invalide, si des profils heritent en
            boucle, ou si le bras de variante demande n'existe pas.
    """
    lecteur = YAML(typ="rt")
    donnees = lecteur.load(Path(chemin_fichier).read_text(encoding="utf-8"))

    if profil:
        chaine: list[str] = []
        courant: str | None = profil
        vus: set[str] = set()
        while courant:
            if courant in vus:
                raise ErreurRegles(f"cycle d'heritage de profils sur {courant!r}")
            vus.add(courant)
            chaine.insert(0, courant)
            courant = donnees.get("profils", {}).get(courant, {}).get("herite_de")
        for nom in chaine:
            for chemin, valeur in donnees["profils"][nom].get("surcharges", {}).items():
                appliquer_surcharge(donnees, chemin, valeur)

    if variante:
        bras = next((b for b in donnees["variantes"]["bras"] if b["nom"] == variante), None)
        if bras is None:
            raise ErreurRegles(f"bras de variante inconnu : {variante!r}")
        for chemin, valeur in bras.get("surcharges", {}).items():
            appliquer_surcharge(donnees, chemin, valeur)

    regles = ReglesWarmup.model_validate(donnees)

    erreurs = valider_semantique(regles, donnees)
    if erreurs:
        raise ErreurRegles("Validation semantique echouee :\n  - " + "\n  - ".join(erreurs))

    return regles
