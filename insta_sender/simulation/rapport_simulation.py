"""Simuler des milliers de comptes : moyennes par jour, histogrammes, relachements, cout.

Fin de V1, ecrit le 2026-10-20. Le simulateur d'un compte existe depuis le debut,
`simuler_compte` ; la mesure de variabilite deroule une flotte de quelques dizaines.
Ici l'echelle change : dix mille comptes, pour voir la distribution reelle de ce
que les regles produisent, pas seulement sa moyenne, et compter combien de fois
chaque contrainte de non-repetition a du etre relachee.

Chaque compte est independant et tient toute sa personnalite de son identifiant :
la flotte se decoupe donc en processus sans rien partager, comme dans
`outils/mesure_variabilite.py`. Un processus fils ne recoit que des valeurs
simples et recharge les regles une fois.

Les metriques journalieres sont celles de `variabilite.py`, dans le meme ordre.
Les histogrammes sont numeriques, bornes et effectifs, sans bibliotheque de trace.
"""

from __future__ import annotations

import hashlib
import math
import os
import time
from collections import Counter
from collections.abc import Iterable, Sequence
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

import numpy as np

from insta_sender.scenario.chargeur import charger_regles
from insta_sender.scenario.schema import ReglesWarmup
from insta_sender.session.parcours import simuler_compte
from insta_sender.simulation.cout import CoutJournee, cumuler, estimer_cout
from insta_sender.simulation.variabilite import METRIQUES, metriques_journee

HISTOGRAMMES: dict[str, tuple[float, float, int]] = {
    "minutes_budget": (10.0, 32.0, 22),
    "nb_sessions": (0.5, 5.5, 5),
    "debut_premiere_session_h": (6.0, 22.0, 32),
    "contenus_par_minute": (0.0, 6.0, 24),
    "taux_like_reels": (0.0, 1.0, 20),
    "likes": (0.0, 40.0, 20),
    "abonnements": (0.0, 6.0, 6),
}
"""Metrique -> (borne basse, borne haute, nombre de classes)."""

HISTOGRAMME_ACTIONS = ("actions_par_jour", 0.0, 1000.0, 50)
"""Actions envoyees par compte-jour, lues dans le cout et non dans les metriques : c'est
ce que le forfait du jour de l'iPhone compte, et sa distribution dit combien de comptes
un iPhone peut porter."""


@dataclass(frozen=True)
class JourResume:
    """Ce qu'un processus fils renvoie pour un compte-jour : de quoi agreger, rien de plus."""

    numero: int
    metriques: tuple[float, ...] | None
    relachements: tuple[str, ...]
    cout: CoutJournee


@dataclass(frozen=True)
class Histogramme:
    """Bornes des classes et effectifs ; les valeurs hors bornes sont comptees a part."""

    bornes: tuple[float, ...]
    effectifs: tuple[int, ...]
    hors_bornes: int

    @property
    def total(self) -> int:
        """Nombre de valeurs comptees, hors bornes comprises."""
        return sum(self.effectifs) + self.hors_bornes


@dataclass(frozen=True)
class BilanJour:
    """Les moyennes d'un jour du protocole sur toute la flotte."""

    numero: int
    journees: int
    """Comptes-jours avec un plan, donc hors repos."""
    repos: int
    moyennes: dict[str, float]
    """Moyenne de chaque metrique, NaN ignores."""
    part_trois_sessions: float


