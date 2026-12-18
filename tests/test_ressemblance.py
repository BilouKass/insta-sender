"""Les debuts de session proches entre comptes d'une meme niche (roadmap V1, D6m)."""

from __future__ import annotations

from datetime import date
from pathlib import Path

from insta_sender.configuration.parametres import Parametres
from insta_sender.interface import operations
from insta_sender.interface.operations import Contexte
from insta_sender.interface.operations.ressemblance import sessions_proches
from insta_sender.persistance.affectations import Affectation, RegistreAffectations
from insta_sender.persistance.depot import DepotFichiers
from insta_sender.persistance.journees import (
    FinSession,
    JournalJournee,
    RegistreJournees,
    SessionDuJour,
    StatutSession,
)

JOUR = date(2026, 12, 17)


def _compte(
    nom: str, debuts: list[str | None], niche: str | None = "campagne", fuseau: str = "UTC"
) -> tuple[Affectation, JournalJournee]:
    journal = JournalJournee(nom, f"ph_{nom}", JOUR, 5, {}, close=True)
    for rang, debut in enumerate(debuts):
        session = SessionDuJour(rang, "matin", 420.0, 8.0)
        if debut is not None:
            session.commencee_le = f"2026-12-17T{debut}:00+00:00"
            session.statut, session.fin = StatutSession.FAITE, FinSession.NORMALE
        journal.sessions.append(session)
    affectation = Affectation(nom, f"ph_{nom}", f"p.{nom}", fuseau, date(2026, 12, 1), niche)
    return affectation, journal


def test_deux_debuts_a_moins_de_25_minutes_sont_rendus_le_plus_serre_d_abord() -> None:
    proches = sessions_proches(
        [
            _compte("a", ["10:00", "18:00"]),
            _compte("b", ["10:20", "18:05"]),
            _compte("c", ["10:45"]),
        ]
    )
    assert [(p["comptes"], p["sessions"], p["ecart_min"]) for p in proches] == [
        (["a", "b"], [1, 1], 5.0),
        (["a", "b"], [0, 0], 20.0),
    ], "10:20 et 10:45 sont a 25 minutes juste : pas moins"


def test_ni_autre_niche_ni_sans_niche_ni_meme_compte_ni_session_pas_commencee() -> None:
    assert not sessions_proches(
        [
            _compte("a", ["10:00", "10:05"]),
            _compte("b", ["10:01"], niche="plage"),
            _compte("c", ["10:02"], niche=None),
            _compte("d", [None]),
        ]
    )


def test_le_rapport_de_flotte_le_montre_sans_en_faire_une_alerte(tmp_path: Path) -> None:
    parametres = Parametres(_env_file=None, dossier_donnees=tmp_path)  # type: ignore[call-arg]
    parametres.aliremote_cle = None
    contexte = Contexte(parametres, DepotFichiers(tmp_path / "comptes"))
    for affectation, journal in (_compte("a", ["10:00"]), _compte("b", ["10:12"])):
        RegistreAffectations(parametres.fichier_affectations).affecter(affectation)
        RegistreJournees(parametres.dossier_journees).enregistrer(journal)
    rapport = operations.rapport_flotte(contexte, JOUR, reseau=False)
    assert [p["ecart_min"] for p in rapport["sessions_proches"]] == [12.0]
    assert rapport["au_vert"], "une mesure, pas une alerte"
    assert any("a et b, 12.0 min" in ligne for ligne in rapport["resume"])
