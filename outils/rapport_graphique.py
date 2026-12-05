"""Trace le rapport d'une simulation de flotte en PNG, depuis le JSON de `insta simuler`.

    uv run python outils/rapport_graphique.py donnees/rapports/dix_mille.json
    uv run python outils/rapport_graphique.py donnees/rapports/dix_mille.json --sortie dossier/

Trois figures, ecrites a cote du JSON sauf `--sortie` :

    <nom>_moyennes.png       les moyennes par jour du protocole, une grandeur par panneau
    <nom>_histogrammes.png   les distributions sur tous les comptes-jours
    <nom>_forfait.png        les credits ALI d'un compte-jour, poste par poste, et le loyer
    <nom>_couts.png          le prix de revient : loyer par palier et credits au-dela des
                             inclus, de un a dix comptes par iPhone, flotte jusqu'a dix mille

Demande l'extra `rapport` : `uv sync --extra rapport`. Une seule teinte par figure,
marques fines, pas de double axe ; les bornes du client sont tracees en pointille
la ou elles existent.
"""

from __future__ import annotations

import argparse
import json
import math
from itertools import pairwise
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.figure import Figure

TEINTE = "#2a78d6"
"""Une seule teinte pour les series ; les bornes sont en gris."""
GRIS = "#8A8F98"
ENCRE = "#1F2328"

PANNEAUX_MOYENNES: tuple[tuple[str, str, tuple[float, float] | None], ...] = (
    ("minutes_budget", "Budget de minutes par jour", (15.0, 25.0)),
    ("nb_sessions", "Nombre de sessions", (2.0, 4.0)),
    ("part_trois_sessions", "Part des journees a trois sessions", None),
    ("contenus_par_minute", "Contenus vus par minute", None),
    ("likes", "Likes par jour", None),
    ("abonnements", "Abonnements par jour", None),
)

TITRES_HISTOGRAMMES = {
    "minutes_budget": "Budget de minutes",
    "nb_sessions": "Sessions par jour",
    "debut_premiere_session_h": "Heure de la premiere session",
    "contenus_par_minute": "Contenus par minute",
    "taux_like_reels": "Taux de like des reels",
    "likes": "Likes par jour",
    "abonnements": "Abonnements par jour",
}


def _style() -> None:
    plt.rcParams.update(
        {
            "font.size": 9,
            "axes.edgecolor": GRIS,
            "axes.labelcolor": ENCRE,
            "axes.titlesize": 10,
            "axes.titleweight": "bold",
            "axes.spines.top": False,
            "axes.spines.right": False,
            "axes.grid": True,
            "axes.axisbelow": True,
            "grid.color": "#E6E8EB",
            "grid.linewidth": 0.6,
            "xtick.color": GRIS,
            "ytick.color": GRIS,
            "figure.facecolor": "white",
            "axes.facecolor": "white",
        }
    )


def _milliers(valeur: float) -> str:
    return f"{valeur:,.0f}".replace(",", " ")


def figure_moyennes(rapport: dict[str, Any]) -> Figure:
    """Une grandeur par panneau, en ligne sur les jours du protocole."""
    jours = sorted(int(j) for j in rapport["par_jour"])
    figure, axes = plt.subplots(2, 3, figsize=(12, 6.5), constrained_layout=True)
    for axe, (metrique, titre, bornes) in zip(axes.flat, PANNEAUX_MOYENNES, strict=True):
        xs: list[int] = []
        ys: list[float] = []
        for jour in jours:
            bilan = rapport["par_jour"][str(jour)]
            valeur = (
                bilan["part_trois_sessions"]
                if metrique == "part_trois_sessions"
                else bilan["moyennes"][metrique]
            )
            if valeur is not None and bilan["journees"] > 0:
                xs.append(jour)
                ys.append(valeur)
        axe.plot(xs, ys, color=TEINTE, linewidth=2, marker="o", markersize=5)
        if bornes is not None:
            for borne in bornes:
                axe.axhline(borne, color=GRIS, linewidth=1, linestyle="--")
            axe.text(
                xs[-1],
                bornes[1],
                "borne client ",
                color=GRIS,
                va="bottom",
                ha="right",
                fontsize=8,
            )
        if metrique == "part_trois_sessions":
            axe.set_ylim(0, 1)
            axe.yaxis.set_major_formatter(lambda v, _: f"{100 * v:.0f} %")
        elif metrique not in {"minutes_budget", "nb_sessions"}:
            axe.set_ylim(bottom=0)
        axe.set_title(titre)
        axe.set_xlabel("jour du protocole")
        axe.set_xticks(jours)
    figure.suptitle(
        f"{rapport['comptes']} comptes simules, jours {jours[0]} a {jours[-1]} : "
        "moyennes par jour du protocole (le jour 0 est un repos)",
        fontsize=11,
    )
    return figure


