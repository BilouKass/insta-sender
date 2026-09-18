"""Bibliotheque de lois nommees, telles qu'elles apparaissent dans le fichier de regles.

Chaque loi est un modele pydantic discrimine par son champ `type`, avec
`extra="forbid"` : une cle mal orthographiee est une erreur au chargement et non
un champ ignore en silence.

PRINCIPE DIRECTEUR : tout ce qui peut echouer doit echouer au chargement du
fichier de regles, pas au premier geste envoye sur un telephone facture a la
minute. C'est pourquoi les validateurs vont plus loin que la simple verification
de type : bornes coherentes, somme des poids egale a 1, et masse de probabilite
suffisante dans les bornes d'une normale tronquee.
"""

from __future__ import annotations

import math
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from insta_sender.comportement.aleatoire import Aleatoire

_TOLERANCE_POIDS = 1e-6
_TENTATIVES_REJET = 1000
_MASSE_MINIMALE = 0.01


class LoiBase(BaseModel):
    """Ancetre commun. Immuable, strict sur les cles inconnues."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    def tirer(self, alea: Aleatoire) -> float:
        """Tire une valeur dans la loi, en consommant le flux aleatoire fourni.

        Contrat commun a toutes les lois. Chaque implementation doit respecter
        ses propres bornes et ne jamais boucler indefiniment : les lois par rejet
        levent une erreur plutot que de tourner sans fin.
        """
        raise NotImplementedError

    def tirer_entier(self, alea: Aleatoire) -> int:
        """Tirage arrondi, pour les grandeurs de comptage."""
        return round(self.tirer(alea))


class Constante(LoiBase):
    """Valeur fixe. Utile pour neutraliser une loi sans changer la structure."""

    type: Literal["constante"]
    valeur: float

    def tirer(self, alea: Aleatoire) -> float:
        return float(self.valeur)


class Uniforme(LoiBase):
    """Uniforme continue sur [bas, haut)."""

    type: Literal["uniforme"]
    bas: float
    haut: float

    @model_validator(mode="after")
    def _bornes_ordonnees(self) -> Uniforme:
        if self.haut <= self.bas:
            raise ValueError(f"haut ({self.haut}) doit depasser bas ({self.bas})")
        return self

    def tirer(self, alea: Aleatoire) -> float:
        return alea.uniforme(self.bas, self.haut)


def _fonction_repartition_normale(x: float, moyenne: float, ecart_type: float) -> float:
    """Fonction de repartition de la normale, via erf de la bibliotheque standard."""
    return 0.5 * (1.0 + math.erf((x - moyenne) / (ecart_type * math.sqrt(2.0))))


class NormaleTronquee(LoiBase):
    """Normale restreinte a [min, max], par rejet.

    Le validateur refuse une configuration dont les bornes contiennent moins de 1 %
    de la masse : le rejet y tournerait des milliers de fois pour rien, et c'est
    presque toujours le signe d'une faute de frappe dans le fichier de regles.
    """

    type: Literal["normale_tronquee"]
    moyenne: float
    ecart_type: float = Field(gt=0)
    min: float
    max: float

    @model_validator(mode="after")
    def _bornes_utilisables(self) -> NormaleTronquee:
        if self.max <= self.min:
            raise ValueError(f"max ({self.max}) doit depasser min ({self.min})")
        masse = _fonction_repartition_normale(
            self.max, self.moyenne, self.ecart_type
        ) - _fonction_repartition_normale(self.min, self.moyenne, self.ecart_type)
        if masse < _MASSE_MINIMALE:
            raise ValueError(
                f"les bornes [{self.min}, {self.max}] ne contiennent que "
                f"{masse:.4%} de la masse de N({self.moyenne}, {self.ecart_type}). "
                "Verifie moyenne et ecart_type."
            )
        return self

    def tirer(self, alea: Aleatoire) -> float:
        for _ in range(_TENTATIVES_REJET):
            valeur = float(alea.generateur.normal(self.moyenne, self.ecart_type))
            if self.min <= valeur <= self.max:
                return valeur
        # Inatteignable en pratique : le validateur garantit au moins 1 % de masse,
        # soit une probabilite d'echec inferieure a 0.99**1000, environ 4e-5.
        raise RuntimeError(
            f"rejet infructueux apres {_TENTATIVES_REJET} tentatives sur {self!r}"
        )


class LogNormale(LoiBase):
    """Log-normale de parametres mu et sigma, bornee optionnellement.

    C'est la loi de reference pour les durees : positive, asymetrique, a longue
    traine. La mediane vaut exp(mu).
    """

    type: Literal["lognormale"]
    mu: float
    sigma: float = Field(gt=0)
    min: float | None = None
    max: float | None = None

    @model_validator(mode="after")
    def _bornes_coherentes(self) -> LogNormale:
        if self.min is not None and self.min < 0:
            raise ValueError("min negatif sur une log-normale")
        if self.min is not None and self.max is not None and self.max <= self.min:
            raise ValueError(f"max ({self.max}) doit depasser min ({self.min})")
        return self

    def tirer(self, alea: Aleatoire) -> float:
        borne_basse = self.min
        borne_haute = self.max
        if borne_basse is None and borne_haute is None:
            return float(alea.generateur.lognormal(self.mu, self.sigma))
        for _ in range(_TENTATIVES_REJET):
            valeur = float(alea.generateur.lognormal(self.mu, self.sigma))
            if borne_basse is not None and valeur < borne_basse:
                continue
            if borne_haute is not None and valeur > borne_haute:
                continue
            return valeur
        raise RuntimeError(
            f"rejet infructueux apres {_TENTATIVES_REJET} tentatives sur {self!r}"
        )


class Exponentielle(LoiBase):
    """Exponentielle de moyenne donnee. Sert aux delais sans memoire."""

    type: Literal["exponentielle"]
    moyenne: float = Field(gt=0)

    def tirer(self, alea: Aleatoire) -> float:
        return float(alea.generateur.exponential(self.moyenne))


class Poisson(LoiBase):
    """Poisson de parametre lambda. Comptage sans surdispersion."""

    type: Literal["poisson"]
    lambda_: float = Field(gt=0, alias="lambda")

    model_config = ConfigDict(extra="forbid", frozen=True, populate_by_name=True)

    def tirer(self, alea: Aleatoire) -> float:
        return float(alea.generateur.poisson(self.lambda_))


class NegativeBinomiale(LoiBase):
    """Binomiale negative. Comptage SURDISPERSE, ce qui est le cas reel.

    Un humain ne regarde pas un nombre de reels distribue selon Poisson : la
    variance observee depasse largement la moyenne. r controle la dispersion,
    et la moyenne vaut r*(1-p)/p.
    """

    type: Literal["negative_binomiale"]
    r: float = Field(gt=0)
    p: float = Field(gt=0, le=1)

    def tirer(self, alea: Aleatoire) -> float:
        return float(alea.generateur.negative_binomial(self.r, self.p))

    def moyenne(self) -> float:
        """Esperance de la loi, r*(1-p)/p. Sert a verifier un reglage sans simuler."""
        return self.r * (1.0 - self.p) / self.p


class Beta(LoiBase):
    """Loi Beta sur [0, 1], eventuellement dilatee par `echelle`.

    C'est la loi naturelle pour une FRACTION : quelle part d'un reel a ete
    regardee. `alpha` et `beta` en fixent la forme.

        alpha < beta   masse vers 0, abandon precoce
        alpha > beta   masse vers 1, visionnage quasi complet
        alpha = beta   symetrique

    `echelle` permet de depasser 1, ce dont on a besoin pour un revisionnage qui
    mord sur la passe suivante.
    """

    type: Literal["beta"]
    alpha: float = Field(gt=0)
    beta: float = Field(gt=0)
    echelle: float = Field(gt=0, default=1.0)

    def tirer(self, alea: Aleatoire) -> float:
        return float(alea.generateur.beta(self.alpha, self.beta)) * self.echelle


class Categorielle(LoiBase):
    """Loi discrete sur des valeurs numeriques ponderees.

    Les cles du dictionnaire sont les valeurs tirees, les valeurs sont les poids.
    La somme doit valoir 1 : c'est une contrainte volontairement stricte, parce
    qu'une somme a 0.95 est presque toujours un oubli et non une intention.
    """

    type: Literal["categorielle"]
    valeurs: dict[float, float]

    @model_validator(mode="after")
    def _poids_valides(self) -> Categorielle:
        if not self.valeurs:
            raise ValueError("categorielle vide")
        if any(poids < 0 for poids in self.valeurs.values()):
            raise ValueError("poids negatif")
        total = sum(self.valeurs.values())
        if abs(total - 1.0) > _TOLERANCE_POIDS:
            raise ValueError(f"la somme des poids vaut {total:.6f} au lieu de 1.0")
        return self

    def tirer(self, alea: Aleatoire) -> float:
        elements = list(self.valeurs.keys())
        poids = [self.valeurs[cle] for cle in elements]
        return float(alea.choisir(elements, poids))


class ComposanteMelange(BaseModel):
    """Une composante ponderee d'un melange."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    poids: float = Field(gt=0)
    loi: Loi


