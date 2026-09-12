"""
Simulation a blanc du fichier de regles : aucun telephone, aucun geste envoye.

But : verifier que les regles font bien ce qu'on croit AVANT de les mettre en
production sur un compte. On echantillonne N sessions (par journees completes,
pour exercer aussi les quotas journaliers) et on sort des statistiques agregees.

Ce que le rapport permet de controler
-------------------------------------
* la duree des sessions et le nombre d'elements vus par session ;
* le taux de like PAR TRANCHE de temps de visionnage (verifie la logistique) ;
* le taux d'abonnement CONDITIONNEL (profil ouvert et temps >= 15 s) ;
* la frequence des retours arriere et leur declencheur ;
* la repartition des categories de vitesse par creneau horaire ;
* les totaux journaliers de likes / abonnements face aux quotas.

Simplification assumee du simulateur (documentee) : la latence reseau et la
selection reelle du geste dans la base ne sont pas rejouees ; on suppose que
le geste choisi respecte sa categorie de vitesse. Le simulateur valide les
REGLES, pas le pilote uiautomator2 / evdev.
"""

from __future__ import annotations

import argparse
import math
import random
import statistics
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from expressions import compiler_expression
from schema_regles import charger_regles

CATEGORIES_VITESSE = ["tres_lent", "lent", "moyen", "rapide", "frenetique"]


# =========================================================================
# 1. Tirage des lois
# =========================================================================


class Tireur:
    """Echantillonnage des lois declarees dans le fichier de regles."""

    def __init__(self, donnees: dict, alea: random.Random) -> None:
        self.donnees = donnees
        self.alea = alea
        self.derniere_categorie: dict[str, str] = {}

    def resoudre(self, specification: Any) -> Any:
        """Suit une reference {ref: famille.nom} ou renvoie la spec telle quelle."""
        if isinstance(specification, dict) and "ref" in specification:
            famille, _, nom = specification["ref"].partition(".")
            return self.donnees[famille][nom]
        return specification

    def tirer(self, specification: Any, contexte: dict) -> Any:
        loi = self.resoudre(specification)
        if not isinstance(loi, dict):
            return loi
        type_loi = loi["type"]
        methode = getattr(self, f"_tirer_{type_loi}")
        return self._borner(methode(loi, contexte), loi)

    # -- lois continues ---------------------------------------------------
    def _borner(self, valeur, loi):
        if not isinstance(valeur, (int, float)) or isinstance(valeur, bool):
            return valeur
        if loi.get("min") is not None:
            valeur = max(valeur, loi["min"])
        if loi.get("max") is not None:
            valeur = min(valeur, loi["max"])
        return valeur

    def _tirer_constante(self, loi, _ctx):
        return loi["valeur"]

    def _tirer_uniforme(self, loi, _ctx):
        return self.alea.uniform(loi["min"], loi["max"])

    def _tirer_normale_tronquee(self, loi, _ctx):
        for _ in range(20):
            valeur = self.alea.gauss(loi["moyenne"], loi["ecart_type"])
            if loi["min"] <= valeur <= loi["max"]:
                return valeur
        return min(max(loi["moyenne"], loi["min"]), loi["max"])

    def _tirer_lognormale(self, loi, _ctx):
        return math.exp(self.alea.gauss(loi["mu_log"], loi["sigma_log"]))

    def _tirer_exponentielle(self, loi, _ctx):
        return self.alea.expovariate(loi["lambda"])

    # -- lois de comptage --------------------------------------------------
    def _poisson(self, lam: float) -> int:
        if lam < 30:
            seuil, k, produit = math.exp(-lam), 0, self.alea.random()
            while produit > seuil:
                k += 1
                produit *= self.alea.random()
            return k
        return max(0, round(self.alea.gauss(lam, math.sqrt(lam))))

    def _tirer_poisson(self, loi, _ctx):
        return self._poisson(loi["lambda"])

    def _tirer_negative_binomiale(self, loi, _ctx):
        """Melange Gamma-Poisson : surdispersion, queue longue realiste."""
        lam = self.alea.gammavariate(loi["r"], (1 - loi["p"]) / loi["p"])
        return self._poisson(lam)

    # -- lois discretes / composees ---------------------------------------
    def _tirer_categorielle(self, loi, _ctx):
        cles = list(loi["valeurs"])
        return self.alea.choices(cles, weights=[loi["valeurs"][c] for c in cles])[0]

    def _tirer_melange(self, loi, contexte):
        composante = self.alea.choices(
            loi["composantes"], weights=[c["poids"] for c in loi["composantes"]]
        )[0]
        return self.tirer(composante["loi"], contexte)

    def _tirer_categorielle_conditionnelle(self, loi, contexte):
        """Categorie de vitesse : table selon le creneau + persistance markovienne."""
        table = loi["tables"][contexte[loi["condition"]]]
        persistance = loi.get("persistance")
        if persistance:
            precedente = self.derniere_categorie.get(persistance["cle"])
            if precedente and self.alea.random() < persistance["p_conserver"]:
                return precedente
        cles = list(table)
        tiree = self.alea.choices(cles, weights=[table[c] for c in cles])[0]
        if persistance:
            self.derniere_categorie[persistance["cle"]] = tiree
        return tiree


