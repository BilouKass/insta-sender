"""La publication pendant le warmup, simulee : calendrier et placement dans la journee.

Section 1 bis des specifications. Chaque test porte une phrase du client ou une
regle de la section 1 bis.3, et la verifie sur des comptes simules sans
telephone. Le choix des medias est teste a part, dans `test_contenu.py`.
"""

from __future__ import annotations

from collections import Counter
from datetime import date
from itertools import pairwise

import pytest

from insta_sender.scenario.schema import ReglesWarmup, TypePublication, types_epinglables
from insta_sender.simulation.moteur import (
    ACTIVITE_ACTION_UNIQUE,
    ACTIVITE_PUBLICATION,
    ACTIVITE_STATS,
    Evenement,
    Issue,
)
from insta_sender.simulation.parcours import JourneeSimulee, simuler_compte

NB_COMPTES = 40
JOURS = range(0, 12)
DEBUT = date(2026, 9, 12)


@pytest.fixture(scope="module")
def comptes(regles: ReglesWarmup) -> list[list[JourneeSimulee]]:
    """Les journees J0 a J11 de chaque compte simule."""
    return [
        list(simuler_compte(regles, f"compte_us_{index:04d}", JOURS, DEBUT))
        for index in range(NB_COMPTES)
    ]


@pytest.fixture(scope="module")
def journees(comptes: list[list[JourneeSimulee]]) -> list[JourneeSimulee]:
    """Toutes les journees, a plat."""
    return [journee for compte in comptes for journee in compte]


def _publiees(journal: tuple[Evenement, ...] | list[Evenement]) -> list[Evenement]:
    return [e for e in journal if e.activite == ACTIVITE_PUBLICATION and e.issue is Issue.FAITE]


def _est_consommation(evenement: Evenement) -> bool:
    return (
        evenement.activite not in (ACTIVITE_PUBLICATION, ACTIVITE_STATS, ACTIVITE_ACTION_UNIQUE)
        and evenement.issue is Issue.FAITE
        and evenement.temps_consomme
        and evenement.duree_s > 0
    )


# ---------------------------------------------------------------------------
# Le calendrier
# ---------------------------------------------------------------------------


def test_neuf_posts_et_dix_huit_stories_de_j3_a_j11(
    comptes: list[list[JourneeSimulee]],
) -> None:
    """Client : "un total de 9 posts", et "une storie modele, et une storie lifestyle"."""
    for compte in comptes:
        publiees = Counter(e.libelle for j in compte for e in _publiees(list(j.evenements())))
        assert publiees == {
            "publier_post": 9,
            "publier_story_modele": 9,
            "publier_story_lifestyle": 9,
            "publier_reel": 1,
        }, compte[0].compte


def test_rien_n_est_publie_avant_le_jour_trois(journees: list[JourneeSimulee]) -> None:
    """Client : jours 0 a 2, consommation seule."""
    for journee in (j for j in journees if j.jour.jour < 3):
        assert not _publiees(list(journee.evenements()))


def test_le_premier_reel_arrive_au_jour_onze(journees: list[JourneeSimulee]) -> None:
    """Client : "Jour 11 : Fin de warms up + post du premier reels"."""
    for journee in journees:
        reels = [
            e for e in _publiees(list(journee.evenements())) if e.libelle == "publier_reel"
        ]
        assert len(reels) == (1 if journee.jour.jour == 11 else 0)


def test_les_deux_stories_du_jour_huit_sont_epinglees_a_la_une(
    journees: list[JourneeSimulee],
) -> None:
    """Une story a la une est une story publiee, puis epinglee sur le profil."""
    for journee in journees:
        epinglees = [
            e.libelle for e in _publiees(list(journee.evenements())) if "a la une" in e.detail
        ]
        if journee.jour.jour == 8:
            assert sorted(epinglees) == ["publier_story_lifestyle", "publier_story_modele"]
        else:
            assert not epinglees


def test_seules_les_stories_s_epinglent(
    journees: list[JourneeSimulee], regles: ReglesWarmup
) -> None:
    epinglables = types_epinglables(regles)
    for journee in journees:
        for prevue in journee.placement.publications:
            assert not prevue.a_la_une or prevue.type in epinglables


