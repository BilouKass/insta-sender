"""Piloter l'organisateur depuis l'API (W4, 2026-11-15) : pilotes et routes.

Aucun vrai organisateur ne tourne ici : le pilote de processus lance un petit script
qui note ses arguments et attend qu'on l'arrete ; le pilote systemd parle a un faux
`systemctl`.
"""

from __future__ import annotations

import subprocess
import sys
import time
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from typer.testing import CliRunner

from insta_sender.interface import cli
from insta_sender.interface.api import ConfigurationApi, creer_application
from insta_sender.interface.operations import Contexte, ErreurOperation
from insta_sender.interface.operations.affectations import affecter_compte
from insta_sender.interface.organisateurs import (
    EtatOrganisateur,
    PiloteProcessus,
    PiloteSystemd,
)
from insta_sender.persistance.affectations import Affectation
from tests.test_api import contexte, env  # noqa: F401 : fixtures

ATTENTE = """
import pathlib, sys, time
pathlib.Path(sys.argv[1]).write_text(" ".join(sys.argv[2:]), encoding="utf-8")
while True:
    time.sleep(0.1)
"""


def test_le_pilote_de_processus_lance_une_fois_et_arrete(tmp_path: Path) -> None:
    script = tmp_path / "attente.py"
    script.write_text(ATTENTE, encoding="utf-8")
    arguments = tmp_path / "arguments.txt"
    pilote = PiloteProcessus(
        lambda: tmp_path / "rapports",
        commande=[sys.executable, str(script), str(arguments)],
        arret_s=5,
    )
    assert not pilote.etat("ph_1").actif
    etat = pilote.lancer("ph_1", 2500)
    assert etat.actif and etat.pid
    assert etat.journal and etat.journal.endswith("organisateur_ph_1.log")
    with pytest.raises(ErreurOperation) as refus:
        pilote.lancer("ph_1", 2500)
    assert refus.value.code == "organisateur.deja_lance"
    for _ in range(200):
        if arguments.exists() and arguments.read_text(encoding="utf-8"):
            break
        time.sleep(0.05)
    assert arguments.read_text(encoding="utf-8") == (
        "organiser --telephone ph_1 --jours 0 --plafond-credits 2500"
    )
    assert not pilote.arreter("ph_1").actif
    with pytest.raises(ErreurOperation) as refus:
        pilote.arreter("ph_1")
    assert refus.value.code == "organisateur.non_lance"
    with pytest.raises(ErreurOperation) as refus:
        pilote.lancer("ph 1; rm -rf", 10)
    assert refus.value.code == "argument"


class FauxSystemctl:
    """Un `systemctl --user` qui retient les appels et l'etat des unites."""

    def __init__(self) -> None:
        self.appels: list[list[str]] = []
        self.actives: set[str] = set()
        self.en_relance: set[str] = set()

    def __call__(self, arguments: list[str]) -> subprocess.CompletedProcess[str]:
        self.appels.append(arguments)
        verbe, unite = arguments[0], arguments[1]
        sortie = ""
        if verbe == "start":
            self.actives.add(unite)
        elif verbe == "stop":
            self.actives.discard(unite)
        elif verbe == "show" and unite in self.en_relance:
            # Ce que systemd montre entre deux echecs, pendant RestartSec.
            sortie = (
                "ActiveState=activating\nSubState=auto-restart\nNRestarts=3\n"
                "ActiveEnterTimestamp=Sun 2026-11-15 18:00:00 UTC\nMainPID=0\n"
            )
        elif verbe == "show":
            actif = unite in self.actives
            sortie = (
                f"ActiveState={'active' if actif else 'inactive'}\n"
                f"SubState={'running' if actif else 'dead'}\nNRestarts=0\n"
                f"ActiveEnterTimestamp={'Sun 2026-11-15 18:00:00 UTC' if actif else ''}\n"
                f"MainPID={4242 if actif else 0}\n"
            )
        return subprocess.CompletedProcess(arguments, 0, sortie, "")