class Melange(LoiBase):
    """Melange de lois. C'est ainsi qu'on modelise un comportement a plusieurs regimes.

    Exemple : la longueur d'un reel se compose d'un format court dominant, d'un
    format moyen et d'un format long rare. Une loi unique ne reproduit pas cette
    forme a plusieurs bosses.
    """

    type: Literal["melange"]
    composantes: list[ComposanteMelange] = Field(min_length=2)

    @model_validator(mode="after")
    def _poids_valides(self) -> Melange:
        total = sum(composante.poids for composante in self.composantes)
        if abs(total - 1.0) > _TOLERANCE_POIDS:
            raise ValueError(f"la somme des poids vaut {total:.6f} au lieu de 1.0")
        return self

    def tirer(self, alea: Aleatoire) -> float:
        composante = alea.choisir(self.composantes, [c.poids for c in self.composantes])
        return composante.loi.tirer(alea)


Loi = Annotated[
    Constante
    | Uniforme
    | NormaleTronquee
    | LogNormale
    | Exponentielle
    | Poisson
    | NegativeBinomiale
    | Beta
    | Categorielle
    | Melange,
    Field(discriminator="type"),
]

ComposanteMelange.model_rebuild()
Melange.model_rebuild()


def ajuster_loi(loi: Loi, decalage: float, plafond: float | None = None) -> Loi:
    """Copie de la loi, deplacee de `decalage` dans son unite naturelle.

    C'est par la qu'une personnalite agit sur une loi de population sans la
    modifier : les lois sont immuables, on en derive une copie.

        normale tronquee   la moyenne glisse, bornee par min et max, qui restent
        uniforme           les deux bornes glissent
        log-normale        mu glisse : un decalage de 0,1 multiplie la mediane par 1,1
        constante          la valeur glisse
        categorielle       les poids penchent vers les grandes valeurs si le decalage
                           est positif, vers les petites sinon, chaque poids etant
                           multiplie par exp(decalage x ecart de la valeur a la moyenne)

    `plafond` remplace la borne haute d'une loi bornee. C'est ce qui permet a un
    jour de repos de depasser le maximum ordinaire, et a lui seul. Les autres
    lois sont rendues telles quelles.
    """
    if decalage == 0 and plafond is None:
        return loi
    if isinstance(loi, NormaleTronquee):
        maximum = loi.max if plafond is None else max(plafond, loi.min + 1e-9)
        moyenne = min(max(loi.moyenne + decalage, loi.min), maximum)
        return loi.model_copy(update={"moyenne": moyenne, "max": maximum})
    if isinstance(loi, Uniforme):
        haut = loi.haut + decalage if plafond is None else plafond
        bas = loi.bas + decalage
        return loi.model_copy(update={"bas": bas, "haut": max(haut, bas + 1e-9)})
    if isinstance(loi, LogNormale):
        plafond_log: float | None = loi.max if plafond is None else plafond
        return loi.model_copy(update={"mu": loi.mu + decalage, "max": plafond_log})
    if isinstance(loi, Constante):
        return loi.model_copy(update={"valeur": loi.valeur + decalage})
    if isinstance(loi, Categorielle) and decalage != 0:
        moyenne = sum(valeur * poids for valeur, poids in loi.valeurs.items())
        penches = {
            valeur: poids * math.exp(decalage * (valeur - moyenne))
            for valeur, poids in loi.valeurs.items()
        }
        total = sum(penches.values())
        return loi.model_copy(update={"valeurs": {v: p / total for v, p in penches.items()}})
    return loi


