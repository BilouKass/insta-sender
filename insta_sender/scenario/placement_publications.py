"""Placer les publications du jour, et la consultation de leurs stats, dans les sessions.

Le client, en tete de son protocole : "chaque actions specifique cite plus bas
doivent etre faites a des moments differents et pas de maniere robotique a la
suite". Et le 2026-09-22 : jamais la premiere chose, jamais la derniere,
scroller deux a quatre minutes avant et une a trois apres ; dans la session
d'apres, aller voir les stats de ce qu'on a publie. Section 1 bis.3 des
specifications.

Les regles dures, qu'aucun tirage ne viole :

1. une publication a lieu dans une session deja planifiee, apres au moins
   `consommation_avant_min` de consommation depuis le debut de la session ou
   l'element precedent, et en laisse au moins `consommation_apres_min` apres elle ;
2. l'ordre partiel `precede` du fichier de regles, par exemple le post avant les
   stories du jour ; le reste de l'ordre est tire ;
3. la repartition du jour n'est jamais celle de la veille ;
4. les publications d'une session sont consultees dans la session suivante, en
   une seule visite du profil ; celles de la derniere session du jour le sont le
   lendemain.

Tout le reste est tire. Chaque publication choisit sa session parmi celles qui
ne precedent pas la publication d'avant, avec un poids proportionnel a la duree
de la session, penalise pour chaque publication qu'elle porte deja, et multiplie
par le nombre de sessions restantes. Dans sa session, la minute est tiree dans
l'intervalle ou elle tient.

Publier passe avant la duree de la session, tranche le 2026-09-22. Si aucun
tirage ne tient dans les sessions telles quelles, un deuxieme passage deplace des
minutes, a budget constant, des sessions qui ne portent rien vers celles qui
publient. Si cela ne suffit pas, un troisieme les allonge, de `allongement_max_min`
au plus chacune, en retenant le tirage qui ajoute le moins. Les ajustements sont
rendus dans `allongements`, et les minutes ajoutees comptees a part dans
l'estimation du cout. Une publication qui ne tient meme pas ainsi est rendue dans
`non_placees` : elle n'aura pas lieu, et c'est journalise.

Mesure du 2026-09-22 sur cent vingt comptes, J3 a J14 : deux jours sur trois
allongent au moins une session, de 2,4 minutes en moyenne, soit environ 12 % de
minutes facturees en plus. Deux a quatre minutes avant, une a trois apres, et la
visite du profil pour les stats ne tiennent pas dans des sessions de 4 a 7
minutes.

Les durees, et les temps de consommation avant et apres, sont tires ICI, avant
l'execution. Le placement sait donc si tout tient, plutot que de voir une
publication coupee en cours de route.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date
from functools import lru_cache
from graphlib import TopologicalSorter
from itertools import pairwise
from typing import Any

from insta_sender.comportement.aleatoire import Aleatoire
from insta_sender.scenario.plan_journee import JourPlanifie, SessionPlanifiee
from insta_sender.scenario.schema import (
    ErreurRegles,
    ReglesWarmup,
    TypePublication,
    resoudre_loi,
    types_epinglables,
)

_MINUTES_PAR_JOUR = 1440


@dataclass(frozen=True)
class PublicationPrevue:
    """Une publication du calendrier, placee dans une session du jour."""

    type: TypePublication
    rang: int
    """Rang dans la journee, 0 pour la premiere : c'est aussi l'ordre chronologique."""
    session: int
    """Index de la session qui la porte."""
    minute_visee: float
    """Minute depuis minuit a partir de laquelle elle part, a la fin d'une activite."""
    duree_s: float
    """Duree du parcours de publication, epinglage compris."""
    avant_min: float = 0.0
    """Consommation exigee avant elle, depuis le debut de session ou l'element precedent."""
    apres_min: float = 0.0
    """Consommation exigee apres elle, avant l'element suivant ou la fin de session."""
    a_la_une: bool = False
    """Vrai pour une story epinglee en plus sur le profil."""


