"""Ou l'on est dans Instagram, et comment on rejoint l'ecran voulu.

Trois choses distinctes vivent ici, et les confondre est l'erreur qui fait
exploser le nombre d'etats.

**Un ecran est un noeud s'il change ce qu'on peut toucher.** La barre de
navigation du bas est le critere le plus discriminant : un reel ouvert depuis la
recherche ou depuis la grille d'un profil ne l'a pas, et on n'en sort que par un
retour ; le meme reel dans l'onglet Reels l'a, et donne acces aux cinq onglets.
Deux noeuds, `REELS_PLEIN_ECRAN` et `REELS_ONGLET`, pour un seul comportement de
visionnage : le corps de l'activite ne se duplique pas, seul le noeud change.

**L'etat d'un objet est un champ, pas un noeud.** Abonne ou non, aime ou non,
enregistre ou non : memes gestes disponibles, seul l'interet d'agir change. Ces
etats vivent dans le contexte du scenario, `deja_abonne` et `contenu_aime` par
exemple, et jamais ici. Quatorze noeuds et huit champs, contre plus de trois mille
combinaisons si on les croisait.

**Le retour est un depilement, pas une arete.** `explorer_profil` est appelee
depuis l'onglet Reels, depuis un reel plein ecran et depuis le fil ; son retour
ramene a chaque fois ailleurs. Un graphe d'aretes ne sait pas l'exprimer, une pile
oui, d'ou `PileEcrans`. Sa regle tient en une phrase : **la pile est une croyance,
la perception est la verite**. Apres chaque retour, le classificateur d'ecran
confirme ; s'il contredit la pile, on jette la pile et on repart du noeud observe.

Ce module ne sait rien des gestes ni de l'appareil. Il ne rend que des noms
d'elements du catalogue de selecteurs, jamais une coordonnee. Le graphe lui-meme
vit dans `catalogue/navigation.yaml`, versionne par version d'application, parce
que la barre de navigation a ete refondue en 2025-2026 et que la position des
onglets n'est pas un invariant.
"""

from __future__ import annotations

from collections import deque
from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Any, Final

from ruamel.yaml import YAML

CATALOGUE_PAR_DEFAUT: Final = Path(__file__).resolve().parent / "catalogue" / "navigation.yaml"

#: Valeur autorisee dans `Activite.ecran` pour une activite sans ecran propre.
#: `visionner_reel` se deroule aussi bien dans l'onglet Reels que dans un reel
#: plein ecran ou dans le fil : son ecran est celui de l'activite appelante.
ECRAN_HERITE: Final = "herite"


class Ecran(StrEnum):
    """Les surfaces d'Instagram que le warmup traverse.

    La publication et les actions uniques du programme, pseudo, bio, passage en
    compte professionnel, n'ont pas encore de noeud : elles n'ont aucune activite
    dans le fichier de regles. Voir la revue du 2026-09-27.
    """

    FIL = "fil"
    REELS_ONGLET = "reels_onglet"
    RECHERCHE = "recherche"
    MESSAGES = "messages"
    PROFIL_PROPRE = "profil_propre"
    REELS_PLEIN_ECRAN = "reels_plein_ecran"
    PROFIL_AUTRE = "profil_autre"
    PUBLICATION_OUVERTE = "publication_ouverte"
    COMMENTAIRES = "commentaires"
    VISIONNEUSE_STORY = "visionneuse_story"
    ABONNEMENTS = "abonnements"
    CREATION_NOTE = "creation_note"
    SELECTEUR_MUSIQUE = "selecteur_musique"
    INCONNU = "inconnu"


@dataclass(frozen=True)
class Transition:
    """Une arete du graphe : un geste sur un element nomme, qui change d'ecran.

    `par_la_barre` distingue un onglet du bas du reste, parce que les deux ne font
    pas la meme chose a la pile : taper un onglet repart de cet onglet, alors
    qu'ouvrir un contenu empile.
    """

    depuis: Ecran
    vers: Ecran
    action: str
    element: str
    par_la_barre: bool = False


