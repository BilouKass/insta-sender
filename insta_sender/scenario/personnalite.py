"""Personnalite statistique d'un compte : ce qui le distingue, et son humeur du jour.

Sans elle, tous les comptes tirent dans les memes lois : une seule personne
repetee avec du bruit. Mesure le 2026-09-15 sur soixante comptes en maintien, la
part de variance due au compte etait nulle sur toutes les metriques de
comportement, et aucune journee ne ressemblait a la veille.

Quatre niveaux, chacun ne modulant que le precedent.

1. Les lois de la population : le fichier de regles.
2. Le PROFIL du compte, tire une fois a la creation et jamais retire : deux
   facteurs latents, `energie` et `engagement`, dont derivent des traits
   correles, un bruit propre a chaque trait, et un jour de repos.
3. L'HUMEUR, un etat par facteur qui garde une part de la veille. C'est ce qui
   relie les journees entre elles sans les rendre identiques.
4. Le tirage du jour, inchange.

Un trait est un nombre sans unite, autour de zero, d'ecart-type proche de un.
Il agit sur l'echelle naturelle du parametre vise, ce qui fait tenir les bornes
du client : en minutes sur une normale tronquee qui garde ses bornes, en logit
sur une probabilite, en facteur multiplicatif sur un poids. Un trait ne leve
jamais un quota, une interdiction ni une capacite.

Le jour de repos n'existe qu'apres le warmup. Il est stable, tire a la creation
et jamais deplace. Ce qui varie d'une semaine a l'autre est son intensite,
parfois nulle.

Tout se tire par etiquette depuis la graine du compte : ajouter un trait ne
change pas les autres, et un profil relu depuis la base vaut le profil tire.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date

from insta_sender.comportement.aleatoire import Aleatoire
from insta_sender.comportement.distributions import Loi, ajuster_loi
from insta_sender.scenario.modeles import Reference
from insta_sender.scenario.schema import (
    CibleBranches,
    CibleCreneaux,
    CibleLoi,
    CibleModeles,
    CibleVitesse,
    LoiOuRef,
    ReglesWarmup,
    resoudre_loi,
)

_JOURS_ANCRAGE: dict[str, tuple[int, ...]] = {
    "samedi": (5,),
    "dimanche": (6,),
    "les_deux": (5, 6),
}
"""Jours de la semaine, au sens de `date.weekday()`, de chaque ancrage du week-end."""

NOMS_JOURS = ("lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche")


@dataclass(frozen=True)
class ProfilCompte:
    """Ce qui est tire une fois a la creation du compte et ne change plus jamais.

    `bruits` porte le bruit propre de chaque trait, deja multiplie par son
    ecart-type. `jour_rupture` est le jour de repos de la PERSONNE, celui ou
    elle a plus de temps pour Instagram, au sens de `date.weekday()` ; il est
    vide quand les regles ne declarent pas de rupture. A ne pas confondre avec
    `JourEffectif.repos`, un jour du protocole sans aucune activite.
    `version_regles` dit avec quelles lois de population le profil a ete tire :
    changer ces lois ne retire pas les profils existants.
    """

    facteurs: dict[str, float]
    bruits: dict[str, float]
    jour_rupture: tuple[int, ...]
    version_regles: str

    def noms_jour_rupture(self) -> str:
        """Le jour de rupture en toutes lettres, ou "aucun"."""
        return ", ".join(NOMS_JOURS[jour] for jour in self.jour_rupture) or "aucun"


@dataclass(frozen=True)
class AjustementsJour:
    """Ce que la personnalite change AUJOURD'HUI, pret a etre lu par le moteur.

    Calcule une fois par jour a partir du profil, de l'humeur et de la rupture
    eventuelle. `lois` contient les lois de `distributions` deplacees, par nom :
    une loi absente se lit telle quelle. Une instance neutre ne change rien.
    """

    traits: dict[str, float]
    lois: dict[str, Loi]
    decalages_logit: dict[str, float]
    poids_creneaux: dict[str, float]
    inclinaison_horaire: float
    """Positif : plus tard dans chaque creneau. Voir `CibleCreneaux.etalement`."""
    inclinaison_vitesse: float
    intensite_rupture: float

    @classmethod
    def neutre(cls) -> AjustementsJour:
        """Aucun ajustement : la population telle quelle."""
        return cls({}, {}, {}, {}, 0.0, 0.0, 0.0)

    @property
    def jour_de_rupture(self) -> bool:
        """Vrai si la rupture est active aujourd'hui."""
        return self.intensite_rupture > 0.0

    def loi(self, regles: ReglesWarmup, valeur: LoiOuRef) -> Loi:
        """Resout une loi, deplacee par la personnalite si elle la vise."""
        if isinstance(valeur, Reference):
            nom = valeur.ref.partition(".")[2]
            ajustee = self.lois.get(nom)
            return ajustee if ajustee is not None else regles.distributions[nom]
        return valeur

    def sensibilite(self, sensibilites: dict[str, float]) -> float:
        """Facteur multiplicatif d'un poids : exp de la somme des traits fois coefficients."""
        if not sensibilites:
            return 1.0
        return math.exp(
            sum(
                self.traits.get(nom, 0.0) * coefficient
                for nom, coefficient in sensibilites.items()
            )
        )