# =========================================================================
# 2. Evaluation des probabilites
# =========================================================================


class EvaluateurProbabilite:
    """Transforme un modele de probabilite + contexte en un flottant de [0,1]."""

    def __init__(self, donnees: dict) -> None:
        self.donnees = donnees
        self._cache: dict[str, Any] = {}

    def _expression(self, source: str):
        if source not in self._cache:
            self._cache[source] = compiler_expression(source)
        return self._cache[source]

    def evaluer_garde(self, source: str, contexte: dict, fonctions: dict) -> bool:
        return bool(self._expression(source).evaluer(contexte, fonctions))

    def evaluer(self, specification: Any, contexte: dict, fonctions: dict) -> float:
        if specification is None:
            return 1.0
        if isinstance(specification, (int, float)):
            return float(specification)
        modele = specification
        if "ref" in modele:
            famille, _, nom = modele["ref"].partition(".")
            modele = self.donnees[famille][nom]

        type_modele = modele["type"]
        if type_modele == "constante":
            probabilite = modele["valeur"]
        elif type_modele == "paliers":
            valeur = contexte.get(modele["variable"], 0.0)
            probabilite = modele["sinon"]
            for palier in modele["paliers"]:
                if valeur <= palier["jusqua"]:
                    probabilite = palier["valeur"]
                    break
        elif type_modele == "logistique":
            score = modele["ordonnee_origine"]
            for variable, coefficient in modele["variables"].items():
                score += coefficient * float(contexte.get(variable, 0.0))
            probabilite = 1.0 / (1.0 + math.exp(-score))
        elif type_modele == "cas":
            probabilite = modele["sinon"]
            for cas in modele["cas"]:
                if self.evaluer_garde(cas["si"], contexte, fonctions):
                    probabilite = cas["valeur"]
                    break
        else:  # pragma: no cover - le schema interdit les autres types
            raise ValueError(f"type de modele inconnu : {type_modele}")

        for modulateur in modele.get("modulateurs", []):
            valeur = contexte.get(modulateur["par"])
            if modulateur.get("type") == "paliers":
                facteur = modulateur["sinon"]
                for palier in modulateur["paliers"]:
                    if valeur is not None and valeur <= palier["jusqua"]:
                        facteur = palier["facteur"]
                        break
            else:
                facteur = modulateur["facteurs"].get(str(valeur), 1.0)
            probabilite *= facteur

        borne = modele.get("borne", {"min": 0.0, "max": 1.0})
        return min(max(probabilite, borne.get("min", 0.0)), borne.get("max", 1.0))


# =========================================================================
# 3. Compteurs de quotas
# =========================================================================


