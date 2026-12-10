"""Le menage d'un telephone apres un arret brutal de son organisateur (roadmap V1, D4).

Un arret brutal (SIGKILL) ne passe par aucun `finally` : le journal garde une session
`en_cours`, Instagram reste ouvert, et une journee qui n'est pas close avant minuit
laisse ses medias dans la galerie. Le lancement suivant doit tout remettre en ordre,
et un lancement normal ne doit toucher a rien.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest

from insta_sender.orchestration.horloges import HorlogeSimulee
from insta_sender.orchestration.journee import COUPEE, JourneeOuverte
from insta_sender.orchestration.menage import INSTAGRAM_FERME, faire_le_menage
from insta_sender.orchestration.organisateur import PosteSimule, organiser_jour
from insta_sender.orchestration.poste import PosteAppareil
from insta_sender.persistance.affectations import Affectation
from insta_sender.persistance.depot import DepotFichiers
from insta_sender.persistance.journees import (
    JournalJournee,
    RegistreJournees,
    SessionDuJour,
    StatutSession,
)
from insta_sender.scenario.schema import ReglesWarmup
from insta_sender.transport.modeles import FermerApplication
from insta_sender.transport.profils import CAPACITES_ALIREMOTE, MODELE_COUT_ALIREMOTE
from insta_sender.transport.rejeu import AppareilRejeu
from tests.test_ecran_reels import capture_synthetique
from tests.test_ouverture_fermeture import accueil_ios_synthetique

DEBUT = date(2026, 11, 2)
JOUR = DEBUT + timedelta(days=9)
FUSEAU = "Europe/Paris"


def _affectation(compte: str, telephone: str = "ph_test", rang: int = 0) -> Affectation:
    return Affectation(compte, telephone, f"pseudo{rang}", FUSEAU, DEBUT)


def _a(heure: int, jour: date = JOUR) -> datetime:
    zone = _affectation("x").zone
    return datetime(jour.year, jour.month, jour.day, heure, 5, tzinfo=zone)


@pytest.fixture
def depot(tmp_path: Path) -> DepotFichiers:
    return DepotFichiers(tmp_path / "comptes")


@pytest.fixture
def journees(tmp_path: Path) -> RegistreJournees:
    return RegistreJournees(tmp_path / "journees")


class PosteTue(PosteSimule):
    """Meurt net a la deuxieme session : la session reste `en_cours`, rien ne se ferme."""

    def __init__(self, horloge: HorlogeSimulee, journees: RegistreJournees) -> None:
        super().__init__(horloge)
        self._journees = journees
        self.seances = 0

    @contextmanager
    def seance(self, ouverte: JourneeOuverte, session: SessionDuJour) -> Iterator[None]:
        self.seances += 1
        if self.seances == 2:
            ouverte.journal.marquer(session.index, StatutSession.EN_COURS)
            self._journees.enregistrer(ouverte.journal)
            # SystemExit, pas Exception : l'organisateur ne doit pas l'avaler, comme
            # il n'a aucune chance d'avaler un SIGKILL.
            raise SystemExit("tue")
        with super().seance(ouverte, session) as executant:
            yield executant


def _tuer_en_pleine_session(
    regles: ReglesWarmup,
    depot: DepotFichiers,
    journees: RegistreJournees,
    affectation: Affectation,
    jour: date = JOUR,
) -> HorlogeSimulee:
    horloge = HorlogeSimulee(_a(0, jour))
    with pytest.raises(SystemExit):
        organiser_jour(
            regles, depot, journees, [affectation], PosteTue(horloge, journees), horloge
        )
    return horloge


def _journal_avec_medias(
    journees: RegistreJournees, compte: str, jour: date, retire: bool
) -> JournalJournee:
    journal = JournalJournee(compte, "ph_test", jour, 0, {})
    journal.sessions.append(SessionDuJour(0, "matin", 600.0, 20.0))
    journal.sessions[0].statut = StatutSession.EN_COURS
    journal.medias["0"] = {
        "source": "s1",
        "fichiers": ["a.jpg"],
        "references": ["ref-a"],
        "retire": retire,
        "echec": None,
    }
    journees.enregistrer(journal)
    return journal


def test_un_lancement_normal_ne_touche_pas_au_telephone(
    regles: ReglesWarmup, depot: DepotFichiers, journees: RegistreJournees
) -> None:
    horloge = HorlogeSimulee(_a(0))
    poste = PosteSimule(horloge)
    bilan = organiser_jour(regles, depot, journees, [_affectation("net")], poste, horloge)
    assert bilan.menage == []
    assert poste.remises_en_ordre == 0
    assert poste.retires == []


def test_tue_en_pleine_session_la_relance_ferme_instagram_et_reprend_la_journee(
    regles: ReglesWarmup, depot: DepotFichiers, journees: RegistreJournees
) -> None:
    affectation = _affectation("tue")
    horloge = _tuer_en_pleine_session(regles, depot, journees, affectation)

    reprise = HorlogeSimulee(horloge.maintenant())
    poste = PosteSimule(reprise)
    bilan = organiser_jour(regles, depot, journees, [affectation], poste, reprise)

    assert poste.remises_en_ordre == 1
    assert bilan.menage == [INSTAGRAM_FERME]
    journal = journees.charger("tue", JOUR)
    assert journal is not None and journal.close
    assert journal.sessions[0].statut == StatutSession.FAITE
    assert journal.sessions[1].statut == StatutSession.MANQUEE
    assert journal.sessions[1].detail == COUPEE
    # La journee reprend : les sessions d'apres la coupure se jouent.
    assert any(s.statut == StatutSession.FAITE for s in journal.sessions[2:])


def test_une_journee_passee_non_close_rend_ses_medias_et_ses_sessions_coupees(
    journees: RegistreJournees,
) -> None:
    veille = JOUR - timedelta(days=1)
    _journal_avec_medias(journees, "veille", veille, retire=False)

    poste = PosteSimule(HorlogeSimulee(_a(0)))
    lignes = faire_le_menage(journees, ["veille"], poste, JOUR)

    assert poste.retires == ["ref-a"]
    assert poste.remises_en_ordre == 1
    journal = journees.charger("veille", veille)
    assert journal is not None
    assert journal.medias["0"]["retire"] is True
    assert journal.sessions[0].statut == StatutSession.MANQUEE
    assert journal.sessions[0].detail == COUPEE
    assert lignes[-1] == INSTAGRAM_FERME
    assert any("1 media(s) retire(s)" in ligne for ligne in lignes)

    # Le menage est idempotent : relance, il ne trouve plus rien.
    poste_suivant = PosteSimule(HorlogeSimulee(_a(0)))
    assert faire_le_menage(journees, ["veille"], poste_suivant, JOUR) == []
    assert poste_suivant.retires == []
    assert poste_suivant.remises_en_ordre == 0


def test_les_medias_du_jour_restent_pour_les_publications_du_jour(
    journees: RegistreJournees,
) -> None:
    _journal_avec_medias(journees, "jour", JOUR, retire=False)
    poste = PosteSimule(HorlogeSimulee(_a(0)))
    lignes = faire_le_menage(journees, ["jour"], poste, JOUR)
    assert poste.retires == []
    # Une session du jour restee en cours : Instagram a pu rester ouvert. Le journal du
    # jour, lui, est laisse a `ouvrir_journee`, qui la marque coupee.
    assert lignes == [INSTAGRAM_FERME]
    journal = journees.charger("jour", JOUR)
    assert journal is not None and journal.sessions[0].statut == StatutSession.EN_COURS


def test_un_journal_illisible_est_signale_sans_bloquer_le_telephone(
    journees: RegistreJournees,
) -> None:
    chemin = journees.chemin("abime", JOUR - timedelta(days=1))
    chemin.parent.mkdir(parents=True)
    chemin.write_text("{pas du json", encoding="utf-8")
    poste = PosteSimule(HorlogeSimulee(_a(0)))
    lignes = faire_le_menage(journees, ["abime"], poste, JOUR)
    assert len(lignes) == 1 and "journal illisible" in lignes[0]
    assert poste.remises_en_ordre == 0


def test_trois_telephones_un_seul_tue_un_seul_remis_en_ordre(
    regles: ReglesWarmup, depot: DepotFichiers, journees: RegistreJournees
) -> None:
    affectations = [_affectation(f"c{n}", f"ph_{n}", n) for n in range(3)]
    horloge = _tuer_en_pleine_session(regles, depot, journees, affectations[1])

    for affectation in affectations:
        reprise = HorlogeSimulee(horloge.maintenant())
        poste = PosteSimule(reprise)
        bilan = organiser_jour(regles, depot, journees, [affectation], poste, reprise)
        attendu = 1 if affectation.compte == "c1" else 0
        assert poste.remises_en_ordre == attendu, affectation.compte
        journal = journees.charger(affectation.compte, JOUR)
        assert journal is not None and journal.close, affectation.compte
        assert not journal.a_statut(StatutSession.EN_COURS, StatutSession.PREVUE)
        assert bilan.arret is None


# -- le vrai poste, sur un appareil de rejeu -----------------------------------------


def _poste(*images: bytes) -> tuple[PosteAppareil, AppareilRejeu]:
    appareil = AppareilRejeu(
        "rejeu-01", CAPACITES_ALIREMOTE, MODELE_COUT_ALIREMOTE, images=list(images)
    )
    return PosteAppareil(appareil, config=None), appareil  # type: ignore[arg-type]


def test_le_poste_ferme_instagram_reste_ouvert_et_rend_le_telephone() -> None:
    poste, appareil = _poste(capture_synthetique().donnees, accueil_ios_synthetique().donnees)
    assert poste.remettre_en_ordre() is None
    assert appareil.primitives == [FermerApplication()]
    assert appareil.etiquette is None  # la session de controle est relachee


def test_le_poste_ne_ferme_rien_depuis_l_ecran_d_accueil() -> None:
    poste, appareil = _poste(accueil_ios_synthetique().donnees)
    assert poste.remettre_en_ordre() is None
    assert appareil.primitives == []
