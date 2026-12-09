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
from collections import Counter
from collections.abc import Collection, Iterable, Iterator, Sequence
from dataclasses import dataclass, field
from graphlib import CycleError, TopologicalSorter
from pathlib import Path
from typing import Any

from ruamel.yaml import YAML

from insta_sender.scenario.programme import JourEffectif, resoudre_programme
from insta_sender.scenario.schema import (
    Activite,
    ErreurRegles,
    Noeud,
    Publication,
    ReglesWarmup,
    Rupture,
    Trait,
)

_TOLERANCE = 1e-6


# ---------------------------------------------------------------------------
# Chemins pointes et surcharges de profil
# ---------------------------------------------------------------------------


Chemin = str | Sequence[str]
"""Un chemin pointe, `programme.8.stories_a_la_une`, ou la liste de ses morceaux.

La liste sert quand une cle contient elle-meme un point, comme les cles de
`profils.prudent.surcharges` : `["profils", "prudent", "surcharges",
"distributions.follows_par_jour.valeurs"]`.
"""


def morceaux_de(chemin: Chemin) -> list[str]:
    """Les morceaux d'un chemin, qu'il soit pointe ou deja decoupe."""
    morceaux = chemin.split(".") if isinstance(chemin, str) else [str(m) for m in chemin]
    if not morceaux or any(m == "" for m in morceaux):
        raise ErreurRegles(f"chemin vide ou mal forme : {chemin!r}")
    return morceaux


def texte_chemin(chemin: Chemin) -> str:
    """Le chemin sous forme pointee, pour les messages."""
    return chemin if isinstance(chemin, str) else ".".join(str(m) for m in chemin)


def index_element(courant: Any, morceau: str, precedent: str | None, chemin: str) -> Any:
    """La cle ou la position qui designe `morceau` dans `courant`, ou une erreur.

    Dans un dictionnaire, la cle telle quelle, ou l'entier qu'elle ecrit si le
    dictionnaire a des cles entieres (`valeurs: {1: 0.70, 2: 0.30}`).

    Dans `programme`, un nombre designe le jour qui porte ce numero, pas la
    position dans la liste : `programme.8.stories_a_la_une` vise le jour 8, meme
    si un jour est insere avant lui. Dans une liste d'objets nommes, comme
    `creneaux_horaires`, un nom designe l'objet dont `nom` vaut ce nom :
    `creneaux_horaires.soir`. Dans toute autre liste, un nombre est une position.
    """
    if isinstance(courant, dict):
        if morceau in courant:
            return morceau
        if morceau.lstrip("-").isdigit() and int(morceau) in courant:
            return int(morceau)
    elif isinstance(courant, list):
        if morceau.isdigit() and precedent == "programme":
            position = next(
                (
                    i
                    for i, jour in enumerate(courant)
                    if isinstance(jour, dict) and jour.get("jour") == int(morceau)
                ),
                None,
            )
            if position is not None:
                return position
            raise ErreurRegles(f"chemin {chemin} : aucun jour {morceau} dans le programme")
        if morceau.isdigit():
            if int(morceau) < len(courant):
                return int(morceau)
        else:
            position = next(
                (
                    i
                    for i, element in enumerate(courant)
                    if isinstance(element, dict) and element.get("nom") == morceau
                ),
                None,
            )
            if position is not None:
                return position
    raise ErreurRegles(f"chemin {chemin} : {morceau!r} introuvable")


def resoudre_chemin(donnees: Any, chemin: Chemin) -> Any:
    """Resout un chemin dans le dictionnaire brut.

    Exemples : `plans_journee.standard.duree_minimale_session_min`, pour un jour
    du programme `programme.8.stories_a_la_une`, pour un creneau nomme
    `creneaux_horaires.soir.poids`.

    Raises:
        ErreurRegles: si un morceau du chemin n'existe pas.
    """
    texte = texte_chemin(chemin)
    courant = donnees
    precedent: str | None = None
    for morceau in morceaux_de(chemin):
        courant = courant[index_element(courant, morceau, precedent, texte)]
        precedent = morceau
    return courant


