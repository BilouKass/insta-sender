"""Le rapport de flotte : la journee d'hier, compte par compte, et ce qui n'est pas au vert.

Le rapport lit les journaux de journee, le depot et les captures d'echec, puis, s'il
y a une cle ALI, les credits du jour et le suivi Instagram (ici, le faux serveur).
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest
from pydantic import SecretStr

from insta_sender.configuration.parametres import Parametres
from insta_sender.interface import operations
from insta_sender.interface.operations import Contexte
from insta_sender.persistance.affectations import Affectation, RegistreAffectations
from insta_sender.persistance.depot import DepotFichiers
from insta_sender.persistance.journees import JournalJournee, RegistreJournees, StatutSession
from insta_sender.scenario.plan_journee import SessionPlanifiee
from insta_sender.transport import aliremote
from insta_sender.transport.aliremote import depuis_options
from insta_sender.transport.aliremote.client import URL_DEFAUT
from tests.aliremote_simule import CLE, ServeurAli, TelephoneSimule

JOUR = date(2026, 11, 30)
TEL = "ph_rapport"


@pytest.fixture
def contexte(tmp_path: Path) -> Contexte:
    parametres = Parametres(_env_file=None, dossier_donnees=tmp_path)  # type: ignore[call-arg]
    parametres.aliremote_cle = None
    contexte = Contexte(parametres, DepotFichiers(tmp_path / "comptes"))
    RegistreAffectations(parametres.fichier_affectations).affecter(
        Affectation("ava_1", TEL, "ava.un", "America/Chicago", date(2026, 10, 24))
    )
    return contexte


def _journee(contexte: Contexte, close: bool = True) -> JournalJournee:
    sessions = [SessionPlanifiee(i, "matin", 420.0 + 180 * i, 8.0) for i in range(3)]
    journal = JournalJournee.depuis_plan("ava_1", TEL, JOUR, 37, {}, sessions)
    journal.marquer(0, "en_cours")
    journal.marquer(0, StatutSession.FAITE, "40 actions faites")
    journal.session(0).duree_jouee_minutes = 8.4
    journal.session(0).emises = [0]
    journal.marquer(1, StatutSession.MANQUEE, "plafond de credits du jour atteint (5900 + 900)")
    journal.marquer(2, "en_cours")
    journal.marquer(2, StatutSession.FAITE, "31 actions faites")
    journal.session(2).duree_jouee_minutes = 7.1
    journal.medias = {
        "0": {"source": "ava/post/03", "fichiers": ["a.jpg"], "references": ["r1"],
              "retire": True, "echec": None},
        "1": {"source": "ava/story_modele/01", "fichiers": ["b.jpg"], "references": ["r2"],
              "retire": False, "echec": None},
    }  # fmt: skip
    journal.close = close
    RegistreJournees(contexte.parametres.dossier_journees).enregistrer(journal)
    return journal


def test_une_journee_se_resume_et_ses_problemes_sont_des_alertes(contexte: Contexte) -> None:
    _journee(contexte)
    echecs = contexte.parametres.dossier_donnees / "echecs" / TEL / JOUR.isoformat() / "ava_1"
    echecs.mkdir(parents=True)
    for rang in range(7):
        (echecs / f"{rang}.jpg").write_bytes(b"x")
        (echecs / f"{rang}_avant.jpg").write_bytes(b"x")  # le contexte, pas un echec
    rapport = operations.rapport_flotte(contexte, JOUR, reseau=False)
    (compte,) = rapport["comptes"]
    assert compte["jour_protocole"] == 37
    assert compte["sessions"] == {"prevues": 3, "faites": 2, "manquees": 1, "a_venir": 0}
    assert compte["minutes_jouees"] == 15.5
    assert compte["publications_emises"] == 1
    assert compte["captures_d_echec"] == 7
    alertes = " | ".join(rapport["alertes"])
    assert "session 1 manquee (plafond de credits du jour atteint" in alertes
    assert "publication 1, media reste sur le telephone" in alertes
    assert "7 captures d'echec" in alertes
    assert not rapport["au_vert"]
    assert rapport["resume"][1].startswith("- ava_1 (J37) : 2/3 sessions, 15.5 min")


def test_un_compte_sans_journee_ce_jour_la_est_une_alerte(contexte: Contexte) -> None:
    rapport = operations.rapport_flotte(contexte, JOUR, reseau=False)
    assert rapport["comptes"][0]["journee"] == "aucune"
    assert rapport["alertes"] == ["ava_1 : aucune journee le 2026-11-30"]


def test_une_journee_propre_est_au_vert(contexte: Contexte) -> None:
    journal = _journee(contexte)
    journal.sessions[1].statut = StatutSession.FAITE
    journal.medias["1"]["retire"] = True
    RegistreJournees(contexte.parametres.dossier_journees).enregistrer(journal)
    rapport = operations.rapport_flotte(contexte, JOUR, reseau=False)
    assert rapport["au_vert"] and rapport["resume"][-1] == "Tout est au vert."


def test_les_credits_et_les_abonnes_viennent_d_ali(
    contexte: Contexte, monkeypatch: pytest.MonkeyPatch
) -> None:
    _journee(contexte)
    serveur = ServeurAli(telephones={TEL: TelephoneSimule(TEL, "1953")})
    serveur.credits_autres_cles = 30_000  # l'agence a deborde son forfait
    serveur.comptes_instagram = [
        {"id": "x", "username": "ava.un", "status": "active", "tracking": True,
         "followers": 254, "followers_change": -3, "posts": 7, "views": 11265,
         "new_views": 24, "device": {"id": TEL}, "last_refreshed_at": "2026-11-30T11:00:00Z"}
    ]  # fmt: skip
    monkeypatch.setattr(
        aliremote,
        "depuis_options",
        lambda **_: depuis_options(cle=CLE, url=URL_DEFAUT, transport=serveur.transport()),
    )
    contexte.parametres.aliremote_cle = SecretStr(CLE)
    rapport = operations.rapport_flotte(contexte, JOUR)
    assert rapport["erreurs"] == []
    assert rapport["instagram"]["ava_1"]["abonnes"] == 254
    assert rapport["agence"]["forfait_inclus"] == 6_000 + 2_500
    alertes = " | ".join(rapport["alertes"])
    assert "ava_1 : -3 abonnes en 24 h" in alertes
    assert "au-dela du forfait" in alertes
    assert "254 abonnes (-3)" in rapport["resume"][1]


def test_une_panne_d_ali_ne_fait_pas_tomber_le_rapport(
    contexte: Contexte, monkeypatch: pytest.MonkeyPatch
) -> None:
    _journee(contexte)
    serveur = ServeurAli(telephones={TEL: TelephoneSimule(TEL, "1953")})
    monkeypatch.setattr(
        aliremote,
        "depuis_options",
        lambda **_: depuis_options(
            cle="mauvaise", url=URL_DEFAUT, transport=serveur.transport()
        ),
    )
    contexte.parametres.aliremote_cle = SecretStr("mauvaise")
    rapport = operations.rapport_flotte(contexte, JOUR)
    assert rapport["erreurs"] and rapport["comptes"][0]["sessions"]["faites"] == 2
