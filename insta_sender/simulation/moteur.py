"""Moteur d'execution de l'arbre de comportement, hors ligne.

Il deroule une session exactement comme le fera l'executeur reel, mais sans
telephone : aucune perception, aucun geste envoye, aucune minute facturee. Les
variables qui viendront de l'ecran sont simulees et clairement identifiees comme
telles, voir `PerceptionSimulee`.

Ce que le moteur garantit, et qui est verifiable par les tests :

- une action dont la capacite n'est pas debloquee n'est JAMAIS emise, meme si sa
  probabilite est non nulle ailleurs dans le fichier ;
- une action dont le quota est atteint n'est pas emise non plus, ni une action
  dont le delai minimal depuis la precedente n'est pas ecoule ;
- chaque decision est journalisee avec sa raison, ce qui permet de lire une
  session comme un recit et non comme une liste d'appels.

Le journal distingue cinq raisons de ne pas agir. Cette distinction est ce qui
permet de comprendre pourquoi un compte n'a rien fait : capacite non debloquee,
garde fausse, quota atteint, delai non ecoule, ou tirage defavorable.

La personnalite du compte entre par les `AjustementsJour` : lois deplacees,
probabilites decalees sur l'echelle logit, poids de branches et d'activites
multiplies par les sensibilites declarees, table de vitesse inclinee. Elle ne
touche ni aux capacites, ni aux quotas, ni aux interdictions.

Pour derouler un compte sur plusieurs jours, passer par `simuler_compte`, dans
`insta_sender.simulation.parcours`.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from insta_sender.comportement.aleatoire import Aleatoire
from insta_sender.compte.etat import HistoriqueQuotas
from insta_sender.scenario.modeles import ModeleBase, Reference, decaler_logit, expression
from insta_sender.scenario.personnalite import AjustementsJour
from insta_sender.scenario.plan_journee import SessionPlanifiee
from insta_sender.scenario.programme import JourEffectif
from insta_sender.scenario.schema import (
    Activite,
    Noeud,
    ReglesWarmup,
    resoudre_loi,
    resoudre_modele,
)

# Duree d'une action sans duree declaree : un appui, un retour en arriere.
_DUREE_ACTION_MIN_S = 0.7
_DUREE_ACTION_MAX_S = 2.1
_PROFONDEUR_MAX = 12
_MINUTES_PAR_JOUR = 1440

# Ce que le compte a FAIT du contenu affiche. Remis a zero a chaque nouveau
# contenu, sinon un profil ouvert sur un reel rendrait le suivant plus aimable.
# A ne pas confondre avec la perception, qui dit ce que le contenu EST.
_ETAT_PAR_CONTENU: dict[str, bool] = {
    "video_bouclee": False,
    "profil_ouvert": False,
    "contenu_aime": False,
    "stories_a_la_une_vues": False,
    "posts_recents_vus": False,
}


class Issue(StrEnum):
    """Pourquoi une action a eu lieu, ou n'a pas eu lieu."""

    FAITE = "faite"
    SANS_CAPACITE = "capacite non debloquee"
    GARDE_FAUSSE = "garde fausse"
    QUOTA_SATURE = "quota sature"
    DELAI_NON_ECOULE = "delai non ecoule"
    TIRAGE_DEFAVORABLE = "tirage defavorable"


@dataclass(frozen=True)
class Evenement:
    """Une ligne du journal de session."""

    minute: float
    profondeur: int
    activite: str
    libelle: str
    issue: Issue
    duree_s: float = 0.0
    detail: str = ""
    temps_consomme: bool = True
    """Faux quand la valeur tiree decrit le CONTENU et non le comportement,
    par exemple la longueur d'un reel qui se charge."""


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

    def plafond(self, nom: str, minute: float = 0.0) -> int:
        """Plafond du quota pour la fenetre qui contient l'instant donne."""
        quota = self.regles.quotas[nom]
        jours = quota.en_jours()
        if jours == 1:
            if nom not in self.plafonds:
                alea = self.alea.derive(f"quota:{nom}")
                self.plafonds[nom] = self._tirer_plafond(nom, alea)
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


