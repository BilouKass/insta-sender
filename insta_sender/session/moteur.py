"""Moteur d'execution de l'arbre de comportement, hors ligne.

Il deroule une session en parcourant les arbres de comportement. Il ne sait pas
s'il joue sur un telephone : l'`Executant` et la `Perception` lui sont donnes par
l'appelant (`parcours.jouer_session`, l'essai reel), simules ou reels. Les variables
qui viendront de l'ecran sont pour l'instant simulees, voir
`session.perception_simulee`.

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

Les publications du jour, et la visite du profil qui consulte leurs stats,
arrivent deja placees, voir `placement_publications`. Le moteur les emet a la
premiere fin d'activite qui suit leur echeance : leur minute visee, et au moins
leur temps de consommation exige depuis le debut de la session ou l'element
precedent. Jamais en premiere action, jamais deux de suite. Une activite en
cours s'arrete a l'echeance, comme elle s'arrete a la fin de la session.

Publier passe avant la duree de la session. Si une activite a deborde, et qu'un
element attendu n'est pas encore parti a la fin prevue, la session continue
jusqu'a lui, puis garantit la consommation qui doit le suivre. Ces minutes en
plus sont visibles dans le journal et comptees par l'estimation du cout. Seul
le garde-fou `max_activites` peut laisser un element en plan : il est alors
journalise `prevue mais non emise`, jamais perdu en silence.

Pour derouler un compte sur plusieurs jours, passer par `simuler_compte`, dans
`insta_sender.session.parcours`.
"""

from __future__ import annotations

import math
from collections.abc import Collection, Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from insta_sender.action.executant import (
    DemandeAction,
    Executant,
    IssueAction,
    SessionInterrompue,
)
from insta_sender.comportement.aleatoire import Aleatoire
from insta_sender.comportement.contraintes import tirer_sous_contrainte
from insta_sender.compte.etat import HistoriqueQuotas
from insta_sender.configuration.journalisation import journal
from insta_sender.perception.perception import Perception
from insta_sender.scenario.actions_uniques import ActionUniquePrevue
from insta_sender.scenario.modeles import ModeleBase, Reference, decaler_logit, expression
from insta_sender.scenario.niches import RechercheNiche, TermeTire, TypeTerme, tirer_terme
from insta_sender.scenario.personnalite import AjustementsJour
from insta_sender.scenario.placement_publications import (
    ConsultationPrevue,
    ElementPlace,
    PublicationAConsulter,
    PublicationPrevue,
)
from insta_sender.scenario.plan_journee import SessionPlanifiee, contrainte_scalaire
from insta_sender.scenario.programme import JourEffectif
from insta_sender.scenario.schema import (
    Activite,
    Noeud,
    ReglesWarmup,
    resoudre_loi,
    resoudre_modele,
)

_journal = journal("simulation.moteur")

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
    SANS_SOURCE = "aucune source disponible"
    NON_EMISE = "prevue mais non emise"
    RIEN_A_CONSULTER = "rien a consulter"
    ECHOUEE = "echouee"
    """L'executant a tente l'action, elle n'a pas eu lieu : ni quota ni effet."""
    INCERTAINE = "effet incertain"
    """Partie sans preuve d'effet : comptee comme faite pour les quotas et les effets."""
    INTERROMPUE = "session interrompue"
    """L'executant a arrete la session ; ce qui restait est journalise non emis."""
    ACTIVITE_COUPEE = "activite coupee"
    """Une action de l'entree a echoue : on n'est pas sur l'ecran de l'activite, son
    corps et sa sortie ne sont pas joues. Le detail nomme l'action echouee."""


ISSUES_ENVOYEES = frozenset({Issue.FAITE, Issue.ECHOUEE, Issue.INCERTAINE})
"""Les issues d'une action envoyee au telephone : elle prend du temps et se paie."""

_ISSUE_DE: dict[IssueAction, Issue] = {
    IssueAction.FAITE: Issue.FAITE,
    IssueAction.ECHOUEE: Issue.ECHOUEE,
    IssueAction.INCERTAINE: Issue.INCERTAINE,
}


ACTIVITE_PUBLICATION = "publication"
"""Nom d'activite porte par les evenements de publication dans le journal."""

ACTIVITE_STATS = "stats"
"""Nom d'activite porte par la visite du profil qui consulte les stats."""

ACTIVITE_ACTION_UNIQUE = "action_unique"
"""Nom d'activite porte par une action unique du programme : pseudo, bio..."""