class Dirichlet(BaseModel):
    """Repartition d'un total en parts inegales dont la somme vaut 1.

    Sert a decouper le budget de minutes d'une journee entre ses sessions. Une
    repartition uniforme serait une signature : personne ne passe exactement le
    meme temps le matin, le midi et le soir. Plus `concentration` est basse, plus
    les parts sont desequilibrees.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    type: Literal["dirichlet"] = "dirichlet"
    concentration: float = Field(gt=0, default=2.0)

    def tirer_parts(
        self, alea: Aleatoire, nombre: int, part_minimale: float = 0.0
    ) -> list[float]:
        """Renvoie `nombre` parts positives dont la somme vaut exactement 1.

        `part_minimale` garantit un plancher a chaque part. Sans plancher, une
        Dirichlet produit regulierement des parts quasi nulles : mesure sur 2000
        tirages a trois parts, 14.7 % des sessions tombaient sous trois minutes et
        la plus courte faisait 21 secondes. Une session Instagram de 21 secondes
        n'est pas un comportement humain, c'est une signature.

        La reservation est deterministe et ne demande aucun rejet : on donne le
        plancher a tout le monde, puis on repartit le reste selon la Dirichlet.

        Le cas a une seule part renvoie [1.0] sans consommer d'aleatoire, pour que
        le nombre de sessions n'influence pas les tirages suivants.
        """
        if nombre < 1:
            raise ValueError("nombre de parts inferieur a 1")
        if part_minimale < 0:
            raise ValueError("part_minimale negative")
        if nombre == 1:
            return [1.0]

        reserve = part_minimale * nombre
        if reserve >= 1.0:
            raise ValueError(
                f"plancher impossible : {nombre} parts d'au moins {part_minimale} "
                f"demandent {reserve:.3f} du total"
            )

        parts = alea.generateur.dirichlet([self.concentration] * nombre)
        reste = 1.0 - reserve
        return [part_minimale + reste * float(part) for part in parts]