def appliquer_surcharge(donnees: dict[str, Any], chemin: str, valeur: Any) -> None:
    """Ecrit une valeur a l'emplacement designe par un chemin pointe.

    Refuse d'ecrire vers un chemin inexistant : une surcharge qui cree une cle
    est presque toujours une faute de frappe dans le nom du chemin. Seule
    exception, une cle facultative d'un jour du programme, comme
    `programme.8.publications_ajoutees` : un jour ne declare que ce qui change.

    Raises:
        ErreurRegles: si le chemin n'existe pas.
    """
    *debut, dernier = chemin.split(".")
    parent = resoudre_chemin(donnees, ".".join(debut)) if debut else donnees
    jour_du_programme = len(debut) == 2 and debut[0] == "programme"
    if not isinstance(parent, dict) or (dernier not in parent and not jour_du_programme):
        raise ErreurRegles(f"surcharge vers un chemin inexistant : {chemin}")
    parent[dernier] = valeur


def ligne_de(donnees: Any, chemin: Chemin) -> int | None:
    """Numero de ligne, en base 1, de l'element designe par un chemin.

    Le chemin se lit comme dans `resoudre_chemin` : jour du programme par son
    numero, objet nomme par son nom. Si la fin du chemin n'existe pas, renvoie
    la ligne du dernier morceau trouve : une erreur sur une reference inconnue
    pointe ainsi vers la section concernee. Renvoie None si rien n'est
    resolvable, ou si le document n'a pas ete charge par ruamel en mode
    conservation.
    """
    try:
        morceaux = morceaux_de(chemin)
    except ErreurRegles:
        return None
    courant = donnees
    ligne: int | None = None
    precedent: str | None = None
    for morceau in morceaux:
        marques = getattr(courant, "lc", None)
        if marques is None:
            return ligne
        try:
            cle = index_element(courant, morceau, precedent, texte_chemin(chemin))
            position = marques.key(cle) if isinstance(courant, dict) else marques.item(cle)
            ligne = position[0] + 1
            courant = courant[cle]
            precedent = morceau
        except (ErreurRegles, KeyError, IndexError, TypeError):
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


