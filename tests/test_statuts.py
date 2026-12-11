"""Le statut des comptes : phase calculee, sante observee, verification par ALI (2026-12-11).

La phase (`non_demarre`, `warmup`, `daily`) vient du calendrier de l'affectation et du
programme des regles. La sante (`inconnue`, `ok`, `flagge`, `deconnecte`) vient de la
verification d'ALI ou d'une session interrompue par un compte en difficulte ; une sante
grave gele le compte et ne se leve qu'avec la quarantaine.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from typer.testing import CliRunner

from insta_sender.configuration.parametres import Parametres
from insta_sender.interface import appareils, cli
from insta_sender.interface.api import ConfigurationApi, creer_application
from insta_sender.interface.operations import Contexte, ErreurOperation, quarantaines
from insta_sender.interface.operations import statuts as op
from insta_sender.orchestration.incidents import SuiviIncidents
from insta_sender.persistance.affectations import Affectation, RegistreAffectations
from insta_sender.persistance.depot import DepotFichiers
from insta_sender.persistance.incidents import RegistreIncidents
from insta_sender.persistance.journees import FinSession, SessionDuJour
from insta_sender.persistance.statuts import DossierStatut, RegistreStatuts, Sante, SourceSante
from insta_sender.scenario.programme import resoudre_programme
from insta_sender.scenario.schema import ReglesWarmup
from insta_sender.transport.suivi import CompteSuivi

DEBUT = date(2026, 11, 2)
TEL = "ph_test"


def _a_midi(jour: date) -> datetime:
    return datetime(jour.year, jour.month, jour.day, 12, 0, tzinfo=UTC)


def _lu(
    statut: str, pseudo: str = "pseudo0", lu_le: str = "2026-11-08T04:00:00Z"
) -> CompteSuivi:
    return CompteSuivi(
        identifiant="ig-1",
        pseudo=pseudo,
        statut=statut,
        suivi=True,
        abonnes=120,
        variation_abonnes=3,
        publications=4,
        vues=5000,
        nouvelles_vues=250,
        appareil=TEL,
        lu_le=lu_le,
    )


class _Suivi:
    def __init__(self, *lus: CompteSuivi) -> None:
        self.lus = list(lus)

    def comptes(self, fenetre: str = "7d") -> list[CompteSuivi]:
        assert fenetre == "24h"
        return list(self.lus)


class _Plateforme:
    def __init__(self) -> None:
        self.fermee = False

    def fermer(self) -> None:
        self.fermee = True


def _ouvrir(*lus: CompteSuivi, plateforme: _Plateforme | None = None) -> op.OuvrirSuivi:
    """Le suivi d'ALI remplace par une lecture fixe ; la plateforme, une fausse."""

    def ouvrir(_contexte: Contexte) -> tuple[Any, Any]:
        return plateforme or _Plateforme(), _Suivi(*lus)

    return ouvrir


@pytest.fixture
def contexte(tmp_path: Path) -> Contexte:
    parametres = Parametres(_env_file=None, dossier_donnees=tmp_path / "donnees")  # type: ignore[call-arg]
    parametres.aliremote_cle = None
    contexte = Contexte(parametres, DepotFichiers(parametres.dossier_comptes))
    RegistreAffectations(parametres.fichier_affectations).affecter(
        Affectation("c0", TEL, "pseudo0", "Europe/Paris", DEBUT)
    )
    return contexte


def _verifier(contexte: Contexte, jour: date, *lus: CompteSuivi) -> op.VerificationRendue:
    return op.verifier_statuts(contexte, ouvrir=_ouvrir(*lus), maintenant=_a_midi(jour))


def _quarantaine(contexte: Contexte) -> object:
    return RegistreIncidents(contexte.parametres.dossier_incidents).quarantaine("c0")


# -- la phase ------------------------------------------------------------------------


def test_la_phase_suit_le_programme_des_regles(regles: ReglesWarmup) -> None:
    jours = frozenset(resoudre_programme(regles))
    assert max(jours) == 11
    assert op.phase_du_jour(-1, jours) == "non_demarre"
    assert op.phase_du_jour(0, jours) == "warmup"
    assert op.phase_du_jour(11, jours) == "warmup"
    assert op.phase_du_jour(12, jours) == "daily"


def test_le_statut_d_un_compte_sain_est_sa_phase(contexte: Contexte) -> None:
    avant = op.statut_compte(contexte, "c0", _a_midi(DEBUT - timedelta(days=1)))
    assert (avant["statut"], avant["jour_protocole"]) == ("non_demarre", -1)
    pendant = op.statut_compte(contexte, "c0", _a_midi(DEBUT + timedelta(days=5)))
    assert (pendant["statut"], pendant["phase"], pendant["jour_protocole"]) == (
        "warmup",
        "warmup",
        5,
    )
    assert pendant["sante"] == "inconnue" and pendant["verification"] is None
    (apres,) = op.lister_statuts(contexte, _a_midi(DEBUT + timedelta(days=12)))
    assert apres["statut"] == "daily" and apres["quarantaine"] is False