def figure_histogrammes(rapport: dict[str, Any]) -> Figure:
    """Une distribution par panneau, barres fines, effectif total en titre."""
    noms = [nom for nom in TITRES_HISTOGRAMMES if nom in rapport["histogrammes"]]
    lignes = math.ceil(len(noms) / 3)
    figure, axes = plt.subplots(lignes, 3, figsize=(12, 3.2 * lignes), constrained_layout=True)
    for axe in axes.flat[len(noms) :]:
        axe.set_visible(False)
    for axe, nom in zip(axes.flat, noms, strict=False):
        histogramme = rapport["histogrammes"][nom]
        bornes = histogramme["bornes"]
        effectifs = histogramme["effectifs"]
        largeurs = [h - b for b, h in pairwise(bornes)]
        axe.bar(
            bornes[:-1],
            effectifs,
            width=[0.92 * largeur for largeur in largeurs],
            align="edge",
            color=TEINTE,
            linewidth=0,
        )
        axe.set_title(TITRES_HISTOGRAMMES[nom])
        axe.set_ylabel("comptes-jours")
        if histogramme["hors_bornes"]:
            axe.text(
                0.98,
                0.95,
                f"{_milliers(histogramme['hors_bornes'])} hors bornes",
                transform=axe.transAxes,
                ha="right",
                va="top",
                color=GRIS,
                fontsize=8,
            )
        if nom == "taux_like_reels":
            axe.xaxis.set_major_formatter(lambda v, _: f"{100 * v:.0f} %")
    journees = sum(b["journees"] for b in rapport["par_jour"].values())
    figure.suptitle(
        f"Distributions sur les {_milliers(journees)} comptes-jours avec un plan", fontsize=11
    )
    return figure


def figure_forfait(rapport: dict[str, Any]) -> Figure:
    """Les credits ALI d'un compte-jour moyen, poste par poste, face a ce qui est inclus."""
    cout = rapport["cout"]
    journees_actives = sum(b["journees"] for b in rapport["par_jour"].values()) or 1
    postes = (
        ("actions", cout["actions"] * CREDITS_PAR_POSTE["action"]),
        ("minutes de flux", cout["minutes_flux"] * CREDITS_PAR_POSTE["minute_flux"]),
        ("captures", cout["captures"] * CREDITS_PAR_POSTE["capture"]),
        ("fichiers envoyes", cout["fichiers_envoyes"] * CREDITS_PAR_POSTE["envoi"]),
        ("requetes", cout["requetes"] * CREDITS_PAR_POSTE["requete"]),
    )
    par_jour = [(nom, credits / journees_actives) for nom, credits in postes]
    total_jour = cout["credits"] / journees_actives
    inclus = CREDITS_INCLUS_PAR_IPHONE + CREDITS_INCLUS_PAR_AGENCE
    figure, (gauche, milieu, droite) = plt.subplots(
        1, 3, figsize=(13, 4), constrained_layout=True
    )

    gauche.bar(["compte-jour moyen"], [total_jour], color=TEINTE, width=0.5, linewidth=0)
    gauche.axhline(inclus, color=GRIS, linewidth=1.2, linestyle="--")
    gauche.text(
        0.3, inclus, f" inclus : {_milliers(inclus)}", color=GRIS, va="bottom", fontsize=8
    )
    gauche.text(
        0, total_jour, f"{_milliers(total_jour)} ", color=ENCRE, va="bottom", ha="center"
    )
    gauche.set_ylim(0, max(total_jour, inclus) * 1.25)
    gauche.set_xlim(-0.6, 0.9)
    gauche.set_ylabel("credits")
    gauche.set_title("Credits par compte-jour, un compte par iPhone")

    noms = [nom for nom, _ in par_jour]
    valeurs = [valeur for _, valeur in par_jour]
    milieu.barh(noms, valeurs, color=TEINTE, height=0.6, linewidth=0)
    for rang, valeur in enumerate(valeurs):
        milieu.text(valeur, rang, f" {_milliers(valeur)}", va="center", color=ENCRE, fontsize=8)
    milieu.invert_yaxis()
    milieu.set_xlim(0, max(valeurs) * 1.25 or 1)
    milieu.set_xlabel("credits par compte-jour")
    milieu.set_title("Ou partent les credits")

    droite.axis("off")
    lignes = [
        f"{rapport['comptes']} comptes, {_milliers(cout['jours'])} comptes-jours,",
        f"{_milliers(journees_actives)} avec un plan",
        "",
        f"Loyer : {_milliers(cout['cout_loyer_usd'])} \\$",
        f"  {cout['prix_jour_usd']:.3f} \\$ par compte-jour",
        "",
        f"Occupation : {_milliers(cout['minutes_occupation'] / 60)} h,",
        f"  dont {_milliers(cout['minutes_ajoutees_publication'] / 60)} h pour publier",
        "",
        f"Hors forfait : {_milliers(cout['credits_hors_forfait'])} credits,",
        f"  {cout['cout_depassement_usd']:.2f} \\$,"
        f" a {cout['prix_mille_credits_usd']:.2f} \\$ le mille",
        "",
        "Contraintes relachees :",
    ] + [f"  {nom} : {_milliers(n)}" for nom, n in rapport["relachements"].items()]
    droite.text(
        0,
        1,
        "\n".join(lignes),
        va="top",
        ha="left",
        fontsize=9,
        color=ENCRE,
        family="monospace",
        transform=droite.transAxes,
    )
    figure.suptitle(
        "Credits ALI Remote d'un compte-jour :"
        " action 2, minute de flux 20, fichier 50, requete 1",
        fontsize=11,
    )
    return figure


