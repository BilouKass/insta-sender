"""
Schema canonique du fichier de regles de warmup (pydantic v2).

Ce module est LA reference du format : le JSON Schema distribue aux
editeurs (`schema_regles.json`) en est genere, et le moteur d'execution
comme le simulateur ne manipulent que les objets valides d'ici.

Trois niveaux de validation
---------------------------
1. Structurel   : pydantic (types, champs obligatoires, valeurs permises).
2. Semantique   : `valider_semantique` (references resolvables, sommes de
                  poids a 1, activites/quotas cites qui existent, paliers
                  croissants, expressions compilables, profils sans cycle).
3. Statistique  : `simulation_a_blanc.py` (10 000 sessions, stats agregees).

Convention : tout est nomme en francais, les durees sont en secondes.
"""

from __future__ import annotations

import math
import re
from pathlib import Path
from typing import Annotated, Any, Literal

import yaml
from expressions import ErreurExpression, compiler_expression
from pydantic import BaseModel, ConfigDict, Field, model_validator

TOLERANCE_SOMME = 1e-6


class ErreurRegles(ValueError):
    """Fichier de regles invalide (structure ou semantique)."""


class Base(BaseModel):
    """Base commune : aucun champ inconnu tolere (anti-faute de frappe)."""

    model_config = ConfigDict(extra="forbid")


# =========================================================================
# 1. Distributions
# =========================================================================


class Reference(Base):
    """Renvoi vers un objet nomme : {ref: distributions.temps_visionnage_reel}."""

    ref: str


class LoiConstante(Base):
    type: Literal["constante"]
    valeur: float


class LoiUniforme(Base):
    type: Literal["uniforme"]
    min: float
    max: float


class LoiNormaleTronquee(Base):
    type: Literal["normale_tronquee"]
    moyenne: float
    ecart_type: float = Field(gt=0)
    min: float
    max: float


class LoiLognormale(Base):
    type: Literal["lognormale"]
    mu_log: float
    sigma_log: float = Field(gt=0)
    min: float | None = None
    max: float | None = None


class LoiExponentielle(Base):
    type: Literal["exponentielle"]
    lambda_: float = Field(alias="lambda", gt=0)
    min: float | None = None
    max: float | None = None


class LoiPoisson(Base):
    type: Literal["poisson"]
    lambda_: float = Field(alias="lambda", gt=0)
    min: int | None = None
    max: int | None = None


class LoiNegativeBinomiale(Base):
    """Nombre d'evenements : queue plus longue qu'une Poisson (surdispersion)."""

    type: Literal["negative_binomiale"]
    r: float = Field(gt=0)
    p: float = Field(gt=0, le=1)
    min: int | None = None
    max: int | None = None


class LoiCategorielle(Base):
    type: Literal["categorielle"]
    valeurs: dict[int | str, float]


class ComposanteMelange(Base):
    poids: float = Field(gt=0)
    loi: Loi


class LoiMelange(Base):
    """Melange de lois : produit des distributions bimodales realistes."""

    type: Literal["melange"]
    composantes: list[ComposanteMelange] = Field(min_length=2)


class Persistance(Base):
    """Chaine de Markov d'ordre 1 sur la categorie tiree (evite le clignotement)."""

    cle: str
    p_conserver: float = Field(ge=0, le=1)


class LoiCategorielleConditionnelle(Base):
    """Loi categorielle dont la table depend d'une variable de contexte."""

    type: Literal["categorielle_conditionnelle"]
    condition: str
    tables: dict[str, dict[str, float]]
    persistance: Persistance | None = None


Loi = Annotated[
    LoiConstante
    | LoiUniforme
    | LoiNormaleTronquee
    | LoiLognormale
    | LoiExponentielle
    | LoiPoisson
    | LoiNegativeBinomiale
    | LoiCategorielle
    | LoiMelange
    | LoiCategorielleConditionnelle,
    Field(discriminator="type"),
]
LoiOuRef = Loi | Reference


