"""Contraintes de variabilite : le "jamais la meme chose" du protocole client.

Ce n'est pas une loi, c'est un REJET applique par-dessus une loi. Le client ecrit
"jamais 15min, re 15min, re 15min", "jamais 3 abonnements juste sur la session du
matin", "jamais similaire entre les comptes". Aucune distribution ne produit ca
toute seule : une log-normale bien reglee finira par sortir deux fois 19 minutes
d'affilee, et c'est normal. La contrainte est une couche au-dessus.

Quatre modes, pour les trois phrases du client.

    etendue_min        les K derniers jours et le candidat ne tiennent pas tous
                       dans un ecart de N : c'est la SERIE qu'on refuse
    ecart_min          une valeur doit differer d'au moins N de CHACUNE des K dernieres
    profil_different   une repartition ne doit pas reproduire celle des K derniers jours
    disjoint           un ensemble tire ne doit croiser aucun ensemble des comptes freres

Etat en V1 : une seule declaration est appliquee, sur le budget de minutes par
jour, par `plan_journee`, en mode etendue_min. Le mode ecart_min y a ete
abandonne le 2026-09-17 : en obligeant chaque jour a fuir chacun des trois
precedents, il forcait une alternance jour haut, jour bas, mesuree a -0,30 de
correlation d'un jour au suivant, et plafonnait a 0,3 la part de variance due au
compte quels que soient ses traits. Les autres declarations sont validees, pas
appliquees.

PRINCIPE : un rejet ne boucle jamais indefiniment. Apres un nombre borne de
tentatives, on garde le candidat qui maximise la distance a l'historique, et on
signale que la contrainte a ete relachee. Ce signalement va au journal : si une
contrainte est relachee souvent, c'est qu'elle est incompatible avec la loi, et
il vaut mieux le voir dans les statistiques que de tourner en rond en production.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field

from insta_sender.comportement.aleatoire import Aleatoire
from insta_sender.comportement.distributions import Loi

_TENTATIVES_PAR_DEFAUT = 50


@dataclass(frozen=True)
class ResultatTirage:
    """Valeur tiree, plus de quoi auditer la facon dont elle a ete obtenue."""

    valeur: float
    tentatives: int
    contrainte_relachee: bool


class ContrainteScalaire(Protocol):
    """Ce qu'attend `tirer_sous_contrainte` : un rejet et une distance sur des scalaires."""

    def respectee(self, candidat: float, historique: Sequence[float]) -> bool:
        """Vrai si le candidat est acceptable au vu de l'historique."""
        ...

    def distance(self, candidat: float, historique: Sequence[float]) -> float:
        """Plus elle est grande, meilleur est le candidat en cas de repli."""
        ...


class ContrainteEtendueMin(BaseModel):
    """Les K derniers jours et le candidat ne tiennent pas tous dans `ecart_min`.

    Traduit : "jamais 15min, re 15min, re 15min". Avec `fenetre_jours: 2`, trois
    budgets consecutifs ne peuvent pas tenir dans une minute. Deux jours proches
    restent possibles, ce qui est humain : c'est la serie qu'on refuse.

    Tant que l'historique compte moins de K jours, tout candidat passe.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    cle: str
    mode: Literal["etendue_min"] = "etendue_min"
    fenetre_jours: int = Field(gt=0)
    ecart_min: float = Field(gt=0)

    def respectee(self, candidat: float, historique: Sequence[float]) -> bool:
        """Vrai si l'etendue des K derniers jours plus le candidat atteint `ecart_min`."""
        recents = historique[-self.fenetre_jours :]
        if len(recents) < self.fenetre_jours:
            return True
        return self.distance(candidat, historique) >= self.ecart_min

    def distance(self, candidat: float, historique: Sequence[float]) -> float:
        """Etendue de la fenetre avec le candidat. Sert au repli."""
        recents = historique[-self.fenetre_jours :]
        if not recents:
            return float("inf")
        valeurs = [candidat, *recents]
        return max(valeurs) - min(valeurs)