@dataclass(frozen=True)
class Itineraire:
    """Comment rejoindre un ecran : des retours, puis des gestes.

    `relance` dit que la pile ne permet pas d'y arriver et qu'il faut relancer
    l'application. C'est le cas depuis `INCONNU`, et au-dela de la profondeur
    maximale : depiler a l'aveugle coute plus cher qu'un redemarrage propre.
    """

    retours: int
    transitions: tuple[Transition, ...]
    relance: bool = False

    @property
    def nb_gestes(self) -> int:
        """Nombre de gestes a jouer, retours compris."""
        return self.retours + len(self.transitions)


@dataclass(frozen=True)
class Catalogue:
    """Le graphe de navigation d'une version d'Instagram."""

    version_application: str
    action_retour: str
    profondeur_max: int
    barre_navigation: Mapping[Ecran, bool]
    onglets: Mapping[Ecran, Transition]
    transitions: tuple[Transition, ...]
    actions_sur_ecran: Mapping[str, Ecran]

    def a_la_barre(self, ecran: Ecran) -> bool:
        """L'ecran porte-t-il la barre de navigation du bas."""
        return self.barre_navigation.get(ecran, False)

    def aretes(self, depuis: Ecran) -> tuple[Transition, ...]:
        """Les gestes possibles depuis cet ecran, les onglets du bas compris.

        L'onglet deja actif en fait partie : retaper un onglet ou l'on est deja est
        volontaire, tranche le 2026-09-27, et cela remonte la file en haut.
        """
        sorties = [t for t in self.transitions if t.depuis is depuis]
        if self.a_la_barre(depuis):
            sorties += [
                Transition(
                    depuis, onglet.vers, onglet.action, onglet.element, par_la_barre=True
                )
                for onglet in self.onglets.values()
            ]
        return tuple(sorties)

    def chemin(self, depuis: Ecran, vers: Ecran) -> tuple[Transition, ...] | None:
        """Le chemin le plus court, sans jamais revenir en arriere.

        None si la cible n'est pas atteignable sans depiler, ce qui est le cas de
        tous les onglets depuis une surface sans barre. C'est `PileEcrans` qui
        traite ce cas, parce que lui seul sait ou un retour ramene.
        """
        if depuis is vers:
            return ()
        file: deque[tuple[Ecran, tuple[Transition, ...]]] = deque([(depuis, ())])
        vus = {depuis}
        while file:
            courant, parcours = file.popleft()
            for arete in self.aretes(courant):
                if arete.vers in vus:
                    continue
                suite = (*parcours, arete)
                if arete.vers is vers:
                    return suite
                vus.add(arete.vers)
                file.append((arete.vers, suite))
        return None

    def actions_de_navigation(self) -> frozenset[str]:
        """Les actions qui changent d'ecran, celles qui n'ont rien a faire dans un corps."""
        return frozenset(t.action for t in self.transitions) | frozenset(
            onglet.action for onglet in self.onglets.values()
        )


def charger_catalogue(chemin: Path | None = None) -> Catalogue:
    """Lit le graphe de navigation, et verifie qu'il ne nomme que des ecrans connus.

    Raises:
        ValueError: si un ecran du fichier n'est pas dans `Ecran`, si un ecran de
            `Ecran` manque au fichier, ou si un onglet n'a pas la barre du bas.
    """
    fichier = chemin or CATALOGUE_PAR_DEFAUT
    donnees: dict[str, Any] = YAML(typ="safe").load(fichier.read_text(encoding="utf-8"))

    declares = set(donnees["ecrans"])
    attendus = {ecran.value for ecran in Ecran}
    if inconnus := declares - attendus:
        raise ValueError(f"{fichier.name} : ecrans hors de l'enumeration : {sorted(inconnus)}")
    if manquants := attendus - declares:
        raise ValueError(f"{fichier.name} : ecrans non declares : {sorted(manquants)}")

    barre = {
        Ecran(nom): bool(valeur["barre_navigation"])
        for nom, valeur in donnees["ecrans"].items()
    }
    onglets = {}
    for nom, valeur in donnees["onglets"].items():
        ecran = Ecran(nom)
        if not barre[ecran]:
            raise ValueError(f"{fichier.name} : l'onglet {nom} n'a pas la barre du bas")
        onglets[ecran] = Transition(
            depuis=ecran,
            vers=ecran,
            action=valeur["action"],
            element=valeur["element"],
            par_la_barre=True,
        )
    transitions = tuple(
        Transition(
            depuis=Ecran(entree["depuis"]),
            vers=Ecran(entree["vers"]),
            action=entree["action"],
            element=entree["element"],
        )
        for entree in donnees["transitions"]
    )
    actions_sur_ecran = {
        action: Ecran(nom) for action, nom in donnees.get("actions_sur_ecran", {}).items()
    }
    return Catalogue(
        version_application=str(donnees["version_application"]),
        action_retour=str(donnees["action_retour"]),
        profondeur_max=int(donnees["profondeur_max"]),
        barre_navigation=barre,
        onglets=onglets,
        transitions=transitions,
        actions_sur_ecran=actions_sur_ecran,
    )


