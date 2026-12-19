"""L'organisateur d'un telephone, joue avec une horloge et un telephone simules.

Chantier du 2026-11-12 (sessions reelles par compte, etape B4).
"""

from __future__ import annotations

import json
import time
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, date, datetime, timedelta
from itertools import pairwise
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from insta_sender.compte.etat import nouvel_etat
from insta_sender.configuration.parametres import Parametres
from insta_sender.interface import cli
from insta_sender.orchestration.horloges import HorlogeSimulee
from insta_sender.orchestration.journee import JourneeOuverte
from insta_sender.orchestration.organisateur import (
    HEURE_PASSEE,
    PLAFOND_ATTEINT,
    TROP_D_ECHECS,
    CompteIndisponible,
    PosteSimule,
    ReglagesOrganisateur,
    organiser_jour,
    verifier_telephone,
)
from insta_sender.persistance.affectations import Affectation
from insta_sender.persistance.depot import DepotFichiers
from insta_sender.persistance.journees import (
    RegistreJournees,
    SessionDuJour,
    StatutSession,
)
from insta_sender.scenario.chargeur import charger_regles
from insta_sender.scenario.restriction import charger_regles_restreintes
from insta_sender.scenario.schema import ReglesWarmup
from insta_sender.session.parcours import preparer_journee

DEBUT = date(2026, 11, 2)
JOUR = DEBUT + timedelta(days=9)
TEL = "ph_test"
FUSEAU = "Europe/Paris"


def _affectation(compte: str, rang: int = 0) -> Affectation:
    return Affectation(compte, TEL, f"pseudo{rang}", FUSEAU, DEBUT)


def _a(heure: int, minute: int = 0, jour: date = JOUR) -> datetime:
    zone = _affectation("x").zone
    return datetime(jour.year, jour.month, jour.day, heure, minute, tzinfo=zone)


@pytest.fixture
def depot(tmp_path: Path) -> DepotFichiers:
    return DepotFichiers(tmp_path / "comptes")


@pytest.fixture
def journees(tmp_path: Path) -> RegistreJournees:
    return RegistreJournees(tmp_path / "journees")


class PosteTemoin(PosteSimule):
    """Le poste simule, qui note l'heure de debut et de fin de chaque session."""

    def __init__(self, horloge: HorlogeSimulee) -> None:
        super().__init__(horloge)
        self.horloge = horloge
        self.seances: list[tuple[str, int, datetime, datetime]] = []

    @contextmanager
    def seance(self, ouverte: JourneeOuverte, session: SessionDuJour) -> Iterator[None]:
        debut = self.horloge.maintenant()
        with super().seance(ouverte, session) as executant:
            yield executant
        fin = self.horloge.maintenant()
        self.seances.append((ouverte.journal.compte, session.index, debut, fin))


def test_une_journee_d_un_compte_se_joue_entiere(
    regles: ReglesWarmup, depot: DepotFichiers, journees: RegistreJournees
) -> None:
    horloge = HorlogeSimulee(_a(0, 5))
    poste = PosteTemoin(horloge)
    bilan = organiser_jour(regles, depot, journees, [_affectation("solo")], poste, horloge)

    journal = journees.charger("solo", JOUR)
    assert journal is not None and journal.close
    assert all(s.statut == StatutSession.FAITE for s in journal.sessions)
    assert bilan.faites == [f"solo:{s.index}" for s in journal.sessions]
    assert bilan.manquees == {}
    # Chaque session commence a son heure, pas avant.
    for compte, index, debut, _ in poste.seances:
        minute = debut.hour * 60 + debut.minute + debut.second / 60
        assert minute >= journal.session(index).debut_minutes - 1e-6, compte
    assert poste.comptes_prepares == ["solo"] * len(journal.sessions)
    etat = depot.charger("solo")
    assert etat is not None and etat.derniere_date == JOUR


def test_cinq_comptes_jouent_chacun_leur_tour(
    regles: ReglesWarmup, depot: DepotFichiers, journees: RegistreJournees
) -> None:
    horloge = HorlogeSimulee(_a(0, 5))
    poste = PosteTemoin(horloge)
    affectations = [_affectation(f"c{n}", n) for n in range(5)]
    bilan = organiser_jour(regles, depot, journees, affectations, poste, horloge)

    assert poste.seances, "aucune session jouee"
    for (_, _, _, fin), (_, _, debut, _) in pairwise(poste.seances):
        assert debut >= fin, "deux sessions se chevauchent sur le telephone"
    total = 0
    for affectation in affectations:
        journal = journees.charger(affectation.compte, JOUR)
        assert journal is not None and journal.close
        total += len(journal.sessions)
    assert len(bilan.faites) + len(bilan.manquees) == total


def test_le_plafond_de_credits_n_est_jamais_depasse(
    regles: ReglesWarmup, depot: DepotFichiers, journees: RegistreJournees
) -> None:
    horloge = HorlogeSimulee(_a(0, 5))
    poste = PosteSimule(horloge)
    affectations = [_affectation(f"c{n}", n) for n in range(3)]
    reglages = ReglagesOrganisateur(plafond_credits=2000.0)
    bilan = organiser_jour(regles, depot, journees, affectations, poste, horloge, reglages)

    assert poste.credits <= 2000.0
    assert any(raison.startswith(PLAFOND_ATTEINT) for raison in bilan.manquees.values())