# ---------------------------------------------------------------------------
# Le placement dans la journee, section 1 bis.3
# ---------------------------------------------------------------------------


def test_jamais_de_publication_en_premiere_ni_en_derniere_action(
    journees: list[JourneeSimulee],
) -> None:
    """Client : pas "juste apres le lancement du warm up". Defaut : ni en fin de session."""
    for journee in journees:
        for session in journee.sessions:
            faites = [e for e in session.journal if e.issue is Issue.FAITE]
            if not _publiees(faites):
                continue
            assert faites[0].activite != ACTIVITE_PUBLICATION
            assert _est_consommation(faites[-1]), (journee.compte, journee.jour.jour)


def test_deux_publications_ne_se_suivent_jamais(journees: list[JourneeSimulee]) -> None:
    """Client : "pas de maniere robotique a la suite". De la consommation les separe."""
    for journee in journees:
        for session in journee.sessions:
            faites = [e for e in session.journal if e.issue is Issue.FAITE]
            indices = [i for i, e in enumerate(faites) if e.activite == ACTIVITE_PUBLICATION]
            for avant, apres in pairwise(indices):
                assert any(_est_consommation(e) for e in faites[avant + 1 : apres])


def test_le_post_precede_les_stories_du_jour(journees: list[JourneeSimulee]) -> None:
    """Client : "Premier post [...] ensuite mettre une storie modele, et une storie [...]"."""
    for journee in (j for j in journees if j.placement.publications):
        ordre = [e.libelle for e in _publiees(list(journee.evenements()))]
        post = ordre.index("publier_post")
        stories = [i for i, libelle in enumerate(ordre) if "story" in libelle]
        assert all(post < i for i in stories), ordre


def test_les_publications_partent_dans_l_ordre_prevu(journees: list[JourneeSimulee]) -> None:
    for journee in (j for j in journees if j.placement.publications):
        prevues = [f"publier_{p.type.value}" for p in journee.placement.publications]
        assert [e.libelle for e in _publiees(list(journee.evenements()))] == prevues


def test_la_repartition_n_est_jamais_celle_de_la_veille(
    comptes: list[list[JourneeSimulee]],
) -> None:
    """Le "jamais la meme chose" du protocole, applique aux publications."""
    for compte in comptes:
        placees = [j.placement for j in compte if j.placement.publications]
        for veille, jour in pairwise(placees):
            assert jour.signature != veille.signature or jour.repetition_relachee


def test_le_post_ne_tombe_pas_toujours_dans_la_premiere_session(
    journees: list[JourneeSimulee],
) -> None:
    """Correction du 2026-09-21. Avec "sessions differentes tant que possible", le post
    tombait en premiere session chaque jour a trois sessions."""
    sessions_du_post = Counter(
        next(p.session for p in j.placement.publications if p.type is TypePublication.POST)
        for j in journees
        if j.placement.publications and len(j.sessions) == 3
    )
    total = sum(sessions_du_post.values())
    assert sessions_du_post[0] / total < 0.75, sessions_du_post
    assert sessions_du_post[1] > 0 and sessions_du_post[2] > 0, sessions_du_post


def test_deux_publications_partagent_parfois_une_session(
    journees: list[JourneeSimulee],
) -> None:
    """La penalite rend le partage moins probable, pas impossible."""
    jours = [j for j in journees if j.placement.publications]
    partages = sum(
        len({p.session for p in j.placement.publications}) < len(j.placement.publications)
        for j in jours
    )
    assert 0.1 < partages / len(jours) < 0.9


def test_aucune_publication_n_est_perdue(journees: list[JourneeSimulee]) -> None:
    """Publier passe avant la duree de la session : tout est place, tout part."""
    for journee in journees:
        assert not journee.placement.non_placees, (journee.compte, journee.jour.jour)
        assert not any(e.issue is Issue.NON_EMISE for e in journee.evenements())


# ---------------------------------------------------------------------------
# Scroller avant et apres, client 2026-09-22
# ---------------------------------------------------------------------------


def _intercales(journal: tuple[Evenement, ...]) -> list[int]:
    return [
        i
        for i, e in enumerate(journal)
        if e.activite in (ACTIVITE_PUBLICATION, ACTIVITE_STATS, ACTIVITE_ACTION_UNIQUE)
        and e.issue is Issue.FAITE
    ]