class PileEcrans:
    """Le chemin parcouru, pour savoir ou un retour ramene.

    Taper un onglet du bas repart de cet onglet et vide la pile : depuis un onglet,
    un retour sort de l'application au lieu de remonter. Ouvrir un contenu empile.
    """

    def __init__(self, catalogue: Catalogue, depart: Ecran) -> None:
        self.catalogue = catalogue
        self._ecrans: list[Ecran] = [depart]

    @property
    def courant(self) -> Ecran:
        """L'ecran ou la pile croit etre."""
        return self._ecrans[-1]

    @property
    def profondeur(self) -> int:
        """Nombre de retours possibles avant de sortir de l'application."""
        return len(self._ecrans) - 1

    def ecrans(self) -> tuple[Ecran, ...]:
        """La pile, du plus ancien au courant."""
        return tuple(self._ecrans)

    def appliquer(self, transition: Transition) -> None:
        """Joue une arete : empile, ou repart de l'onglet si elle vient de la barre.

        Raises:
            ValueError: si la transition ne part pas de l'ecran courant.
        """
        if transition.depuis is not self.courant:
            raise ValueError(
                f"transition depuis {transition.depuis.value} alors que la pile est sur "
                f"{self.courant.value}"
            )
        if transition.par_la_barre:
            self._ecrans = [transition.vers]
        else:
            self._ecrans.append(transition.vers)

    def retour(self) -> Ecran:
        """Depile d'un cran et rend l'ecran atteint.

        Raises:
            ValueError: si la pile est sur un onglet, ou un retour sortirait de
                l'application.
        """
        if self.profondeur == 0:
            raise ValueError(f"retour impossible depuis {self.courant.value} : pile vide")
        self._ecrans.pop()
        return self.courant

    def confirmer(self, observe: Ecran) -> bool:
        """Confronte la pile a ce que la perception voit, et la jette si elle a tort.

        La pile est une croyance. Un ecran inattendu, une interruption ou une story
        qui s'est terminee toute seule la desynchronisent, et des gestes joues sur
        une pile fausse partent dans le vide. Rend False quand la pile a ete jetee :
        l'appelant sait alors qu'il a perdu son historique de retours.
        """
        if observe is self.courant:
            return True
        self._ecrans = [observe]
        return False

    def echapper(self) -> Itineraire:
        """Depile jusqu'au premier ecran qui porte la barre du bas.

        C'est la procedure de secours generale : elle sert au rattrapage avant une
        publication, comme a la sortie d'une interruption. Zero retour si la barre
        est deja la.
        """
        if self.catalogue.a_la_barre(self.courant):
            return Itineraire(0, ())
        for retours in range(1, self.profondeur + 1):
            if retours > self.catalogue.profondeur_max:
                break
            if self.catalogue.a_la_barre(self._ecrans[-1 - retours]):
                return Itineraire(retours, ())
        return Itineraire(0, (), relance=True)

    def itineraire(self, cible: Ecran) -> Itineraire:
        """Comment rejoindre `cible` depuis la pile actuelle.

        D'abord sans depiler, parce qu'ouvrir un contenu depuis la surface courante
        coute un geste. Sinon on s'echappe vers la barre du bas, d'ou tout onglet est
        a un geste, puis on suit le graphe.
        """
        direct = self.catalogue.chemin(self.courant, cible)
        if direct is not None:
            return Itineraire(0, direct)
        echappee = self.echapper()
        if echappee.relance:
            return echappee
        suite = self.catalogue.chemin(self._ecrans[-1 - echappee.retours], cible)
        if suite is None:
            return Itineraire(0, (), relance=True)
        return Itineraire(echappee.retours, suite)
