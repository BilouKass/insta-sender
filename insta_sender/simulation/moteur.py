"""Moteur d'execution de l'arbre de comportement, hors ligne.

Il deroule une session exactement comme le fera l'executeur reel, mais sans
telephone : aucune perception, aucun geste envoye, aucune minute facturee. Les
variables qui viendront de l'ecran sont simulees et clairement identifiees comme
telles, voir `PerceptionSimulee`.

Ce que le moteur garantit, et qui est verifiable par les tests :

- une action dont la capacite n'est pas debloquee n'est JAMAIS emise, meme si sa
  probabilite est non nulle ailleurs dans le fichier ;
- une action dont le quota est sature n'est pas emise non plus ;
- chaque decision est journalisee avec sa raison, ce qui permet de lire une
  session comme un recit et non comme une liste d'appels.

Le journal distingue quatre raisons de ne pas agir. Cette distinction est ce qui
permet de comprendre pourquoi un compte n'a rien fait : capacite non debloquee,
garde fausse, tirage defavorable, ou quota atteint.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from insta_sender.comportement.aleatoire import Aleatoire
from insta_sender.comportement.distributions import Loi
from insta_sender.scenario.modeles import ModeleBase, Reference
from insta_sender.scenario.plan_journee import SessionPlanifiee, resoudre_loi
from insta_sender.scenario.programme import JourEffectif
from insta_sender.scenario.schema import Activite, Noeud, ReglesWarmup

# Duree d'une action sans duree declaree : un appui, un retour en arriere.
_DUREE_ACTION_MIN_S = 0.7
_DUREE_ACTION_MAX_S = 2.1
_PROFONDEUR_MAX = 12


class Issue(StrEnum):
    """Pourquoi une action a eu lieu, ou n'a pas eu lieu."""

    FAITE = "faite"
    SANS_CAPACITE = "capacite non debloquee"
    GARDE_FAUSSE = "garde fausse"
    TIRAGE_DEFAVORABLE = "tirage defavorable"
    QUOTA_SATURE = "quota sature"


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
    """Suit la consommation des quotas actifs du jour.

    Le plafond est TIRE une fois par fenetre et non fixe, parce qu'un plafond
    toujours identique est un motif reconnaissable. Il est memorise pour que
    toutes les sessions de la journee partagent le meme.
    """

    regles: ReglesWarmup
    alea: Aleatoire
    plafonds: dict[str, int] = field(default_factory=dict)
    consommes: dict[str, int] = field(default_factory=dict)

    def plafond(self, nom: str) -> int:
        """Plafond du quota, tire au premier appel puis memorise."""
        if nom not in self.plafonds:
            declaration = self.regles.quotas[nom].maximum
            if isinstance(declaration, int):
                self.plafonds[nom] = declaration
            else:
                loi = resoudre_loi(self.regles, declaration)
                self.plafonds[nom] = max(0, loi.tirer_entier(self.alea.derive(f"quota:{nom}")))
        return self.plafonds[nom]

    def restant(self, nom: str) -> int:
        """Nombre d'actions encore autorisees sur la fenetre."""
        if nom not in self.regles.quotas:
            return 0
        return max(0, self.plafond(nom) - self.consommes.get(nom, 0))

    def sature(self, nom: str) -> bool:
        """Vrai si le quota est atteint."""
        return self.restant(nom) <= 0

    def consommer(self, nom: str) -> None:
        """Incremente la consommation du quota."""
        self.consommes[nom] = self.consommes.get(nom, 0) + 1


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
            "video_bouclee": False,
            "stories_a_la_une_vues": False,
            "posts_recents_vus": False,
        }