class Quotas:
    """Compteurs par fenetre glissante, simplifies a l'heure et a la journee."""

    def __init__(self, definitions: dict) -> None:
        self.definitions = definitions
        self.compteurs: dict[str, float] = defaultdict(float)
        self.saturations: Counter = Counter()

    def nouvelle_journee(self) -> None:
        self.compteurs.clear()

    def nouvelle_heure(self) -> None:
        for nom, definition in self.definitions.items():
            if definition["fenetre"].endswith("h") and int(definition["fenetre"][:-1]) <= 1:
                self.compteurs[nom] = 0

    def sature(self, nom: str) -> bool:
        return self.compteurs[nom] >= self.definitions[nom]["maximum"]

    def consommer(self, noms: list[str], quantite: float = 1.0) -> bool:
        """Renvoie False (et ne consomme rien) si un quota est deja sature."""
        for nom in noms:
            if self.sature(nom):
                self.saturations[nom] += 1
                return False
        for nom in noms:
            self.compteurs[nom] += quantite
        return True


# =========================================================================
# 4. Moteur d'execution a blanc
# =========================================================================


class MoteurSimulation:
    """Interprete l'arbre d'activites sur une horloge virtuelle."""

    def __init__(self, donnees: dict, alea: random.Random, journal: Journal) -> None:
        self.donnees = donnees
        self.alea = alea
        self.journal = journal
        self.tireur = Tireur(donnees, alea)
        self.probabilites = EvaluateurProbabilite(donnees)
        self.quotas = Quotas(donnees["quotas"])

    # -- fonctions exposees aux expressions -------------------------------
    def _fonctions(self) -> dict:
        return {
            "quota_sature": lambda nom: self.quotas.sature(nom),
            "quota_restant": lambda nom: (
                self.donnees["quotas"][nom]["maximum"] - self.quotas.compteurs[nom]
            ),
            "heure": lambda: self.contexte["heure_locale"],
        }

    def _avancer(self, secondes: float) -> None:
        self.contexte["duree_session_s"] += secondes
        self.contexte["duree_activite_s"] += secondes
        self.quotas.compteurs["duree_ecran_jour"] += secondes

    # -- execution des noeuds ---------------------------------------------
    def executer_noeud(self, noeud: dict) -> None:
        self.contexte["memoire_taille"] = len(self.memoire)
        if self.memoire:
            self.contexte["precedent_type"] = self.memoire[-1]
            self.contexte["precedent_temps_visionnage_s"] = self.contexte.get(
                "temps_visionnage_s", 0.0
            )

        if noeud.get("si") and not self.probabilites.evaluer_garde(
            noeud["si"], self.contexte, self._fonctions()
        ):
            return
        if "probabilite" in noeud:
            p = self.probabilites.evaluer(
                noeud["probabilite"], self.contexte, self._fonctions()
            )
            self.journal.probabilite(noeud.get("action") or noeud.get("sous_activite"), p)
            if self.alea.random() >= p:
                return

        if noeud.get("quotas") and not self.quotas.consommer(noeud["quotas"]):
            return

        if "sequence" in noeud and noeud["sequence"] is not None:
            for enfant in noeud["sequence"]:
                self.executer_noeud(enfant)
        elif "boucle" in noeud and noeud["boucle"] is not None:
            self._executer_boucle(noeud["boucle"])
        elif "choix_pondere" in noeud and noeud["choix_pondere"] is not None:
            branches = noeud["choix_pondere"]["branches"]
            branche = self.alea.choices(branches, weights=[b["poids"] for b in branches])[0]
            self.journal.branche(branche["nom"])
            for enfant in branche.get("sequence", []):
                self.executer_noeud(enfant)
        elif noeud.get("sous_activite"):
            self.executer_activite(noeud["sous_activite"])
        elif noeud.get("action"):
            self._executer_action(noeud)

    def _executer_boucle(self, boucle: dict) -> None:
        nb = int(self.tireur.tirer(boucle["nb_iterations"], self.contexte))
        for _ in range(nb):
            if boucle.get("condition_arret") and self.probabilites.evaluer_garde(
                boucle["condition_arret"], self.contexte, self._fonctions()
            ):
                break
            self.executer_noeud(boucle["iteration"])

    def _executer_action(self, noeud: dict) -> None:
        nom = noeud["action"]
        repetitions = (
            int(self.tireur.tirer(noeud["repetitions"], self.contexte))
            if "repetitions" in noeud
            else 1
        )
        for _ in range(max(repetitions, 0)):
            duree = (
                float(self.tireur.tirer(noeud["duree"], self.contexte))
                if "duree" in noeud
                else 0.0
            )
            self.contexte["duree_action_s"] = duree
            if noeud.get("consomme_du_temps", True):
                self._avancer(duree)

            if noeud.get("geste"):
                categorie = noeud["geste"].get("categorie_vitesse")
                if isinstance(categorie, dict):
                    categorie = self.tireur.tirer(categorie, self.contexte)
                self.journal.geste(
                    noeud["geste"]["type_geste"], categorie, self.contexte["creneau_horaire"]
                )

            if noeud.get("variable_sortie"):
                self.contexte[noeud["variable_sortie"]] = duree

            for cible, expression in noeud.get("effets", {}).items():
                self.contexte[cible] = self.probabilites._expression(str(expression)).evaluer(
                    self.contexte, self._fonctions()
                )

            if noeud.get("memoriser"):
                self.memoire.append(noeud["memoriser"])

            if "pause_apres" in noeud:
                self._avancer(float(self.tireur.tirer(noeud["pause_apres"], self.contexte)))

            self.journal.action(nom, self.contexte)

            for enfant in noeud.get("enchainer", []):
                self.executer_noeud(enfant)

    def executer_activite(self, nom: str) -> None:
        activite = self.donnees["activites"][nom]
        precedente = self.contexte.get("activite_courante")
        self.contexte["activite_courante"] = nom
        self.contexte["ecran_courant"] = activite["ecran"]
        for noeud in activite.get("entree", []):
            self.executer_noeud(noeud)
        if activite.get("corps"):
            self.executer_noeud(activite["corps"])
        for noeud in activite.get("sortie", []):
            self.executer_noeud(noeud)
        self.contexte["activite_courante"] = precedente

    # -- session ----------------------------------------------------------
    def executer_session(self, plan: dict, heure: float, contexte_compte: dict) -> None:
        creneau = creneau_de_heure(self.donnees, heure)
        self.memoire: list[str] = []
        self.contexte = {
            "heure_locale": heure,
            "creneau_horaire": creneau,
            "duree_session_s": 0.0,
            "duree_activite_s": 0.0,
            "duree_cible_session_s": float(
                self.tireur.tirer(plan["duree_cible_s"], {"creneau_horaire": creneau})
            ),
            "duree_cible_activite_s": 0.0,
            "temps_visionnage_s": 0.0,
            "duree_reel_s": 1.0,
            "ratio_visionnage": 0.0,
            "duree_action_s": 0.0,
            "memoire_taille": 0,
            "precedent_temps_visionnage_s": 0.0,
            "precedent_type": "",
            "deja_abonne": 0,
            "profil_ouvert": 0,
            "bio_lue": 0,
            "a_scrolle_grille": 0,
            "a_fait_replay": 0,
            "nb_activites_faites": 0,
            **contexte_compte,
        }
        self.journal.debut_session(self.contexte)

        for noeud in plan.get("demarrage", []):
            self.executer_noeud(noeud)

        enchainement = plan["enchainement"]
        etats = list(enchainement["etat_initial"])
        etat = self.alea.choices(
            etats, weights=[enchainement["etat_initial"][e] for e in etats]
        )[0]
        for _ in range(enchainement["max_activites"]):
            if etat == "fin" or self.quotas.sature("duree_ecran_jour"):
                break
            part = float(
                self.tireur.tirer(enchainement["part_duree_par_activite"], self.contexte)
            )
            self.contexte["duree_activite_s"] = 0.0
            self.contexte["duree_cible_activite_s"] = (
                self.contexte["duree_cible_session_s"] * part
            )
            self.executer_activite(enchainement["activites"][etat])
            self.contexte["nb_activites_faites"] += 1
            self.journal.activite(etat)
            if self.contexte["duree_session_s"] >= self.contexte["duree_cible_session_s"]:
                break
            table = enchainement["transitions"][etat]
            arrivees = list(table)
            etat = self.alea.choices(arrivees, weights=[table[a] for a in arrivees])[0]

        for noeud in plan.get("cloture", []):
            self.executer_noeud(noeud)
        self.journal.fin_session(self.contexte)