ElementSession = ElementPlace | ActionUniquePrevue
"""Ce qui s'intercale entre deux activites : publication, consultation, action unique."""

LIBELLE_CONSULTATION = "consulter_stats"

_ACTIVITES_INTERCALEES = frozenset(
    {ACTIVITE_PUBLICATION, ACTIVITE_STATS, ACTIVITE_ACTION_UNIQUE}
)
"""Ce qui n'est pas de la consommation : rien de tout cela ne compte comme tel."""


def libelle_publication(prevue: PublicationPrevue) -> str:
    """Libelle d'une publication dans le journal, par exemple `publier_post`."""
    return f"publier_{prevue.type.value}"


@dataclass(frozen=True)
class ConsultationEmise:
    """Une visite du profil faite, et ce qu'elle a vraiment consulte."""

    prevue: ConsultationPrevue
    rangs_du_jour: tuple[int, ...]
    """Publications du jour consultees : celles de la liste qui ont bien ete emises."""
    reportees: tuple[PublicationAConsulter, ...]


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


@dataclass(frozen=True)
class ResultatSession:
    """Ce qu'une session a donne : son journal et ce que l'appelant doit retenir.

    Rendu par `MoteurSession.derouler` depuis le 2026-12-06 ; auparavant, l'appelant
    lisait six listes publiques du moteur apres coup.
    """

    journal: tuple[Evenement, ...]
    publications_emises: tuple[PublicationPrevue, ...]
    """Les publications effectivement emises, sans celles restees sans source."""
    consultations_emises: tuple[ConsultationEmise, ...]
    elements_non_emis: tuple[ElementSession, ...]
    """Ce qui etait prevu et n'est pas parti : a liberer, jamais perdu en silence."""
    actions_uniques_faites: tuple[str, ...]
    """Les actions uniques faites ou d'effet incertain ; une ratee reste due."""
    termes_cherches: tuple[str, ...]
    """Les termes vraiment tapes, pour l'historique de recherche du compte."""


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


