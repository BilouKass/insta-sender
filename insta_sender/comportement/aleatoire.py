"""Source unique d'aleatoire du systeme.

Aucun autre module ne doit appeler `random` ni `numpy.random` directement. Un test
d'architecture (`tests/test_architecture.py`) fait echouer la construction si cette
regle est violee.

Trois problemes sont resolus ici, et chacun se paie cher si on l'ignore.

1. REPRODUCTIBILITE. Un generateur global rend un incident impossible a rejouer.
   Ici la graine d'une session est stockee en base, donc rejouer un bug consiste
   a reconstruire un `Aleatoire` avec cette graine.

2. INDEPENDANCE DES SOUS-SYSTEMES. Avec un seul generateur lineaire, ajouter un
   tirage dans le placement des sessions decale toute la suite, et tous les gestes
   de la session changent. Comparer deux executions devient impossible et un
   bisect est inutilisable. `derive()` regle ca : chaque sous-systeme possede son
   propre flux, derive de la graine parente et de son etiquette.

3. DECORRELATION DE FLOTTE. Deux comptes lances a la meme seconde dans deux
   processus ne doivent pas produire les memes tirages. Les graines viennent des
   identifiants persistants, jamais de l'horloge.

Vocabulaire : `graine` = seed, `generateur` = numpy Generator.
"""

from __future__ import annotations

import hashlib
from collections.abc import Sequence
from typing import TypeVar

import numpy as np

T = TypeVar("T")

_MASQUE_64 = (1 << 64) - 1


def derive_graine(graine_parent: int, etiquette: str) -> int:
    """Derive une graine fille, de facon deterministe et stable entre executions.

    On passe par blake2b et non par `hash()` : `hash()` sur une chaine est
    randomise par PYTHONHASHSEED, donc il donnerait des graines differentes a
    chaque lancement de l'interpreteur. Ce serait exactement le bug qu'on cherche
    a eviter.

    Args:
        graine_parent: graine du generateur parent.
        etiquette: nom du sous-systeme, par exemple "gestes" ou "placement_sessions".

    Returns:
        Un entier non signe sur 64 bits.
    """
    empreinte = hashlib.blake2b(
        etiquette.encode("utf-8"),
        key=(graine_parent & _MASQUE_64).to_bytes(8, "little"),
        digest_size=8,
    ).digest()
    return int.from_bytes(empreinte, "little")


def graine_compte(identifiant: str) -> int:
    """Graine permanente d'un compte, tiree une fois et jamais rechangee.

    Elle fixe la personnalite du compte : les facteurs latents, les traits et le
    jour de rupture de `scenario/personnalite.py` en derivent, par des sous-flux
    nommes. Plus tard, le donneur gestuel synthetique en derivera aussi.
    Elle derive de l'identifiant du compte pour etre reconstructible, et non d'un
    tirage perdu si la base est restauree.
    """
    return derive_graine(0, f"compte:{identifiant}")


def graine_session(graine_du_compte: int, jour_iso: str, index_session: int) -> int:
    """Graine d'une session, reconstructible a partir de valeurs stockees en base.

    Args:
        graine_du_compte: la graine permanente du compte.
        jour_iso: la date au format AAAA-MM-JJ, en heure locale du compte.
        index_session: le rang de la session dans la journee, a partir de 0.
    """
    return derive_graine(graine_du_compte, f"session:{jour_iso}:{index_session}")