@dataclass
class RapportSimulation:
    """Le resultat d'une simulation de flotte, serialisable en JSON."""

    comptes: int
    jours: tuple[int, ...]
    debut: date
    profil: str | None
    duree_s: float = 0.0
    par_jour: dict[int, BilanJour] = field(default_factory=dict)
    histogrammes: dict[str, Histogramme] = field(default_factory=dict)
    relachements: dict[str, int] = field(default_factory=dict)
    cout: CoutJournee = field(default_factory=CoutJournee)
    version_regles: str | None = None

    @property
    def journees(self) -> int:
        """Comptes-jours simules, repos compris."""
        return self.cout.jours

    def vers_dict(self) -> dict[str, Any]:
        """Forme JSON du rapport. Les NaN deviennent null."""

        def nombre(valeur: float) -> float | None:
            return None if math.isnan(valeur) else valeur

        return {
            "comptes": self.comptes,
            "jours": list(self.jours),
            "debut": self.debut.isoformat(),
            "profil": self.profil,
            "version_regles": self.version_regles,
            "duree_s": round(self.duree_s, 3),
            "journees": self.journees,
            "par_jour": {
                str(numero): {
                    "journees": bilan.journees,
                    "repos": bilan.repos,
                    "part_trois_sessions": nombre(bilan.part_trois_sessions),
                    "moyennes": {nom: nombre(v) for nom, v in bilan.moyennes.items()},
                }
                for numero, bilan in self.par_jour.items()
            },
            "histogrammes": {
                nom: {
                    "bornes": list(h.bornes),
                    "effectifs": list(h.effectifs),
                    "hors_bornes": h.hors_bornes,
                }
                for nom, h in self.histogrammes.items()
            },
            "relachements": dict(self.relachements),
            "cout": {
                "jours": self.cout.jours,
                "sessions": self.cout.sessions,
                "minutes_occupation": round(self.cout.minutes_occupation, 1),
                "minutes_ajoutees_publication": round(
                    self.cout.minutes_ajoutees_publication, 1
                ),
                "requetes": self.cout.requetes,
                "actions": self.cout.actions,
                "captures": self.cout.captures,
                "minutes_flux": self.cout.minutes_flux,
                "fichiers_envoyes": self.cout.fichiers_envoyes,
                "credits": self.cout.credits,
                "credits_hors_forfait": round(self.cout.credits_hors_forfait, 1),
                "prix_jour_usd": round(self.cout.prix_jour_usd, 4),
                "prix_mille_credits_usd": self.cout.prix_mille_credits_usd,
                "cout_loyer_usd": round(self.cout.cout_loyer_usd, 2),
                "cout_depassement_usd": round(self.cout.cout_depassement_usd, 2),
                "cout_usd": round(self.cout.cout_usd, 2),
            },
        }


# ---------------------------------------------------------------------------
# Le travail d'un processus fils
# ---------------------------------------------------------------------------

Tache = tuple[str, str | None, str, int, int, str, str]
"""chemin des regles, profil, identifiant, premier jour, dernier jour, date du jour 0,
version des regles."""

_REGLES: dict[tuple[str, str | None, str], ReglesWarmup] = {}
"""Les regles chargees, par fichier, profil et version.

La version est dans la cle depuis le 2026-11-09 : l'API reste lancee pendant que
le site modifie le fichier, et sans elle une simulation faite dans le meme
processus aurait tourne sur les regles d'avant la modification."""


def _regles(chemin: str, profil: str | None, version: str) -> ReglesWarmup:
    cle = (chemin, profil, version)
    if cle not in _REGLES:
        _REGLES[cle] = charger_regles(chemin, profil=profil)
    return _REGLES[cle]


def version_fichier(chemin: str | Path) -> str:
    """La version d'un fichier de regles, la meme que celle de l'edition et de l'API."""
    texte = Path(chemin).read_bytes().decode("utf-8").replace("\r\n", "\n")
    return hashlib.sha256(texte.encode("utf-8")).hexdigest()[:16]


def resumer_compte(tache: Tache) -> list[JourResume]:
    """Simule un compte et ne garde de chaque jour que son resume. Tourne dans un fils."""
    chemin, profil, identifiant, premier, dernier, debut, version = tache
    regles = _regles(chemin, profil, version)
    facturation = regles.facturation
    resumes: list[JourResume] = []
    jours = range(premier, dernier + 1)
    journees = simuler_compte(regles, identifiant, jours, date.fromisoformat(debut))
    # Le numero vient de la plage, pas de `journee.jour.jour` : apres le warmup, tous les
    # jours partagent le jour type du maintien, numerote 12 (corrige le 2026-12-18).
    for numero, journee in zip(jours, journees, strict=True):
        relaches: list[str] = []
        if journee.plan is not None:
            if journee.plan.contrainte_relachee:
                relaches.append("minutes")
            if journee.plan.contrainte_sessions_relachee:
                relaches.append("sessions")
            if journee.plan.placement_relache:
                relaches.append("placement")
        if journee.quotas is not None:
            relaches.extend(f"plafond:{nom}" for nom in journee.quotas.contraintes_relachees)
        if journee.repartition_follows_repetee:
            relaches.append("repartition_follows")
        mesures = metriques_journee(journee)
        cout = (
            estimer_cout(journee, facturation)
            if facturation is not None
            else CoutJournee(jours=1)
        )
        resumes.append(
            JourResume(
                numero=numero,
                metriques=None if mesures is None else tuple(mesures),
                relachements=tuple(relaches),
                cout=cout,
            )
        )
    return resumes