# =========================================================================
# 2. Modeles de probabilite
# =========================================================================


class Borne(Base):
    min: float = Field(ge=0, le=1)
    max: float = Field(ge=0, le=1)


class ModulateurFacteurs(Base):
    """Multiplie la probabilite selon la valeur d'une variable categorielle."""

    par: str
    facteurs: dict[str, float]


class PalierFacteur(Base):
    jusqua: float
    facteur: float = Field(ge=0)


class ModulateurPaliers(Base):
    """Multiplie la probabilite selon des seuils sur une variable numerique."""

    par: str
    type: Literal["paliers"]
    paliers: list[PalierFacteur] = Field(min_length=1)
    sinon: float = Field(ge=0)


Modulateur = ModulateurFacteurs | ModulateurPaliers


class ModeleBase(Base):
    description: str | None = None
    modulateurs: list[Modulateur] = Field(default_factory=list)
    borne: Borne = Borne(min=0.0, max=1.0)


class ModeleConstante(ModeleBase):
    type: Literal["constante"]
    valeur: float = Field(ge=0, le=1)


class Palier(Base):
    jusqua: float
    valeur: float = Field(ge=0, le=1)


class ModelePaliers(ModeleBase):
    """Probabilite en escalier sur une variable numerique (lisible par tous)."""

    type: Literal["paliers"]
    variable: str
    paliers: list[Palier] = Field(min_length=1)
    sinon: float = Field(ge=0, le=1)


class ModeleLogistique(ModeleBase):
    """p = sigmoide(ordonnee_origine + somme(coef_i * variable_i)).

    Forme compacte et monotone : ideale pour p(like | temps de visionnage).
    """

    type: Literal["logistique"]
    ordonnee_origine: float
    variables: dict[str, float]


class Cas(Base):
    si: str
    valeur: float = Field(ge=0, le=1)


class ModeleCas(ModeleBase):
    """Liste de gardes evaluees dans l'ordre : premier cas vrai gagne.

    C'est la forme d'ecriture des probabilites conditionnelles composees,
    du type p(abonnement | profil ouvert ET temps_visionnage >= 15 s).
    """

    type: Literal["cas"]
    cas: list[Cas] = Field(min_length=1)
    sinon: float = Field(ge=0, le=1)


ModeleProbabilite = Annotated[
    ModeleConstante | ModelePaliers | ModeleLogistique | ModeleCas,
    Field(discriminator="type"),
]
Probabilite = float | Reference | ModeleProbabilite


# =========================================================================
# 3. Gestes, quotas, creneaux, chronotypes
# =========================================================================


class Creneau(Base):
    nom: str
    debut: str = Field(pattern=r"^\d{2}:\d{2}$")
    fin: str = Field(pattern=r"^\d{2}:\d{2}$")


class Chronotype(Base):
    poids_creneaux: dict[str, float]
    biais_vitesse: int = Field(ge=-2, le=2, default=0)
    nb_sessions_jour: LoiOuRef


class BruitGeste(Base):
    echelle_spatiale: LoiOuRef
    echelle_temporelle: LoiOuRef
    rotation_degres: LoiOuRef


class AntiRejeu(Base):
    fenetre_gestes: int = Field(ge=0)
    bruit: BruitGeste


class PolitiqueGestes(Base):
    """Comment choisir un geste dans la base : jamais quel geste."""

    source: str
    cles_de_filtrage: list[str]
    nb_min_candidats: int = Field(ge=1)
    repli: list[dict[str, Any]] = Field(default_factory=list)
    ponderation: Literal["uniforme", "recence_inverse", "frequence_observee"] = "uniforme"
    anti_rejeu: AntiRejeu


class Quota(Base):
    compteur: str
    fenetre: str = Field(pattern=r"^\d+(m|h)$")
    maximum: int = Field(ge=0)
    a_saturation: Literal["desactiver_action", "terminer_session", "ralentir"]