def test_le_pilote_systemd_ecrit_le_plafond_et_demarre_l_unite(tmp_path: Path) -> None:
    faux = FauxSystemctl()
    pilote = PiloteSystemd(lambda: tmp_path / "organisateurs", executer=faux)
    etat = pilote.lancer("ph_7868", 3000)
    assert etat.actif and etat.pid == 4242
    assert (tmp_path / "organisateurs" / "ph_7868.env").read_text() == "PLAFOND=3000\n"
    assert ["start", "insta-organisateur@ph_7868.service"] in faux.appels
    with pytest.raises(ErreurOperation):
        pilote.lancer("ph_7868", 3000)
    assert not pilote.arreter("ph_7868").actif
    pilote.fermer()  # les services survivent au serveur : rien n'est arrete
    assert ["stop", "insta-organisateur@ph_7868.service"] in faux.appels


def test_un_organisateur_qui_echoue_en_boucle_se_voit(tmp_path: Path) -> None:
    """Entre deux echecs, l'unite reste demarree (on peut l'arreter) mais en relance."""
    faux = FauxSystemctl()
    faux.en_relance.add("insta-organisateur@ph_7868.service")
    pilote = PiloteSystemd(lambda: tmp_path / "organisateurs", executer=faux)
    etat = pilote.etat("ph_7868")
    assert etat.actif and etat.en_relance and etat.relances == 3 and etat.pid is None
    assert etat.vers_dict()["en_relance"] is True
    sain = PiloteSystemd(lambda: tmp_path / "organisateurs", executer=FauxSystemctl())
    assert not sain.lancer("ph_1", 100).en_relance


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------


class FauxPilote:
    nom = "faux"

    def __init__(self) -> None:
        self.actifs: dict[str, float] = {}

    def lancer(self, telephone: str, plafond_credits: float) -> EtatOrganisateur:
        if telephone in self.actifs:
            raise ErreurOperation("organisateur.deja_lance", "deja")
        self.actifs[telephone] = plafond_credits
        return self.etat(telephone)

    def arreter(self, telephone: str) -> EtatOrganisateur:
        if self.actifs.pop(telephone, None) is None:
            raise ErreurOperation("organisateur.non_lance", "non")
        return self.etat(telephone)

    def etat(self, telephone: str) -> EtatOrganisateur:
        return EtatOrganisateur(telephone, telephone in self.actifs, pilote=self.nom)

    def fermer(self) -> None:
        self.actifs.clear()


def test_les_routes_de_l_organisateur(contexte: Contexte, env: Path) -> None:  # noqa: F811
    affecter_compte(
        contexte, Affectation("c1", "ph_1", "pseudo.un", "America/Chicago", date(2026, 11, 1))
    )
    pilote = FauxPilote()
    application = creer_application(
        lambda: contexte, ConfigurationApi(fichier_env=env), organisateurs=pilote
    )
    with TestClient(application, base_url="http://localhost") as client:
        etat: Any = client.get("/organisateur").json()["donnees"]
        assert etat[0]["organisateur"]["actif"] is False
        compte = etat[0]["comptes"][0]
        assert compte["compte"] == "c1" and compte["journee_ouverte"] is False
        assert compte["numero"] >= 14

        lance = client.post("/organisateur/ph_1", json={"plafond_credits": 2500}).json()
        assert lance["ok"] and lance["donnees"]["actif"] and pilote.actifs == {"ph_1": 2500}
        assert client.post("/organisateur/ph_1").status_code == 409
        inconnu = client.post("/organisateur/ph_2").json()
        assert inconnu["erreurs"][0]["code"] == "affectation.inconnue"
        assert client.post("/organisateur/ph.2").json()["erreurs"][0]["code"] == "argument"
        assert client.delete("/organisateur/ph_1").json()["donnees"]["actif"] is False
        assert client.delete("/organisateur/ph_1").status_code == 409
        client.post("/organisateur/ph_1")
    assert pilote.actifs == {}  # le serveur arrete ce qu'il a lance en s'arretant


def test_sans_fin_seulement_en_reel(contexte: Contexte) -> None:  # noqa: F811
    affecter_compte(
        contexte, Affectation("c1", "ph_1", "pseudo.un", "Europe/Paris", date(2026, 11, 1))
    )
    for options in (["--a-blanc"], ["--accelere"]):
        resultat = CliRunner().invoke(
            cli.application,
            ["organiser", "--telephone", "ph_1", "--jours", "0", *options],
            obj=lambda: contexte,
        )
        assert resultat.exit_code == 1 and "sans fin" in resultat.stdout