@dataclass(frozen=True)
class PublicationAConsulter:
    """Une publication emise dont les stats restent a voir, gardee d'un jour sur l'autre."""

    type: TypePublication
    date: date
    minute: float
    """Minute depuis minuit ou elle est partie, pour savoir si une story se lit encore."""
    source: str | None = None
    """Identifiant de la source publiee, None en simulation sans medias."""

    def vers_dict(self) -> dict[str, Any]:
        """Forme JSON, relue par `depuis_dict`."""
        return {
            "type": self.type.value,
            "date": self.date.isoformat(),
            "minute": self.minute,
            "source": self.source,
        }

    @classmethod
    def depuis_dict(cls, donnees: dict[str, Any]) -> PublicationAConsulter:
        """Relit la forme JSON."""
        return cls(
            type=TypePublication(donnees["type"]),
            date=date.fromisoformat(donnees["date"]),
            minute=float(donnees["minute"]),
            source=donnees.get("source"),
        )


@dataclass(frozen=True)
class ConsultationPrevue:
    """Une visite du profil pour lire les chiffres des publications en attente."""

    session: int
    minute_visee: float
    ouverture_s: float
    """Temps pour aller sur son profil."""
    cibles_du_jour: tuple[int, ...]
    """Rangs des publications du jour a consulter, emises dans la session precedente."""
    reportees: tuple[PublicationAConsulter, ...]
    """Publications des jours precedents, consultees dans la premiere session."""
    durees_cibles_s: tuple[float, ...]
    """Temps passe sur chaque cible, du jour puis reportees, dans cet ordre."""
    avant_min: float = 0.0
    apres_min: float = 0.0

    @property
    def duree_s(self) -> float:
        """Duree de la visite si toutes les cibles sont consultees."""
        return self.ouverture_s + sum(self.durees_cibles_s)


ElementPlace = PublicationPrevue | ConsultationPrevue
"""Ce que le moteur intercale entre deux activites de consommation."""


@dataclass(frozen=True)
class PlacementJour:
    """Les publications et les consultations du jour, placees.

    `signature` resume la repartition des publications, quelle publication dans
    quelle session et dans quel ordre ; l'etat du compte la retient pour le
    lendemain. `allongements` donne, par session, les minutes ajoutees pour que
    les publications tiennent, negatives pour une session qui en a cede a une
    autre : leur somme est facturee. `non_placees` n'auront pas lieu. `expirees`
    sont des publications des jours precedents dont les stats ne se lisent plus.
    """

    publications: tuple[PublicationPrevue, ...]
    signature: str | None
    consultations: tuple[ConsultationPrevue, ...] = ()
    allongements: dict[int, float] = field(default_factory=dict)
    non_placees: tuple[PublicationPrevue, ...] = ()
    expirees: tuple[PublicationAConsulter, ...] = ()
    repetition_relachee: bool = False

    def de_la_session(self, index: int) -> tuple[ElementPlace, ...]:
        """Les publications et la consultation d'une session, dans l'ordre chronologique."""
        elements: list[ElementPlace] = [c for c in self.consultations if c.session == index]
        elements.extend(p for p in self.publications if p.session == index)
        return tuple(sorted(elements, key=lambda e: e.minute_visee))

    @property
    def minutes_ajoutees(self) -> float:
        """Minutes ajoutees a la journee pour publier, celles cedees entre sessions deduites."""
        return max(0.0, sum(self.allongements.values()))

    @property
    def minutes_deplacees(self) -> float:
        """Minutes prises a des sessions sans publication, sans rien couter."""
        return -sum(v for v in self.allongements.values() if v < 0)


AUCUNE_PUBLICATION = PlacementJour(publications=(), signature=None)

_TEL_QUEL = "tel_quel"
_REDISTRIBUER = "redistribuer"
_ALLONGER = "allonger"
_MODES = (_TEL_QUEL, _REDISTRIBUER, _ALLONGER)
"""Du moins cher au plus cher : sessions intactes, minutes deplacees, minutes ajoutees."""