def test_au_moins_deux_minutes_de_scroll_avant_chaque_publication(
    journees: list[JourneeSimulee],
) -> None:
    """Client : jamais la premiere chose, "scroller qq minutes avant". Deux a quatre.

    Depuis le debut de la session, ou la fin de l'element precedent.
    """
    for journee in journees:
        for session in journee.sessions:
            depuis = session.session.debut_minutes
            for evenement in session.journal:
                if evenement.issue is not Issue.FAITE:
                    continue
                if evenement.activite == ACTIVITE_PUBLICATION:
                    assert evenement.minute - depuis >= 2.0 - 1e-9, (journee.compte, evenement)
                if evenement.activite in (ACTIVITE_PUBLICATION, ACTIVITE_STATS):
                    depuis = evenement.minute + evenement.duree_s / 60


def test_au_moins_une_minute_de_scroll_apres_chaque_publication(
    journees: list[JourneeSimulee],
) -> None:
    """Client : jamais la derniere chose. Une a trois minutes de consommation apres."""
    for journee in journees:
        for session in journee.sessions:
            journal = session.journal
            fin_session = max(
                (e.minute + e.duree_s / 60 for e in journal if e.issue is Issue.FAITE),
                default=session.session.fin_minutes,
            )
            indices = _intercales(journal)
            for position, indice in enumerate(indices):
                evenement = journal[indice]
                if evenement.activite != ACTIVITE_PUBLICATION:
                    continue
                fin = evenement.minute + evenement.duree_s / 60
                suivant = (
                    journal[indices[position + 1]].minute
                    if position + 1 < len(indices)
                    else fin_session
                )
                # Deux secondes de grace : la pause qui suit le dernier geste d'une
                # session n'est pas journalisee, le moteur, lui, la compte (2026-11-30).
                assert suivant - fin >= 1.0 - 2 / 60, (journee.compte, journee.jour.jour)


def test_les_sessions_ne_s_allongent_que_dans_la_limite_declaree(
    journees: list[JourneeSimulee], regles: ReglesWarmup
) -> None:
    """Publier passe avant la duree de la session, mais jamais sans borne."""
    assert regles.publication is not None
    borne = regles.publication.placement.allongement_max_min
    for journee in journees:
        assert all(v <= borne + 1e-9 for v in journee.placement.allongements.values())
        if journee.plan is not None:
            assert journee.placement.minutes_ajoutees <= borne * len(journee.sessions)


# ---------------------------------------------------------------------------
# Consulter les stats, client 2026-09-22
# ---------------------------------------------------------------------------


def test_les_stats_sont_consultees_dans_la_session_suivante(
    journees: list[JourneeSimulee],
) -> None:
    """Client : "aller verifier dans la session d'apres les stats du precedent post"."""
    for journee in journees:
        rangs = {p.rang: p for p in journee.placement.publications}
        for consultation in journee.consultations:
            for rang in consultation.rangs_du_jour:
                assert rangs[rang].session == consultation.prevue.session - 1


def test_toute_publication_finit_consultee(comptes: list[list[JourneeSimulee]]) -> None:
    """Chaque publication du jour 3 au jour 10 est lue, le jour meme ou le lendemain.

    Une story lue le lendemain l'est dans les 24 heures ; au-dela, elle est declaree
    expiree, jamais perdue sans trace.
    """
    for compte in comptes:
        publiees = sum(len(j.placement.publications) for j in compte if 3 <= j.jour.jour <= 10)
        lues = sum(
            sum(len(c.rangs_du_jour) + len(c.reportees) for c in j.consultations)
            + len(j.placement.expirees)
            for j in compte
        )
        assert lues >= publiees, compte[0].compte


def test_une_consultation_n_est_jamais_la_premiere_action(
    journees: list[JourneeSimulee],
) -> None:
    for journee in journees:
        for session in journee.sessions:
            faites = [e for e in session.journal if e.issue is Issue.FAITE]
            if faites:
                assert faites[0].activite not in (ACTIVITE_PUBLICATION, ACTIVITE_STATS)
