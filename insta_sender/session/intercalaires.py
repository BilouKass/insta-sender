"""Ce qui s'intercale entre deux activites : publications, consultations, actions uniques.

Sorti de `session.moteur` le 2026-12-09. Les elements arrivent deja places (voir
`placement_publications` et `actions_uniques`). Chacun part a la premiere fin
d'activite qui suit son echeance : sa minute visee, et au moins son temps de
consommation exige depuis le debut de la session ou l'element precedent. Jamais en
premiere action, jamais deux de suite. Un element en retard repousse la fin de la
session : publier passe avant la duree prevue.
"""

from __future__ import annotations

from collections.abc import Collection, Sequence

from insta_sender.action.executant import DemandeAction, Executant
from insta_sender.configuration.journalisation import journal
from insta_sender.scenario.actions_uniques import ActionUniquePrevue
from insta_sender.scenario.placement_publications import ConsultationPrevue, PublicationPrevue
from insta_sender.session.fil import (
    ACTIVITE_ACTION_UNIQUE,
    ACTIVITE_PUBLICATION,
    ACTIVITE_STATS,
    ISSUE_DE,
    LIBELLE_CONSULTATION,
    ConsultationEmise,
    ElementSession,
    FilSession,
    Issue,
    libelle_publication,
)

_journal = journal("session.intercalaires")