@dataclass(frozen=True)
class _Tirages:
    """Ce qui est tire une fois pour la journee, identique d'une tentative a l'autre."""

    durees: list[float]
    avant: list[float]
    apres: list[float]
    a_la_une: list[bool]
    consultation: dict[int, tuple[float, float, float, list[float]]]
    """Par session : consommation avant, apres, ouverture du profil, temps par cible."""


@dataclass(frozen=True)
class PublicationsDuJour:
    """Ce que la journee publie et consulte, et la repartition a ne pas refaire.

    Objet parametre de `placer_publications` depuis le 2026-12-09.
    """

    types: Sequence[TypePublication] = ()
    """Une entree par publication du jour."""
    a_la_une: Sequence[TypePublication] = ()
    """Une entree par story a epingler : les N premieres stories de chaque type le sont."""
    a_consulter: Sequence[PublicationAConsulter] = ()
    """Publications des jours precedents dont les stats restent a voir."""
    signature_veille: str | None = None
    """La repartition de la veille, a ne pas reproduire."""
    date_jour: date | None = None
    """La date du jour, pour savoir si une story reportee se lit encore."""


@dataclass(frozen=True)
class _Donnees:
    """Ce que chaque tentative de placement recoit, identique d'une tentative a l'autre."""

    regles: ReglesWarmup
    jour: JourPlanifie
    types: Sequence[TypePublication]
    tirages: _Tirages
    reportees: tuple[PublicationAConsulter, ...]
    plancher_min: float


def placer_publications(
    regles: ReglesWarmup,
    jour: JourPlanifie,
    publications: PublicationsDuJour,
    alea: Aleatoire,
    plancher_min: float = 3.0,
) -> PlacementJour:
    """Place les publications du jour et la consultation de leurs stats.

    Trois passages, du moins cher au plus cher. Les sessions telles que le plan
    les a decoupees. Puis a budget constant : les sessions qui publient prennent
    des minutes a celles qui ne portent rien, sans les faire passer sous
    `plancher_min`. Enfin, en allongeant les sessions, ce qui coute.

    Args:
        regles: le jeu de regles, avec sa section publication.
        jour: la journee planifiee, dont les sessions sont deja placees.
        publications: ce que la journee publie et consulte.
        alea: le sous-flux dedie au placement.
        plancher_min: duree minimale d'une session, que la redistribution respecte.

    Raises:
        ErreurRegles: si le jour publie et que les regles n'ont pas de section
            publication.
    """
    types = publications.types
    if not jour.sessions or (not types and not publications.a_consulter):
        return AUCUNE_PUBLICATION
    if regles.publication is None:
        raise ErreurRegles("des publications sont prevues sans section publication")

    reportees, expirees = _trier_reportees(
        regles, publications.a_consulter, jour.sessions[0], publications.date_jour
    )
    tirages = _tirer(
        regles, types, publications.a_la_une, len(jour.sessions), len(reportees), alea
    )
    donnees = _Donnees(regles, jour, types, tirages, reportees, plancher_min)

    retenu: _Candidat | None = None
    for mode in _MODES:
        meilleur: _Candidat | None = None
        for tentative in range(regles.publication.placement.tentatives):
            alea_tentative = alea.derive(f"tentative:{mode}:{tentative}")
            candidat = _construire(donnees, alea_tentative, mode, None)
            if candidat is None:
                continue
            candidat.repetition = (
                regles.publication.placement.repartition_differente_de_la_veille
                and candidat.signature is not None
                and candidat.signature == publications.signature_veille
            )
            if meilleur is None or candidat.cle() < meilleur.cle():
                meilleur = candidat
            if mode != _ALLONGER and not candidat.repetition:
                break
        if meilleur is not None:
            retenu = meilleur
            break

    if retenu is None:
        retenu = _placer_ce_qui_tient(donnees, alea)

    return PlacementJour(
        publications=retenu.publications,
        signature=retenu.signature,
        consultations=retenu.consultations,
        allongements=retenu.allongements,
        non_placees=retenu.non_placees,
        expirees=expirees,
        repetition_relachee=retenu.repetition,
    )


# ---------------------------------------------------------------------------
# Ce qui est tire une fois
# ---------------------------------------------------------------------------


