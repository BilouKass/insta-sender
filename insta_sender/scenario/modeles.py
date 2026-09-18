"""Modeles de probabilite conditionnelle et lois dependant du contexte.

Porte depuis le prototype, avec deux changements.

Les lois simples ne sont plus redefinies ici : elles viennent de
`insta_sender.comportement.distributions`, qui les valide plus strictement et
consomme l'aleatoire injecte.

Ce module ne garde que ce qui a besoin du CONTEXTE pour etre evalue, et qui ne
peut donc pas etre une `Loi` ordinaire dont la signature est `tirer(alea)` :

- les modeles de probabilite (`constante`, `paliers`, `logistique`, `cas`), qui
  repondent a la question "avec quelle probabilite fait-on ceci, ici, maintenant" ;
- la categorielle conditionnelle, dont la table depend du creneau horaire, et sa
  persistance markovienne.

Le `ModulateurFacteurs` du prototype recoit un champ `type` explicite, sinon
l'union avec `ModulateurPaliers` est ambigue et pydantic choisit au hasard.
"""

from __future__ import annotations

import math
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from insta_sender.comportement.aleatoire import Aleatoire
from insta_sender.scenario.expressions import ExpressionCompilee, compiler_expression

_TOLERANCE_POIDS = 1e-6

# Les modeles sont immuables, donc on ne peut pas y stocker l'expression compilee.
# Le cache est global et indexe par source : deux gardes identiques partagent la
# meme compilation, ce qui est exactement le comportement voulu.
_CACHE_EXPRESSIONS: dict[str, ExpressionCompilee] = {}


def expression(source: str) -> ExpressionCompilee:
    """Compile une garde, ou renvoie la compilation deja en cache."""
    compilee = _CACHE_EXPRESSIONS.get(source)
    if compilee is None:
        compilee = compiler_expression(source)
        _CACHE_EXPRESSIONS[source] = compilee
    return compilee


def decaler_logit(probabilite: float, decalage: float) -> float:
    """Deplace une probabilite sur l'echelle logit, l'echelle naturelle d'un trait.

    Zero et un restent zero et un : une action impossible le reste, quelle que
    soit la personnalite. C'est ce qui garantit qu'un `sinon: 0.0` tient.
    """
    if decalage == 0.0 or probabilite <= 0.0 or probabilite >= 1.0:
        return probabilite
    logit = math.log(probabilite / (1.0 - probabilite)) + decalage
    return 1.0 / (1.0 + math.exp(-logit))


class Base(BaseModel):
    """Ancetre commun : immuable et strict sur les cles inconnues."""

    model_config = ConfigDict(extra="forbid", frozen=True)


class Reference(Base):
    """Renvoi vers une entree nommee du fichier, par chemin pointe.

    Exemple : `{ref: distributions.minutes_par_jour}`.
    """

    ref: str


# ---------------------------------------------------------------------------
# Modulateurs et bornes
# ---------------------------------------------------------------------------


class Borne(Base):
    """Plafond dur applique APRES les modulateurs. Garde-fou de dernier recours."""

    min: float = Field(ge=0, le=1, default=0.0)
    max: float = Field(ge=0, le=1, default=1.0)

    @model_validator(mode="after")
    def _ordonnees(self) -> Borne:
        if self.max < self.min:
            raise ValueError(f"borne max ({self.max}) inferieure a min ({self.min})")
        return self


class ModulateurFacteurs(Base):
    """Multiplie la probabilite selon la valeur d'une variable categorielle."""

    type: Literal["facteurs"]
    par: str
    facteurs: dict[str, float]
    sinon: float = Field(ge=0, default=1.0)

    def facteur(self, contexte: dict[str, Any]) -> float:
        """Renvoie le facteur multiplicatif applicable au contexte courant."""
        valeur = contexte.get(self.par)
        return self.facteurs.get(str(valeur), self.sinon)


class PalierFacteur(Base):
    """Un echelon : en dessous de `jusqua`, le facteur vaut `facteur`."""

    jusqua: float
    facteur: float = Field(ge=0)