class MoteurSession:
    """Deroule une session en parcourant les arbres de comportement."""

    def __init__(
        self,
        regles: ReglesWarmup,
        jour: JourEffectif,
        alea: Aleatoire,
        quotas: CompteurQuotas,
        contexte_compte: dict[str, Any],
        perception: PerceptionSimulee | None = None,
    ) -> None:
        self.regles = regles
        self.jour = jour
        self.alea = alea
        self.quotas = quotas
        self.perception = perception or PerceptionSimulee()
        self.contexte: dict[str, Any] = dict(contexte_compte)
        self.contexte.update(
            {
                "jour_protocole": jour.jour,
                "orientation": jour.orientation,
                "memoire_taille": 0,
                "precedent_temps_visionnage_s": 0.0,
                "nb_likes_session": 0,
                "nb_abonnements_session": 0,
                "nb_elements_vus": 0,
                "nb_partages_session": 0,
                "nb_reactions_story_session": 0,
            }
        )
        self.memoire_vitesse: dict[str, str] = {}
        self.journal: list[Evenement] = []
        self._minute = 0.0
        self._fin = 0.0
        self._activite = ""

    # -- fonctions exposees au mini-langage des gardes ----------------------

    def _fonctions(self) -> dict[str, Any]:
        return {
            "quota_restant": self.quotas.restant,
            "quota_sature": self.quotas.sature,
            "capacite_active": self.jour.autorise,
            "heure": lambda: self._minute / 60.0,
        }

    # -- deroulement --------------------------------------------------------

    def derouler(self, session: SessionPlanifiee, plan_journee_nom: str) -> list[Evenement]:
        """Deroule une session planifiee et renvoie son journal.

        Les activites s'enchainent selon la chaine de Markov du plan de journee,
        jusqu'a epuisement du temps ou du nombre maximal d'activites.
        """
        plan = self.regles.plans_journee[plan_journee_nom]
        self._minute = session.debut_minutes
        self._fin = session.fin_minutes
        self.contexte["index_session"] = session.index
        self.contexte["creneau_horaire"] = session.creneau
        self.contexte["duree_cible_session_s"] = session.duree_minutes * 60

        alea_plan = self.alea.derive("enchainement")
        etats = list(plan.enchainement.etat_initial)
        courant = alea_plan.choisir(etats, [plan.enchainement.etat_initial[e] for e in etats])

        for rang in range(plan.enchainement.max_activites):
            if self._minute >= self._fin:
                break
            self._executer_activite(self.regles.activites[courant], courant)
            transitions = plan.enchainement.transitions.get(courant)
            if not transitions or rang + 1 >= plan.enchainement.max_activites:
                break
            suivants = list(transitions)
            courant = alea_plan.choisir(suivants, [transitions[s] for s in suivants])

        return self.journal

    def _executer_activite(self, activite: Activite, nom: str, profondeur: int = 0) -> None:
        precedente, self._activite = self._activite, nom
        self.contexte["activite_courante"] = nom
        self.contexte["ecran_courant"] = activite.ecran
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
        if noeud.si is not None:
            from insta_sender.scenario.modeles import expression

            if not expression(noeud.si).evaluer(self.contexte, self._fonctions()):
                self._noter(libelle, Issue.GARDE_FAUSSE, profondeur, noeud.si)
                return

        # 3. Le quota.
        for quota in noeud.quotas:
            if self.quotas.sature(quota):
                self._noter(libelle, Issue.QUOTA_SATURE, profondeur, quota)
                return

        # 4. La probabilite.
        if noeud.probabilite is not None:
            probabilite = self._resoudre_probabilite(noeud.probabilite)
            if not self.alea.derive("tirages").bernoulli(probabilite):
                self._noter(
                    libelle, Issue.TIRAGE_DEFAVORABLE, profondeur, f"p={probabilite:.3f}"
                )
                return

        # 5. La forme du noeud.
        if noeud.sequence is not None:
            for enfant in noeud.sequence:
                self._executer(enfant, profondeur)
        elif noeud.boucle is not None:
            loi = resoudre_loi(self.regles, noeud.boucle.nb_iterations)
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
        from insta_sender.scenario.modeles import expression

        eligibles = [
            branche
            for branche in noeud.choix_pondere.branches
            if branche.si is None
            or expression(branche.si).evaluer(self.contexte, self._fonctions())
        ]
        if not eligibles:
            return
        # Le poids peut etre une constante ou un modele evalue dans le contexte,
        # ce qui permet a un melange de deriver au fil des jours.
        poids = [self._resoudre_probabilite(b.poids) for b in eligibles]
        if sum(poids) <= 0:
            poids = [1.0] * len(eligibles)
        branche = self.alea.derive("branches").choisir(eligibles, poids)
        for enfant in branche.sequence:
            self._executer(enfant, profondeur)

    def _emettre(self, noeud: Noeud, profondeur: int) -> None:
        """Emet une action : consomme du temps, met a jour contexte et quotas."""
        assert noeud.action is not None
        alea_durees = self.alea.derive("durees")

        repetitions = 1
        if noeud.repetitions is not None:
            loi = resoudre_loi(self.regles, noeud.repetitions)
            repetitions = max(1, loi.tirer_entier(alea_durees))

        # La duree est tiree UNE FOIS PAR REPETITION et non une fois puis
        # multipliee. Sans cela, deux passes sur un meme reel durent exactement
        # le meme temps, ce qui est un motif parfaitement regulier.
        if noeud.duree is not None:
            loi = resoudre_loi(self.regles, noeud.duree)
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
                self.quotas.consommer(quota)

        self._mettre_a_jour_contexte(noeud, sum(tirages))

        if noeud.pause_apres is not None:
            loi = resoudre_loi(self.regles, noeud.pause_apres)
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
            self.contexte["precedent_temps_visionnage_s"] = float(
                self.contexte.get("temps_visionnage_s", 0) or 0
            )
            self.contexte["temps_visionnage_s"] = 0.0
            self.contexte["ratio_visionnage"] = 0.0
            self.contexte["nb_elements_vus"] = int(self.contexte.get("nb_elements_vus", 0)) + 1
            # Nouveau contenu affiche : la perception repart de zero.
            self.contexte.update(
                self.perception.nouveau_contenu(
                    self.alea.derive("perception"), self.jour.orientation
                )
            )

        compteurs = {
            "aimer_contenu": "nb_likes_session",
            "suivre_compte": "nb_abonnements_session",
            "partager_reel": "nb_partages_session",
            "reagir_story": "nb_reactions_story_session",
        }
        if noeud.action in compteurs:
            cle = compteurs[noeud.action]
            self.contexte[cle] = int(self.contexte.get(cle, 0)) + 1

    def _resoudre_probabilite(self, probabilite: Any) -> float:
        if isinstance(probabilite, int | float):
            return float(probabilite)
        if isinstance(probabilite, Reference):
            _, _, nom = probabilite.ref.partition(".")
            modele = self.regles.modeles_probabilite[nom]
            return modele.evaluer(self.contexte, self._fonctions())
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
                categorie = self.regles.gestes.categorie_vitesse.tirer(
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


def resoudre_loi_publique(regles: ReglesWarmup, valeur: Any) -> Loi:
    """Reexport pratique pour les outils : resout une loi ou un renvoi."""
    return resoudre_loi(regles, valeur)