# =========================================================================
# 5. Journal et agregation
# =========================================================================


class Journal:
    """Collecte les evenements pour produire le rapport statistique."""

    def __init__(self) -> None:
        self.durees_session: list[float] = []
        self.elements_par_session: list[int] = []
        self.actions = Counter()
        self.branches = Counter()
        self.activites = Counter()
        self.gestes_par_creneau: dict[str, Counter] = defaultdict(Counter)
        self.likes_par_tranche: dict[str, list[int]] = defaultdict(list)
        self.abonnements_conditionnels = {"occasions": 0, "abonnements": 0}
        self.retours_arriere = {"occasions": 0, "declenches": 0, "apres_zapping": 0}
        self.likes_jour: list[int] = []
        self.abonnements_jour: list[int] = []
        self._elements_session = 0
        self._en_attente_like: tuple[str, bool] | None = None

    # -- evenements --------------------------------------------------------
    def debut_session(self, contexte: dict) -> None:
        self._elements_session = 0

    def fin_session(self, contexte: dict) -> None:
        self.durees_session.append(contexte["duree_session_s"])
        self.elements_par_session.append(self._elements_session)

    def action(self, nom: str, contexte: dict) -> None:
        self.actions[nom] += 1
        if nom in {"regarder_reel", "regarder_publication"}:
            self._elements_session += 1
            self._tranche_courante = tranche_visionnage(contexte["temps_visionnage_s"])
            self.likes_par_tranche[self._tranche_courante].append(0)
        if nom in {"like_reel", "like_publication"} and self.likes_par_tranche.get(
            getattr(self, "_tranche_courante", None)
        ):
            self.likes_par_tranche[self._tranche_courante][-1] = 1
        if nom == "abonnement":
            self.abonnements_conditionnels["abonnements"] += 1
        if nom == "retour_arriere":
            self.retours_arriere["declenches"] += 1
            if contexte.get("precedent_temps_visionnage_s", 99) < 1.2:
                self.retours_arriere["apres_zapping"] += 1

    def probabilite(self, nom: str | None, valeur: float) -> None:
        if nom == "retour_arriere":
            self.retours_arriere["occasions"] += 1
        if nom == "abonnement":
            self.abonnements_conditionnels["occasions"] += 1

    def geste(self, type_geste: str, categorie: str | None, creneau: str) -> None:
        if type_geste.startswith("swipe_vertical") and categorie in CATEGORIES_VITESSE:
            self.gestes_par_creneau[creneau][categorie] += 1

    def branche(self, nom: str) -> None:
        self.branches[nom] += 1

    def activite(self, nom: str) -> None:
        self.activites[nom] += 1