def test_un_compte_non_affecte_est_inconnu(contexte: Contexte) -> None:
    with pytest.raises(ErreurOperation) as statut:
        op.statut_compte(contexte, "personne")
    assert statut.value.code == "compte.inconnu"
    with pytest.raises(ErreurOperation) as verification:
        op.verifier_statuts(contexte, "personne", ouvrir=_ouvrir())
    assert verification.value.code == "compte.inconnu"


# -- la verification par ALI ---------------------------------------------------------


def test_ali_actif_rend_le_compte_ok_et_garde_ses_chiffres(contexte: Contexte) -> None:
    rendu = _verifier(contexte, DEBUT + timedelta(days=3), _lu("active"))
    assert rendu["changements"] == [{"compte": "c0", "avant": "inconnue", "apres": "ok"}]
    (ligne,) = rendu["comptes"]
    assert ligne["sante"] == "ok" and ligne["source"] == "verification"
    assert ligne["statut"] == "warmup"
    verification = ligne["verification"]
    assert verification is not None
    assert verification["statut_ali"] == "active" and verification["vues"] == 5000
    assert verification["nouvelles_vues_24h"] == 250 and verification["abonnes"] == 120
    audit = contexte.parametres.fichier_audit.read_text(encoding="utf-8")
    assert "compte.verification" in audit
    # Une seconde verification ne change rien et ne le dit pas.
    assert _verifier(contexte, DEBUT + timedelta(days=4), _lu("active"))["changements"] == []


def test_deux_jours_indisponible_deconnectent_et_gelent_le_compte(contexte: Contexte) -> None:
    jour = DEBUT + timedelta(days=13)
    assert _verifier(contexte, jour, _lu("unavailable"))["changements"] == []
    # La meme journee, une verification de plus ne compte pas : une lecture en retard.
    assert _verifier(contexte, jour, _lu("unavailable"))["changements"] == []
    assert _quarantaine(contexte) is None

    rendu = _verifier(contexte, jour + timedelta(days=1), _lu("unavailable"))
    assert rendu["changements"] == [
        {"compte": "c0", "avant": "inconnue", "apres": "deconnecte"}
    ]
    (ligne,) = rendu["comptes"]
    assert ligne["statut"] == "deconnecte" and ligne["phase"] == "daily"
    assert ligne["quarantaine"] is True
    assert "ALI ne voit plus @pseudo0" in (ligne["raison_quarantaine"] or "")
    dossier = RegistreIncidents(contexte.parametres.dossier_incidents).charger("c0")
    assert dossier.quarantaine is not None and dossier.quarantaine.par == "verification"


def test_un_jour_actif_entre_deux_remet_le_compte_a_zero(contexte: Contexte) -> None:
    jour = DEBUT + timedelta(days=13)
    _verifier(contexte, jour, _lu("unavailable"))
    _verifier(contexte, jour + timedelta(days=1), _lu("active"))
    rendu = _verifier(contexte, jour + timedelta(days=2), _lu("unavailable"))
    assert rendu["comptes"][0]["sante"] == "ok" and _quarantaine(contexte) is None


def test_une_sante_grave_ne_se_leve_qu_avec_la_quarantaine(contexte: Contexte) -> None:
    jour = DEBUT + timedelta(days=13)
    _verifier(contexte, jour, _lu("unavailable"))
    _verifier(contexte, jour + timedelta(days=1), _lu("unavailable"))
    # ALI revoit le compte : il reste deconnecte et gele tant qu'une personne n'a pas leve.
    rendu = _verifier(contexte, jour + timedelta(days=2), _lu("active"))
    assert rendu["comptes"][0]["statut"] == "deconnecte" and _quarantaine(contexte)

    quarantaines.lever_quarantaine(contexte, "c0", "reconnecte a la main", par="baptiste")
    ligne = op.statut_compte(contexte, "c0", _a_midi(jour + timedelta(days=2)))
    assert ligne["sante"] == "inconnue" and ligne["source"] == "levee"
    assert ligne["statut"] == "daily" and ligne["quarantaine"] is False
    assert "baptiste" in ligne["detail"]
    rendu = _verifier(contexte, jour + timedelta(days=3), _lu("active"))
    assert rendu["comptes"][0]["sante"] == "ok"