def test_lance_tard_les_sessions_passees_sont_manquees(
    regles: ReglesWarmup, depot: DepotFichiers, journees: RegistreJournees
) -> None:
    horloge = HorlogeSimulee(_a(23, 55))
    poste = PosteSimule(horloge)
    bilan = organiser_jour(regles, depot, journees, [_affectation("tard")], poste, horloge)

    journal = journees.charger("tard", JOUR)
    assert journal is not None and journal.close
    assert bilan.faites == []
    assert all(s.statut == StatutSession.MANQUEE for s in journal.sessions)
    assert set(bilan.manquees.values()) == {HEURE_PASSEE}


def test_un_arret_en_pleine_session_se_reprend_au_lancement_suivant(
    regles: ReglesWarmup, depot: DepotFichiers, journees: RegistreJournees
) -> None:
    class PosteCoupe(PosteSimule):
        def __init__(self, horloge: HorlogeSimulee) -> None:
            super().__init__(horloge)
            self.seances = 0

        @contextmanager
        def seance(self, ouverte: JourneeOuverte, session: SessionDuJour) -> Iterator[None]:
            self.seances += 1
            if self.seances == 2:
                ouverte.journal.marquer(session.index, StatutSession.EN_COURS)
                journees.enregistrer(ouverte.journal)
                raise KeyboardInterrupt
            with super().seance(ouverte, session) as executant:
                yield executant

    horloge = HorlogeSimulee(_a(0, 5))
    coupe = [_affectation("coupe")]
    with pytest.raises(KeyboardInterrupt):
        organiser_jour(regles, depot, journees, coupe, PosteCoupe(horloge), horloge)
    journal = journees.charger("coupe", JOUR)
    assert journal is not None and not journal.close
    assert [s.statut for s in journal.sessions[:2]] == [
        StatutSession.FAITE,
        StatutSession.EN_COURS,
    ]

    reprise = HorlogeSimulee(horloge.maintenant())
    bilan = organiser_jour(regles, depot, journees, coupe, PosteSimule(reprise), reprise)
    journal = journees.charger("coupe", JOUR)
    assert journal is not None and journal.close
    assert journal.sessions[0].statut == StatutSession.FAITE
    assert journal.sessions[1].statut == StatutSession.MANQUEE
    assert "coupe:0" not in bilan.faites


def test_un_compte_indisponible_manque_sa_session_sans_arreter_le_telephone(
    regles: ReglesWarmup, depot: DepotFichiers, journees: RegistreJournees
) -> None:
    class PosteSansC1(PosteSimule):
        def preparer_compte(self, affectation: Affectation) -> None:
            if affectation.compte == "c1":
                raise CompteIndisponible("deconnecte")
            super().preparer_compte(affectation)

    horloge = HorlogeSimulee(_a(0, 5))
    affectations = [_affectation("c0", 0), _affectation("c1", 1)]
    bilan = organiser_jour(regles, depot, journees, affectations, PosteSansC1(horloge), horloge)
    assert any(f.startswith("c0:") for f in bilan.faites)
    assert not any(f.startswith("c1:") for f in bilan.faites)
    raisons_c1 = [r for cle, r in bilan.manquees.items() if cle.startswith("c1:")]
    assert raisons_c1 and any("deconnecte" in r for r in raisons_c1)
    assert bilan.arret is None


def test_trois_echecs_de_suite_arretent_le_telephone_pour_la_journee(
    regles: ReglesWarmup, depot: DepotFichiers, journees: RegistreJournees
) -> None:
    class PosteEnPanne(PosteSimule):
        @contextmanager
        def seance(self, ouverte: JourneeOuverte, session: SessionDuJour) -> Iterator[None]:
            raise RuntimeError("telephone injoignable")
            yield None  # pragma: no cover

    horloge = HorlogeSimulee(_a(0, 5))
    affectations = [_affectation(f"c{n}", n) for n in range(3)]
    bilan = organiser_jour(
        regles, depot, journees, affectations, PosteEnPanne(horloge), horloge
    )
    assert bilan.faites == []
    assert bilan.arret is not None and bilan.arret.startswith(TROP_D_ECHECS)
    assert TROP_D_ECHECS in bilan.manquees.values()
    for affectation in affectations:
        journal = journees.charger(affectation.compte, JOUR)
        assert journal is not None and journal.close


def test_un_telephone_vit_dans_un_seul_fuseau() -> None:
    new_york = Affectation("b", TEL, "b", "America/New_York", DEBUT)
    with pytest.raises(ValueError, match="fuseaux"):
        verifier_telephone([_affectation("a"), new_york])
    ailleurs = Affectation("b", "ph_autre", "b", FUSEAU, DEBUT)
    with pytest.raises(ValueError, match="plusieurs telephones"):
        verifier_telephone([_affectation("a"), ailleurs])
    with pytest.raises(ValueError, match="aucun compte"):
        verifier_telephone([])