# ---------------------------------------------------------------------------
# Tirage du profil, a la creation
# ---------------------------------------------------------------------------


def tirer_profil(regles: ReglesWarmup, graine: int) -> ProfilCompte:
    """Tire le profil d'un compte depuis sa graine. Meme graine, meme profil, toujours.

    Chaque facteur, chaque bruit de trait et le jour de rupture ont leur propre
    sous-flux nomme : ajouter un trait au fichier de regles ne change ni les
    facteurs ni les autres traits des comptes existants.
    """
    alea = Aleatoire(graine).derive("personnalite")
    facteurs = {
        nom: float(alea.derive(f"facteur:{nom}").generateur.normal())
        for nom in regles.personnalite.facteurs
    }
    bruits = {
        nom: trait.ecart_type_propre * float(alea.derive(f"trait:{nom}").generateur.normal())
        for nom, trait in regles.personnalite.traits.items()
    }
    return ProfilCompte(
        facteurs=facteurs,
        bruits=bruits,
        jour_rupture=_tirer_jour_rupture(regles, alea.derive("jour_de_rupture")),
        version_regles=regles.meta.version,
    )


def _tirer_jour_rupture(regles: ReglesWarmup, alea: Aleatoire) -> tuple[int, ...]:
    rupture = regles.rupture
    if rupture is None:
        return ()
    if alea.bernoulli(rupture.part_week_end):
        ancrages = list(rupture.ancrage_week_end)
        choisi = alea.choisir(ancrages, [rupture.ancrage_week_end[a] for a in ancrages])
        return _JOURS_ANCRAGE[choisi]
    return (alea.entier(0, 4),)


# ---------------------------------------------------------------------------
# Humeur, d'un jour a l'autre
# ---------------------------------------------------------------------------


def humeur_initiale(regles: ReglesWarmup, graine: int) -> dict[str, float]:
    """Humeur du premier jour, tiree dans sa loi stationnaire.

    Partir de zero donnerait a tous les comptes une premiere semaine plus
    reguliere que les suivantes.
    """
    ecart_type = regles.personnalite.humeur.ecart_type
    alea = Aleatoire(graine).derive("humeur:initiale")
    return {
        nom: ecart_type * float(alea.derive(nom).generateur.normal())
        for nom in regles.personnalite.facteurs
    }


def avancer_humeur(
    regles: ReglesWarmup, humeur: dict[str, float], graine: int, jour: date
) -> dict[str, float]:
    """Humeur du jour : une part de la veille, plus une innovation propre a la date.

    Processus autoregressif d'ordre 1 : h = memoire x h_veille + innovation. Le
    bruit d'innovation est reduit pour que l'ecart-type stationnaire reste celui
    declare, quelle que soit la memoire. L'innovation derive de la date, donc un
    compte repris depuis la base retrouve exactement l'humeur qu'il aurait eue.
    """
    parametres = regles.personnalite.humeur
    innovation = parametres.ecart_type * math.sqrt(1.0 - parametres.memoire**2)
    alea = Aleatoire(graine).derive(f"humeur:{jour.isoformat()}")
    return {
        nom: parametres.memoire * humeur.get(nom, 0.0)
        + innovation * float(alea.derive(nom).generateur.normal())
        for nom in regles.personnalite.facteurs
    }


# ---------------------------------------------------------------------------
# Jour de rupture
# ---------------------------------------------------------------------------