def test_en_attente_ou_non_suivi_la_sante_ne_bouge_pas(contexte: Contexte) -> None:
    jour = DEBUT + timedelta(days=2)
    rendu = _verifier(contexte, jour, _lu("pending"))
    assert rendu["changements"] == [] and rendu["non_suivis"] == []
    assert rendu["comptes"][0]["sante"] == "inconnue"
    rendu = _verifier(contexte, jour, _lu("active", pseudo="autre"))
    assert rendu["non_suivis"] == ["c0"] and rendu["changements"] == []
    verification = rendu["comptes"][0]["verification"]
    assert verification is not None and verification["suivi_ali"] is False


def test_la_plateforme_est_fermee_apres_la_lecture(contexte: Contexte) -> None:
    plateforme = _Plateforme()
    op.verifier_statuts(contexte, ouvrir=_ouvrir(_lu("active"), plateforme=plateforme))
    assert plateforme.fermee


# -- la session : un compte en difficulte est flagge --------------------------------


def test_une_session_d_un_compte_en_difficulte_le_flagge(contexte: Contexte) -> None:
    suivi = SuiviIncidents.dans(contexte.parametres.dossier_incidents)
    session = SessionDuJour(0, "matin", 420.0, 8.0)
    session.fin = FinSession.INTERROMPUE_COMPTE
    session.detail = "fenetre Confirm it's you"
    assert suivi.noter("c0", DEBUT + timedelta(days=4), session) is not None

    ligne = op.statut_compte(contexte, "c0", _a_midi(DEBUT + timedelta(days=4)))
    assert (ligne["statut"], ligne["sante"], ligne["source"]) == ("flagge", "flagge", "session")
    assert ligne["quarantaine"] is True and ligne["phase"] == "warmup"
    # ALI ne voit pas une fenetre de verification : il ne l'efface pas.
    rendu = _verifier(contexte, DEBUT + timedelta(days=5), _lu("active"))
    assert rendu["comptes"][0]["statut"] == "flagge" and rendu["changements"] == []


def test_un_ecran_sans_issue_ne_flagge_pas(contexte: Contexte) -> None:
    suivi = SuiviIncidents.dans(contexte.parametres.dossier_incidents)
    session = SessionDuJour(0, "matin", 420.0, 8.0)
    session.fin = FinSession.INTERROMPUE_ECRAN
    suivi.noter("c0", DEBUT, session)
    assert op.statut_compte(contexte, "c0", _a_midi(DEBUT))["sante"] == "inconnue"


# -- le registre ---------------------------------------------------------------------


def test_le_dossier_se_relit_et_refuse_un_nom_qui_sortirait(tmp_path: Path) -> None:
    registre = RegistreStatuts(tmp_path / "statuts")
    dossier = registre.noter_sante("c0", Sante.FLAGGE, SourceSante.SESSION, "x")
    assert registre.charger("c0") == dossier
    assert DossierStatut.depuis_dict(dossier.vers_dict()) == dossier
    assert registre.comptes() == ["c0"]
    with pytest.raises(ValueError):
        registre.chemin("../c0")


# -- l'API et la ligne de commande ---------------------------------------------------


def test_l_api_liste_montre_et_verifie(
    contexte: Contexte, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    configuration = ConfigurationApi(mode="local", fichier_env=tmp_path / ".env")
    client = TestClient(
        creer_application(lambda: contexte, configuration), base_url="http://localhost"
    )
    (ligne,) = client.get("/flotte/statuts").json()["donnees"]
    assert ligne["compte"] == "c0" and ligne["statut"] == "daily"
    assert client.get("/comptes/c0/statut").json()["donnees"]["sante"] == "inconnue"
    assert client.get("/comptes/personne/statut").status_code == 404

    # Sans cle ALI, la verification le dit.
    reponse = client.post("/flotte/statuts/verification", json={})
    assert reponse.status_code == 400, reponse.text

    monkeypatch.setattr(appareils, "ouvrir_suivi_instagram", _ouvrir(_lu("active")))
    reponse = client.post("/flotte/statuts/verification", json={"compte": "c0"})
    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["donnees"]["changements"][0]["apres"] == "ok"


def test_la_ligne_de_commande_liste_montre_et_verifie(
    contexte: Contexte, monkeypatch: pytest.MonkeyPatch
) -> None:
    runner = CliRunner()

    def lancer(*args: str) -> int:
        return runner.invoke(cli.application, list(args), obj=lambda: contexte).exit_code

    assert lancer("compte", "statut", "lister") == 0
    assert lancer("compte", "statut", "voir", "c0") == 0
    monkeypatch.setattr(appareils, "ouvrir_suivi_instagram", _ouvrir(_lu("active")))
    assert lancer("compte", "statut", "verifier") == 0
    assert RegistreStatuts(contexte.parametres.dossier_statuts).charger("c0").sante is Sante.OK