class ContrainteEcartMin(BaseModel):
    """La valeur doit differer d'au moins `ecart_min` de chacune des K dernieres.

    Forme la plus stricte. Sur une plage etroite, elle force une alternance :
    voir la docstring du module. Declaree pour `nb_sessions_jour` et
    `follows_par_jour`, ou elle n'est pas appliquee.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    cle: str
    mode: Literal["ecart_min"] = "ecart_min"
    fenetre_jours: int = Field(gt=0)
    ecart_min: float = Field(gt=0)

    def respectee(self, candidat: float, historique: Sequence[float]) -> bool:
        """Vrai si le candidat s'ecarte assez de chaque valeur de la fenetre.

        L'historique est ordonne du plus ancien au plus recent ; seules les
        `fenetre_jours` dernieres valeurs comptent.
        """
        recents = historique[-self.fenetre_jours :]
        return all(abs(candidat - ancien) >= self.ecart_min for ancien in recents)

    def distance(self, candidat: float, historique: Sequence[float]) -> float:
        """Distance au plus proche voisin dans la fenetre. Sert au repli."""
        recents = historique[-self.fenetre_jours :]
        if not recents:
            return float("inf")
        return min(abs(candidat - ancien) for ancien in recents)


class ContrainteProfilDifferent(BaseModel):
    """La repartition ne doit pas reproduire celle des K derniers jours.

    Traduit : "jamais 3 abonnements juste sur la session du matin, ou alors
    possible mais pas avoir la meme chose le lendemain". On compare des vecteurs
    normalises par distance de Manhattan.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    cle: str
    mode: Literal["profil_different"] = "profil_different"
    fenetre_jours: int = Field(gt=0)
    ecart_min: float = Field(gt=0, default=0.35)

    def respectee(
        self, candidat: Sequence[float], historique: Sequence[Sequence[float]]
    ) -> bool:
        recents = historique[-self.fenetre_jours :]
        return all(
            _distance_manhattan(candidat, ancien) >= self.ecart_min
            for ancien in recents
            if len(ancien) == len(candidat)
        )

    def distance(
        self, candidat: Sequence[float], historique: Sequence[Sequence[float]]
    ) -> float:
        recents = [a for a in historique[-self.fenetre_jours :] if len(a) == len(candidat)]
        if not recents:
            return float("inf")
        return min(_distance_manhattan(candidat, ancien) for ancien in recents)


class ContrainteDisjonction(BaseModel):
    """L'ensemble tire ne doit croiser aucun ensemble deja pris par les comptes freres.

    Traduit : "jamais similaire entre les comptes". C'est la contrainte la plus
    couteuse, parce qu'elle impose d'interroger l'etat du parc avant chaque
    abonnement, et non seulement l'historique du compte courant.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    cle: str
    mode: Literal["disjoint"] = "disjoint"
    fenetre_jours: int = Field(gt=0)

    def filtrer(self, candidats: Sequence[str], deja_prises: Iterable[str]) -> list[str]:
        """Retire les candidats deja utilises par un compte frere dans la fenetre.

        Renvoie une liste possiblement vide : c'est a l'appelant de decider quoi
        faire, et la bonne reponse est en general de ne pas agir plutot que de
        violer la contrainte.
        """
        interdites = set(deja_prises)
        return [candidat for candidat in candidats if candidat not in interdites]


def _distance_manhattan(gauche: Sequence[float], droite: Sequence[float]) -> float:
    return sum(abs(a - b) for a, b in zip(gauche, droite, strict=True))


def tirer_sous_contrainte(
    loi: Loi,
    alea: Aleatoire,
    contrainte: ContrainteScalaire,
    historique: Sequence[float],
    tentatives: int = _TENTATIVES_PAR_DEFAUT,
    entier: bool = False,
) -> ResultatTirage:
    """Tire dans la loi jusqu'a satisfaire la contrainte, avec repli borne.

    Args:
        loi: la loi sous-jacente, par exemple la normale tronquee des minutes.
        alea: le sous-flux dedie a ce tirage.
        contrainte: la regle de non-repetition, en mode etendue_min ou ecart_min.
        historique: les valeurs precedentes, de la plus ancienne a la plus recente.
        tentatives: borne dure sur le nombre de rejets.
        entier: tirer par `tirer_entier`, pour un nombre de sessions ou un plafond
            de quota ; la valeur rendue est alors entiere, portee par un float.

    Returns:
        Un `ResultatTirage`. Si `contrainte_relachee` vaut True, la valeur retenue
        est celle qui s'ecartait le plus de l'historique parmi les candidats testes.
        Ce cas doit etre journalise, il signale une contrainte trop serree pour la loi.
    """

    def tirer() -> float:
        return float(loi.tirer_entier(alea)) if entier else loi.tirer(alea)

    if not historique:
        return ResultatTirage(tirer(), tentatives=1, contrainte_relachee=False)

    meilleur_candidat = None
    meilleure_distance = -1.0

    for numero in range(1, tentatives + 1):
        candidat = tirer()
        if contrainte.respectee(candidat, historique):
            return ResultatTirage(candidat, tentatives=numero, contrainte_relachee=False)
        distance = contrainte.distance(candidat, historique)
        if distance > meilleure_distance:
            meilleure_distance = distance
            meilleur_candidat = candidat

    assert meilleur_candidat is not None
    return ResultatTirage(meilleur_candidat, tentatives=tentatives, contrainte_relachee=True)