class Intercalaires:
    """Les elements d'une session, leur echeance, et ce qui en a ete emis."""

    def __init__(self, fil: FilSession, executant: Executant, jour: int) -> None:
        self._fil = fil
        self._jour = jour
        """Le jour du protocole, pour le journal technique."""
        self._executant = executant
        self._en_attente: list[ElementSession] = []
        self._fin_dernier_element = 0.0
        self._apres_dernier_element = 0.0
        self._manquantes: frozenset[int] = frozenset()
        self._publiees: set[int] = set()
        self.publications_emises: list[PublicationPrevue] = []
        """Les publications effectivement emises, sans celles restees sans source."""
        self.consultations_emises: list[ConsultationEmise] = []
        self.elements_non_emis: list[ElementSession] = []
        """Ce qui etait prevu et n'est pas parti : a liberer, jamais perdu en silence."""
        self.actions_uniques_faites: list[str] = []
        """Les actions uniques faites ou d'effet incertain ; une ratee reste due."""

    def commencer(
        self,
        debut_minutes: float,
        elements: Sequence[ElementSession],
        sans_source: Collection[int],
        publiees_du_jour: Collection[int],
    ) -> None:
        """Prend les elements de la session, tries par minute visee."""
        self._en_attente = sorted(elements, key=lambda e: e.minute_visee)
        self._fil.a_consomme = False
        self._fin_dernier_element = debut_minutes
        self._apres_dernier_element = 0.0
        self._manquantes = frozenset(sans_source)
        self._publiees = set(publiees_du_jour)

    @property
    def en_attente(self) -> bool:
        """Un element attend encore : il garde la session ouverte."""
        return bool(self._en_attente)

    def borne(self) -> float:
        """Instant ou l'activite en cours s'arrete : element du, ou fin de session."""
        if self._en_attente:
            return self._echeance(self._en_attente[0])
        return self._fil.fin

    def emettre_si_du(self) -> None:
        """Emet le prochain element si son echeance est passee et qu'on a consomme."""
        if not (
            self._en_attente
            and self._fil.a_consomme
            and self._fil.minute >= self._echeance(self._en_attente[0])
        ):
            return
        element = self._en_attente.pop(0)
        if isinstance(element, PublicationPrevue):
            self._publier(element, element.rang in self._manquantes)
            self._publiees.update(p.rang for p in self.publications_emises)
        elif isinstance(element, ActionUniquePrevue):
            self._action_unique(element)
        else:
            self._consulter(element)

    def abandonner_le_reste(self) -> None:
        """Ce que le garde-fou a laisse en plan : journalise, et rendu a l'appelant."""
        for element in self._en_attente:
            self._noter_non_emis(element)
        self._en_attente = []

    def _echeance(self, element: ElementSession) -> float:
        """Instant a partir duquel un element peut partir.

        Sa minute visee, et au moins la consommation exigee depuis le debut de la
        session ou l'element precedent : le plus grand du temps demande apres le
        precedent et avant celui-ci. Une activite qui a deborde repousse donc
        l'element, elle ne raccourcit jamais la consommation qui le precede.
        """
        ecart = max(element.avant_min, self._apres_dernier_element)
        return max(element.minute_visee, self._fin_dernier_element + ecart)

    def _apres_element(self, apres_min: float) -> None:
        """Retient la fin d'un element et garantit la consommation qui doit le suivre."""
        self._fil.a_consomme = False
        self._fin_dernier_element = self._fil.minute
        self._apres_dernier_element = apres_min
        self._fil.fin = max(self._fil.fin, self._fil.minute + apres_min)

    def _publier(self, prevue: PublicationPrevue, sans_source: bool) -> None:
        """Emet une publication, puis garantit la consommation qui suit."""
        with self._fil.dans(ACTIVITE_PUBLICATION):
            detail = f"rang {prevue.rang}" + (", epinglee a la une" if prevue.a_la_une else "")
            libelle = libelle_publication(prevue)
            if sans_source:
                self._fil.noter(libelle, Issue.SANS_SOURCE, 0, detail)
                return
            resultat = self._executant.executer(
                DemandeAction(libelle, prevue.duree_s, detail, rang=prevue.rang)
            )
            issue = ISSUE_DE[resultat.issue]
            self._fil.noter(libelle, issue, 0, detail, resultat.duree_s)
            if issue is Issue.ECHOUEE:
                # Rien n'a ete publie : la source reservee est rendue a l'appelant.
                self.elements_non_emis.append(prevue)
            else:
                self.publications_emises.append(prevue)
            self._fil.avancer(resultat.duree_s)
            self._apres_element(prevue.apres_min)

    def _action_unique(self, prevue: ActionUniquePrevue) -> None:
        """Emet une action unique ; ratee, elle reste due."""
        with self._fil.dans(ACTIVITE_ACTION_UNIQUE):
            resultat = self._executant.executer(
                DemandeAction(prevue.action, prevue.duree_s, "")
            )
            issue = ISSUE_DE[resultat.issue]
            self._fil.noter(prevue.action, issue, 0, resultat.raison, resultat.duree_s)
            if issue is Issue.ECHOUEE:
                # Decide le 2026-11-30 : retentee le lendemain, et le ratage journalise.
                _journal.warning(
                    "moteur.action_unique_ratee",
                    action=prevue.action,
                    jour=self._jour,
                    raison=resultat.raison,
                )
            else:
                self.actions_uniques_faites.append(prevue.action)
            self._fil.avancer(resultat.duree_s)
            self._apres_element(prevue.apres_min)

    def _consulter(self, prevue: ConsultationPrevue) -> None:
        """Va sur son profil et lit les chiffres de ce qui a vraiment ete publie."""
        with self._fil.dans(ACTIVITE_STATS):
            nb_du_jour = len(prevue.cibles_du_jour)
            gardees = [
                (rang, duree)
                for rang, duree in zip(
                    prevue.cibles_du_jour, prevue.durees_cibles_s[:nb_du_jour], strict=True
                )
                if rang in self._publiees
            ]
            duree_reportees = sum(prevue.durees_cibles_s[nb_du_jour:])
            if not gardees and not prevue.reportees:
                self._fil.noter(LIBELLE_CONSULTATION, Issue.RIEN_A_CONSULTER, 0)
                return
            duree = prevue.ouverture_s + sum(d for _, d in gardees) + duree_reportees
            morceaux = [f"rang {rang}" for rang, _ in gardees]
            morceaux += [f"{r.type.value} du {r.date.isoformat()}" for r in prevue.reportees]
            detail = ", ".join(morceaux)
            resultat = self._executant.executer(
                DemandeAction(LIBELLE_CONSULTATION, duree, detail)
            )
            issue = ISSUE_DE[resultat.issue]
            self._fil.noter(LIBELLE_CONSULTATION, issue, 0, detail, resultat.duree_s)
            if issue is not Issue.ECHOUEE:
                self.consultations_emises.append(
                    ConsultationEmise(prevue, tuple(r for r, _ in gardees), prevue.reportees)
                )
            self._fil.avancer(resultat.duree_s)
            self._apres_element(prevue.apres_min)

    def _noter_non_emis(self, element: ElementSession) -> None:
        if isinstance(element, ActionUniquePrevue):
            activite, libelle, detail = ACTIVITE_ACTION_UNIQUE, element.action, ""
        elif isinstance(element, PublicationPrevue):
            activite = ACTIVITE_PUBLICATION
            libelle, detail = libelle_publication(element), f"rang {element.rang}"
        else:
            activite, libelle, detail = ACTIVITE_STATS, LIBELLE_CONSULTATION, ""
        with self._fil.dans(activite):
            self._fil.noter(libelle, Issue.NON_EMISE, 0, detail)
        self.elements_non_emis.append(element)