@dataclass
class _Verification:
    """Ce que partagent les controles semantiques : les regles, les noms connus, les erreurs."""

    regles: ReglesWarmup
    donnees: Any
    erreurs: list[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        regles = self.regles
        self.noms_creneaux = {creneau.nom for creneau in regles.creneaux_horaires}
        self.noms_activites = set(regles.activites)
        self.noms_quotas = set(regles.quotas)
        self.noms_plans_journee = set(regles.plans_journee)
        self.noms_distributions = set(regles.distributions)
        self.noms_modeles = set(regles.modeles_probabilite)
        self.noms_facteurs = set(regles.personnalite.facteurs)
        self.noms_traits = set(regles.personnalite.traits)
        self.interdites = set(regles.interdictions)

    def inconnus(
        self, noms: Iterable[str], connus: Collection[str], contexte: str, quoi: str
    ) -> None:
        """Note une erreur `contexte : quoi 'nom'` pour chaque nom absent de `connus`."""
        for nom in noms:
            if nom not in connus:
                self.erreurs.append(f"{contexte} : {quoi} {nom!r}")

    def reference_si_nommee(self, valeur: Any, contexte: str) -> None:
        """Verifie la reference d'une valeur qui en porte une (`ref`) ; rien sinon."""
        if valeur is not None and hasattr(valeur, "ref"):
            self.reference(valeur.ref, contexte)

    def reference(self, ref: str, contexte: str) -> None:
        """Note une erreur si `ref` ne vise ni une distribution ni un modele connus."""
        tete, _, queue = ref.partition(".")
        if tete == "distributions" and queue not in self.noms_distributions:
            self.erreurs.append(f"{contexte} : distribution inconnue {queue!r}")
        elif tete == "modeles_probabilite" and queue not in self.noms_modeles:
            self.erreurs.append(f"{contexte} : modele de probabilite inconnu {queue!r}")
        elif tete not in {"distributions", "modeles_probabilite"}:
            self.erreurs.append(f"{contexte} : reference vers une section inconnue {tete!r}")


def valider_semantique(regles: ReglesWarmup, donnees: Any) -> list[str]:
    """Retourne la liste des erreurs semantiques. Vide si le fichier est sain.

    Six controles, dans l'ordre ou ils comptent ; chacun ajoute ses erreurs a la liste.
    """
    verification = _Verification(regles, donnees)
    for controle in (
        _verifier_interdictions,
        _verifier_references,
        _verifier_personnalite,
        _verifier_enchainements,
        _verifier_programme,
        _verifier_contraintes_et_gestes,
    ):
        controle(verification)
    return verification.erreurs


def _verifier_interdictions(c: _Verification) -> None:
    """Le controle le plus important : aucune activite ne declenche une action interdite."""
    # 1. Le controle le plus important : les interdictions absolues
    for nom_activite, activite in c.regles.activites.items():
        for noeud in noeuds_de(activite):
            if noeud.action and noeud.action in c.interdites:
                ligne = ligne_de(c.donnees, f"activites.{nom_activite}")
                position = f" (ligne {ligne})" if ligne else ""
                c.erreurs.append(
                    f"activites.{nom_activite}{position} : declenche l'action "
                    f"{noeud.action!r}, qui figure dans interdictions"
                )


def _verifier_references(c: _Verification) -> None:
    """Chaque reference, sous-activite et quota nomme existe."""
    # 2. References resolvables
    for nom_activite, activite in c.regles.activites.items():
        for noeud in noeuds_de(activite):
            _verifier_references_du_noeud(c, noeud, f"activites.{nom_activite}")
    if c.regles.publication is not None:
        for champ, loi in _lois_de_publication(c.regles.publication).items():
            c.reference_si_nommee(loi, f"publication.{champ}")


def _verifier_references_du_noeud(c: _Verification, noeud: Noeud, contexte: str) -> None:
    for champ in ("repetitions", "duree", "pause_apres", "delai_depuis_precedent_min"):
        c.reference_si_nommee(getattr(noeud, champ), f"{contexte}.{champ}")
    c.reference_si_nommee(noeud.probabilite, f"{contexte}.probabilite")
    if noeud.boucle is not None:
        c.reference_si_nommee(noeud.boucle.nb_iterations, f"{contexte}.boucle")
    if noeud.sous_activite:
        c.inconnus([noeud.sous_activite], c.noms_activites, contexte, "sous-activite inconnue")
    c.inconnus(noeud.quotas, c.noms_quotas, contexte, "quota inconnu")


def _lois_de_publication(publication: Publication) -> dict[str, Any]:
    """Les lois de la section publication, par champ, pour verifier leurs references."""
    lois: dict[str, Any] = {
        f"types.{t}.duree_s": p.duree_s for t, p in publication.types.items()
    }
    lois["duree_epinglage_s"] = publication.duree_epinglage_s
    lois["placement.consommation_avant_min"] = publication.placement.consommation_avant_min
    lois["placement.consommation_apres_min"] = publication.placement.consommation_apres_min
    consultation = publication.consultation_stats
    if consultation is not None:
        for champ in (
            "ouverture_profil_s",
            "par_publication_s",
            "consommation_avant_min",
            "consommation_apres_min",
        ):
            lois[f"consultation_stats.{champ}"] = getattr(consultation, champ)
    return lois


def _verifier_personnalite(c: _Verification) -> None:
    """Chaque trait vise quelque chose qui existe ; la rupture aussi."""
    # 3. Personnalite : chaque trait vise quelque chose qui existe
    for nom, trait in c.regles.personnalite.traits.items():
        _verifier_trait(c, trait, f"personnalite.traits.{nom}")
    for nom_activite, activite in c.regles.activites.items():
        for noeud in noeuds_de(activite):
            if noeud.choix_pondere is None:
                continue
            for branche in noeud.choix_pondere.branches:
                c.inconnus(
                    branche.sensibilites,
                    c.noms_traits,
                    f"activites.{nom_activite}, branche {branche.nom!r}",
                    "sensibilite a un trait inconnu",
                )
    if c.regles.rupture is not None:
        _verifier_rupture(c, c.regles.rupture)


def _verifier_trait(c: _Verification, trait: Trait, contexte: str) -> None:
    c.inconnus(trait.facteurs, c.noms_facteurs, contexte, "facteur inconnu")
    cible = trait.cible
    if cible.type == "loi":
        c.inconnus(
            [cible.distribution], c.noms_distributions, contexte, "distribution inconnue"
        )
    elif cible.type == "modeles":
        c.inconnus(cible.modeles, c.noms_modeles, contexte, "modele de probabilite inconnu")
    elif cible.type == "creneaux":
        c.inconnus(cible.sensibilites, c.noms_creneaux, contexte, "creneau inconnu")


def _verifier_rupture(c: _Verification, rupture: Rupture) -> None:
    _somme_vaut_un(
        rupture.ancrage_week_end.values(), "rupture.ancrage_week_end", c.erreurs, c.donnees
    )
    c.inconnus(
        [rupture.distribution_minutes],
        c.noms_distributions,
        "rupture.distribution_minutes",
        "distribution inconnue",
    )
    c.inconnus(
        rupture.decalages_traits, c.noms_traits, "rupture.decalages_traits", "trait inconnu"
    )
    c.reference_si_nommee(rupture.intensite, "rupture.intensite")


def _verifier_enchainements(c: _Verification) -> None:
    """Les poids somment a un, et les enchainements nomment des activites connues."""
    # 4. Sommes de poids et enchainements
    for nom, plan in c.regles.plans_journee.items():
        _somme_vaut_un(
            plan.enchainement.etat_initial.values(),
            f"plans_journee.{nom}.enchainement.etat_initial",
            c.erreurs,
            c.donnees,
        )
        for depart, arrivees in plan.enchainement.transitions.items():
            _somme_vaut_un(
                arrivees.values(),
                f"plans_journee.{nom}.enchainement.transitions.{depart}",
                c.erreurs,
                c.donnees,
            )
            c.inconnus(
                arrivees,
                c.noms_activites,
                f"plans_journee.{nom}.transitions",
                "activite inconnue",
            )
        c.inconnus(
            plan.enchainement.etat_initial,
            c.noms_activites,
            f"plans_journee.{nom}.etat_initial",
            "activite inconnue",
        )
        _verifier_sensibilites_du_plan(c, nom, plan.enchainement.sensibilites)
        c.inconnus(
            plan.creneaux_autorises, c.noms_creneaux, f"plans_journee.{nom}", "creneau inconnu"
        )

    if c.regles.variantes.actives and c.regles.variantes.bras:
        _somme_vaut_un(
            [bras.poids for bras in c.regles.variantes.bras],
            "variantes.bras",
            c.erreurs,
            c.donnees,
        )


def _verifier_sensibilites_du_plan(
    c: _Verification, nom: str, sensibilites: dict[str, dict[str, float]]
) -> None:
    contexte = f"plans_journee.{nom}.enchainement.sensibilites"
    for arrivee, traits in sensibilites.items():
        c.inconnus([arrivee], c.noms_activites, contexte, "activite inconnue")
        c.inconnus(traits, c.noms_traits, f"{contexte}.{arrivee}", "trait inconnu")


def _verifier_programme(c: _Verification) -> None:
    """Le programme se resout et debloque ce que les activites exigent ; les publications."""
    # 5. Coherence du programme
    try:
        resolus = resoudre_programme(c.regles)
    except ErreurRegles as err:
        c.erreurs.append(str(err))
        resolus = {}

    capacites_declarees = {c for jour in resolus.values() for c in jour.capacites}
    for nom_activite, activite in c.regles.activites.items():
        for noeud in noeuds_de(activite):
            if noeud.requiert_capacite and noeud.requiert_capacite not in capacites_declarees:
                c.erreurs.append(
                    f"activites.{nom_activite} : capacite {noeud.requiert_capacite!r} "
                    "jamais debloquee par le programme"
                )

    for jour in resolus.values():
        if jour.plan_journee:
            c.inconnus(
                [jour.plan_journee],
                c.noms_plans_journee,
                f"jour {jour.jour}",
                "plan de journee inconnu",
            )
        for action in sorted(jour.interdits_explicites & jour.capacites):
            c.erreurs.append(
                f"jour {jour.jour} : {action!r} est a la fois interdit et debloque ce jour-la"
            )
        c.inconnus(jour.quotas_actifs, c.noms_quotas, f"jour {jour.jour}", "quota inconnu")

    c.erreurs.extend(_valider_publications(c.regles, resolus))
    c.erreurs.extend(_valider_actions_uniques(c.regles, resolus))
    if c.regles.actions_uniques is not None:
        section = c.regles.actions_uniques
        lois_uniques = {f"duree_s.{nom}": loi for nom, loi in section.duree_s.items()}
        lois_uniques["consommation_avant_min"] = section.consommation_avant_min
        lois_uniques["consommation_apres_min"] = section.consommation_apres_min
        for champ, loi in lois_uniques.items():
            c.reference_si_nommee(loi, f"actions_uniques.{champ}")


def _verifier_contraintes_et_gestes(c: _Verification) -> None:
    """Les contraintes de non-repetition et les tables de vitesse des gestes."""
    # 6. Contraintes et gestes
    # `media_publie` n'est plus une cle disjointe depuis le 2026-09-21 : trente jours
    # de disjonction interdisaient de decliner une source sur plusieurs comptes. La
    # regle vit dans `publication.sources`.
    declarees = c.regles.contraintes.non_repetition + c.regles.contraintes.decorrelation_flotte
    for contrainte in declarees:
        if contrainte.mode == "disjoint" and contrainte.cle not in {"cibles_abonnement"}:
            c.erreurs.append(
                f"contraintes : mode disjoint sur une cle non prevue {contrainte.cle!r}"
            )

    for creneau in c.regles.gestes.categorie_vitesse.tables:
        if creneau not in c.noms_creneaux:
            c.erreurs.append(f"gestes.categorie_vitesse : creneau inconnu {creneau!r}")


def _valider_publications(regles: ReglesWarmup, resolus: dict[int, JourEffectif]) -> list[str]:
    """Les publications du programme et du maintien, face a ce que `publication` declare.

    Tout type publie, precede ou consulte doit etre declare dans
    `publication.types` : c'est la que vit tout ce qui distingue un type. Une story
    a la une doit etre d'un type epinglable, et publiee le jour meme en nombre
    suffisant. Le maintien doit dire ce qu'il publie, `{}` compris.
    """
    erreurs: list[str] = []
    if regles.maintien is not None and regles.maintien.publications is None:
        erreurs.append("maintien : publications non declarees, ecrire {} pour aucune")

    utilises = {t for jour in resolus.values() for t in jour.publications}
    if regles.maintien is not None:
        utilises |= set(regles.maintien.publications or {})
    publication = regles.publication
    if publication is None:
        if utilises:
            erreurs.append("publications declarees sans section publication")
        return erreurs

    declares = set(publication.types)
    for type_publication in sorted(utilises - declares):
        erreurs.append(
            f"publication.types : type publie mais non declare {type_publication.value!r}"
        )
    for nom, proprietes in publication.types.items():
        for suivant in sorted(set(proprietes.precede) - declares):
            erreurs.append(
                f"publication.types.{nom.value}.precede : type non declare {suivant.value!r}"
            )
    try:
        TopologicalSorter({t: set(p.precede) for t, p in publication.types.items()}).prepare()
    except CycleError as err:
        cycle = " -> ".join(str(t) for t in err.args[1])
        erreurs.append(f"publication.types : precede forme un cycle, {cycle}")
    if publication.consultation_stats is not None:
        for consulte in sorted(set(publication.consultation_stats.types) - declares):
            erreurs.append(
                f"publication.consultation_stats : type non declare {consulte.value!r}"
            )

    epinglables = {t for t, p in publication.types.items() if p.epinglable}
    for jour in resolus.values():
        publies = Counter(jour.publications)
        for type_publication, nombre in sorted(Counter(jour.stories_a_la_une).items()):
            if type_publication not in epinglables:
                erreurs.append(
                    f"jour {jour.jour} : {type_publication.value!r} n'est pas epinglable, "
                    "on ne peut pas l'epingler a la une"
                )
            elif nombre > publies[type_publication]:
                erreurs.append(
                    f"jour {jour.jour} : {nombre} story(s) a la une {type_publication.value!r} "
                    f"pour {publies[type_publication]} publiee(s) ce jour-la"
                )
    return erreurs


def _valider_actions_uniques(
    regles: ReglesWarmup, resolus: dict[int, JourEffectif]
) -> list[str]:
    """Chaque action unique du programme est soit faite hors de l'outil, soit dotee d'une
    duree ; jamais les deux. Sans section `actions_uniques`, rien n'est verifie : elles
    ne sont alors jamais emises."""
    section = regles.actions_uniques
    if section is None:
        return []
    erreurs: list[str] = []
    for action in sorted(set(section.hors_outil) & set(section.duree_s)):
        erreurs.append(f"actions_uniques : {action!r} est a la fois hors de l'outil et emise")
    connues = set(section.hors_outil) | set(section.duree_s)
    for jour in sorted(resolus.values(), key=lambda j: j.jour):
        for action in jour.actions_uniques:
            if action not in connues:
                erreurs.append(
                    f"jour {jour.jour} : action unique {action!r} sans duree dans "
                    "actions_uniques.duree_s, ni declaree hors_outil"
                )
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
    return regles_depuis_donnees(donnees, profil=profil, variante=variante)


def regles_depuis_donnees(
    donnees: Any,
    profil: str | None = None,
    variante: str | None = None,
) -> ReglesWarmup:
    """Patche, valide et retourne les regles d'un document deja lu par ruamel.

    Le meme controle que `charger_regles`, pour un document qui n'est pas encore
    sur le disque : l'edition valide ainsi un candidat avant de l'ecrire.
    Les surcharges sont appliquees sur `donnees` elles-memes : passer une copie
    si le document doit rester intact.

    Raises:
        pydantic.ValidationError: si la structure est invalide.
        ErreurRegles: si la semantique est invalide, ou un profil ou bras inconnu.
    """
    if not isinstance(donnees, dict):
        raise ErreurRegles("le document de regles doit etre un dictionnaire a la racine")

    if profil:
        if profil not in (donnees.get("profils") or {}):
            raise ErreurRegles(f"profil inconnu : {profil!r}")
        chaine: list[str] = []
        courant: str | None = profil
        vus: set[str] = set()
        while courant:
            if courant in vus:
                raise ErreurRegles(f"cycle d'heritage de profils sur {courant!r}")
            if courant not in donnees["profils"]:
                raise ErreurRegles(
                    f"profil {chaine[0]!r} herite d'un profil inconnu {courant!r}"
                )
            vus.add(courant)
            chaine.insert(0, courant)
            courant = donnees.get("profils", {}).get(courant, {}).get("herite_de")
        for nom in chaine:
            for chemin, valeur in donnees["profils"][nom].get("surcharges", {}).items():
                try:
                    appliquer_surcharge(donnees, chemin, valeur)
                except ErreurRegles as err:
                    raise ErreurRegles(f"profil {nom!r} : {err}") from err

    if variante:
        bras = next((b for b in donnees["variantes"]["bras"] if b["nom"] == variante), None)
        if bras is None:
            raise ErreurRegles(f"bras de variante inconnu : {variante!r}")
        for chemin, valeur in bras.get("surcharges", {}).items():
            try:
                appliquer_surcharge(donnees, chemin, valeur)
            except ErreurRegles as err:
                raise ErreurRegles(f"variante {variante!r} : {err}") from err

    regles = ReglesWarmup.model_validate(donnees)

    erreurs = valider_semantique(regles, donnees)
    if erreurs:
        raise ErreurRegles("Validation semantique echouee :\n  - " + "\n  - ".join(erreurs))

    return regles