class PerceptionSimulee:
    """Remplace la couche perception pendant une simulation.

    En execution reelle, ces variables viennent de l'ecran : les hashtags disent
    si le contenu appartient a la niche, les compteurs disent si l'engagement est
    eleve. Ici elles sont tirees, avec des proportions plausibles a reviser des
    que la premiere sonde aura mesure le reel.
    """

    def __init__(self, part_niche: float = 0.35) -> None:
        self.part_niche = part_niche

    def nouveau_contenu(self, alea: Aleatoire, orientation: str | None) -> dict[str, Any]:
        """Tire les caracteristiques observables du contenu affiche."""
        part = self.part_niche if orientation == "niche_modele" else self.part_niche * 0.4
        return {
            "contenu_dans_niche": alea.bernoulli(part),
            "engagement_visible_eleve": alea.bernoulli(0.18),
            "story_de_femme": alea.bernoulli(0.55),
            "deja_abonne": alea.bernoulli(0.06),
        }


class MoteurSession:
    """Deroule une session en parcourant les arbres de comportement."""

    def __init__(
        self,
        regles: ReglesWarmup,
        jour: JourEffectif,
        alea: Aleatoire,
        quotas: CompteurQuotas,
        ajustements: AjustementsJour | None = None,
        perception: PerceptionSimulee | None = None,
    ) -> None:
        self.regles = regles
        self.jour = jour
        self.alea = alea
        self.quotas = quotas
        self.ajustements = ajustements or AjustementsJour.neutre()
        self.vitesse = regles.gestes.categorie_vitesse.inclinee(
            self.ajustements.inclinaison_vitesse
        )
        self.perception = perception or PerceptionSimulee()
        self.contexte: dict[str, Any] = {
            "jour_protocole": jour.jour,
            "orientation": jour.orientation,
            "memoire_taille": 0,
            "precedent_temps_visionnage_s": 0.0,
        }
        self.memoire_vitesse: dict[str, str] = {}
        self.journal: list[Evenement] = []
        self._minute = 0.0
        self._fin = 0.0
        self._activite = ""

    # -- fonctions exposees au mini-langage des gardes ----------------------

    def _fonctions(self) -> dict[str, Any]:
        return {
            "quota_restant": lambda nom: self.quotas.restant(nom, self._minute),
            "quota_sature": lambda nom: self.quotas.sature(nom, self._minute),
            "capacite_active": self.jour.autorise,
            "heure": lambda: self._minute / 60.0,
        }

    # -- deroulement --------------------------------------------------------

    def derouler(self, session: SessionPlanifiee) -> list[Evenement]:
        """Deroule une session planifiee et renvoie son journal.

        Les activites s'enchainent selon la chaine de Markov du plan de journee du
        jour, jusqu'a epuisement du temps planifie.

        Raises:
            ValueError: si le jour n'a pas de plan de journee, un jour de repos par
                exemple.
        """
        if self.jour.plan_journee is None:
            raise ValueError(f"jour {self.jour.jour} : aucun plan de journee a derouler")
        plan = self.regles.plans_journee[self.jour.plan_journee]
        self._minute = session.debut_minutes
        self._fin = session.fin_minutes
        self.contexte["creneau_horaire"] = session.creneau

        alea_plan = self.alea.derive("enchainement")
        enchainement = plan.enchainement
        etats = list(enchainement.etat_initial)
        courant = alea_plan.choisir(etats, self._poids_activites(enchainement.etat_initial))

        # La session dure le temps PLANIFIE : on enchaine les activites tant qu'il
        # en reste. S'arreter apres un petit nombre fixe d'activites faisait finir
        # des sessions plusieurs minutes avant l'heure, et des journees reellement
        # passees sous les quinze minutes du client. `max_activites` n'est plus
        # qu'un garde-fou contre une chaine d'activites qui ne consommerait rien.
        for _ in range(plan.enchainement.max_activites):
            if self._minute >= self._fin:
                break
            # La memoire du retour arriere est celle de la SURFACE, pas de la
            # session. En arrivant sur l'onglet Reels, le contenu precedent n'est
            # pas un reel du dessus : c'est une photo du fil, ou rien du tout.
            self.contexte["memoire_taille"] = 0
            self.contexte["precedent_temps_visionnage_s"] = 0.0
            self._executer_activite(self.regles.activites[courant], courant)
            transitions = enchainement.transitions.get(courant)
            if not transitions:
                break
            suivants = list(transitions)
            courant = alea_plan.choisir(suivants, self._poids_activites(transitions))

        return self.journal

    def _poids_activites(self, table: dict[str, float]) -> list[float]:
        """Poids d'une table d'activites, penches par les sensibilites declarees."""
        assert self.jour.plan_journee is not None
        sensibilites = self.regles.plans_journee[
            self.jour.plan_journee
        ].enchainement.sensibilites
        return [
            poids * self.ajustements.sensibilite(sensibilites.get(activite, {}))
            for activite, poids in table.items()
        ]

    def _loi(self, valeur: Any) -> Any:
        """Resout une loi du fichier, deplacee par la personnalite si elle la vise."""
        return self.ajustements.loi(self.regles, valeur)

    def _executer_activite(self, activite: Activite, nom: str, profondeur: int = 0) -> None:
        precedente, self._activite = self._activite, nom
        for noeud in activite.entree:
            self._executer(noeud, profondeur)
        if activite.corps is not None:
            self._executer(activite.corps, profondeur)
        for noeud in activite.sortie:
            self._executer(noeud, profondeur)
        self._activite = precedente

    def _executer(self, noeud: Noeud, profondeur: int) -> None:
        if profondeur > _PROFONDEUR_MAX or self._minute >= self._fin:
            return

        libelle = self._libelle(noeud)

        # 1. La capacite d'abord : une action non debloquee est IMPOSSIBLE.
        if noeud.requiert_capacite and not self.jour.autorise(noeud.requiert_capacite):
            self._noter(libelle, Issue.SANS_CAPACITE, profondeur, noeud.requiert_capacite)
            return

        # 2. La garde.
        if noeud.si is not None and not expression(noeud.si).evaluer(
            self.contexte, self._fonctions()
        ):
            self._noter(libelle, Issue.GARDE_FAUSSE, profondeur, noeud.si)
            return

        # 3. Le quota.
        for quota in noeud.quotas:
            if self.quotas.sature(quota, self._minute):
                self._noter(libelle, Issue.QUOTA_SATURE, profondeur, quota)
                return

        # 4. Le delai depuis la derniere fois que l'action a eu lieu.
        if (
            noeud.delai_depuis_precedent_min is not None
            and noeud.action is not None
            and not self.quotas.delai_ecoule(noeud.action, self._minute)
        ):
            self._noter(libelle, Issue.DELAI_NON_ECOULE, profondeur, noeud.action)
            return

        # 5. La probabilite.
        if noeud.probabilite is not None:
            probabilite = self._resoudre_probabilite(noeud.probabilite)
            if not self.alea.derive("tirages").bernoulli(probabilite):
                self._noter(
                    libelle, Issue.TIRAGE_DEFAVORABLE, profondeur, f"p={probabilite:.3f}"
                )
                return

        # 6. La forme du noeud.
        if noeud.sequence is not None:
            for enfant in noeud.sequence:
                self._executer(enfant, profondeur)
        elif noeud.boucle is not None:
            loi = self._loi(noeud.boucle.nb_iterations)
            for _ in range(max(0, loi.tirer_entier(self.alea.derive("boucles")))):
                if self._minute >= self._fin:
                    break
                self._executer(noeud.boucle.iteration, profondeur)
        elif noeud.choix_pondere is not None:
            self._choisir_branche(noeud, profondeur)
        elif noeud.sous_activite is not None:
            self._executer_activite(
                self.regles.activites[noeud.sous_activite], noeud.sous_activite, profondeur + 1
            )
        elif noeud.action is not None:
            self._emettre(noeud, profondeur)

        for enfant in noeud.enchainer:
            self._executer(enfant, profondeur)

    def _choisir_branche(self, noeud: Noeud, profondeur: int) -> None:
        assert noeud.choix_pondere is not None
        eligibles = [
            branche
            for branche in noeud.choix_pondere.branches
            if branche.si is None
            or expression(branche.si).evaluer(self.contexte, self._fonctions())
        ]
        if not eligibles:
            return
        # Le poids peut etre une constante ou un modele evalue dans le contexte,
        # ce qui permet a un melange de deriver au fil des jours. La personnalite
        # le multiplie ensuite, selon les sensibilites que la branche declare.
        poids = [
            self._resoudre_probabilite(b.poids) * self.ajustements.sensibilite(b.sensibilites)
            for b in eligibles
        ]
        if sum(poids) <= 0:
            poids = [1.0] * len(eligibles)
        branche = self.alea.derive("branches").choisir(eligibles, poids)
        for enfant in branche.sequence:
            self._executer(enfant, profondeur)

    def _emettre(self, noeud: Noeud, profondeur: int) -> None:
        """Emet une action : consomme du temps, met a jour contexte, quotas et delais."""
        assert noeud.action is not None
        alea_durees = self.alea.derive("durees")

        repetitions = 1
        if noeud.repetitions is not None:
            loi = self._loi(noeud.repetitions)
            repetitions = max(1, loi.tirer_entier(alea_durees))

        # La duree est tiree UNE FOIS PAR REPETITION et non une fois puis
        # multipliee. Sans cela, deux passes sur un meme reel durent exactement
        # le meme temps, ce qui est un motif parfaitement regulier.
        if noeud.duree is not None:
            loi = self._loi(noeud.duree)
            tirages = [loi.tirer(alea_durees) for _ in range(repetitions)]
        elif noeud.consomme_du_temps:
            tirages = [
                alea_durees.uniforme(_DUREE_ACTION_MIN_S, _DUREE_ACTION_MAX_S)
                for _ in range(repetitions)
            ]
        else:
            tirages = [0.0]

        # Une duree peut etre exprimee comme une FRACTION d'une autre grandeur,
        # typiquement la longueur du reel affiche. C'est ce qui lie le temps passe
        # sur un contenu a la longueur reelle de ce contenu.
        if noeud.duree_fraction_de:
            reference = float(self.contexte.get(noeud.duree_fraction_de, 0) or 0)
            tirages = [tirage * reference for tirage in tirages]

        # UNE REPETITION, UN EVENEMENT. Trois passes sur un reel sont trois
        # periodes distinctes, chacune avec sa propre duree et son propre geste.
        # Les agreger en un seul evenement effacerait justement l'irregularite
        # qu'on vient de produire.
        libelle = self._libelle(noeud)
        for rang, tirage in enumerate(tirages, start=1):
            detail = self._detail(noeud)
            if repetitions > 1:
                detail = f"passe {rang}/{repetitions}" + (f", {detail}" if detail else "")
            self._noter(
                libelle,
                Issue.FAITE,
                profondeur,
                detail,
                tirage,
                noeud.consomme_du_temps,
            )
            # `consomme_du_temps` ne gouverne QUE l'horloge. La valeur tiree reste
            # disponible pour le contexte, ce qui permet a une action de poser la
            # longueur d'un reel sans faire avancer le temps.
            if noeud.consomme_du_temps:
                self._minute += tirage / 60.0
            for quota in noeud.quotas:
                self.quotas.consommer(quota, self._minute)

        # Le delai minimal est tire a chaque emission et court a partir de cet
        # instant : l'ecart entre deux abonnements n'est jamais deux fois le meme.
        if noeud.delai_depuis_precedent_min is not None:
            loi = self._loi(noeud.delai_depuis_precedent_min)
            delai = loi.tirer(self.alea.derive("delais"))
            self.quotas.imposer_delai(noeud.action, self._minute, delai)

        self._mettre_a_jour_contexte(noeud, sum(tirages))

        if noeud.pause_apres is not None:
            loi = self._loi(noeud.pause_apres)
            self._minute += loi.tirer(alea_durees) / 60.0

    def _mettre_a_jour_contexte(self, noeud: Noeud, duree: float) -> None:
        if noeud.variable_sortie:
            self.contexte[noeud.variable_sortie] = duree
        if noeud.variable_cumul:
            ancienne = float(self.contexte.get(noeud.variable_cumul, 0) or 0)
            self.contexte[noeud.variable_cumul] = ancienne + duree
        for cle, valeur in noeud.effets.items():
            self.contexte[cle] = valeur

        # Le ratio se deduit, il ne se declare pas : c'est la part du reel
        # reellement vue, et elle peut depasser 1 en cas de revisionnage.
        longueur = float(self.contexte.get("duree_contenu_s", 0) or 0)
        vu = float(self.contexte.get("temps_visionnage_s", 0) or 0)
        if longueur > 0:
            self.contexte["ratio_visionnage"] = vu / longueur
        if noeud.memoriser:
            self.contexte["memoire_taille"] = int(self.contexte.get("memoire_taille", 0)) + 1
            self.contexte["precedent_temps_visionnage_s"] = vu
            self.contexte["temps_visionnage_s"] = 0.0
            self.contexte["ratio_visionnage"] = 0.0
            # Nouveau contenu affiche : ce qu'on en a fait et ce qu'on en percoit
            # repartent de zero.
            self.contexte.update(_ETAT_PAR_CONTENU)
            self.contexte.update(
                self.perception.nouveau_contenu(
                    self.alea.derive("perception"), self.jour.orientation
                )
            )

    def _resoudre_probabilite(self, probabilite: Any) -> float:
        if isinstance(probabilite, int | float):
            return float(probabilite)
        if isinstance(probabilite, Reference):
            # Un modele nomme peut etre vise par un trait : la probabilite est
            # alors decalee sur l'echelle logit, zero et un restant intouches.
            modele = resoudre_modele(self.regles, probabilite)
            valeur = modele.evaluer(self.contexte, self._fonctions())
            nom = probabilite.ref.partition(".")[2]
            return decaler_logit(valeur, self.ajustements.decalages_logit.get(nom, 0.0))
        if isinstance(probabilite, ModeleBase):
            return probabilite.evaluer(self.contexte, self._fonctions())
        raise TypeError(f"probabilite non resolvable : {probabilite!r}")

    def _libelle(self, noeud: Noeud) -> str:
        if noeud.action:
            return noeud.action
        if noeud.sous_activite:
            return f"-> {noeud.sous_activite}"
        if noeud.boucle:
            return "boucle"
        if noeud.choix_pondere:
            return "choix"
        return "sequence"

    def _detail(self, noeud: Noeud) -> str:
        morceaux: list[str] = []
        if noeud.geste is not None:
            categorie = noeud.geste.categorie_vitesse
            if categorie is None:
                categorie = self.vitesse.tirer(
                    self.alea.derive("vitesse"), self.contexte, self.memoire_vitesse
                )
            morceaux.append(f"{noeud.geste.type_geste} / {categorie}")
        return ", ".join(morceaux)

    def _noter(
        self,
        libelle: str,
        issue: Issue,
        profondeur: int,
        detail: str = "",
        duree: float = 0.0,
        temps_consomme: bool = True,
    ) -> None:
        self.journal.append(
            Evenement(
                minute=self._minute,
                profondeur=profondeur,
                activite=self._activite,
                libelle=libelle,
                issue=issue,
                duree_s=duree,
                detail=detail,
                temps_consomme=temps_consomme,
            )
        )
