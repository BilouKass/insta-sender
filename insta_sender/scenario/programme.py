"""Resolution du calendrier J0 a J11.

Section absente du prototype, et c'est le plus gros ajout du portage. Le client
decrit son protocole comme une suite de jours dont la plupart disent
"exactement la meme chose que le jour precedent, plus telle action". Le format
le dit de la meme facon, avec `herite_de`.

TROIS REGLES D'HERITAGE, et la troisieme est la plus importante.

1. Ce qui est declare en absolu REMPLACE : `capacites`, `quotas_actifs`.
2. Ce qui est declare en delta S'AJOUTE a l'heritage : `capacites_ajoutees`,
   `capacites_retirees`, et leurs equivalents pour les quotas.
3. Les `actions_uniques` ne sont JAMAIS heritees. Donner un pseudo arrive une
   seule fois dans la vie d'un compte ; si le jour 2 heritait du jour 1, il
   redemanderait un pseudo tous les jours jusqu'au jour 11. Il en va de meme des
   `stories_a_la_une` : epingler ses premieres stories est un geste du jour 8.

Les publications suivent les deux premieres regles : `publications` remplace,
`publications_ajoutees` s'ajoute. Le jour 11 herite ainsi du post et des deux
stories, et ajoute le premier reel.

Une capacite absente du jour courant rend l'action IMPOSSIBLE, pas improbable.
C'est une garantie structurelle, pas une probabilite a zero : aucune evolution
du fichier de regles ne peut faire liker un compte au jour 1.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass

from insta_sender.scenario.schema import (
    ContrainteTelephone,
    ErreurRegles,
    Maintien,
    ReglesWarmup,
    TypePublication,
)


@dataclass(frozen=True)
class JourEffectif:
    """Etat resolu d'un jour du protocole, heritage applique."""

    jour: int
    repos: bool
    plan_journee: str | None
    orientation: str | None
    capacites: frozenset[str]
    actions_uniques: tuple[str, ...]
    quotas_actifs: frozenset[str]
    publications: tuple[TypePublication, ...]
    """Une entree par publication du jour, dans l'ordre de `TypePublication`."""
    stories_a_la_une: tuple[TypePublication, ...]
    """Une entree par story a epingler a la une ce jour-la, dans l'ordre des types."""
    interdits_explicites: frozenset[str]
    contrainte_telephone: ContrainteTelephone | None
    marque_fin_warmup: bool

    def autorise(self, capacite: str) -> bool:
        """Vrai si la capacite est debloquee ce jour-la."""
        return capacite in self.capacites


def developper(nombres: Mapping[TypePublication, int]) -> tuple[TypePublication, ...]:
    """Transforme des nombres par type en une entree par publication, dans l'ordre des types."""
    return tuple(
        type_publication
        for type_publication in TypePublication
        for _ in range(nombres.get(type_publication, 0))
    )


def resoudre_programme(regles: ReglesWarmup) -> dict[int, JourEffectif]:
    """Applique l'heritage entre jours et renvoie l'etat effectif de chacun.

    Leve `ErreurRegles` si un jour est declare deux fois, si un heritage pointe
    vers un jour inexistant ou posterieur, ou si une capacite retiree n'etait pas
    presente.
    """
    declares = {jour.jour: jour for jour in regles.programme}
    if len(declares) != len(regles.programme):
        occurrences = Counter(jour.jour for jour in regles.programme)
        doublons = sorted(numero for numero, nombre in occurrences.items() if nombre > 1)
        raise ErreurRegles(f"jours declares plusieurs fois : {doublons}")

    resolus: dict[int, JourEffectif] = {}

    for numero in sorted(declares):
        jour = declares[numero]

        if jour.herite_de is not None:
            if jour.herite_de not in resolus:
                raise ErreurRegles(
                    f"jour {numero} : herite_de {jour.herite_de}, "
                    f"qui n'est pas un jour deja resolu"
                )
            parent = resolus[jour.herite_de]
        else:
            parent = None

        # Capacites : absolu remplace, delta s'ajoute.
        if jour.capacites is not None:
            capacites = set(jour.capacites)
        else:
            capacites = set(parent.capacites) if parent else set()
        inconnues = set(jour.capacites_retirees) - capacites
        if inconnues:
            raise ErreurRegles(
                f"jour {numero} : retrait de capacites absentes {sorted(inconnues)}"
            )
        capacites |= set(jour.capacites_ajoutees)
        capacites -= set(jour.capacites_retirees)

        # Quotas : meme logique.
        if jour.quotas_actifs is not None:
            quotas = set(jour.quotas_actifs)
        else:
            quotas = set(parent.quotas_actifs) if parent else set()
        quotas |= set(jour.quotas_actifs_ajoutes)
        quotas -= set(jour.quotas_actifs_retires)

        # Publications : meme logique, sur des nombres par type.
        if jour.publications is not None:
            nombres = Counter(jour.publications)
        else:
            nombres = Counter(parent.publications) if parent else Counter()
        nombres.update(jour.publications_ajoutees)

        resolus[numero] = JourEffectif(
            jour=numero,
            repos=jour.repos,
            # Herite si non declare.
            plan_journee=jour.plan_journee or (parent.plan_journee if parent else None),
            orientation=jour.orientation or (parent.orientation if parent else None),
            capacites=frozenset(capacites),
            # JAMAIS heritees.
            actions_uniques=tuple(jour.actions_uniques),
            quotas_actifs=frozenset(quotas),
            publications=developper(nombres),
            # JAMAIS heritees, comme les actions uniques.
            stories_a_la_une=developper(jour.stories_a_la_une),
            interdits_explicites=frozenset(jour.interdits_explicites),
            contrainte_telephone=jour.contrainte_telephone,
            marque_fin_warmup=jour.marque_fin_warmup,
        )

    return resolus


def resoudre_maintien(resolus: dict[int, JourEffectif], maintien: Maintien) -> JourEffectif:
    """Construit le jour type du regime permanent, apres la fin du warmup."""
    if maintien.herite_de not in resolus:
        raise ErreurRegles(
            f"maintien : herite_de {maintien.herite_de}, qui n'est pas un jour du programme"
        )
    parent = resolus[maintien.herite_de]
    capacites = set(parent.capacites) | set(maintien.capacites_ajoutees)
    capacites -= set(maintien.capacites_retirees)
    return JourEffectif(
        jour=maintien.herite_de + 1,
        repos=False,
        plan_journee=parent.plan_journee,
        orientation=parent.orientation,
        capacites=frozenset(capacites),
        actions_uniques=(),
        quotas_actifs=frozenset(parent.quotas_actifs | set(maintien.quotas_actifs_ajoutes)),
        publications=developper(maintien.publications or {}),
        stories_a_la_une=(),
        interdits_explicites=parent.interdits_explicites,
        contrainte_telephone=None,
        marque_fin_warmup=False,
    )


def jour_effectif(
    resolus: dict[int, JourEffectif],
    maintien_resolu: JourEffectif | None,
    jour_protocole: int,
) -> JourEffectif:
    """Renvoie l'etat du jour demande, ou le regime permanent au-dela du warmup."""
    if jour_protocole in resolus:
        return resolus[jour_protocole]
    if maintien_resolu is not None:
        return maintien_resolu
    dernier = max(resolus)
    raise ErreurRegles(
        f"jour {jour_protocole} hors programme (dernier jour declare : {dernier}) "
        "et aucune section maintien"
    )