def intensite_rupture(
    regles: ReglesWarmup, profil: ProfilCompte, graine: int, jour: date, en_maintien: bool
) -> float:
    """Intensite de la rupture du jour, dans [0, 1]. Zero presque tous les jours.

    Nulle pendant le warmup, hors du jour de rupture du compte, et les semaines
    ou la rupture ne se manifeste pas. Tiree par date : un compte repris depuis
    la base retrouve la meme intensite.
    """
    rupture = regles.rupture
    if rupture is None or not en_maintien or jour.weekday() not in profil.jour_rupture:
        return 0.0
    alea = Aleatoire(graine).derive(f"rupture:{jour.isoformat()}")
    if not alea.bernoulli(rupture.p_par_semaine):
        return 0.0
    return min(1.0, max(0.0, resoudre_loi(regles, rupture.intensite).tirer(alea)))


# ---------------------------------------------------------------------------
# Les ajustements du jour
# ---------------------------------------------------------------------------


def valeurs_traits(
    regles: ReglesWarmup, profil: ProfilCompte, humeur: dict[str, float]
) -> dict[str, float]:
    """Valeur du jour de chaque trait : chargements sur facteur plus humeur, plus bruit."""
    valeurs: dict[str, float] = {}
    for nom, trait in regles.personnalite.traits.items():
        total = profil.bruits.get(nom, 0.0)
        for facteur, chargement in trait.facteurs.items():
            total += chargement * (profil.facteurs.get(facteur, 0.0) + humeur.get(facteur, 0.0))
        valeurs[nom] = _borner(total, trait.borne)
    return valeurs


def ajustements_du_jour(
    regles: ReglesWarmup,
    profil: ProfilCompte,
    humeur: dict[str, float],
    intensite: float = 0.0,
) -> AjustementsJour:
    """Traduit profil, humeur et rupture du jour en ajustements lisibles par le moteur.

    Deux traits qui visent la meme loi ou le meme modele s'additionnent. La
    rupture decale d'abord les traits qu'elle cite, a proportion de son
    intensite, puis elargit la loi du budget de minutes jusqu'a `minutes_max`.
    """
    traits = valeurs_traits(regles, profil, humeur)
    rupture = regles.rupture
    if intensite > 0.0 and rupture is not None:
        for nom, decalage in rupture.decalages_traits.items():
            borne = regles.personnalite.traits[nom].borne
            traits[nom] = _borner(traits[nom] + decalage * intensite, borne)

    decalages_lois: dict[str, float] = {}
    decalages_logit: dict[str, float] = {}
    poids_creneaux: dict[str, float] = {}
    inclinaison_horaire = 0.0
    inclinaison_vitesse = 0.0

    for nom, trait in regles.personnalite.traits.items():
        valeur = traits[nom]
        cible = trait.cible
        if isinstance(cible, CibleLoi):
            decalages_lois[cible.distribution] = (
                decalages_lois.get(cible.distribution, 0.0) + valeur * cible.amplitude
            )
        elif isinstance(cible, CibleModeles):
            for modele in cible.modeles:
                decalages_logit[modele] = (
                    decalages_logit.get(modele, 0.0) + valeur * cible.amplitude
                )
        elif isinstance(cible, CibleCreneaux):
            for creneau, sensibilite in cible.sensibilites.items():
                poids_creneaux[creneau] = poids_creneaux.get(creneau, 1.0) * math.exp(
                    valeur * sensibilite
                )
            inclinaison_horaire += valeur * cible.etalement
        elif isinstance(cible, CibleVitesse):
            inclinaison_vitesse += valeur * cible.amplitude
        else:
            assert isinstance(cible, CibleBranches)

    plafonds: dict[str, float] = {}
    if intensite > 0.0 and rupture is not None:
        nom_minutes = rupture.distribution_minutes
        decalages_lois[nom_minutes] = (
            decalages_lois.get(nom_minutes, 0.0) + rupture.minutes_supplementaires * intensite
        )
        plafonds[nom_minutes] = rupture.minutes_max

    lois = {
        nom: ajuster_loi(regles.distributions[nom], decalage, plafonds.get(nom))
        for nom, decalage in decalages_lois.items()
    }
    return AjustementsJour(
        traits=traits,
        lois=lois,
        decalages_logit=decalages_logit,
        poids_creneaux=poids_creneaux,
        inclinaison_horaire=inclinaison_horaire,
        inclinaison_vitesse=inclinaison_vitesse,
        intensite_rupture=intensite,
    )


def _borner(valeur: float, borne: float) -> float:
    return max(-borne, min(borne, valeur))