def _trier_reportees(
    regles: ReglesWarmup,
    a_consulter: Sequence[PublicationAConsulter],
    premiere: SessionPlanifiee,
    date_jour: date | None,
) -> tuple[tuple[PublicationAConsulter, ...], tuple[PublicationAConsulter, ...]]:
    """Separe les publications reportees encore lisibles de celles qui ne le sont plus.

    Seuls les types epinglables, les stories, expirent : leurs vues ne se lisent
    que `delai_max_story_h` apres la publication.
    """
    assert regles.publication is not None
    consultation = regles.publication.consultation_stats
    if consultation is None:
        return (), tuple(a_consulter)
    ephemeres = types_epinglables(regles)
    gardees: list[PublicationAConsulter] = []
    expirees: list[PublicationAConsulter] = []
    for publication in a_consulter:
        jours = (date_jour - publication.date).days if date_jour is not None else 1
        age_min = jours * _MINUTES_PAR_JOUR + premiere.debut_minutes - publication.minute
        if publication.type in ephemeres and age_min > consultation.delai_max_story_h * 60:
            expirees.append(publication)
        else:
            gardees.append(publication)
    return tuple(gardees), tuple(expirees)


def _tirer(
    regles: ReglesWarmup,
    types: Sequence[TypePublication],
    a_la_une: Sequence[TypePublication],
    nb_sessions: int,
    nb_reportees: int,
    alea: Aleatoire,
) -> _Tirages:
    """Durees, temps de consommation et epinglages, tires une fois pour la journee."""
    assert regles.publication is not None
    publication = regles.publication
    placement = publication.placement
    alea_durees = alea.derive("durees")
    alea_marges = alea.derive("marges")

    a_epingler = Counter(a_la_une)
    epinglees = []
    for type_publication in types:
        epinglees.append(a_epingler[type_publication] > 0)
        a_epingler[type_publication] -= 1

    durees = []
    for type_publication, epinglee in zip(types, epinglees, strict=True):
        duree = resoudre_loi(regles, publication.types[type_publication].duree_s).tirer(
            alea_durees
        )
        if epinglee:
            duree += resoudre_loi(regles, publication.duree_epinglage_s).tirer(alea_durees)
        durees.append(duree)
    avant = [
        resoudre_loi(regles, placement.consommation_avant_min).tirer(alea_marges) for _ in types
    ]
    apres = [
        resoudre_loi(regles, placement.consommation_apres_min).tirer(alea_marges) for _ in types
    ]

    par_session: dict[int, tuple[float, float, float, list[float]]] = {}
    consultation = publication.consultation_stats
    if consultation is not None:
        for index in range(nb_sessions):
            alea_session = alea.derive(f"consultation:{index}")
            par_session[index] = (
                resoudre_loi(regles, consultation.consommation_avant_min).tirer(alea_session),
                resoudre_loi(regles, consultation.consommation_apres_min).tirer(alea_session),
                resoudre_loi(regles, consultation.ouverture_profil_s).tirer(alea_session),
                [
                    resoudre_loi(regles, consultation.par_publication_s).tirer(alea_session)
                    for _ in range(len(types) + nb_reportees)
                ],
            )
    return _Tirages(durees, avant, apres, epinglees, par_session)


# ---------------------------------------------------------------------------
# Une tentative
# ---------------------------------------------------------------------------


@dataclass
class _Candidat:
    publications: tuple[PublicationPrevue, ...]
    consultations: tuple[ConsultationPrevue, ...]
    allongements: dict[int, float]
    signature: str | None
    non_placees: tuple[PublicationPrevue, ...] = ()
    repetition: bool = False

    def cle(self) -> tuple[bool, float]:
        """Ce qu'on minimise : reproduire la veille, puis les minutes ajoutees a la journee."""
        return (self.repetition, max(0.0, sum(self.allongements.values())))


@dataclass
class _Bloc:
    """Un element a placer dans une session, avant de connaitre sa minute."""

    duree_min: float
    avant_min: float
    apres_min: float
    indice: int | None = None
    """Indice dans `types` pour une publication, None pour la consultation."""