# =========================================================================
# 4. Arbre d'activites
# =========================================================================


class Geste(Base):
    type_geste: str
    categorie_vitesse: str | Reference


class Noeud(Base):
    """Noeud de l'arbre de comportement.

    Exactement un des champs de forme est renseigne :
    `action`, `sous_activite`, `boucle`, `choix_pondere` ou `sequence`.
    Les autres champs sont des decorateurs applicables a n'importe quelle forme.
    """

    # --- forme du noeud (exclusifs) ---
    action: str | None = None
    sous_activite: str | None = None
    boucle: Boucle | None = None
    choix_pondere: ChoixPondere | None = None
    sequence: list[Noeud] | None = None

    # --- decorateurs ---
    si: str | None = None  # garde (expression)
    probabilite: Probabilite | None = None  # porte de Bernoulli
    quotas: list[str] = Field(default_factory=list)
    repetitions: LoiOuRef | None = None
    duree: LoiOuRef | None = None
    pause_apres: LoiOuRef | None = None
    geste: Geste | None = None
    variable_sortie: str | None = None
    effets: dict[str, str] = Field(default_factory=dict)
    memoriser: str | None = None
    parametres: dict[str, Any] = Field(default_factory=dict)
    enchainer: list[Noeud] = Field(default_factory=list)
    consomme_du_temps: bool = True

    @model_validator(mode="after")
    def _une_seule_forme(self) -> Noeud:
        formes = [
            self.action,
            self.sous_activite,
            self.boucle,
            self.choix_pondere,
            self.sequence,
        ]
        renseignees = [f for f in formes if f is not None]
        if len(renseignees) != 1:
            raise ValueError(
                "un noeud doit avoir exactement une forme parmi "
                "action / sous_activite / boucle / choix_pondere / sequence"
            )
        return self


class Boucle(Base):
    nb_iterations: LoiOuRef
    condition_arret: str | None = None
    iteration: Noeud


class Branche(Base):
    nom: str
    poids: float = Field(ge=0)
    si: str | None = None
    sequence: list[Noeud] = Field(default_factory=list)


class ChoixPondere(Base):
    """Tirage pondere entre branches mutuellement exclusives."""

    branches: list[Branche] = Field(min_length=1)


Noeud.model_rebuild()
ComposanteMelange.model_rebuild()


class Activite(Base):
    description: str | None = None
    ecran: str
    entree: list[Noeud] = Field(default_factory=list)
    corps: Noeud | None = None
    sortie: list[Noeud] = Field(default_factory=list)


# =========================================================================
# 5. Sessions
# =========================================================================


class EnchainementMarkov(Base):
    """Graphe pondere d'etats d'ecran : la partie "chaine de Markov" du format."""

    type: Literal["markov"]
    max_activites: int = Field(ge=1)
    etat_initial: dict[str, float]
    transitions: dict[str, dict[str, float]]
    activites: dict[str, str]
    part_duree_par_activite: LoiOuRef


class PlanSession(Base):
    nom: str
    poids: float = Field(gt=0)
    creneaux: list[str] = Field(min_length=1)
    chronotypes: list[str] = Field(min_length=1)
    duree_cible_s: LoiOuRef
    demarrage: list[Noeud] = Field(default_factory=list)
    enchainement: EnchainementMarkov
    cloture: list[Noeud] = Field(default_factory=list)


class Sessions(Base):
    plans: list[PlanSession] = Field(min_length=1)


class Profil(Base):
    description: str | None = None
    herite_de: str | None = None
    chronotype: str | None = None
    surcharges: dict[str, Any] = Field(default_factory=dict)


class BrasVariante(Base):
    nom: str
    poids: float = Field(ge=0)
    surcharges: dict[str, Any] = Field(default_factory=dict)


