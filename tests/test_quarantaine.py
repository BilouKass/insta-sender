"""Les incidents de session et la quarantaine des comptes (roadmap V1, D7, 2026-12-10).

Definition d'un incident (`orchestration/incidents.py`) : un ecran sans issue apres le
geste de retour, ou un compte en difficulte. Trois incidents de suite, d'une journee sur
l'autre, mettent le compte en quarantaine ; un compte en difficulte, tout de suite. Le
reste (canal, temps, panne de la plateforme, session non jouee) n'en est pas.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from typer.testing import CliRunner

from insta_sender.action.executant import (
    DemandeAction,
    NatureInterruption,
    ResultatAction,
    SessionInterrompue,
)
from insta_sender.configuration.parametres import Parametres
from insta_sender.interface import cli, operations
from insta_sender.interface.api import ConfigurationApi, creer_application
from insta_sender.interface.operations import Contexte, ErreurOperation
from insta_sender.interface.operations import quarantaines as op
from insta_sender.orchestration.horloges import HorlogeSimulee
from insta_sender.orchestration.incidents import (
    EN_QUARANTAINE,
    PAR_ORGANISATEUR,
    est_incident,
    fin_de_session,
    noter_fin,
)
from insta_sender.orchestration.journee import JourneeOuverte
from insta_sender.orchestration.organisateur import (
    PosteSimule,
    ReglagesOrganisateur,
    organiser_jour,
)
from insta_sender.persistance.affectations import Affectation, RegistreAffectations
from insta_sender.persistance.depot import DepotFichiers
from insta_sender.persistance.incidents import RegistreIncidents
from insta_sender.persistance.journees import (
    FinSession,
    JournalJournee,
    RegistreJournees,
    SessionDuJour,
    StatutSession,
)
from insta_sender.scenario.schema import ReglesWarmup

DEBUT = date(2026, 11, 2)
JOUR = DEBUT + timedelta(days=9)
TEL = "ph_test"
FUSEAU = "Europe/Paris"


def _affectation(compte: str = "c0") -> Affectation:
    return Affectation(compte, TEL, "pseudo0", FUSEAU, DEBUT)


def _a(heure: int, jour: date = JOUR) -> datetime:
    zone = _affectation().zone
    return datetime(jour.year, jour.month, jour.day, heure, 5, tzinfo=zone)


@pytest.fixture
def registre(tmp_path: Path) -> RegistreIncidents:
    return RegistreIncidents(tmp_path / "incidents")


# -- la definition et le compteur --------------------------------------------------


def test_seuls_l_ecran_sans_issue_et_le_compte_en_difficulte_sont_des_incidents() -> None:
    incidents = {fin for fin in FinSession if est_incident(fin)}
    assert incidents == {FinSession.INTERROMPUE_ECRAN, FinSession.INTERROMPUE_COMPTE}
    assert fin_de_session(None) is FinSession.NORMALE
    for nature in NatureInterruption:
        assert fin_de_session(nature).value == f"interrompue_{nature.value}"


def test_trois_incidents_de_suite_mettent_en_quarantaine(registre: RegistreIncidents) -> None:
    ecran = FinSession.INTERROMPUE_ECRAN
    assert noter_fin(registre, "c0", JOUR, 0, ecran, "bloque") is None
    # D'une journee sur l'autre : le compteur ne repart pas a minuit.
    assert noter_fin(registre, "c0", JOUR + timedelta(days=1), 0, ecran, "bloque") is None
    quarantaine = noter_fin(registre, "c0", JOUR + timedelta(days=1), 1, ecran, "encore")
    assert quarantaine is not None and quarantaine.par == PAR_ORGANISATEUR
    assert "3 incidents de suite" in quarantaine.raison
    dossier = registre.charger("c0")
    assert dossier.incidents_de_suite == 3
    assert len(dossier.derniers_incidents()) == 3


def test_une_session_normale_remet_le_compteur_a_zero(registre: RegistreIncidents) -> None:
    ecran = FinSession.INTERROMPUE_ECRAN
    noter_fin(registre, "c0", JOUR, 0, ecran, "bloque")
    noter_fin(registre, "c0", JOUR, 1, ecran, "bloque")
    noter_fin(registre, "c0", JOUR, 2, FinSession.NORMALE, "40 actions faites")
    assert noter_fin(registre, "c0", JOUR, 3, ecran, "bloque") is None
    assert registre.charger("c0").incidents_de_suite == 1


def test_canal_temps_panne_et_non_jouee_ne_comptent_pas(registre: RegistreIncidents) -> None:
    neutres = (
        FinSession.INTERROMPUE_CANAL,
        FinSession.INTERROMPUE_TEMPS,
        FinSession.INTERROMPUE_LIMITE,
        FinSession.PANNE,
        FinSession.NON_JOUEE,
        FinSession.COUPEE,
    )
    noter_fin(registre, "c0", JOUR, 0, FinSession.INTERROMPUE_ECRAN, "bloque")
    for rang, fin in enumerate(neutres * 3, start=1):
        assert noter_fin(registre, "c0", JOUR, rang, fin, "pas le compte") is None
    # Ni remis a zero, ni augmente.
    assert registre.charger("c0").incidents_de_suite == 1


def test_un_compte_en_difficulte_est_mis_en_quarantaine_tout_de_suite(
    registre: RegistreIncidents,
) -> None:
    quarantaine = noter_fin(
        registre, "c0", JOUR, 0, FinSession.INTERROMPUE_COMPTE, "verification demandee"
    )
    assert quarantaine is not None and quarantaine.raison.startswith("compte en difficulte")


def test_lever_remet_le_compteur_a_zero_et_garde_la_trace(registre: RegistreIncidents) -> None:
    for rang in range(3):
        noter_fin(registre, "c0", JOUR, rang, FinSession.INTERROMPUE_ECRAN, "bloque")
    dossier = registre.lever("c0", "ecran releve, corrige", "baptiste")
    assert dossier.quarantaine is None and dossier.incidents_de_suite == 0
    assert [e["type"] for e in dossier.historique][-2:] == ["quarantaine", "levee"]


def test_un_nom_qui_sortirait_du_dossier_est_refuse(registre: RegistreIncidents) -> None:
    for nom in ("../x", "a/b", ".cache", ""):
        with pytest.raises(ValueError):
            registre.chemin(nom)


def test_un_journal_d_avant_d7_se_relit_sans_fin(tmp_path: Path) -> None:
    journees = RegistreJournees(tmp_path)
    journal = JournalJournee("c0", TEL, JOUR, 9, {})
    journal.sessions.append(SessionDuJour(0, "matin", 420.0, 8.0))
    donnees = journal.vers_dict()
    del donnees["sessions"][0]["fin"]
    relu = JournalJournee.depuis_dict(donnees)
    assert relu.sessions[0].fin is None
    journees.enregistrer(relu)
    assert journees.charger("c0", JOUR) is not None


# -- dans l'organisateur -----------------------------------------------------------


class ExecutantBloque:
    """Un executant qui tombe sur un ecran sans issue des la premiere action."""

    def __init__(self, nature: NatureInterruption = NatureInterruption.ECRAN) -> None:
        self.nature = nature

    def executer(self, demande: DemandeAction) -> ResultatAction:
        raise SessionInterrompue("ecran inattendu : pas sur les Reels", nature=self.nature)

    def attendre(self, secondes: float) -> float:
        return secondes


class PosteBloque(PosteSimule):
    """Le poste simule ; ses `bloquees` premieres seances tombent sur un ecran sans issue."""

    def __init__(
        self,
        horloge: HorlogeSimulee,
        bloquees: int,
        nature: NatureInterruption = NatureInterruption.ECRAN,
    ) -> None:
        super().__init__(horloge)
        self.bloquees = bloquees
        self.nature = nature
        self.seances = 0

    @contextmanager
    def seance(  # type: ignore[override]
        self, ouverte: JourneeOuverte, session: SessionDuJour
    ) -> Iterator[ExecutantBloque | None]:
        self.seances += 1
        if self.seances <= self.bloquees:
            yield ExecutantBloque(self.nature)
            return
        with super().seance(ouverte, session) as executant:
            yield executant


def _organiser(
    regles: ReglesWarmup,
    tmp_path: Path,
    **options: object,
) -> tuple[PosteBloque, RegistreJournees, RegistreIncidents]:
    horloge = HorlogeSimulee(_a(0))
    poste = PosteBloque(horloge, **options)  # type: ignore[arg-type]
    journees = RegistreJournees(tmp_path / "journees")
    incidents = RegistreIncidents(tmp_path / "incidents")
    organiser_jour(
        regles,
        DepotFichiers(tmp_path / "comptes"),
        journees,
        [_affectation()],
        poste,
        horloge,
        ReglagesOrganisateur(dossier_incidents=incidents.dossier),
    )
    return poste, journees, incidents


def test_trois_sessions_sans_issue_gelent_le_compte_et_la_suite_ne_coute_rien(
    regles: ReglesWarmup, tmp_path: Path
) -> None:
    poste, journees, incidents = _organiser(regles, tmp_path, bloquees=3)
    journal = journees.charger("c0", JOUR)
    assert journal is not None and journal.close
    assert len(journal.sessions) > 3, "il faut des sessions apres le gel pour le verifier"
    premieres, suivantes = journal.sessions[:3], journal.sessions[3:]
    for session in premieres:
        # Les actions ont eu lieu : la session reste faite, sa fin dit l'incident.
        assert session.statut == StatutSession.FAITE
        assert session.fin is FinSession.INTERROMPUE_ECRAN
    for session in suivantes:
        assert session.statut == StatutSession.MANQUEE
        assert session.fin is FinSession.QUARANTAINE
        assert session.detail.startswith(EN_QUARANTAINE)
    assert poste.seances == 3  # aucune seance, donc aucun credit, une fois gele
    assert incidents.quarantaine("c0") is not None


def test_des_interruptions_du_canal_ne_gelent_pas(regles: ReglesWarmup, tmp_path: Path) -> None:
    _, journees, incidents = _organiser(
        regles, tmp_path, bloquees=3, nature=NatureInterruption.CANAL
    )
    journal = journees.charger("c0", JOUR)
    assert journal is not None
    assert [s.fin for s in journal.sessions[:3]] == [FinSession.INTERROMPUE_CANAL] * 3
    assert all(s.statut == StatutSession.FAITE for s in journal.sessions)
    assert incidents.quarantaine("c0") is None


def test_un_compte_gele_a_la_main_ne_joue_plus_puis_repart_une_fois_leve(
    regles: ReglesWarmup, tmp_path: Path
) -> None:
    incidents = RegistreIncidents(tmp_path / "incidents")
    incidents.mettre_en_quarantaine("c0", "un ecran vu en direct", "baptiste")
    poste, journees, _ = _organiser(regles, tmp_path, bloquees=0)
    journal = journees.charger("c0", JOUR)
    assert journal is not None
    assert all(s.fin is FinSession.QUARANTAINE for s in journal.sessions)
    assert poste.seances == 0

    incidents.lever("c0", "verifie", "baptiste")
    lendemain = JOUR + timedelta(days=1)
    horloge = HorlogeSimulee(_a(0, lendemain))
    poste = PosteBloque(horloge, bloquees=0)
    organiser_jour(
        regles,
        DepotFichiers(tmp_path / "comptes"),
        journees,
        [_affectation()],
        poste,
        horloge,
        ReglagesOrganisateur(dossier_incidents=incidents.dossier),
    )
    journal = journees.charger("c0", lendemain)
    assert journal is not None
    assert all(s.fin is FinSession.NORMALE for s in journal.sessions)
    assert poste.seances == len(journal.sessions)


def test_un_registre_illisible_ne_laisse_pas_jouer(
    regles: ReglesWarmup, tmp_path: Path
) -> None:
    chemin = RegistreIncidents(tmp_path / "incidents").chemin("c0")
    chemin.parent.mkdir(parents=True)
    chemin.write_text("{abime", encoding="utf-8")
    poste, journees, _ = _organiser(regles, tmp_path, bloquees=0)
    journal = journees.charger("c0", JOUR)
    assert journal is not None
    assert all("registre des incidents illisible" in s.detail for s in journal.sessions)
    assert poste.seances == 0


# -- la ligne de commande, l'API et le rapport ---------------------------------------


@pytest.fixture
def contexte(tmp_path: Path) -> Contexte:
    parametres = Parametres(_env_file=None, dossier_donnees=tmp_path / "donnees")  # type: ignore[call-arg]
    parametres.aliremote_cle = None
    contexte = Contexte(parametres, DepotFichiers(parametres.dossier_comptes))
    RegistreAffectations(parametres.fichier_affectations).affecter(_affectation())
    return contexte


def test_geler_puis_lever_par_l_operation_et_le_rapport_le_dit(contexte: Contexte) -> None:
    rendu = op.mettre_en_quarantaine(contexte, "c0", "doute", par="baptiste")
    assert rendu["quarantaine"] is not None and rendu["quarantaine"]["par"] == "baptiste"
    rapport = operations.rapport_flotte(contexte, JOUR, reseau=False)
    (ligne,) = rapport["comptes"]
    assert ligne["quarantaine"] is not None
    assert any("EN QUARANTAINE (doute)" in alerte for alerte in rapport["alertes"])
    assert not rapport["au_vert"]
    assert "EN QUARANTAINE" in rapport["resume"][1]

    assert op.lever_quarantaine(contexte, "c0", "verifie")["quarantaine"] is None
    (ligne,) = operations.rapport_flotte(contexte, JOUR, reseau=False)["comptes"]
    assert ligne["quarantaine"] is None and ligne["incidents_de_suite"] == 0
    audit = contexte.parametres.fichier_audit.read_text(encoding="utf-8")
    assert "compte.quarantaine" in audit and "compte.quarantaine_levee" in audit


def test_un_incident_du_jour_est_une_alerte_du_rapport(contexte: Contexte) -> None:
    journal = JournalJournee("c0", TEL, JOUR, 9, {})
    journal.sessions.append(SessionDuJour(0, "matin", 420.0, 8.0))
    journal.marquer(0, StatutSession.EN_COURS)
    journal.marquer(
        0, StatutSession.FAITE, "3 actions faites, interrompue", FinSession.INTERROMPUE_ECRAN
    )
    journal.close = True
    RegistreJournees(contexte.parametres.dossier_journees).enregistrer(journal)
    rapport = operations.rapport_flotte(contexte, JOUR, reseau=False)
    assert any("session 0, incident" in alerte for alerte in rapport["alertes"])


def test_geler_un_compte_inconnu_ou_sans_raison_est_refuse(contexte: Contexte) -> None:
    with pytest.raises(ErreurOperation) as inconnu:
        op.mettre_en_quarantaine(contexte, "personne", "doute")
    assert inconnu.value.code == "compte.inconnu"
    with pytest.raises(ErreurOperation) as vide:
        op.lever_quarantaine(contexte, "c0", "  ")
    assert vide.value.code == "argument"


def test_l_api_gele_liste_et_leve(contexte: Contexte, tmp_path: Path) -> None:
    configuration = ConfigurationApi(mode="local", fichier_env=tmp_path / ".env")
    client = TestClient(
        creer_application(lambda: contexte, configuration), base_url="http://localhost"
    )
    reponse = client.put("/comptes/c0/quarantaine", json={"raison": "doute"})
    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["donnees"]["quarantaine"]["raison"] == "doute"
    (dossier,) = client.get("/flotte/quarantaines").json()["donnees"]
    assert dossier["compte"] == "c0" and dossier["quarantaine"] is not None
    reponse = client.delete("/comptes/c0/quarantaine", params={"raison": "verifie"})
    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["donnees"]["quarantaine"] is None
    assert client.put("/comptes/personne/quarantaine", json={"raison": "x"}).status_code == 404


def test_la_ligne_de_commande_gele_et_leve(contexte: Contexte) -> None:
    runner = CliRunner()

    def lancer(*args: str) -> int:
        resultat = runner.invoke(cli.application, list(args), obj=lambda: contexte)
        return resultat.exit_code

    assert lancer("compte", "quarantaine", "mettre", "c0", "--raison", "doute") == 0
    assert RegistreIncidents(contexte.parametres.dossier_incidents).quarantaine("c0")
    assert lancer("compte", "quarantaine", "lever", "c0", "--raison", "ok") == 0
    assert RegistreIncidents(contexte.parametres.dossier_incidents).quarantaine("c0") is None
    assert lancer("compte", "quarantaine", "lister") == 0
