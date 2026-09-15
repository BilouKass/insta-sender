"""Contraintes de variabilite : le "jamais la meme chose" du protocole client.

Ce n'est pas une loi, c'est un REJET applique par-dessus une loi. Le client ecrit
"jamais 15min, re 15min, re 15min", "jamais 3 abonnements juste sur la session du
matin", "jamais similaire entre les comptes". Aucune distribution ne produit ca
toute seule : une log-normale bien reglee finira par sortir deux fois 19 minutes
d'affilee, et c'est normal. La contrainte est une couche au-dessus.

Trois modes, correspondant aux trois phrases du client.

    ecart_min          une valeur doit differer d'au moins N des K dernieres
    profil_different   une repartition ne doit pas reproduire celle des K derniers jours
    disjoint           un ensemble tire ne doit croiser aucun ensemble des comptes freres

Etat en V1 : une seule declaration est appliquee, en mode ecart_min, sur le
budget de minutes par jour, par `plan_journee`. Les autres declarations en mode
ecart_min, ainsi que profil_different et disjoint, sont declarees et validees.
Les trois classes sont testees unitairement. Aucun module ne les applique encore.

PRINCIPE : un rejet ne boucle jamais indefiniment. Apres un nombre borne de
tentatives, on garde le candidat qui maximise la distance a l'historique, et on
signale que la contrainte a ete relachee. Ce signalement va au journal : si une
contrainte est relachee souvent, c'est qu'elle est incompatible avec la loi, et
il vaut mieux le voir dans les statistiques que de tourner en rond en production.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Literal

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


class ContrainteEcartMin(BaseModel):
    """La valeur doit differer d'au moins `ecart_min` de chacune des K dernieres.

    Traduit : "chaque jour entre 15 et 25 minutes, jamais a chaque fois le meme
    nombre".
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
    contrainte: ContrainteEcartMin,
    historique: Sequence[float],
    tentatives: int = _TENTATIVES_PAR_DEFAUT,
) -> ResultatTirage:
    """Tire dans la loi jusqu'a satisfaire la contrainte, avec repli borne.

    Args:
        loi: la loi sous-jacente, par exemple la normale tronquee des minutes.
        alea: le sous-flux dedie a ce tirage.
        contrainte: la regle de non-repetition.
        historique: les valeurs precedentes, de la plus ancienne a la plus recente.
        tentatives: borne dure sur le nombre de rejets.

    Returns:
        Un `ResultatTirage`. Si `contrainte_relachee` vaut True, la valeur retenue
        est celle qui s'ecartait le plus de l'historique parmi les candidats testes.
        Ce cas doit etre journalise, il signale une contrainte trop serree pour la loi.
    """
    if not historique:
        return ResultatTirage(loi.tirer(alea), tentatives=1, contrainte_relachee=False)

    meilleur_candidat = None
    meilleure_distance = -1.0

    for numero in range(1, tentatives + 1):
        candidat = loi.tirer(alea)
        if contrainte.respectee(candidat, historique):
            return ResultatTirage(candidat, tentatives=numero, contrainte_relachee=False)
        distance = contrainte.distance(candidat, historique)
        if distance > meilleure_distance:
            meilleure_distance = distance
            meilleur_candidat = candidat

    assert meilleur_candidat is not None
    return ResultatTirage(meilleur_candidat, tentatives=tentatives, contrainte_relachee=True)