class Variantes(Base):
    actives: bool = False
    bras: list[BrasVariante] = Field(default_factory=list)


class Meta(Base):
    nom: str
    version: str
    auteur: str | None = None
    description: str | None = None
    graine_par_defaut: int | None = None


# =========================================================================
# 6. Racine
# =========================================================================


class ReglesWarmup(Base):
    version_schema: Literal["1.0"]
    meta: Meta
    creneaux_horaires: list[Creneau] = Field(min_length=1)
    chronotypes: dict[str, Chronotype]
    distributions: dict[str, Loi]
    modeles_probabilite: dict[str, ModeleProbabilite]
    gestes: PolitiqueGestes
    quotas: dict[str, Quota]
    activites: dict[str, Activite]
    sessions: Sessions
    profils: dict[str, Profil] = Field(default_factory=dict)
    variantes: Variantes = Variantes()


# =========================================================================
# 7. Validation semantique (niveau 2) sur le dictionnaire brut
# =========================================================================

_SELECTEUR = re.compile(r"^(?P<cle>[^\[\]]+)\[(?P<champ>[^=]+)=(?P<valeur>[^\]]+)\]$")


def resoudre_chemin(donnees: Any, chemin: str) -> Any:
    """Resout un chemin pointe, avec selecteur de liste `cle[champ=valeur]`.

    Exemple : `sessions.plans[nom=soiree_au_lit].duree_cible_s.ref`
    """
    courant = donnees
    for morceau in chemin.split("."):
        selecteur = _SELECTEUR.match(morceau)
        if selecteur:
            liste = courant[selecteur["cle"]]
            attendu = selecteur["valeur"]
            for element in liste:
                if str(element.get(selecteur["champ"])) == attendu:
                    courant = element
                    break
            else:
                raise KeyError(
                    f"aucun element {selecteur['champ']}={attendu} dans {selecteur['cle']}"
                )
        else:
            courant = courant[morceau]
    return courant


def appliquer_surcharge(donnees: dict, chemin: str, valeur: Any) -> None:
    """Ecrit `valeur` a l'emplacement designe par un chemin pointe."""
    *debut, dernier = chemin.split(".")
    parent = resoudre_chemin(donnees, ".".join(debut)) if debut else donnees
    if dernier not in parent:
        raise ErreurRegles(f"surcharge vers un chemin inexistant : {chemin}")
    parent[dernier] = valeur


def _parcourir(noeud: Any, chemin: str = ""):
    """Parcours recursif (dict/list) en yieldant (chemin, cle, valeur)."""
    if isinstance(noeud, dict):
        for cle, valeur in noeud.items():
            yield chemin, cle, valeur
            yield from _parcourir(valeur, f"{chemin}.{cle}")
    elif isinstance(noeud, list):
        for i, valeur in enumerate(noeud):
            yield from _parcourir(valeur, f"{chemin}[{i}]")


def _somme_vaut_un(valeurs, chemin: str, erreurs: list[str]) -> None:
    total = sum(valeurs)
    if not math.isclose(total, 1.0, abs_tol=1e-6):
        erreurs.append(f"{chemin} : la somme des poids vaut {total:.6f} au lieu de 1.0")