def _construire(
    donnees: _Donnees, alea: Aleatoire, mode: str, sous_ensemble: Sequence[int] | None
) -> _Candidat | None:
    """Tire l'ordre et les sessions, puis place chaque element. None si rien ne tient."""
    regles, jour, types = donnees.regles, donnees.jour, donnees.types
    tirages, reportees, plancher_min = donnees.tirages, donnees.reportees, donnees.plancher_min
    assert regles.publication is not None
    placement = regles.publication.placement
    consultation = regles.publication.consultation_stats
    sessions = jour.sessions
    retenus = list(range(len(types))) if sous_ensemble is None else list(sous_ensemble)

    ordre = _ordonner(regles, types, retenus, alea.derive("ordre"))
    choisies = _choisir_sessions(ordre, sessions, placement.penalite_meme_session, alea)
    if choisies is None:
        return None
    session_de = dict(zip(ordre, choisies, strict=True))

    # Les blocs de chaque session : la consultation d'abord, puis les publications.
    blocs: dict[int, list[_Bloc]] = defaultdict(list)
    cibles: dict[int, list[int]] = defaultdict(list)
    reportees_gardees: list[PublicationAConsulter] = []
    if consultation is not None:
        consultes = set(consultation.types)
        for indice in ordre:
            suivante = session_de[indice] + 1
            if suivante < len(sessions) and types[indice] in consultes:
                cibles[suivante].append(indice)
        reportees_gardees = [r for r in reportees if r.type in consultes]
        for index in range(len(sessions)):
            nb_cibles = len(cibles[index]) + (len(reportees_gardees) if index == 0 else 0)
            if nb_cibles:
                avant, apres, ouverture, par_cible = tirages.consultation[index]
                duree = ouverture + sum(par_cible[:nb_cibles])
                blocs[index].append(_Bloc(duree / 60.0, avant, apres))
    for indice in ordre:
        blocs[session_de[indice]].append(
            _Bloc(
                tirages.durees[indice] / 60.0,
                tirages.avant[indice],
                tirages.apres[indice],
                indice,
            )
        )

    allongements = _ajuster_sessions(
        sessions, blocs, mode, placement.allongement_max_min, plancher_min
    )
    if allongements is None:
        return None
    alea_minutes = alea.derive("minutes")
    minutes: dict[tuple[int, int | None], float] = {}
    for index, session in enumerate(sessions):
        if not blocs[index]:
            continue
        fin = session.fin_minutes + allongements.get(index, 0.0)
        minutes_session = _minutes(session.debut_minutes, fin, blocs[index], alea_minutes)
        for bloc, minute in zip(blocs[index], minutes_session, strict=True):
            minutes[(index, bloc.indice)] = minute

    rangs = {indice: rang for rang, indice in enumerate(ordre)}
    publications = tuple(
        PublicationPrevue(
            type=types[indice],
            rang=rangs[indice],
            session=session_de[indice],
            minute_visee=minutes[(session_de[indice], indice)],
            duree_s=tirages.durees[indice],
            avant_min=tirages.avant[indice],
            apres_min=tirages.apres[indice],
            a_la_une=tirages.a_la_une[indice],
        )
        for indice in ordre
    )
    consultations = []
    for index in range(len(sessions)):
        if (index, None) not in minutes:
            continue
        avant, apres, ouverture, par_cible = tirages.consultation[index]
        du_jour = tuple(rangs[i] for i in cibles[index])
        reportees_ici = tuple(reportees_gardees) if index == 0 else ()
        consultations.append(
            ConsultationPrevue(
                session=index,
                minute_visee=minutes[(index, None)],
                ouverture_s=ouverture,
                cibles_du_jour=du_jour,
                reportees=reportees_ici,
                durees_cibles_s=tuple(par_cible[: len(du_jour) + len(reportees_ici)]),
                avant_min=avant,
                apres_min=apres,
            )
        )
    return _Candidat(publications, tuple(consultations), allongements, _signature(publications))


