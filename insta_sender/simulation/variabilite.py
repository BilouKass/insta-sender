"""Variabilite d'une flotte simulee : ce qui distingue un compte, et ce qui relie ses journees.

Un compte credible a deux proprietes que les moyennes de flotte ne voient pas.

- Il se distingue des autres comptes. Une flotte ou chaque compte tire dans les
  memes lois est une seule personne repetee, meme si chaque journee est plausible
  prise seule.
- Ses journees se suivent sans etre identiques. Un humain a des habitudes : une
  journee patiente suit plus souvent une journee patiente.

Les tests de conformite verifient des moyennes, et une flotte de clones les passe
tous. Ce module mesure ce qu'ils ne voient pas, sur un cube comptes x jours x
metriques journalieres :

    icc               part de la variance expliquee par le compte. 0 : les comptes
                      sont interchangeables. 1 : un compte refait toujours pareil.
    autocorrelation   correlation d'une journee avec la veille (decalage 1), ou
                      avec la semaine d'avant (decalage 7), dans un meme compte.
                      Negative : le compte alterne jour haut, jour bas. Au
                      decalage 1, le bilan retire d'abord le rythme de semaine
                      du compte : un jour de rupture hebdomadaire n'est pas une
                      alternance, et ce qui reste est l'humeur.
    synchronie        correlation moyenne entre les series de deux comptes, une
                      fois retire a chacun son propre rythme de semaine. Haute :
                      la flotte bouge en bloc pour une raison qui n'est pas son
                      rythme hebdomadaire, par exemple un changement de regles
                      applique a tous le meme jour. La version brute garde le
                      rythme de semaine, que des comptes au repos le meme
                      week-end partagent legitimement.
    identification    part des journees rattachees au bon compte par le profil
                      moyen le plus proche. Hasard : 1 / nombre de comptes.

Ressemblance et synchronie sont independantes : deux clones sans memoire ne sont
pas synchrones, et deux comptes tres differents peuvent bouger ensemble.

Aucun tirage ici : pour une flotte donnee, les mesures sont deterministes.
"""

from __future__ import annotations

import math
import re
import statistics as st
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from itertools import combinations

import numpy as np
import numpy.typing as npt

from insta_sender.comportement.aleatoire import graine_compte
from insta_sender.scenario.partage_telephone import ordonner_sur_telephone
from insta_sender.scenario.schema import ReglesWarmup
from insta_sender.simulation.lecture import contenus_du_journal
from insta_sender.simulation.moteur import Issue
from insta_sender.simulation.parcours import JourneeSimulee, simuler_compte

Tableau = npt.NDArray[np.float64]

METRIQUES: tuple[str, ...] = (
    "minutes_budget",
    "nb_sessions",
    "debut_premiere_session_h",
    "centre_horaire_h",
    "contenus_par_minute",
    "part_reels",
    "temps_median_reel_s",
    "taux_like_reels",
    "taux_profil_ouvert",
    "part_gestes_rapides",
    "likes",
    "abonnements",
)
"""Metriques journalieres, dans l'ordre du dernier axe du cube."""

METRIQUES_HORAIRES = frozenset({"debut_premiere_session_h", "centre_horaire_h"})
"""Metriques qui disent QUAND le compte est actif, et non comment il interagit."""

# Le moteur ecrit chaque geste "type_geste / categorie" dans le detail de l'evenement.
_CATEGORIE_GESTE = re.compile(r"/ (tres_lent|lent|moyen|rapide|frenetique)\b")
_GESTES_RAPIDES = frozenset({"rapide", "frenetique"})