CREDITS_PAR_POSTE = {"requete": 1, "action": 2, "capture": 10, "minute_flux": 20, "envoi": 50}
"""Le bareme ALI, celui de `regles/warmup_client.yaml` (section `facturation`)."""
CREDITS_INCLUS_PAR_IPHONE = 6_000
CREDITS_INCLUS_PAR_AGENCE = 2_500
"""Par jour ; ceux de l'agence sont partages par toute la flotte."""
JOURS_PAR_MOIS = 30
PALIERS_IPHONE = ((100, 35.0), (30, 40.0), (10, 45.0), (1, 49.0))
"""Prix d'un iPhone par mois selon la taille de la flotte, grille ALI Remote V2."""
LOYER_PAR_CONFIGURATION: tuple[tuple[str, float], ...] = (
    ("un compte par iPhone,\nALI Wi-Fi inclus", 49.0),
    ("+ SIM (11 $)", 60.0),
    ("+ routeur Wi-Fi par pays\n(90 $ pour 20)", 53.5),
    ("10 iPhones", 45.0),
    ("30 iPhones", 40.0),
    ("100 iPhones", 35.0),
    ("deux comptes\npar iPhone", 24.5),
    ("trois comptes\npar iPhone", 49.0 / 3),
)
"""Loyer par compte et par mois, en dollars, d'apres la grille d'ALI Remote."""


def _prix_iphone(iphones: int) -> float:
    return next(prix for seuil, prix in PALIERS_IPHONE if iphones >= seuil)


def _distribution_credits(rapport: dict[str, Any]) -> tuple[list[float], list[float]]:
    """Centres de classes et probabilites des credits par compte-jour.

    Le rapport porte l'histogramme des actions ; les credits s'en deduisent au
    rapport moyen credits par action de la simulation, qui inclut le flux, les
    fichiers et les requetes. Une approximation : un jour charge en actions l'est
    aussi en minutes de flux.
    """
    histogramme = rapport["histogrammes"]["actions_par_jour"]
    bornes = histogramme["bornes"]
    effectifs = histogramme["effectifs"]
    total = sum(effectifs) + histogramme["hors_bornes"]
    rapport_credits = rapport["cout"]["credits"] / max(1, rapport["cout"]["actions"])
    centres = [(b + h) / 2 * rapport_credits for b, h in pairwise(bornes)]
    probabilites = [e / total for e in effectifs]
    if histogramme["hors_bornes"]:
        centres.append(bornes[-1] * rapport_credits)
        probabilites.append(histogramme["hors_bornes"] / total)
    return centres, probabilites