def _ordonner(
    regles: ReglesWarmup, types: Sequence[TypePublication], retenus: list[int], alea: Aleatoire
) -> list[int]:
    """Ordre de la journee, en indices dans `types`, sous l'ordre partiel `precede`.

    L'ordre est d'abord tire au hasard. Puis chaque type qui en precede d'autres
    est retire et reinsere a une position tiree, avant le premier element qu'il
    doit preceder. Les types sont traites dans l'ordre topologique inverse : dans
    une chaine A avant B avant C, B est reinsere avant C, puis A avant B.
    """
    assert regles.publication is not None
    declares = regles.publication.types
    contraints = _types_contraints(
        tuple((t, tuple(p.precede)) for t, p in declares.items()),
        frozenset(types[i] for i in retenus),
    )

    ordre = alea.melanger([i for i in retenus if types[i] not in contraints])
    for type_publication in contraints:
        suivants = set(declares[type_publication].precede)
        for indice in (i for i in retenus if types[i] is type_publication):
            premier = next(
                (rang for rang, i in enumerate(ordre) if types[i] in suivants), len(ordre)
            )
            ordre.insert(alea.entier(0, premier), indice)
    return ordre


@lru_cache(maxsize=256)
def _types_contraints(
    precedences: tuple[tuple[TypePublication, tuple[TypePublication, ...]], ...],
    presents: frozenset[TypePublication],
) -> tuple[TypePublication, ...]:
    """Les types presents qui en precedent d'autres, dans l'ordre topologique.

    Ne depend que des regles et des types du jour, pas du tirage : calcule une
    fois par combinaison, au lieu d'une fois par candidat (soixante-dix par jour,
    mesure le 2026-10-21).
    """
    graphe = {t: set(p) for t, p in precedences}
    declares = dict(precedences)
    return tuple(
        t
        for t in TopologicalSorter(graphe).static_order()
        if t in presents and t in declares and declares[t]
    )


def _choisir_sessions(
    ordre: list[int],
    sessions: Sequence[SessionPlanifiee],
    penalite: float,
    alea: Aleatoire,
) -> list[int] | None:
    """Une session par publication, jamais avant celle de la publication d'avant.

    Poids d'une session : sa duree, penalisee pour chaque publication qu'elle porte
    deja, multipliee par le nombre de sessions qui restent a partir d'elle. Sans ce
    dernier facteur, tirer puis trier mettait le post, premier du jour, en premiere
    session huit jours sur dix ; avec lui, environ deux fois sur trois.
    """
    alea_sessions = alea.derive("sessions")
    nombre = len(sessions)
    portees = [0] * nombre
    choisies: list[int] = []
    plancher = 0
    for _ in ordre:
        indices = list(range(plancher, nombre))
        poids = [
            sessions[i].duree_minutes * penalite ** portees[i] * (nombre - i) for i in indices
        ]
        if sum(poids) <= 0:
            return None
        index = alea_sessions.choisir(indices, poids)
        portees[index] += 1
        choisies.append(index)
        plancher = index
    return choisies


def _ecarts(blocs: list[_Bloc]) -> list[float]:
    """Consommation exigee avant chaque bloc : le plus grand de l'apres du precedent et
    de l'avant du bloc, depuis le debut de la session pour le premier."""
    return [blocs[0].avant_min] + [
        max(precedent.apres_min, bloc.avant_min) for precedent, bloc in pairwise(blocs)
    ]


def _besoin(blocs: list[_Bloc]) -> float:
    """Duree minimale d'une session qui porte ces blocs, consommation comprise."""
    return sum(_ecarts(blocs)) + sum(b.duree_min for b in blocs) + blocs[-1].apres_min