@dataclass(frozen=True, eq=False)
class Flotte:
    """Cube de mesures comptes x jours x metriques. NaN quand il n'y a rien a mesurer.

    Les jours sont consecutifs, sinon l'autocorrelation ne voudrait rien dire.
    `jours_semaine` donne le jour de la semaine de chaque colonne, au sens de
    `date.weekday()` ; vide, la synchronie ne retire aucun rythme de semaine.
    """

    comptes: tuple[str, ...]
    jours: tuple[int, ...]
    valeurs: Tableau
    jours_semaine: tuple[int, ...] = ()

    def serie(self, metrique: str) -> Tableau:
        """La matrice comptes x jours d'une metrique."""
        return self.valeurs[:, :, METRIQUES.index(metrique)]


@dataclass(frozen=True)
class LigneBilan:
    """Les mesures d'une metrique sur toute la flotte."""

    metrique: str
    moyenne: float
    icc: float
    autocorrelation_jour: float
    """Rythme de semaine de chaque compte retire : ce qui reste est l'humeur."""
    autocorrelation_semaine: float
    synchronie: float
    """Rythme de semaine de chaque compte retire."""
    synchronie_brute: float


# ---------------------------------------------------------------------------
# Mesurer une flotte simulee
# ---------------------------------------------------------------------------


def metriques_journee(journee: JourneeSimulee) -> list[float] | None:
    """Mesure une journee, dans l'ordre de METRIQUES. None un jour de repos.

    Une metrique sans objet vaut NaN, par exemple le taux de like un jour sans reel.
    Les reels revus apres un retour en arriere ne comptent pas une seconde fois.
    """
    plan = journee.plan
    if plan is None or not plan.sessions:
        return None

    contenus = [c for s in journee.sessions for c in contenus_du_journal(s.journal)]
    reels = [c for c in contenus if c.format == "reel" and not c.retour]
    faites = [e for e in journee.evenements() if e.issue is Issue.FAITE]
    actions = Counter(e.libelle for e in faites)
    categories = [c for e in faites for c in _CATEGORIE_GESTE.findall(e.detail)]
    durees = [s.duree_minutes for s in plan.sessions]
    centres = [s.debut_minutes + s.duree_minutes / 2 for s in plan.sessions]

    valeurs: dict[str, float] = {
        "minutes_budget": plan.minutes_totales,
        "nb_sessions": len(plan.sessions),
        "debut_premiere_session_h": min(s.debut_minutes for s in plan.sessions) / 60,
        "centre_horaire_h": float(np.average(centres, weights=durees)) / 60,
        "contenus_par_minute": len(contenus) / plan.minutes_totales,
        "part_reels": _part(len(reels), len(contenus)),
        "temps_median_reel_s": st.median(c.temps_s for c in reels) if reels else math.nan,
        "taux_like_reels": _part(sum(c.aime for c in reels), len(reels)),
        "taux_profil_ouvert": _part(sum(c.profil_ouvert for c in contenus), len(contenus)),
        "part_gestes_rapides": _part(
            sum(c in _GESTES_RAPIDES for c in categories), len(categories)
        ),
        "likes": actions["aimer_contenu"],
        "abonnements": actions["suivre_compte"],
    }
    return [float(valeurs[nom]) for nom in METRIQUES]


def metriques_compte(
    regles: ReglesWarmup, identifiant: str, jours: range, debut: date
) -> Tableau:
    """Simule un compte et mesure chacun de ses jours. Rend une matrice jours x metriques."""
    lignes = [
        metriques_journee(journee) or [math.nan] * len(METRIQUES)
        for journee in simuler_compte(regles, identifiant, jours, debut)
    ]
    return np.array(lignes, dtype=float)


def jours_semaine(jours: range, debut: date) -> tuple[int, ...]:
    """Le jour de la semaine de chaque jour du protocole, `debut` etant le jour 0."""
    return tuple((debut + timedelta(days=jour)).weekday() for jour in jours)