class ModulateurPaliers(Base):
    """Multiplie la probabilite selon des seuils sur une variable numerique.

    C'est la forme qui porte le bridage des comptes neufs. Pour le like : facteur
    0 avant le jour 3, 0.45 aux jours 3 et 4, 0.75 du jour 5 au jour 7, 1 ensuite.
    """

    type: Literal["paliers"]
    par: str
    paliers: list[PalierFacteur] = Field(min_length=1)
    sinon: float = Field(ge=0)

    @model_validator(mode="after")
    def _paliers_croissants(self) -> ModulateurPaliers:
        seuils = [palier.jusqua for palier in self.paliers]
        if seuils != sorted(seuils):
            raise ValueError(f"paliers non croissants : {seuils}")
        return self

    def facteur(self, contexte: dict[str, Any]) -> float:
        """Renvoie le facteur du premier palier atteint, sinon la valeur par defaut."""
        valeur = float(contexte.get(self.par, 0) or 0)
        for palier in self.paliers:
            if valeur < palier.jusqua:
                return palier.facteur
        return self.sinon


Modulateur = Annotated[ModulateurFacteurs | ModulateurPaliers, Field(discriminator="type")]


# ---------------------------------------------------------------------------
# Modeles de probabilite
# ---------------------------------------------------------------------------


class ModeleBase(Base):
    """Contrat commun : une probabilite brute, puis les modulateurs, puis la borne."""

    description: str | None = None
    modulateurs: list[Modulateur] = Field(default_factory=list)
    borne: Borne = Borne()

    def _brute(self, contexte: dict[str, Any], fonctions: dict[str, Any]) -> float:
        raise NotImplementedError

    def evaluer(
        self, contexte: dict[str, Any], fonctions: dict[str, Any] | None = None
    ) -> float:
        """Probabilite finale dans [0, 1], modulateurs et borne appliques.

        L'ordre compte : on module d'abord, on borne ensuite. Une borne appliquee
        avant les modulateurs ne garantirait plus rien.
        """
        valeur = self._brute(contexte, fonctions or {})
        for modulateur in self.modulateurs:
            valeur *= modulateur.facteur(contexte)
        return max(self.borne.min, min(self.borne.max, valeur))


class ModeleConstante(ModeleBase):
    """Probabilite fixe, eventuellement modulee."""

    type: Literal["constante"]
    valeur: float = Field(ge=0, le=1)

    def _brute(self, contexte: dict[str, Any], fonctions: dict[str, Any]) -> float:
        return self.valeur


class Palier(Base):
    """Un echelon de probabilite : en dessous de `jusqua`, la valeur vaut `valeur`."""

    jusqua: float
    valeur: float = Field(ge=0, le=1)


class ModelePaliers(ModeleBase):
    """Probabilite en escalier sur une variable numerique.

    C'est la forme la plus lisible pour un non-developpeur, a privilegier quand
    la logistique n'apporte rien.
    """

    type: Literal["paliers"]
    variable: str
    paliers: list[Palier] = Field(min_length=1)
    sinon: float = Field(ge=0, le=1)

    @model_validator(mode="after")
    def _paliers_croissants(self) -> ModelePaliers:
        seuils = [palier.jusqua for palier in self.paliers]
        if seuils != sorted(seuils):
            raise ValueError(f"paliers non croissants : {seuils}")
        return self

    def _brute(self, contexte: dict[str, Any], fonctions: dict[str, Any]) -> float:
        valeur = float(contexte.get(self.variable, 0) or 0)
        for palier in self.paliers:
            if valeur < palier.jusqua:
                return palier.valeur
        return self.sinon


class ModeleLogistique(ModeleBase):
    """p = sigmoide(ordonnee + somme des coefficients fois variables).

    Monotone et saturante, donc la bonne forme pour une probabilite qui croit
    avec le temps de visionnage sans jamais atteindre 1.
    """

    type: Literal["logistique"]
    ordonnee_origine: float
    variables: dict[str, float]

    def _brute(self, contexte: dict[str, Any], fonctions: dict[str, Any]) -> float:
        total = self.ordonnee_origine
        for nom, coefficient in self.variables.items():
            total += coefficient * float(contexte.get(nom, 0) or 0)
        return 1.0 / (1.0 + math.exp(-total))


class Cas(Base):
    """Une garde et la probabilite qui s'applique si elle est vraie."""

    si: str
    valeur: float = Field(ge=0, le=1)

    @model_validator(mode="after")
    def _garde_compilable(self) -> Cas:
        expression(self.si)
        return self