def _commande(tmp_path: Path, *args: str) -> tuple[int, dict[str, Any]]:
    parametres = Parametres(_env_file=None, dossier_donnees=tmp_path)  # type: ignore[call-arg]

    def fabrique() -> cli.Contexte:
        return cli.Contexte(parametres, DepotFichiers(parametres.dossier_comptes))

    resultat = CliRunner().invoke(cli.application, list(args), obj=fabrique)
    return resultat.exit_code, json.loads(resultat.stdout)


def _affecter(tmp_path: Path, compte: str, pseudo: str) -> None:
    debut = (date.today() - timedelta(days=9)).isoformat()
    code, sortie = _commande(
        tmp_path,
        "affectation",
        "ajouter",
        compte,
        "--telephone",
        TEL,
        "--pseudo",
        pseudo,
        "--debut",
        debut,
    )
    assert code == 0, sortie


def test_a_blanc_la_commande_joue_la_journee_sans_rien_ecrire(tmp_path: Path) -> None:
    _affecter(tmp_path, "c1", "pseudo.un")
    code, sortie = _commande(
        tmp_path, "organiser", "--telephone", TEL, "--a-blanc", "--depuis", "00:05"
    )
    assert code == 0, sortie
    jour = sortie["donnees"]["jours"][0]
    assert sortie["donnees"]["mode"] == "a_blanc"
    assert jour["faites"] >= 1
    assert jour["comptes"]["c1"]["close"] is True
    assert {s["statut"] for s in jour["comptes"]["c1"]["sessions"]} == {StatutSession.FAITE}
    # Les vraies donnees n'ont pas bouge.
    assert not (tmp_path / "journees").exists()
    assert not (tmp_path / "comptes" / "c1.json").exists()


def test_en_reel_plusieurs_comptes_attendent_le_changement_de_compte(tmp_path: Path) -> None:
    _affecter(tmp_path, "c1", "pseudo.un")
    _affecter(tmp_path, "c2", "pseudo.deux")
    code, sortie = _commande(tmp_path, "organiser", "--telephone", TEL)
    assert code == 1
    assert sortie["erreurs"][0]["code"] == "non_ecrit"
    code, sortie = _commande(tmp_path, "organiser", "--telephone", "ph_inconnu", "--a-blanc")
    assert code == 1
    assert sortie["erreurs"][0]["code"] == "affectation.inconnue"


def test_l_horloge_acceleree_saute_les_attentes_sans_dormir() -> None:
    from insta_sender.orchestration.horloges import HorlogeAcceleree

    depart = _a(0, 5)
    horloge = HorlogeAcceleree(depart)
    avant = time.monotonic()
    horloge.attendre(3 * 3600)
    assert time.monotonic() - avant < 1.0
    ecart = (horloge.maintenant() - depart).total_seconds()
    assert 3 * 3600 <= ecart < 3 * 3600 + 5


def test_les_options_de_l_essai_accelere_se_verifient(tmp_path: Path) -> None:
    _affecter(tmp_path, "c1", "pseudo.un")
    code, sortie = _commande(
        tmp_path, "organiser", "--telephone", TEL, "--a-blanc", "--accelere"
    )
    assert code == 1 and sortie["erreurs"][0]["code"] == "argument"
    code, sortie = _commande(
        tmp_path, "organiser", "--telephone", TEL, "--accelere", "--jours", "2"
    )
    assert code == 1 and sortie["erreurs"][0]["code"] == "argument"
    code, sortie = _commande(tmp_path, "organiser", "--telephone", TEL, "--depuis", "08:00")
    assert code == 1 and sortie["erreurs"][0]["code"] == "argument"


def test_les_regles_restreintes_gardent_le_plan_du_jour(chemin_regles: Path) -> None:
    completes = charger_regles(chemin_regles)
    restreintes = charger_regles_restreintes(chemin_regles)
    for numero in (0, 4, 9, 20):
        jour = DEBUT + timedelta(days=numero)
        a = preparer_journee(completes, nouvel_etat(completes, "r"), numero, jour)
        b = preparer_journee(restreintes, nouvel_etat(restreintes, "r"), numero, jour)
        assert a.plan == b.plan
    for plan in restreintes.plans_journee.values():
        if plan.enchainement is not None:
            assert set(plan.enchainement.etat_initial) <= {
                "parcourir_reels",
                "parcourir_fil",
                "recherche_thematique",
                "consulter_messages",
            }
            assert "parcourir_reels" in plan.enchainement.etat_initial


def test_l_horloge_simulee_avance_meme_d_un_rien() -> None:
    # Le 2026-12-19, une session prevue a 960.000000003 minutes bouclait sans fin :
    # l'attente restante, sous la microseconde, s'arrondissait a zero.
    depart = datetime(2026, 11, 3, 16, 0, tzinfo=UTC)
    horloge = HorlogeSimulee(depart)
    horloge.attendre(1.8e-7)
    assert horloge.maintenant() > depart
    horloge.attendre(0.0)
    assert horloge.maintenant() == depart + timedelta(microseconds=1)