def mesurer_flotte(
    regles: ReglesWarmup, identifiants: Sequence[str], jours: range, debut: date
) -> Flotte:
    """Simule et mesure une flotte. Chaque compte tient sa personnalite de son identifiant.

    Raises:
        ValueError: si les jours ne sont pas consecutifs, ou s'il y en a moins de deux.
    """
    if jours.step != 1 or len(jours) < 2:
        raise ValueError(f"il faut au moins deux jours consecutifs, recu {jours}")
    matrices = [
        metriques_compte(regles, identifiant, jours, debut) for identifiant in identifiants
    ]
    return Flotte(
        tuple(identifiants), tuple(jours), np.stack(matrices), jours_semaine(jours, debut)
    )


@dataclass(frozen=True)
class BilanTelephone:
    """Ce que le partage d'un iPhone change aux horaires de ses comptes (2026-11-12).

    Mesure sur l'heure de la premiere session du jour, telle que chaque compte l'a
    tiree, puis telle que le telephone la joue apres `ordonner_sur_telephone`.
    """

    synchronie_tiree: float
    synchronie_jouee: float
    """Correlation moyenne entre comptes, rythme de semaine retire : le partage ne
    doit pas faire bouger les comptes ensemble."""
    icc_tiree: float
    icc_jouee: float
    """Part de la variance due au compte : le partage ne doit pas effacer la marque
    de chaque compte (son chronotype)."""
    part_decalees: float
    """Part des sessions jouees que le partage a repoussees."""
    decalage_moyen_min: float
    """Decalage moyen des sessions repoussees, en minutes ; 0 s'il n'y en a pas."""
    part_abandonnees: float
    """Part des sessions abandonnees, repoussees trop loin de leur creneau."""


def mesurer_partage_telephone(
    regles: ReglesWarmup, identifiants: Sequence[str], jours: range, debut: date
) -> BilanTelephone:
    """Simule des comptes qui partagent un iPhone et mesure ce que le partage change.

    Chaque compte tire sa journee seul, comme en production ; les sessions de tous
    passent ensuite par le telephone, jour par jour.
    """
    journees = {c: list(simuler_compte(regles, c, jours, debut)) for c in identifiants}
    graines = {c: graine_compte(c) for c in identifiants}
    tirees = np.full((len(identifiants), len(jours)), math.nan)
    jouees = np.full((len(identifiants), len(jours)), math.nan)
    total = abandonnees = 0
    decalages: list[float] = []
    for j in range(len(jours)):
        plans = {
            c: (graines[c], journee.plan)
            for c in identifiants
            if (journee := journees[c][j]).plan is not None
        }
        if not plans:
            continue
        date_jour = journees[identifiants[0]][j].date
        ordre = ordonner_sur_telephone(regles, plans, date_jour.isoformat())
        for i, compte in enumerate(identifiants):
            les_siennes = [s for s in ordre if s.compte == compte]
            if not les_siennes:
                continue
            tirees[i, j] = min(s.session.debut_minutes for s in les_siennes) / 60
            jouables = [s for s in les_siennes if not s.abandonnee]
            if jouables:
                jouees[i, j] = min(s.debut_minutes for s in jouables) / 60
        total += len(ordre)
        abandonnees += sum(s.abandonnee for s in ordre)
        decalages.extend(
            s.decalage_minutes for s in ordre if not s.abandonnee and s.decalage_minutes > 0
        )
    semaine = jours_semaine(jours, debut)
    jouees_total = total - abandonnees
    return BilanTelephone(
        synchronie_tiree=synchronie(tirees, semaine),
        synchronie_jouee=synchronie(jouees, semaine),
        icc_tiree=icc(tirees),
        icc_jouee=icc(jouees),
        part_decalees=_part(len(decalages), jouees_total),
        decalage_moyen_min=float(np.mean(decalages)) if decalages else 0.0,
        part_abandonnees=_part(abandonnees, total),
    )