class ModeleCas(ModeleBase):
    """Liste de gardes evaluees dans l'ordre, le premier cas vrai gagne.

    C'est la forme des probabilites conditionnelles composees, du type
    p(abonnement sachant profil ouvert ET stories vues ET quota disponible).
    """

    type: Literal["cas"]
    cas: list[Cas] = Field(min_length=1)
    sinon: float = Field(ge=0, le=1)

    def _brute(self, contexte: dict[str, Any], fonctions: dict[str, Any]) -> float:
        for branche in self.cas:
            if expression(branche.si).evaluer(contexte, fonctions):
                return branche.valeur
        return self.sinon


ModeleProbabilite = Annotated[
    ModeleConstante | ModelePaliers | ModeleLogistique | ModeleCas,
    Field(discriminator="type"),
]

Probabilite = float | Reference | ModeleProbabilite


# ---------------------------------------------------------------------------
# Categorielle conditionnelle et persistance
# ---------------------------------------------------------------------------


class Persistance(Base):
    """Chaine de Markov d'ordre 1 sur la categorie tiree.

    Sans elle, la categorie de vitesse changerait a chaque balayage, ce qui est
    le contraire d'un humain : on scrolle vite pendant huit balayages puis on
    ralentit. `cle` nomme l'etat conserve entre deux tirages.
    """

    cle: str
    p_conserver: float = Field(ge=0, le=1)


class CategorielleConditionnelle(Base):
    """Loi categorielle dont la table depend d'une variable de contexte.

    C'est elle qui porte la phrase du client sur le scroll qui n'a pas la meme
    cinematique a 23 h qu'a 9 h : une table de poids par creneau horaire.

    Elle ne peut pas etre une `Loi` ordinaire, dont la signature `tirer(alea)`
    ignore le contexte.
    """

    type: Literal["categorielle_conditionnelle"]
    condition: str
    tables: dict[str, dict[str, float]]
    persistance: Persistance | None = None

    @model_validator(mode="after")
    def _tables_valides(self) -> CategorielleConditionnelle:
        if not self.tables:
            raise ValueError("aucune table")
        categories = {cle for table in self.tables.values() for cle in table}
        for nom, table in self.tables.items():
            total = sum(table.values())
            if abs(total - 1.0) > _TOLERANCE_POIDS:
                raise ValueError(
                    f"table {nom!r} : la somme des poids vaut {total:.6f} au lieu de 1.0"
                )
            if set(table) != categories:
                manquantes = categories - set(table)
                raise ValueError(f"table {nom!r} : categories manquantes {sorted(manquantes)}")
        return self

    def inclinee(self, inclinaison: float) -> CategorielleConditionnelle:
        """Copie dont chaque table penche vers ses dernieres categories.

        L'ordre des categories dans une table est un ordre de vitesse, de la plus
        lente a la plus rapide. Chaque poids est multiplie par
        exp(inclinaison x rang centre) : a inclinaison positive, un compte vif ;
        a inclinaison negative, un compte pose. La persistance est conservee.
        """
        if inclinaison == 0.0:
            return self
        tables: dict[str, dict[str, float]] = {}
        for nom, table in self.tables.items():
            centre = (len(table) - 1) / 2
            penches = {
                categorie: poids * math.exp(inclinaison * (rang - centre))
                for rang, (categorie, poids) in enumerate(table.items())
            }
            total = sum(penches.values())
            tables[nom] = {categorie: poids / total for categorie, poids in penches.items()}
        return self.model_copy(update={"tables": tables})

    def tirer(
        self,
        alea: Aleatoire,
        contexte: dict[str, Any],
        memoire: dict[str, str] | None = None,
    ) -> str:
        """Tire une categorie pour le contexte courant.

        Si une persistance est declaree et qu'une categorie precedente existe en
        memoire, elle est conservee avec la probabilite `p_conserver`. La memoire
        est mise a jour en place.
        """
        if self.persistance is not None and memoire is not None:
            precedente = memoire.get(self.persistance.cle)
            if precedente is not None and alea.bernoulli(self.persistance.p_conserver):
                return precedente

        cle_table = str(contexte.get(self.condition, ""))
        table = self.tables.get(cle_table)
        if table is None:
            raise KeyError(
                f"aucune table pour {self.condition}={cle_table!r} "
                f"(tables disponibles : {sorted(self.tables)})"
            )

        categories = list(table.keys())
        tiree = alea.choisir(categories, [table[c] for c in categories])
        if self.persistance is not None and memoire is not None:
            memoire[self.persistance.cle] = tiree
        return tiree