def tranche_visionnage(secondes: float) -> str:
    for seuil, etiquette in ((3, "0-3s"), (8, "3-8s"), (15, "8-15s"), (30, "15-30s")):
        if secondes < seuil:
            return etiquette
    return "30s+"


def creneau_de_heure(donnees: dict, heure: float) -> str:
    for creneau in donnees["creneaux_horaires"]:
        debut = int(creneau["debut"][:2]) + int(creneau["debut"][3:]) / 60
        fin = int(creneau["fin"][:2]) + int(creneau["fin"][3:]) / 60 + 1 / 60
        if debut <= fin:
            if debut <= heure < fin:
                return creneau["nom"]
        elif heure >= debut or heure < fin:  # creneau a cheval sur minuit
            return creneau["nom"]
    return donnees["creneaux_horaires"][0]["nom"]


# =========================================================================
# 6. Boucle principale
# =========================================================================


def simuler(chemin_regles: str, nb_sessions: int, profil: str | None, graine: int) -> Journal:
    _, donnees = charger_regles(chemin_regles, profil=profil)
    alea = random.Random(graine)
    journal = Journal()
    moteur = MoteurSimulation(donnees, alea, journal)

    nom_chronotype = (donnees["profils"].get(profil, {}) or {}).get("chronotype", "neutre")
    chronotype = donnees["chronotypes"][nom_chronotype]
    plans = donnees["sessions"]["plans"]

    faites = 0
    jour = 0
    while faites < nb_sessions:
        jour += 1
        moteur.quotas.nouvelle_journee()
        nb_jour = int(moteur.tireur.tirer(chronotype["nb_sessions_jour"], {}))
        heures = sorted(tirer_heure(donnees, chronotype, alea) for _ in range(nb_jour))
        for heure in heures:
            if faites >= nb_sessions:
                break
            moteur.quotas.nouvelle_heure()
            creneau = creneau_de_heure(donnees, heure)
            eligibles = [
                p
                for p in plans
                if creneau in p["creneaux"] and nom_chronotype in p["chronotypes"]
            ]
            if not eligibles:
                continue
            plan = alea.choices(eligibles, weights=[p["poids"] for p in eligibles])[0]
            moteur.executer_session(
                plan,
                heure,
                {
                    "age_compte_jours": 5 if profil == "compte_neuf" else 90,
                    "profil_compte": profil or "base",
                },
            )
            faites += 1
        journal.likes_jour.append(int(moteur.quotas.compteurs["likes_jour"]))
        journal.abonnements_jour.append(int(moteur.quotas.compteurs["abonnements_jour"]))
    journal.nb_jours = jour
    journal.saturations = moteur.quotas.saturations
    return journal