def bilan(flotte: Flotte) -> list[LigneBilan]:
    """Les mesures de chaque metrique, dans l'ordre de METRIQUES."""
    lignes: list[LigneBilan] = []
    for nom in METRIQUES:
        serie = flotte.serie(nom)
        lignes.append(
            LigneBilan(
                metrique=nom,
                moyenne=float(np.nanmean(serie)),
                icc=icc(serie),
                autocorrelation_jour=autocorrelation(serie, 1, flotte.jours_semaine),
                autocorrelation_semaine=autocorrelation(serie, 7),
                synchronie=synchronie(serie, flotte.jours_semaine),
                synchronie_brute=synchronie(serie),
            )
        )
    return lignes


# ---------------------------------------------------------------------------
# Statistiques sur une matrice comptes x jours
# ---------------------------------------------------------------------------


def icc(serie: Tableau) -> float:
    """Part de la variance due au compte : ICC(1) par analyse de variance a un facteur.

    Estimateur classique a effectifs inegaux, les NaN etant ignores. Il peut etre
    legerement negatif quand la vraie valeur est nulle : c'est le bruit
    d'estimation, a lire comme zero. Rend NaN si la metrique ne varie pas du tout.
    """
    groupes = [ligne[~np.isnan(ligne)] for ligne in serie]
    groupes = [groupe for groupe in groupes if groupe.size >= 2]
    nb_groupes = len(groupes)
    if nb_groupes < 2:
        return math.nan
    effectifs = np.array([groupe.size for groupe in groupes], dtype=float)
    total = effectifs.sum()
    moyenne = np.concatenate(groupes).mean()
    carre_inter = sum(g.size * (g.mean() - moyenne) ** 2 for g in groupes) / (nb_groupes - 1)
    carre_intra = sum(((g - g.mean()) ** 2).sum() for g in groupes) / (total - nb_groupes)
    effectif_moyen = (total - (effectifs**2).sum() / total) / (nb_groupes - 1)
    denominateur = carre_inter + (effectif_moyen - 1) * carre_intra
    if denominateur <= 0:
        return math.nan
    return float((carre_inter - carre_intra) / denominateur)


def autocorrelation(
    serie: Tableau, decalage: int = 1, jours_semaine: Sequence[int] = ()
) -> float:
    """Correlation entre le jour d et le jour d + decalage, a l'interieur des comptes.

    Chaque serie est centree sur la moyenne de SON compte : on mesure si une
    journee au-dessus des habitudes du compte en annonce une autre, pas si le
    compte est au-dessus de la flotte. Les paires de tous les comptes sont
    poolees.

    Avec `jours_semaine`, c'est le rythme hebdomadaire du compte qui est retire
    plutot que sa seule moyenne : un jour de rupture chaque samedi ne compte
    alors plus comme une alternance, et ce qui reste est la memoire d'un jour a
    l'autre, l'humeur.

    Ce centrage cree un biais d'environ -1 / nombre de jours : une serie sans
    aucune memoire donne une valeur legerement negative, pas zero.
    """
    if decalage < 1 or decalage >= serie.shape[1]:
        return math.nan
    if jours_semaine:
        ecarts = _sans_rythme_de_semaine(serie, jours_semaine)
    else:
        ecarts = serie - _moyennes_par_compte(serie)
    avant = ecarts[:, :-decalage].ravel()
    apres = ecarts[:, decalage:].ravel()
    presents = ~np.isnan(avant) & ~np.isnan(apres)
    return _correlation(avant[presents], apres[presents])