# ---------------------------------------------------------------------------
# La flotte
# ---------------------------------------------------------------------------


def simuler_rapport(
    chemin_regles: str | Path,
    comptes: int,
    jours: Sequence[int],
    debut: date,
    profil: str | None = None,
    processus: int | None = None,
    prefixe: str = "sim",
) -> RapportSimulation:
    """Simule `comptes` comptes sur `jours` et agrege. `processus` a 1 : pas de fils."""
    if comptes < 1 or not jours:
        raise ValueError("au moins un compte et un jour")
    depart = time.perf_counter()
    premier, dernier = min(jours), max(jours)
    chemin = str(chemin_regles)
    version = version_fichier(chemin)
    taches: list[Tache] = [
        (chemin, profil, f"{prefixe}_{index:05d}", premier, dernier, debut.isoformat(), version)
        for index in range(comptes)
    ]
    nombre_processus = processus or min(8, os.cpu_count() or 1)
    plage = tuple(range(premier, dernier + 1))
    if nombre_processus <= 1 or comptes < 4:
        rapport = agreger(
            (r for compte in map(resumer_compte, taches) for r in compte),
            comptes,
            plage,
            debut,
            profil,
        )
    else:
        with ProcessPoolExecutor(max_workers=nombre_processus) as executeur:
            lots = executeur.map(
                resumer_compte, taches, chunksize=max(1, comptes // (nombre_processus * 8))
            )
            rapport = agreger(
                (r for compte in lots for r in compte), comptes, plage, debut, profil
            )
    rapport.duree_s = time.perf_counter() - depart
    rapport.version_regles = version
    return rapport


def agreger(
    resumes: Iterable[JourResume],
    comptes: int,
    jours: tuple[int, ...],
    debut: date,
    profil: str | None,
) -> RapportSimulation:
    """Agrege les resumes de compte-jour : moyennes, histogrammes, relachements, cout."""
    par_jour: dict[int, list[tuple[float, ...]]] = {numero: [] for numero in jours}
    repos: Counter[int] = Counter()
    relachements: Counter[str] = Counter()
    valeurs: dict[str, list[float]] = {nom: [] for nom in HISTOGRAMMES}
    actions_par_jour: list[float] = []
    couts: list[CoutJournee] = []
    for resume in resumes:
        couts.append(resume.cout)
        relachements.update(resume.relachements)
        if resume.metriques is None:
            repos[resume.numero] += 1
            continue
        par_jour.setdefault(resume.numero, []).append(resume.metriques)
        actions_par_jour.append(float(resume.cout.actions))
        for nom in HISTOGRAMMES:
            valeur = resume.metriques[METRIQUES.index(nom)]
            if not math.isnan(valeur):
                valeurs[nom].append(valeur)

    bilans: dict[int, BilanJour] = {}
    indice_sessions = METRIQUES.index("nb_sessions")
    for numero in jours:
        lignes = par_jour.get(numero, [])
        if lignes:
            tableau = np.array(lignes, dtype=float)
            moyennes = {
                nom: float(np.nanmean(tableau[:, i]))
                if np.isfinite(tableau[:, i]).any()
                else math.nan
                for i, nom in enumerate(METRIQUES)
            }
            part_trois = float(np.mean(tableau[:, indice_sessions] == 3))
        else:
            moyennes = dict.fromkeys(METRIQUES, math.nan)
            part_trois = math.nan
        bilans[numero] = BilanJour(numero, len(lignes), repos[numero], moyennes, part_trois)

    histogrammes: dict[str, Histogramme] = {}
    nom_actions, bas_actions, haut_actions, classes_actions = HISTOGRAMME_ACTIONS
    series = [(nom, valeurs[nom], *bornes) for nom, bornes in HISTOGRAMMES.items()]
    series.append((nom_actions, actions_par_jour, bas_actions, haut_actions, classes_actions))
    for nom, liste, bas, haut, classes in series:
        serie = np.array(liste, dtype=float)
        effectifs, bornes = np.histogram(serie, bins=classes, range=(bas, haut))
        hors = int(((serie < bas) | (serie > haut)).sum()) if serie.size else 0
        histogrammes[nom] = Histogramme(
            tuple(float(b) for b in bornes), tuple(int(e) for e in effectifs), hors
        )

    return RapportSimulation(
        comptes=comptes,
        jours=jours,
        debut=debut,
        profil=profil,
        par_jour=bilans,
        histogrammes=histogrammes,
        relachements=dict(sorted(relachements.items())),
        cout=cumuler(couts),
    )


# ---------------------------------------------------------------------------
# Rendu texte
# ---------------------------------------------------------------------------

_COLONNES = ("minutes_budget", "nb_sessions", "contenus_par_minute", "likes", "abonnements")


def rendre_texte(rapport: RapportSimulation, largeur_barre: int = 40) -> str:
    """Le rapport lisible : table par jour, histogrammes en barres, relachements, cout."""
    lignes: list[str] = [
        f"SIMULATION : {rapport.comptes} comptes, jours {rapport.jours[0]} a"
        f" {rapport.jours[-1]}, jour 0 le {rapport.debut.isoformat()},"
        f" profil {rapport.profil or 'de base'},"
        f" {rapport.journees} comptes-jours en {rapport.duree_s:.1f} s",
        "",
        "MOYENNES PAR JOUR DU PROTOCOLE",
        f"{'jour':>4} {'journees':>8} {'repos':>6} {'3 sess.':>8}"
        + "".join(f"{nom[:12]:>14}" for nom in _COLONNES),
    ]
    for numero, bilan in rapport.par_jour.items():
        ligne = f"{numero:>4} {bilan.journees:>8} {bilan.repos:>6} "
        ligne += f"{_pct(bilan.part_trois_sessions):>8}"
        ligne += "".join(f"{_nombre(bilan.moyennes[nom]):>14}" for nom in _COLONNES)
        lignes.append(ligne)
    for nom, histogramme in rapport.histogrammes.items():
        lignes.append("")
        lignes.append(
            f"HISTOGRAMME {nom} ({histogramme.total} valeurs, "
            f"{histogramme.hors_bornes} hors bornes)"
        )
        plafond = max(histogramme.effectifs, default=0) or 1
        for bas, haut, effectif in zip(
            histogramme.bornes[:-1], histogramme.bornes[1:], histogramme.effectifs, strict=True
        ):
            barre = "#" * round(largeur_barre * effectif / plafond)
            lignes.append(f"  {bas:>7.2f} - {haut:<7.2f} {effectif:>7} {barre}")
    lignes.append("")
    lignes.append("CONTRAINTES RELACHEES, en comptes-jours")
    if rapport.relachements:
        for nom, nombre in rapport.relachements.items():
            part = _pct(nombre / max(rapport.journees, 1))
            lignes.append(f"  {nom:<28} {nombre:>7}   {part:>7}")
    else:
        lignes.append("  aucune")
    cout = rapport.cout
    lignes.append("")
    lignes.append("COUT ESTIME, iPhone loue au mois, credits par poste")
    lignes.append(f"  {'occupation, minutes':<28} {cout.minutes_occupation:>10.1f}")
    lignes.append(
        f"  {'dont ajoutees pour publier':<28} {cout.minutes_ajoutees_publication:>10.1f}"
    )
    lignes.append(f"  {'actions envoyees':<28} {cout.actions:>10}")
    lignes.append(f"  {'minutes de flux':<28} {cout.minutes_flux:>10}")
    lignes.append(f"  {'captures':<28} {cout.captures:>10}")
    lignes.append(f"  {'fichiers envoyes':<28} {cout.fichiers_envoyes:>10}")
    lignes.append(f"  {'requetes':<28} {cout.requetes:>10}")
    lignes.append(f"  {'credits':<28} {cout.credits:>10}")
    hors = f"{cout.credits_hors_forfait:.0f} credits"
    lignes.append(f"  {'hors forfait':<28} {hors if cout.forfait_depasse else 'aucun':>10}")
    lignes.append(
        f"  {'loyer':<28} {cout.cout_loyer_usd:>10.2f} $"
        f"   ({cout.jours} comptes-jours a {cout.prix_jour_usd:.3f} $)"
    )
    lignes.append(
        f"  {'depassement':<28} {cout.cout_depassement_usd:>10.2f} $"
        f"   ({cout.credits_hors_forfait:.0f} credits"
        f" a {cout.prix_mille_credits_usd:.2f} $ / 1000)"
    )
    lignes.append(f"  {'prix de revient':<28} {cout.cout_usd:>10.2f} $")
    return "\n".join(lignes) + "\n"


def _nombre(valeur: float) -> str:
    return "-" if math.isnan(valeur) else f"{valeur:.2f}"


def _pct(valeur: float) -> str:
    return "-" if math.isnan(valeur) else f"{100 * valeur:.0f} %"