def _ajuster_sessions(
    sessions: Sequence[SessionPlanifiee],
    blocs: dict[int, list[_Bloc]],
    mode: str,
    allongement_max: float,
    plancher_min: float,
) -> dict[int, float] | None:
    """Les minutes a ajouter a chaque session, ou a lui retirer. None si rien ne tient.

    `tel_quel` n'ajuste rien. `redistribuer` prend les minutes manquantes aux
    sessions qui ne portent rien, au prorata de ce qu'elles ont au-dessus du
    plancher : la journee garde son budget. `allonger` les ajoute. Dans les deux
    cas, une session ne s'allonge jamais de plus de `allongement_max`, ni jusqu'a
    toucher la session suivante.
    """
    manques: dict[int, float] = {}
    for index, session in enumerate(sessions):
        if blocs[index]:
            manque = _besoin(blocs[index]) - session.duree_minutes
            if manque > 0:
                manques[index] = manque
    if not manques:
        return {}
    if mode == _TEL_QUEL:
        return None
    for index, manque in manques.items():
        if manque > allongement_max:
            return None
        suivante = sessions[index + 1] if index + 1 < len(sessions) else None
        if (
            suivante is not None
            and sessions[index].fin_minutes + manque >= suivante.debut_minutes
        ):
            return None
    ajustements = dict(manques)
    if mode == _REDISTRIBUER:
        marges = {
            index: session.duree_minutes - plancher_min
            for index, session in enumerate(sessions)
            if not blocs[index] and session.duree_minutes > plancher_min
        }
        disponible = sum(marges.values())
        a_prendre = sum(manques.values())
        if a_prendre > disponible:
            return None
        for index, marge in marges.items():
            ajustements[index] = -a_prendre * marge / disponible
    return ajustements


def _minutes(debut: float, fin: float, blocs: list[_Bloc], alea: Aleatoire) -> list[float]:
    """Les minutes de depart des blocs d'une session qui les contient.

    Chaque minute est tiree entre le plus tot possible et le plus tard qui laisse la
    place aux blocs suivants et a la consommation finale.
    """
    ecarts = _ecarts(blocs)
    au_plus_tard = [0.0] * len(blocs)
    limite = fin - blocs[-1].apres_min
    for rang in range(len(blocs) - 1, -1, -1):
        au_plus_tard[rang] = limite - blocs[rang].duree_min
        limite = au_plus_tard[rang] - ecarts[rang]

    minutes = []
    fin_precedente = debut
    for rang, bloc in enumerate(blocs):
        au_plus_tot = fin_precedente + ecarts[rang]
        minute = alea.uniforme(au_plus_tot, max(au_plus_tot, au_plus_tard[rang]))
        minutes.append(minute)
        fin_precedente = minute + bloc.duree_min
    return minutes


def _placer_ce_qui_tient(donnees: _Donnees, alea: Aleatoire) -> _Candidat:
    """Rien ne tient, meme en allongeant : on retire des publications jusqu'a ce que ca tienne.

    Les retirees sont les dernieres dans l'ordre des types, carrousel et reel
    d'abord, le post en dernier recours. Elles sont rendues dans `non_placees`,
    sans minute ni session, et n'auront pas lieu : c'est journalise, jamais
    rattrape le lendemain.
    """
    regles, types, tirages = donnees.regles, donnees.types, donnees.tirages
    assert regles.publication is not None
    retenus = list(range(len(types)))
    retires: list[int] = []
    while retenus:
        retires.append(retenus.pop())
        for tentative in range(regles.publication.placement.tentatives):
            candidat = _construire(
                donnees, alea.derive(f"reduit:{len(retires)}:{tentative}"), _ALLONGER, retenus
            )
            if candidat is not None:
                candidat.non_placees = _non_placees(types, tirages, retires)
                return candidat
    return _Candidat((), (), {}, None, _non_placees(types, tirages, retires))


def _non_placees(
    types: Sequence[TypePublication], tirages: _Tirages, indices: list[int]
) -> tuple[PublicationPrevue, ...]:
    return tuple(
        PublicationPrevue(
            type=types[indice],
            rang=-1,
            session=-1,
            minute_visee=0.0,
            duree_s=tirages.durees[indice],
            a_la_une=tirages.a_la_une[indice],
        )
        for indice in sorted(indices)
    )


def _signature(publications: Sequence[PublicationPrevue]) -> str | None:
    """Quelle publication dans quelle session, dans l'ordre du jour."""
    if not publications:
        return None
    return ";".join(f"{p.type.value}@{p.session}" for p in publications)