def valider_semantique(donnees: dict) -> list[str]:
    """Retourne la liste des erreurs semantiques (vide si le fichier est sain)."""
    erreurs: list[str] = []
    noms_distributions = set(donnees.get("distributions", {}))
    noms_modeles = set(donnees.get("modeles_probabilite", {}))
    noms_activites = set(donnees.get("activites", {}))
    noms_quotas = set(donnees.get("quotas", {}))
    noms_creneaux = {c["nom"] for c in donnees.get("creneaux_horaires", [])}
    noms_chronotypes = set(donnees.get("chronotypes", {}))

    # -- 7.1 references {ref: ...} ---------------------------------------
    for chemin, cle, valeur in _parcourir(donnees):
        if cle == "ref" and isinstance(valeur, str):
            famille, _, nom = valeur.partition(".")
            if famille == "distributions" and nom not in noms_distributions:
                erreurs.append(f"{chemin}.ref : distribution inconnue '{nom}'")
            elif famille == "modeles_probabilite" and nom not in noms_modeles:
                erreurs.append(f"{chemin}.ref : modele de probabilite inconnu '{nom}'")
            elif famille not in {"distributions", "modeles_probabilite"}:
                erreurs.append(f"{chemin}.ref : famille inconnue '{famille}'")

        # -- 7.2 activites et quotas cites --------------------------------
        if cle == "sous_activite" and valeur not in noms_activites:
            erreurs.append(f"{chemin}.sous_activite : activite inconnue '{valeur}'")
        if cle == "quotas" and isinstance(valeur, list):
            for quota in valeur:
                if quota not in noms_quotas:
                    erreurs.append(f"{chemin}.quotas : quota inconnu '{quota}'")

        # -- 7.3 expressions ----------------------------------------------
        if cle in {"si", "condition_arret"} and isinstance(valeur, str):
            try:
                compiler_expression(valeur)
            except ErreurExpression as err:
                erreurs.append(f"{chemin}.{cle} : {err}")
        if cle == "effets" and isinstance(valeur, dict):
            for cible, expression in valeur.items():
                try:
                    compiler_expression(str(expression))
                except ErreurExpression as err:
                    erreurs.append(f"{chemin}.effets.{cible} : {err}")

    # -- 7.4 sommes de poids ---------------------------------------------
    for nom, loi in donnees.get("distributions", {}).items():
        if loi.get("type") == "categorielle":
            _somme_vaut_un(loi["valeurs"].values(), f"distributions.{nom}", erreurs)
        elif loi.get("type") == "melange":
            _somme_vaut_un(
                [c["poids"] for c in loi["composantes"]], f"distributions.{nom}", erreurs
            )
        elif loi.get("type") == "categorielle_conditionnelle":
            for cle_table, table in loi["tables"].items():
                _somme_vaut_un(
                    table.values(), f"distributions.{nom}.tables.{cle_table}", erreurs
                )
            manquants = (
                noms_creneaux - set(loi["tables"])
                if loi["condition"] == "creneau_horaire"
                else set()
            )
            for absent in sorted(manquants):
                erreurs.append(f"distributions.{nom}.tables : creneau '{absent}' non couvert")

    for nom, chrono in donnees.get("chronotypes", {}).items():
        _somme_vaut_un(
            chrono["poids_creneaux"].values(), f"chronotypes.{nom}.poids_creneaux", erreurs
        )
        for creneau in chrono["poids_creneaux"]:
            if creneau not in noms_creneaux:
                erreurs.append(f"chronotypes.{nom} : creneau inconnu '{creneau}'")

    for plan in donnees.get("sessions", {}).get("plans", []):
        base = f"sessions.plans[{plan['nom']}]"
        enchainement = plan["enchainement"]
        _somme_vaut_un(enchainement["etat_initial"].values(), f"{base}.etat_initial", erreurs)
        etats = set(enchainement["activites"]) | {"fin"}
        for depart, arrivees in enchainement["transitions"].items():
            _somme_vaut_un(arrivees.values(), f"{base}.transitions.{depart}", erreurs)
            for arrivee in arrivees:
                if arrivee not in etats:
                    erreurs.append(
                        f"{base}.transitions.{depart} : etat d'arrivee inconnu '{arrivee}'"
                    )
        for etat, activite in enchainement["activites"].items():
            if activite not in noms_activites:
                erreurs.append(f"{base}.activites.{etat} : activite inconnue '{activite}'")
            if etat not in enchainement["transitions"]:
                erreurs.append(f"{base}.transitions : aucune ligne pour l'etat '{etat}'")
        for creneau in plan["creneaux"]:
            if creneau not in noms_creneaux:
                erreurs.append(f"{base}.creneaux : creneau inconnu '{creneau}'")
        for chrono in plan["chronotypes"]:
            if chrono not in noms_chronotypes:
                erreurs.append(f"{base}.chronotypes : chronotype inconnu '{chrono}'")

    # -- 7.5 paliers strictement croissants -------------------------------
    for nom, modele in donnees.get("modeles_probabilite", {}).items():
        if modele.get("type") == "paliers":
            seuils = [p["jusqua"] for p in modele["paliers"]]
            if seuils != sorted(seuils) or len(set(seuils)) != len(seuils):
                erreurs.append(
                    f"modeles_probabilite.{nom}.paliers : seuils non strictement croissants"
                )
        borne = modele.get("borne", {})
        if borne and borne.get("min", 0) > borne.get("max", 1):
            erreurs.append(f"modeles_probabilite.{nom}.borne : min > max")

    # -- 7.6 profils : heritage sans cycle, surcharges resolvables --------
    profils = donnees.get("profils", {})
    for nom, profil in profils.items():
        vus, courant = {nom}, profil.get("herite_de")
        while courant:
            if courant in vus:
                erreurs.append(f"profils.{nom} : cycle d'heritage sur '{courant}'")
                break
            if courant not in profils:
                erreurs.append(f"profils.{nom}.herite_de : profil inconnu '{courant}'")
                break
            vus.add(courant)
            courant = profils[courant].get("herite_de")
        for chemin in profil.get("surcharges", {}):
            try:
                resoudre_chemin(donnees, chemin)
            except (KeyError, TypeError, IndexError):
                erreurs.append(f"profils.{nom}.surcharges : chemin introuvable '{chemin}'")

    if donnees.get("variantes", {}).get("actives"):
        _somme_vaut_un(
            [b["poids"] for b in donnees["variantes"]["bras"]], "variantes.bras", erreurs
        )

    return erreurs