class Aleatoire:
    """Generateur injectable. Une instance par session, des sous-flux par sous-systeme.

    Exemple d'usage :

        alea = Aleatoire(graine_session(graine_compte_x, "2026-09-12", 0))
        alea_gestes = alea.derive("gestes")
        alea_plan = alea.derive("placement_sessions")

    Ajouter un tirage dans `alea_plan` ne modifie plus rien dans `alea_gestes`.
    """

    __slots__ = ("_enfants", "_generateur", "graine")

    def __init__(self, graine: int) -> None:
        self.graine: int = graine & _MASQUE_64
        # Cree au premier tirage : un sous-flux derive puis jamais tire ne coute
        # rien, et la creation d'un generateur numpy est la part la plus chere
        # d'une journee simulee (mesure le 2026-10-20). Meme graine, memes tirages.
        self._generateur: np.random.Generator | None = None
        self._enfants: dict[str, Aleatoire] = {}

    @property
    def generateur(self) -> np.random.Generator:
        """Acces direct au generateur numpy, pour les lois qui en ont besoin."""
        if self._generateur is None:
            self._generateur = np.random.default_rng(self.graine)
        return self._generateur

    def derive(self, etiquette: str) -> Aleatoire:
        """Renvoie le sous-flux nomme, en le creant au premier appel.

        Le meme nom renvoie toujours la meme instance, donc les tirages successifs
        d'un sous-systeme se suivent normalement. Deux noms differents sont
        independants.
        """
        enfant = self._enfants.get(etiquette)
        if enfant is None:
            enfant = Aleatoire(derive_graine(self.graine, etiquette))
            self._enfants[etiquette] = enfant
        return enfant

    # ---- primitives de tirage -------------------------------------------------

    def uniforme(self, bas: float = 0.0, haut: float = 1.0) -> float:
        """Reel dans [bas, haut).

        Meme calcul que `Generator.uniform`, `bas + (haut - bas) * u`, sans son
        analyse d'arguments : quatre fois plus rapide, memes bits (verifie sur
        deux cent mille tirages le 2026-10-21).
        """
        return bas + (haut - bas) * self.generateur.random()

    def entier(self, bas: int, haut: int) -> int:
        """Entier dans [bas, haut], bornes INCLUSES."""
        return int(self.generateur.integers(bas, haut + 1))

    def bernoulli(self, probabilite: float) -> bool:
        """Vrai avec la probabilite donnee. Borne silencieusement dans [0, 1]."""
        if probabilite <= 0.0:
            return False
        if probabilite >= 1.0:
            return True
        return bool(self.generateur.random() < probabilite)

    def choisir(self, options: Sequence[T], poids: Sequence[float] | None = None) -> T:
        """Choisit un element, avec des poids optionnels non normalises.

        Reproduit a l'identique `Generator.choice(n, p=poids / total)` : les poids
        sont normalises un a un, cumules dans l'ordre, la somme cumulee est
        ramenee a sa derniere valeur, puis un seul reel est tire et l'indice est
        le nombre de valeurs cumulees qui lui sont inferieures ou egales. Ecrit en
        Python pur le 2026-10-20 : numpy coutait 70 microsecondes par appel sur
        trois ou quatre options, un tiers d'une journee simulee.
        """
        if not options:
            raise ValueError("choisir() sur une sequence vide")
        if poids is None:
            return options[int(self.generateur.integers(0, len(options)))]
        if len(poids) != len(options):
            raise ValueError(f"{len(poids)} poids pour {len(options)} options")
        if any(poid < 0 for poid in poids):
            raise ValueError("poids negatif")
        # Sous huit valeurs, numpy additionne sequentiellement depuis zero : la
        # boucle Python rend les memes bits. Au-dela, son ordre d'addition change
        # (huit accumulateurs) et seul numpy garantit le meme total qu'avant.
        if len(poids) < 8:
            total = 0.0
            for poid in poids:
                total += float(poid)
        else:
            total = float(np.asarray(poids, dtype=float).sum())
        if total <= 0:
            raise ValueError("somme des poids nulle")
        cumules: list[float] = []
        cumul = 0.0
        for poid in poids:
            cumul += float(poid) / total
            cumules.append(cumul)
        dernier = cumules[-1]
        tirage = self.generateur.random()
        indice = sum(1 for valeur in cumules if valeur / dernier <= tirage)
        return options[min(indice, len(options) - 1)]

    def melanger(self, sequence: Sequence[T]) -> list[T]:
        """Copie melangee. Ne modifie pas l'entree."""
        copie = list(sequence)
        self.generateur.shuffle(copie)
        return copie

    def __repr__(self) -> str:
        return f"Aleatoire(graine={self.graine})"