class MoteurSession:
    """Deroule une session en parcourant les arbres de comportement."""

    def __init__(
        self,
        regles: ReglesWarmup,
        jour: JourEffectif,
        alea: Aleatoire,
        quotas: CompteurQuotas,
        *,
        executant: Executant,
        perception: Perception,
        ajustements: AjustementsJour | None = None,
        recherche: RechercheNiche | None = None,
    ) -> None:
        self.regles = regles
        self.recherche = recherche
        """Le vocabulaire de la niche du compte ; None : les recherches ne tapent rien."""
        self._termes_cherches: list[str] = []
        self.jour = jour
        self.alea = alea
        self.quotas = quotas
        self.ajustements = ajustements or AjustementsJour.neutre()
        self.vitesse = regles.gestes.categorie_vitesse.inclinee(
            self.ajustements.inclinaison_vitesse
        )
        self.perception = perception
        """Ce que le contenu affiche EST ; simulee tant que C2 n'est pas ecrite."""
        self.executant = executant
        """Joue les actions et dit ce qui s'est passe."""
        self.contexte: dict[str, Any] = {
            "jour_protocole": jour.jour,
            "orientation": jour.orientation,
            "memoire_taille": 0,
            "precedent_temps_visionnage_s": 0.0,
        }
        self.memoire_vitesse: dict[str, str] = {}
        self._evenements: list[Evenement] = []
        self._minute = 0.0
        self._fin = 0.0
        self._activite = ""
        self._en_attente: list[ElementSession] = []
        self._a_consomme = False
        self._fin_dernier_element = 0.0
        self._apres_dernier_element = 0.0
        self._publications_emises: list[PublicationPrevue] = []
        self._consultations_emises: list[ConsultationEmise] = []
        self._elements_non_emis: list[ElementSession] = []
        self._actions_uniques_faites: list[str] = []
        self._derniere_echouee = ""
        """La derniere action que l'executant a rendue echouee, pour couper une entree."""
        self._echecs = 0

    # -- fonctions exposees au mini-langage des gardes ----------------------

    def _fonctions(self) -> dict[str, Any]:
        # Construites une fois par moteur : les fermetures lisent la minute et les
        # quotas au moment de l'appel, pas a la construction.
        fonctions = getattr(self, "_fonctions_memo", None)
        if fonctions is None:
            fonctions = {
                "quota_restant": lambda nom: self.quotas.restant(nom, self._minute),
                "quota_sature": lambda nom: self.quotas.sature(nom, self._minute),
                "capacite_active": self.jour.autorise,
                "heure": lambda: self._minute / 60.0,
            }
            self._fonctions_memo = fonctions
        return fonctions

    # -- deroulement --------------------------------------------------------

    def derouler(
        self,
        session: SessionPlanifiee,
        elements: Sequence[ElementSession] = (),
        sans_source: Collection[int] = (),
        publiees_du_jour: Collection[int] = (),
    ) -> ResultatSession:
        """Deroule une session planifiee et rend son journal et ce qu'elle a emis.

        Les activites s'enchainent selon la chaine de Markov du plan de journee du
        jour, jusqu'a epuisement du temps planifie. Les publications de la session,
        et la visite du profil qui consulte les stats, s'intercalent entre deux
        activites.

        Args:
            session: la session planifiee, allongee si le placement l'a demande.
            elements: publications et consultation placees dans cette session.
            sans_source: les rangs des publications pour lesquelles la
                bibliotheque n'avait rien. Elles sont journalisees, pas emises.
            publiees_du_jour: les rangs deja emis dans les sessions precedentes :
                une consultation ne regarde que ce qui a vraiment ete publie.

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

        self._en_attente = sorted(elements, key=lambda e: e.minute_visee)
        self._a_consomme = False
        self._fin_dernier_element = session.debut_minutes
        self._apres_dernier_element = 0.0
        manquantes = frozenset(sans_source)
        publiees = set(publiees_du_jour)

        alea_plan = self.alea.derive("enchainement")
        enchainement = plan.enchainement
        etats = list(enchainement.etat_initial)
        courant = alea_plan.choisir(etats, self._poids_activites(enchainement.etat_initial))

        # La session dure le temps PLANIFIE : on enchaine les activites tant qu'il
        # en reste. S'arreter apres un petit nombre fixe d'activites faisait finir
        # des sessions plusieurs minutes avant l'heure, et des journees reellement
        # passees sous les quinze minutes du client. `max_activites` n'est plus
        # qu'un garde-fou contre une chaine d'activites qui ne consommerait rien.
        try:
            for _ in range(plan.enchainement.max_activites):
                if (
                    self._en_attente
                    and self._a_consomme
                    and self._minute >= self._echeance(self._en_attente[0])
                ):
                    element = self._en_attente.pop(0)
                    if isinstance(element, PublicationPrevue):
                        self._publier(element, element.rang in manquantes)
                        publiees.update(p.rang for p in self._publications_emises)
                    elif isinstance(element, ActionUniquePrevue):
                        self._action_unique(element)
                    else:
                        self._consulter(element, publiees)
                # Un element encore attendu garde la session ouverte : publier passe
                # avant la duree prevue.
                if self._minute >= self._fin and not self._en_attente:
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
        except SessionInterrompue as arret:
            # Quelqu'un a pris la main, ou le canal a lache : on ne continue pas.
            self._noter("session", Issue.INTERROMPUE, 0, str(arret))

        # Le garde-fou a coupe avant la fin : ce qui reste est journalise, et rendu
        # a l'appelant, qui libere les sources reservees.
        for element in self._en_attente:
            self._noter_non_emis(element)
        self._en_attente = []
        return ResultatSession(
            tuple(self._evenements),
            tuple(self._publications_emises),
            tuple(self._consultations_emises),
            tuple(self._elements_non_emis),
            tuple(self._actions_uniques_faites),
            tuple(self._termes_cherches),
        )

    def _echeance(self, element: ElementSession) -> float:
        """Instant a partir duquel un element peut partir.

        Sa minute visee, et au moins la consommation exigee depuis le debut de la
        session ou l'element precedent : le plus grand du temps demande apres le
        precedent et avant celui-ci. Une activite qui a deborde repousse donc
        l'element, elle ne raccourcit jamais la consommation qui le precede.
        """
        ecart = max(element.avant_min, self._apres_dernier_element)
        return max(element.minute_visee, self._fin_dernier_element + ecart)

    def _borne(self) -> float:
        """Instant ou l'activite en cours s'arrete : fin de session, ou element du."""
        if self._en_attente:
            return self._echeance(self._en_attente[0])
        return self._fin

    def _apres_element(self, apres_min: float) -> None:
        """Retient la fin d'un element et garantit la consommation qui doit le suivre."""
        self._a_consomme = False
        self._fin_dernier_element = self._minute
        self._apres_dernier_element = apres_min
        self._fin = max(self._fin, self._minute + apres_min)

    def _publier(self, prevue: PublicationPrevue, sans_source: bool) -> None:
        """Emet une publication entre deux activites, puis garantit la consommation qui suit."""
        precedente, self._activite = self._activite, ACTIVITE_PUBLICATION
        detail = f"rang {prevue.rang}" + (", epinglee a la une" if prevue.a_la_une else "")
        if sans_source:
            self._noter(libelle_publication(prevue), Issue.SANS_SOURCE, 0, detail)
        else:
            libelle = libelle_publication(prevue)
            resultat = self.executant.executer(
                DemandeAction(libelle, prevue.duree_s, detail, rang=prevue.rang)
            )
            issue = _ISSUE_DE[resultat.issue]
            self._noter(libelle, issue, 0, detail, resultat.duree_s)
            if issue is Issue.ECHOUEE:
                # Rien n'a ete publie : la source reservee est rendue a l'appelant.
                self._elements_non_emis.append(prevue)
            else:
                self._publications_emises.append(prevue)
            self._minute += resultat.duree_s / 60.0
            self._apres_element(prevue.apres_min)
        self._activite = precedente

    def _action_unique(self, prevue: ActionUniquePrevue) -> None:
        """Emet une action unique entre deux activites ; ratee, elle reste due."""
        precedente, self._activite = self._activite, ACTIVITE_ACTION_UNIQUE
        resultat = self.executant.executer(DemandeAction(prevue.action, prevue.duree_s, ""))
        issue = _ISSUE_DE[resultat.issue]
        self._noter(prevue.action, issue, 0, resultat.raison, resultat.duree_s)
        if issue is Issue.ECHOUEE:
            # Decide le 2026-11-30 : retentee le lendemain, et le ratage journalise.
            _journal.warning(
                "moteur.action_unique_ratee",
                action=prevue.action,
                jour=self.jour.jour,
                raison=resultat.raison,
            )
        else:
            self._actions_uniques_faites.append(prevue.action)
        self._minute += resultat.duree_s / 60.0
        self._apres_element(prevue.apres_min)
        self._activite = precedente

    def _consulter(self, prevue: ConsultationPrevue, publiees: set[int]) -> None:
        """Va sur son profil et lit les chiffres de ce qui a vraiment ete publie."""
        precedente, self._activite = self._activite, ACTIVITE_STATS
        nb_du_jour = len(prevue.cibles_du_jour)
        gardees = [
            (rang, duree)
            for rang, duree in zip(
                prevue.cibles_du_jour, prevue.durees_cibles_s[:nb_du_jour], strict=True
            )
            if rang in publiees
        ]
        duree_reportees = sum(prevue.durees_cibles_s[nb_du_jour:])
        if not gardees and not prevue.reportees:
            self._noter(LIBELLE_CONSULTATION, Issue.RIEN_A_CONSULTER, 0)
        else:
            duree = prevue.ouverture_s + sum(d for _, d in gardees) + duree_reportees
            morceaux = [f"rang {rang}" for rang, _ in gardees]
            morceaux += [f"{r.type.value} du {r.date.isoformat()}" for r in prevue.reportees]
            detail = ", ".join(morceaux)
            resultat = self.executant.executer(
                DemandeAction(LIBELLE_CONSULTATION, duree, detail)
            )
            issue = _ISSUE_DE[resultat.issue]
            self._noter(LIBELLE_CONSULTATION, issue, 0, detail, resultat.duree_s)
            if issue is not Issue.ECHOUEE:
                self._consultations_emises.append(
                    ConsultationEmise(prevue, tuple(r for r, _ in gardees), prevue.reportees)
                )
            self._minute += resultat.duree_s / 60.0
            self._apres_element(prevue.apres_min)
        self._activite = precedente

    def _noter_non_emis(self, element: ElementSession) -> None:
        precedente = self._activite
        if isinstance(element, ActionUniquePrevue):
            self._activite = ACTIVITE_ACTION_UNIQUE
            libelle, detail = element.action, ""
        elif isinstance(element, PublicationPrevue):
            self._activite = ACTIVITE_PUBLICATION
            libelle = libelle_publication(element)
            detail = f"rang {element.rang}"
        else:
            self._activite = ACTIVITE_STATS
            libelle, detail = LIBELLE_CONSULTATION, ""
        self._noter(libelle, Issue.NON_EMISE, 0, detail)
        self._elements_non_emis.append(element)
        self._activite = precedente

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
        # L'entree amene sur l'ecran de l'activite. Si l'executant dit qu'elle a
        # echoue, on n'y est pas : le corps et la sortie se joueraient sur le mauvais
        # ecran (s'abonner depuis un reel, revenir en arriere hors de l'onglet). On
        # coupe l'activite, la session continue. Une issue incertaine ne coupe pas :
        # elle compte comme faite. En simulation rien n'echoue, rien ne change.
        echecs = self._echecs
        for noeud in activite.entree:
            self._executer(noeud, profondeur)
            if self._echecs > echecs:
                self._noter(nom, Issue.ACTIVITE_COUPEE, profondeur, self._derniere_echouee)
                self._activite = precedente
                return
        if activite.corps is not None:
            self._executer(activite.corps, profondeur)
        for noeud in activite.sortie:
            self._executer(noeud, profondeur)
        self._activite = precedente

    def _executer(self, noeud: Noeud, profondeur: int) -> None:
        if profondeur > _PROFONDEUR_MAX or self._minute >= self._borne():
            return
        refus = self._refus(noeud)
        if refus is not None:
            issue, detail = refus
            self._noter(self._libelle(noeud), issue, profondeur, detail)
            return
        self._jouer_forme(noeud, profondeur)
        for enfant in noeud.enchainer:
            self._executer(enfant, profondeur)

    def _refus(self, noeud: Noeud) -> tuple[Issue, str] | None:
        """Le premier controle qui refuse le noeud, et pourquoi ; None s'il passe.

        L'ordre est celui du journal et des tirages : capacite, garde, quota, delai,
        puis probabilite, seule a tirer. Ne pas le changer : l'empreinte en depend.
        """
        # 1. La capacite d'abord : une action non debloquee est IMPOSSIBLE.
        if noeud.requiert_capacite and not self.jour.autorise(noeud.requiert_capacite):
            return Issue.SANS_CAPACITE, noeud.requiert_capacite
        # 2. La garde.
        if noeud.si is not None and not expression(noeud.si).evaluer(
            self.contexte, self._fonctions()
        ):
            return Issue.GARDE_FAUSSE, noeud.si
        # 3. Le quota.
        for quota in noeud.quotas:
            if self.quotas.sature(quota, self._minute):
                return Issue.QUOTA_SATURE, quota
        # 4. Le delai depuis la derniere fois que l'action a eu lieu.
        if (
            noeud.delai_depuis_precedent_min is not None
            and noeud.action is not None
            and not self.quotas.delai_ecoule(noeud.action, self._minute)
        ):
            return Issue.DELAI_NON_ECOULE, noeud.action
        # 5. La probabilite.
        if noeud.probabilite is not None:
            probabilite = self._resoudre_probabilite(noeud.probabilite)
            if not self.alea.derive("tirages").bernoulli(probabilite):
                return Issue.TIRAGE_DEFAVORABLE, f"p={probabilite:.3f}"
        return None

    def _jouer_forme(self, noeud: Noeud, profondeur: int) -> None:
        """Joue le noeud selon sa forme : sequence, boucle, choix, sous-activite ou action."""
        if noeud.sequence is not None:
            for enfant in noeud.sequence:
                self._executer(enfant, profondeur)
        elif noeud.boucle is not None:
            loi = self._loi(noeud.boucle.nb_iterations)
            for _ in range(max(0, loi.tirer_entier(self.alea.derive("boucles")))):
                if self._minute >= self._borne():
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
        """Emet une action : consomme du temps, met a jour contexte, quotas et delais.

        UNE REPETITION, UN EVENEMENT. Trois passes sur un reel sont trois periodes
        distinctes, chacune avec sa propre duree et son propre geste. Les agreger en
        un seul evenement effacerait justement l'irregularite qu'on vient de produire.
        Une action echouee ne consomme ni quota ni effet, et arrete ses repetitions ;
        une action incertaine compte comme faite : mieux vaut un like de moins qu'un
        like rejoue deux fois. Le temps reellement passe compte dans tous les cas.
        """
        assert noeud.action is not None
        alea_durees = self.alea.derive("durees")
        repetitions, tirages = self._tirer_durees(noeud, alea_durees)
        libelle = self._libelle(noeud)
        durees: list[float] = []
        for rang, tirage in enumerate(tirages, start=1):
            duree = self._jouer_repetition(
                noeud, profondeur, libelle, rang, repetitions, tirage
            )
            if duree is None:
                break
            durees.append(duree)
        else:
            self._apres_emission(noeud, durees)
        if noeud.pause_apres is not None:
            loi = self._loi(noeud.pause_apres)
            self._minute += self.executant.attendre(loi.tirer(alea_durees)) / 60.0

    def _tirer_durees(self, noeud: Noeud, alea_durees: Aleatoire) -> tuple[int, list[float]]:
        """Le nombre de repetitions annonce, et la duree tiree de chacune."""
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
        return repetitions, tirages

    def _jouer_repetition(
        self,
        noeud: Noeud,
        profondeur: int,
        libelle: str,
        rang: int,
        repetitions: int,
        tirage: float,
    ) -> float | None:
        """Une repetition jouee par l'executant ; sa duree, ou None si elle a echoue."""
        assert noeud.action is not None
        detail, vitesse = self._detail(noeud)
        if repetitions > 1:
            detail = f"passe {rang}/{repetitions}" + (f", {detail}" if detail else "")
        # Un terme de la niche, tire sur son propre flux : sans niche, rien ne
        # change, ni la demande ni les autres tirages.
        terme = self._tirer_terme() if noeud.terme_de_niche else None
        if terme is not None:
            detail = f"{terme.type} {terme.saisi}" + (f", {detail}" if detail else "")
        prevue = tirage if noeud.consomme_du_temps else 0.0
        resultat = self.executant.executer(
            DemandeAction(
                noeud.action,
                prevue,
                detail,
                terme.saisi if terme is not None else None,
                vitesse,
            )
        )
        issue = _ISSUE_DE[resultat.issue]
        if terme is not None and issue is not Issue.ECHOUEE:
            self._termes_cherches.append(terme.terme)
        # `consomme_du_temps` ne gouverne QUE l'horloge. La valeur tiree reste
        # disponible pour le contexte, ce qui permet a une action de poser la
        # longueur d'un reel sans faire avancer le temps.
        duree = resultat.duree_s if noeud.consomme_du_temps else tirage
        self._noter(libelle, issue, profondeur, detail, duree, noeud.consomme_du_temps)
        if noeud.consomme_du_temps:
            self._minute += duree / 60.0
        if issue is Issue.ECHOUEE:
            self._echecs += 1
            self._derniere_echouee = noeud.action
            return None
        for quota in noeud.quotas:
            self.quotas.consommer(quota, self._minute)
        return duree

    def _apres_emission(self, noeud: Noeud, durees: list[float]) -> None:
        """Apres une emission reussie : le delai avant la prochaine, et le contexte."""
        assert noeud.action is not None
        # Le delai minimal est tire a chaque emission et court a partir de cet
        # instant : l'ecart entre deux abonnements n'est jamais deux fois le meme.
        if noeud.delai_depuis_precedent_min is not None:
            loi = self._loi(noeud.delai_depuis_precedent_min)
            delai = loi.tirer(self.alea.derive("delais"))
            self.quotas.imposer_delai(noeud.action, self._minute, delai)
        self._mettre_a_jour_contexte(noeud, sum(durees))

    def _tirer_terme(self) -> TermeTire | None:
        """Un terme de la niche du compte, hors des recents et de ceux de la session.

        Les comptes de reference attendent la capacite `rechercher_profil_connu`. Sans
        niche, ou une niche absente du vocabulaire, rien n'est tire.
        """
        if self.recherche is None:
            return None
        types: list[TypeTerme] = ["hashtag", "mot_cle"]
        if self.jour.autorise("rechercher_profil_connu"):
            types.append("compte")
        try:
            return tirer_terme(
                self.recherche.lexique,
                self.recherche.niche,
                self.alea.derive("recherche"),
                self.recherche.exclus | set(self._termes_cherches),
                types,
            )
        except KeyError:
            return None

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
                self.perception.nouveau_contenu(self.jour.orientation).vers_contexte()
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

    def _detail(self, noeud: Noeud) -> tuple[str, str | None]:
        """Le geste du noeud, pour le journal, et sa categorie de vitesse, pour l'executant."""
        if noeud.geste is None:
            return "", None
        categorie = noeud.geste.categorie_vitesse
        if categorie is None:
            categorie = self.vitesse.tirer(
                self.alea.derive("vitesse"), self.contexte, self.memoire_vitesse
            )
        return f"{noeud.geste.type_geste} / {categorie}", str(categorie)

    def _noter(
        self,
        libelle: str,
        issue: Issue,
        profondeur: int,
        detail: str = "",
        duree: float = 0.0,
        temps_consomme: bool = True,
    ) -> None:
        if issue in ISSUES_ENVOYEES and temps_consomme and duree > 0:
            self._a_consomme = self._activite not in _ACTIVITES_INTERCALEES
        self._evenements.append(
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