def charger_regles(
    chemin_fichier: str | Path,
    profil: str | None = None,
    variante: str | None = None,
) -> tuple[ReglesWarmup, dict]:
    """Charge, patche (profil + variante), valide et retourne les regles.

    Retourne le couple (modele pydantic, dictionnaire resolu). Le
    dictionnaire sert au simulateur et a la journalisation des surcharges.
    """
    donnees = yaml.safe_load(Path(chemin_fichier).read_text(encoding="utf-8"))

    chaine_profils: list[str] = []
    if profil:
        courant: str | None = profil
        while courant:
            chaine_profils.insert(0, courant)
            courant = donnees.get("profils", {}).get(courant, {}).get("herite_de")
    for nom_profil in chaine_profils:
        for chemin, valeur in donnees["profils"][nom_profil].get("surcharges", {}).items():
            appliquer_surcharge(donnees, chemin, valeur)

    if variante:
        bras = next(b for b in donnees["variantes"]["bras"] if b["nom"] == variante)
        for chemin, valeur in bras.get("surcharges", {}).items():
            appliquer_surcharge(donnees, chemin, valeur)

    erreurs = valider_semantique(donnees)
    if erreurs:
        raise ErreurRegles("Validation semantique echouee :\n  - " + "\n  - ".join(erreurs))

    return ReglesWarmup.model_validate(donnees), donnees


if __name__ == "__main__":
    import json
    import sys

    fichier = sys.argv[1] if len(sys.argv) > 1 else "exemple_regles_warmup.yaml"
    modele, _ = charger_regles(fichier)
    print(
        f"OK  {fichier} : {len(modele.activites)} activites, "
        f"{len(modele.distributions)} distributions, "
        f"{len(modele.modeles_probabilite)} modeles, {len(modele.quotas)} quotas."
    )
    Path("schema_regles.json").write_text(
        json.dumps(ReglesWarmup.model_json_schema(), indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    print("JSON Schema ecrit dans schema_regles.json")