def synchronie(serie: Tableau, jours_semaine: Sequence[int] = ()) -> float:
    """Correlation moyenne, sur toutes les paires de comptes, de leurs series journalieres.

    Mesure si la flotte bouge en bloc. Avec `jours_semaine`, chaque compte est
    d'abord debarrasse de son propre rythme hebdomadaire : sa moyenne par jour
    de la semaine est soustraite. Un repos partage le meme week-end ne compte
    alors plus comme un mouvement de flotte, un changement applique a tous le
    meme jour compte toujours. Seuls les jours mesures chez les deux comptes
    d'une paire comptent. Une paire dont une serie est constante est ignoree.
    """
    if jours_semaine:
        serie = _sans_rythme_de_semaine(serie, jours_semaine)
    correlations: list[float] = []
    for gauche, droite in combinations(range(serie.shape[0]), 2):
        presents = ~np.isnan(serie[gauche]) & ~np.isnan(serie[droite])
        valeur = _correlation(serie[gauche][presents], serie[droite][presents])
        if not math.isnan(valeur):
            correlations.append(valeur)
    return float(np.mean(correlations)) if correlations else math.nan


def identification(flotte: Flotte, metriques: Iterable[str] = METRIQUES) -> float:
    """Part des journees reconnues : profil appris sur la premiere moitie, teste sur la seconde.

    Le profil d'un compte est la moyenne de ses journees de la premiere moitie de
    la periode. Chaque journee de la seconde moitie est attribuee au profil le plus
    proche. C'est ce que ferait un observateur qui apprend un compte puis le
    retrouve plus tard. Le decoupage dans le temps, et non jour pair contre jour
    impair, evite qu'une alternance d'un jour a l'autre fausse la mesure.

    Chaque metrique est centree et reduite sur toute la flotte, pour qu'aucune ne
    domine par son unite. Une valeur manquante prend la moyenne de la flotte : elle
    ne rapproche d'aucun compte. Hasard : 1 / nombre de comptes.
    """
    indices = [METRIQUES.index(nom) for nom in metriques]
    cube = flotte.valeurs[:, :, indices]
    presents = ~np.all(np.isnan(cube), axis=2)
    moyenne = np.nanmean(cube, axis=(0, 1))
    ecart = np.nanstd(cube, axis=(0, 1))
    reduit = np.nan_to_num((cube - moyenne) / np.where(ecart > 0, ecart, 1.0))

    moitie = cube.shape[1] // 2
    profils = np.array(
        [
            reduit[compte, :moitie][presents[compte, :moitie]].mean(axis=0)
            if presents[compte, :moitie].any()
            else np.full(len(indices), np.inf)
            for compte in range(cube.shape[0])
        ]
    )

    justes = essais = 0
    for compte in range(cube.shape[0]):
        for journee in reduit[compte, moitie:][presents[compte, moitie:]]:
            distances = ((profils - journee) ** 2).sum(axis=1)
            justes += int(np.argmin(distances) == compte)
            essais += 1
    return justes / essais if essais else math.nan


def _part(numerateur: float, denominateur: float) -> float:
    return numerateur / denominateur if denominateur else math.nan


def _sans_rythme_de_semaine(serie: Tableau, jours_semaine: Sequence[int]) -> Tableau:
    """Retire a chaque compte sa moyenne par jour de la semaine, NaN ignores."""
    colonnes = np.asarray(jours_semaine)
    residus = serie.copy()
    for jour in range(7):
        masque = colonnes == jour
        if not masque.any():
            continue
        residus[:, masque] = serie[:, masque] - _moyennes_par_compte(serie[:, masque])
    return residus


def _moyennes_par_compte(serie: Tableau) -> Tableau:
    """Moyenne de chaque ligne en ignorant les NaN, sans avertissement sur une ligne vide."""
    presents = ~np.isnan(serie)
    effectifs = presents.sum(axis=1, keepdims=True)
    sommes = np.where(presents, serie, 0.0).sum(axis=1, keepdims=True)
    moyennes: Tableau = np.divide(
        sommes, effectifs, out=np.full(sommes.shape, np.nan), where=effectifs > 0
    )
    return moyennes


def _correlation(gauche: Tableau, droite: Tableau) -> float:
    if gauche.size < 3 or np.std(gauche) == 0 or np.std(droite) == 0:
        return math.nan
    return float(np.corrcoef(gauche, droite)[0, 1])
