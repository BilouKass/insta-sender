"""Les quotas et les delais d'un compte, au fil de ses sessions.

Sorti de `session.moteur` le 2026-12-09 : le moteur demande seulement si une action
est permise, et dit quand elle a eu lieu.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from insta_sender.comportement.aleatoire import Aleatoire
from insta_sender.comportement.contraintes import tirer_sous_contrainte
from insta_sender.compte.etat import HistoriqueQuotas
from insta_sender.scenario.modeles import Reference
from insta_sender.scenario.plan_journee import contrainte_scalaire
from insta_sender.scenario.schema import ReglesWarmup, resoudre_loi

_MINUTES_PAR_JOUR = 1440


@dataclass
class CompteurQuotas:
    """Decide si un quota, ou un delai, autorise encore une action.

    La fenetre d'un quota se compte de deux facons, selon l'unite declaree.

    En jours et en semaines, elle compte des JOURS DU PROTOCOLE : "1d" est la
    journee du compte, "1w" les sept derniers jours, aujourd'hui compris. C'est le
    sens des consignes du client, "1 a 3 abonnements par jour".

    En heures et en minutes, elle compte du TEMPS : "24h" bloque jusqu'a vingt-quatre
    heures apres la derniere consommation, meme a cheval sur deux jours. C'est ce
    qu'il faut pour une note, qui vit exactement 24 heures.

    Le plafond est TIRE et non fixe, parce qu'un plafond toujours identique est un
    motif reconnaissable. Une fenetre "1d" le tire une fois par journee. Toute autre
    fenetre le tire une fois par tranche de sa longueur, avec l'aleatoire du compte.

    Sans `historique`, rien ne survit a la journee : suffisant pour un quota
    quotidien, faux pour les autres. `derouler_journee` le passe toujours, depuis
    l'etat du compte. `HistoriqueQuotas` vit dans `insta_sender.compte.etat`.
    """

    regles: ReglesWarmup
    alea: Aleatoire
    jour: int = 0
    historique: HistoriqueQuotas | None = None
    plafonds: dict[str, int] = field(default_factory=dict)
    """Plafonds des fenetres d'un jour, tires pour cette journee."""
    consommes: dict[str, int] = field(default_factory=dict)
    """Consommations de la journee, pour les bilans. Les decisions lisent la fenetre."""
    contraintes_relachees: list[str] = field(default_factory=list)
    """Quotas dont la non-repetition du plafond n'a pas pu etre tenue aujourd'hui."""
    _memoire: HistoriqueQuotas = field(init=False, repr=False)

    def __post_init__(self) -> None:
        self._memoire = self.historique or HistoriqueQuotas(self.alea)

    def _instant(self, minute: float) -> float:
        return self.jour * _MINUTES_PAR_JOUR + minute

    def _tirer_plafond(self, nom: str, alea: Aleatoire) -> int:
        declaration = self.regles.quotas[nom].maximum
        if isinstance(declaration, int):
            return declaration
        return max(0, resoudre_loi(self.regles, declaration).tirer_entier(alea))

    def _tirer_plafond_journalier(self, nom: str, alea: Aleatoire) -> int:
        """Le plafond d'un quota a fenetre d'un jour, sous contrainte de non-repetition.

        Le fichier de regles declare la contrainte sur le nom de la distribution que
        le quota reference, `follows_par_jour` pour `follows_jour`. Les plafonds des
        jours precedents sont ceux que l'etat du compte a retenus, cle (quota, jour),
        et les plus anciens sont oublies au-dela de la fenetre d'historique. Sans
        contrainte declaree, le tirage est celui d'avant, a l'identique.
        """
        declaration = self.regles.quotas[nom].maximum
        contrainte = (
            contrainte_scalaire(self.regles, declaration.ref.partition(".")[2])
            if isinstance(declaration, Reference)
            else None
        )
        if isinstance(declaration, int) or contrainte is None:
            plafond = self._tirer_plafond(nom, alea)
        else:
            historique = [
                float(self._memoire.plafonds[(nom, jour)])
                for jour in range(self.jour - contrainte.fenetre_jours, self.jour)
                if (nom, jour) in self._memoire.plafonds
            ]
            tirage = tirer_sous_contrainte(
                resoudre_loi(self.regles, declaration),
                alea,
                contrainte,
                historique,
                entier=True,
            )
            plafond = max(0, int(tirage.valeur))
            if tirage.contrainte_relachee:
                self.contraintes_relachees.append(nom)
        self._memoire.plafonds[(nom, self.jour)] = plafond
        for cle in [c for c in self._memoire.plafonds if c[0] == nom and c[1] < self.jour - 30]:
            del self._memoire.plafonds[cle]
        return plafond

    def plafond(self, nom: str, minute: float = 0.0) -> int:
        """Plafond du quota pour la fenetre qui contient l'instant donne."""
        quota = self.regles.quotas[nom]
        jours = quota.en_jours()
        if jours == 1:
            if nom not in self.plafonds:
                alea = self.alea.derive(f"quota:{nom}")
                self.plafonds[nom] = self._tirer_plafond_journalier(nom, alea)
            return self.plafonds[nom]
        if jours is not None:
            tranche = self.jour // jours
        else:
            tranche = int(self._instant(minute) // quota.duree_minutes())
        cle = (nom, tranche)
        if cle not in self._memoire.plafonds:
            alea = self._memoire.alea.derive(f"quota:{nom}:{tranche}")
            self._memoire.plafonds[cle] = self._tirer_plafond(nom, alea)
        return self._memoire.plafonds[cle]

    def consommes_sur_fenetre(self, nom: str, minute: float = 0.0) -> int:
        """Consommations comptees sur la fenetre glissante qui se termine a cet instant."""
        quota = self.regles.quotas[nom]
        instants = self._memoire.horodatages.get(nom, [])
        jours = quota.en_jours()
        if jours is not None:
            premier = self.jour - jours
            return sum(1 for t in instants if premier < t // _MINUTES_PAR_JOUR <= self.jour)
        fin = self._instant(minute)
        return sum(1 for t in instants if fin - quota.duree_minutes() < t <= fin)

    def restant(self, nom: str, minute: float = 0.0) -> int:
        """Nombre d'actions encore autorisees sur la fenetre."""
        if nom not in self.regles.quotas:
            return 0
        return max(0, self.plafond(nom, minute) - self.consommes_sur_fenetre(nom, minute))

    def sature(self, nom: str, minute: float = 0.0) -> bool:
        """Vrai si le quota est atteint."""
        return self.restant(nom, minute) <= 0

    def consommer(self, nom: str, minute: float = 0.0) -> None:
        """Enregistre une consommation a l'instant donne."""
        self.consommes[nom] = self.consommes.get(nom, 0) + 1
        self._memoire.horodatages.setdefault(nom, []).append(self._instant(minute))

    def delai_ecoule(self, action: str, minute: float = 0.0) -> bool:
        """Vrai si l'action peut se reproduire a cet instant."""
        return self._instant(minute) >= self._memoire.reprises.get(action, -math.inf)

    def imposer_delai(self, action: str, minute: float, delai_min: float) -> None:
        """Bloque l'action pendant `delai_min` minutes a partir de cet instant."""
        self._memoire.reprises[action] = self._instant(minute) + delai_min