def tirer_heure(donnees: dict, chronotype: dict, alea: random.Random) -> float:
    """Tire une heure de la journee selon les poids de creneaux du chronotype."""
    noms = list(chronotype["poids_creneaux"])
    nom = alea.choices(noms, weights=[chronotype["poids_creneaux"][n] for n in noms])[0]
    creneau = next(c for c in donnees["creneaux_horaires"] if c["nom"] == nom)
    debut = int(creneau["debut"][:2]) + int(creneau["debut"][3:]) / 60
    fin = int(creneau["fin"][:2]) + int(creneau["fin"][3:]) / 60
    if fin < debut:
        fin += 24
    return (debut + alea.random() * (fin - debut)) % 24


def pourcentage(numerateur: float, denominateur: float) -> str:
    return f"{100 * numerateur / denominateur:5.1f}%" if denominateur else "   n/a"


def afficher_rapport(journal: Journal, nb_sessions: int, profil: str | None) -> None:
    durees = journal.durees_session
    elements = journal.elements_par_session
    print("=" * 74)
    print(
        f"SIMULATION A BLANC - {len(durees)} sessions sur {journal.nb_jours} jours"
        f" - profil : {profil or 'base'}"
    )
    print("=" * 74)

    print("\n-- Sessions --------------------------------------------------------")
    print(f"  duree mediane      : {statistics.median(durees) / 60:6.1f} min")
    print(f"  duree moyenne      : {statistics.fmean(durees) / 60:6.1f} min")
    print(f"  duree p90          : {sorted(durees)[int(0.9 * len(durees))] / 60:6.1f} min")
    print(f"  elements vus (med) : {statistics.median(elements):6.0f}")
    print(f"  elements vus (p90) : {sorted(elements)[int(0.9 * len(elements))]:6.0f}")

    print("\n-- Taux de like par tranche de temps de visionnage ------------------")
    print("   (verifie que la logistique p_like est bien croissante)")
    for tranche in ("0-3s", "3-8s", "8-15s", "15-30s", "30s+"):
        observations = journal.likes_par_tranche.get(tranche, [])
        if observations:
            print(
                f"  {tranche:>7} : {pourcentage(sum(observations), len(observations))}"
                f"   ({len(observations):>7} elements)"
            )

    print("\n-- Abonnement ------------------------------------------------------")
    occ = journal.abonnements_conditionnels["occasions"]
    abo = journal.abonnements_conditionnels["abonnements"]
    print(f"  occasions (profil ouvert) : {occ:>8}")
    print(
        f"  abonnements               : {abo:>8}  soit {pourcentage(abo, occ)} des profils ouverts"
    )
    print(f"  abonnements / jour (moy)  : {statistics.fmean(journal.abonnements_jour):6.1f}")
    print(
        f"  abonnements / jour (p95)  : {sorted(journal.abonnements_jour)[int(0.95 * len(journal.abonnements_jour))]:6.0f}"
    )

    print("\n-- Likes -----------------------------------------------------------")
    print(f"  likes / jour (moy)        : {statistics.fmean(journal.likes_jour):6.1f}")
    print(
        f"  likes / jour (p95)        : {sorted(journal.likes_jour)[int(0.95 * len(journal.likes_jour))]:6.0f}"
    )

    print("\n-- Retours arriere -------------------------------------------------")
    ret = journal.retours_arriere
    print(f"  occasions      : {ret['occasions']:>8}")
    print(
        f"  declenches     : {ret['declenches']:>8}  soit {pourcentage(ret['declenches'], ret['occasions'])}"
    )
    print(
        f"  dont apres zapping (<1.2 s) : {pourcentage(ret['apres_zapping'], max(ret['declenches'], 1))}"
    )

    print("\n-- Categories de vitesse des scrolls par creneau --------------------")
    entete = "  " + "creneau".ljust(14) + "".join(c.rjust(12) for c in CATEGORIES_VITESSE)
    print(entete)
    for creneau, compte in sorted(journal.gestes_par_creneau.items()):
        total = sum(compte.values())
        ligne = "  " + creneau.ljust(14)
        ligne += "".join(pourcentage(compte[c], total).rjust(12) for c in CATEGORIES_VITESSE)
        print(ligne)

    print("\n-- Branches d'exploration dans un reel ------------------------------")
    total_branches = sum(journal.branches.values())
    for nom, compte in journal.branches.most_common():
        print(f"  {nom:<28} {pourcentage(compte, total_branches)}")

    print("\n-- Actions les plus frequentes -------------------------------------")
    for nom, compte in journal.actions.most_common(10):
        print(f"  {nom:<28} {compte:>9}")

    print("\n-- Quotas atteints (nombre d'actions bloquees) ----------------------")
    if journal.saturations:
        for nom, compte in journal.saturations.most_common():
            print(f"  {nom:<28} {compte:>9}")
    else:
        print("  aucun quota atteint")
    print()


def main() -> None:
    analyseur = argparse.ArgumentParser(description="Simulation a blanc des regles de warmup.")
    analyseur.add_argument(
        "--regles", default=str(Path(__file__).with_name("exemple_regles_warmup.yaml"))
    )
    analyseur.add_argument("--sessions", type=int, default=10000)
    analyseur.add_argument("--profil", default=None)
    analyseur.add_argument("--graine", type=int, default=1234)
    arguments = analyseur.parse_args()
    journal = simuler(arguments.regles, arguments.sessions, arguments.profil, arguments.graine)
    afficher_rapport(journal, arguments.sessions, arguments.profil)


if __name__ == "__main__":
    main()