def _depassement_par_iphone_jour(
    centres: list[float], probabilites: list[float], comptes: int
) -> tuple[float, float]:
    """Esperance des credits au-dela des inclus et probabilite de les depasser, pour un
    iPhone qui porte `comptes` comptes dont les journees sont tirees independamment."""
    pas = centres[1] - centres[0]
    taille = len(centres)
    courant = list(probabilites)
    for _ in range(comptes - 1):
        suivant = [0.0] * (len(courant) + taille - 1)
        for i, pi in enumerate(courant):
            if pi == 0.0:
                continue
            for j, pj in enumerate(probabilites):
                suivant[i + j] += pi * pj
        courant = suivant
    origine = centres[0] * comptes
    esperance = 0.0
    probabilite = 0.0
    for indice, p in enumerate(courant):
        valeur = origine + indice * pas
        if valeur > CREDITS_INCLUS_PAR_IPHONE:
            esperance += p * (valeur - CREDITS_INCLUS_PAR_IPHONE)
            probabilite += p
    return esperance, probabilite


PRIX_MILLE_CREDITS_PAR_DEFAUT = 0.45
"""Prix du millier de credits au-dela des inclus, si le rapport ne le porte pas."""
COMPTES_PAR_IPHONE = tuple(range(1, 11))
FLOTTES = (10, 25, 50, 100, 200, 500, 1000, 2000, 5000, 10000)


def figure_couts(rapport: dict[str, Any]) -> Figure:
    """Le prix de revient ALI : loyer par palier, plus les credits au-dela des inclus.

    De un a dix comptes par iPhone : ce que les credits inclus laissent passer, ce
    que le depassement coute, le prix de revient d'un compte, puis celui d'une
    flotte jusqu'a dix mille comptes, paliers de prix compris. Les 2 500 credits de
    l'agence sont laisses de cote : sur une flotte, ils comptent peu par iPhone.
    """
    prix_credits = (
        rapport["cout"].get("prix_mille_credits_usd") or PRIX_MILLE_CREDITS_PAR_DEFAUT
    )
    centres, probabilites = _distribution_credits(rapport)
    comptes = list(COMPTES_PAR_IPHONE)
    depassements: list[float] = []
    parts_jours: list[float] = []
    for k in comptes:
        esperance, probabilite = _depassement_par_iphone_jour(centres, probabilites, k)
        depassements.append(esperance * JOURS_PAR_MOIS)
        parts_jours.append(probabilite)
    surcouts = [d / 1000 * prix_credits / k for d, k in zip(depassements, comptes, strict=True)]

    figure, axes = plt.subplots(2, 2, figsize=(13, 9), constrained_layout=True)
    loyer, forfait, revient, flotte = axes.flat

    noms = [nom for nom, _ in LOYER_PAR_CONFIGURATION]
    valeurs = [valeur for _, valeur in LOYER_PAR_CONFIGURATION]
    loyer.barh(noms, valeurs, color=TEINTE, height=0.6, linewidth=0)
    for rang, valeur in enumerate(valeurs):
        loyer.text(valeur, rang, f" {valeur:.1f} $", va="center", color=ENCRE, fontsize=8)
    loyer.invert_yaxis()
    loyer.set_xlim(0, max(valeurs) * 1.2)
    loyer.set_title(
        "1. Loyer par compte et par mois, grille ALI Remote\n"
        "49 \\$ l'iPhone ; 45 \\$ des 10, 40 \\$ des 30, 35 \\$ des 100"
    )
    loyer.tick_params(axis="y", labelsize=8)

    forfait.bar(comptes, depassements, color=TEINTE, width=0.7, linewidth=0)
    for k, d, part in zip(comptes, depassements, parts_jours, strict=True):
        forfait.text(
            k, d, f"{100 * part:.0f} %", ha="center", va="bottom", color=ENCRE, fontsize=8
        )
    forfait.set_xticks(comptes)
    forfait.set_xlabel("comptes par iPhone")
    forfait.set_ylabel("credits au-dela des 6 000 du jour, par iPhone-mois")
    forfait.set_ylim(0, max(depassements) * 1.15 or 1)
    forfait.set_title("2. Credits au-dela des inclus, et part des jours qui les depassent")

    # Un groupe de barres par nombre de comptes, une barre par palier de prix, une
    # seule teinte du clair au fonce.
    paliers = (
        ("1 a 9 iPhones : 49 $", 49.0, "#b5d3f3"),
        ("10 a 29 : 45 $", 45.0, "#7fb0e8"),
        ("30 a 99 : 40 $", 40.0, "#2a78d6"),
        ("100 et plus : 35 $", 35.0, "#1a4f93"),
    )
    largeur = 0.2
    for rang, (nom, prix, couleur) in enumerate(paliers):
        positions = [k + (rang - 1.5) * largeur for k in comptes]
        bases = [prix / k for k in comptes]
        revient.bar(positions, bases, color=couleur, width=largeur, linewidth=0, label=nom)
        revient.bar(
            positions,
            surcouts,
            bottom=bases,
            color="#eb6834",
            width=largeur,
            linewidth=0,
            label=(
                f"depassement a {prix_credits:.2f} \\$ le millier de credits"
                if rang == 0
                else None
            ),
        )
        if prix in (49.0, 35.0):
            for position, base, sup in zip(positions, bases, surcouts, strict=True):
                revient.text(
                    position,
                    base + sup,
                    f"{base + sup:.1f}",
                    ha="center",
                    va="bottom",
                    color=ENCRE,
                    fontsize=6.5,
                    rotation=90,
                )
    revient.set_xticks(comptes)
    revient.set_xlabel("comptes par iPhone")
    revient.set_ylabel("$ par compte et par mois")
    revient.set_ylim(0, 62)
    revient.legend(fontsize=7, frameon=False, ncol=2)
    revient.set_title("3. Prix de revient d'un compte par mois, par palier de prix")

    for k, depassement in zip(comptes, depassements, strict=True):
        if k not in (1, 2, 3, 5, 10):
            continue
        couts = []
        for taille in FLOTTES:
            iphones = math.ceil(taille / k)
            couts.append(
                iphones * _prix_iphone(iphones) + iphones * depassement / 1000 * prix_credits
            )
        flotte.plot(
            FLOTTES, couts, linewidth=2, marker="o", markersize=4, label=f"{k} par iPhone"
        )
        flotte.text(
            FLOTTES[-1],
            couts[-1],
            f" {_milliers(couts[-1])} $",
            va="center",
            color=ENCRE,
            fontsize=8,
        )
    flotte.set_xscale("log")
    flotte.set_yscale("log")
    flotte.set_xticks(FLOTTES)
    flotte.set_xticklabels([_milliers(f) for f in FLOTTES], fontsize=8)
    flotte.yaxis.set_major_formatter(lambda v, _: _milliers(v))
    flotte.set_xlabel("comptes dans la flotte")
    flotte.set_ylabel("$ par mois, paliers de prix compris")
    flotte.legend(fontsize=8, frameon=False, title="comptes par iPhone", title_fontsize=8)
    flotte.set_title("4. Prix de revient mensuel d'une flotte, jusqu'a dix mille comptes")

    figure.suptitle(
        "Prix de revient ALI Remote : iPhone de 49 a 35 \\$ par mois selon la flotte, plus"
        f" {prix_credits:.2f} \\$ par millier de credits au-dela des 6 000 du jour",
        fontsize=11,
    )
    return figure


def principal() -> None:
    """Point d'entree en ligne de commande."""
    analyseur = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    analyseur.add_argument(
        "rapport", type=Path, help="le JSON ecrit par insta simuler --rapport"
    )
    analyseur.add_argument("--sortie", type=Path, default=None, help="dossier des PNG")
    analyseur.add_argument("--ppp", type=int, default=150, help="resolution des PNG")
    arguments = analyseur.parse_args()
    rapport = json.loads(arguments.rapport.read_text(encoding="utf-8"))
    dossier = arguments.sortie or arguments.rapport.parent
    dossier.mkdir(parents=True, exist_ok=True)
    _style()
    for suffixe, fabrique in (
        ("moyennes", figure_moyennes),
        ("histogrammes", figure_histogrammes),
        ("forfait", figure_forfait),
        ("couts", figure_couts),
    ):
        figure = fabrique(rapport)
        chemin = dossier / f"{arguments.rapport.stem}_{suffixe}.png"
        figure.savefig(chemin, dpi=arguments.ppp)
        plt.close(figure)
        print(chemin)


if __name__ == "__main__":
    principal()
