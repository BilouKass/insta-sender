"""Les baux des telephones allumes, et le verdict de la sonde qui se relit tel quel."""

from __future__ import annotations

import json
import os
import socket
from datetime import UTC, datetime
from pathlib import Path

import pytest

from insta_sender.persistance.baux import Bail, DepotBaux, processus_vivant
from insta_sender.transport.appareil import CapacitesAppareil


def test_un_bail_pris_est_relu_puis_rendu(tmp_path: Path) -> None:
    """Le bail porte le telephone, ce processus, cet hote et l'heure en UTC."""
    depot = DepotBaux(tmp_path / "baux")
    bail = depot.prendre("tel_001", maintenant=datetime(2026, 10, 1, 8, 30, tzinfo=UTC))

    assert bail.processus == os.getpid()
    assert bail.hote == socket.gethostname()
    assert depot.actifs() == [bail]
    brut = json.loads((tmp_path / "baux" / "tel_001.json").read_text(encoding="utf-8"))
    assert brut["debut"] == "2026-10-01T08:30:00+00:00"

    depot.rendre("tel_001")
    depot.rendre("tel_001")  # idempotent
    assert depot.actifs() == []


def test_un_bail_dont_le_processus_est_mort_est_orphelin(tmp_path: Path) -> None:
    """C'est le telephone qu'un balayage doit eteindre."""
    depot = DepotBaux(tmp_path)
    depot.prendre("tel_001")
    assert depot.orphelins(vivant=lambda _pid: True) == []
    assert [b.telephone for b in depot.orphelins(vivant=lambda _pid: False)] == ["tel_001"]


def test_un_bail_d_un_autre_hote_n_est_pas_juge(tmp_path: Path) -> None:
    """Un processus d'une autre machine n'est pas jugeable : bail visible, pas orphelin."""
    depot = DepotBaux(tmp_path)
    ailleurs = Bail("tel_002", 4242, "autre-machine", datetime.now(UTC))
    (tmp_path / "tel_002.json").write_text(json.dumps(ailleurs.vers_dict()), encoding="utf-8")
    assert depot.orphelins(vivant=lambda _pid: False) == []
    assert [b.telephone for b in depot.actifs()] == ["tel_002"]


def test_processus_vivant_ne_tue_rien_et_repond_juste() -> None:
    """Le processus courant vit, le processus zero n'existe pas."""
    assert processus_vivant(os.getpid()) is True
    assert processus_vivant(0) is False


def test_un_identifiant_impropre_est_refuse(tmp_path: Path) -> None:
    """Un identifiant de telephone ne devient jamais un chemin."""
    with pytest.raises(ValueError, match="impropre"):
        DepotBaux(tmp_path).prendre("../ailleurs")


def test_les_capacites_se_relisent_telles_quelles() -> None:
    """Les bornes ABS passent par des listes JSON et reviennent en couples ; None reste None."""
    capacites = CapacitesAppareil(
        version_android="15",
        abi="arm64-v8a",
        largeur=1080,
        hauteur=2400,
        densite=420,
        root_effectif=True,
        digitiseur_inscriptible=None,
        bornes_abs={"ABS_MT_POSITION_X": (0, 1079), "ABS_MT_PRESSURE": (0, 255)},
        dump_uiautomator_ms=842.5,
    )
    aller_retour = CapacitesAppareil.depuis_dict(json.loads(json.dumps(capacites.vers_dict())))
    assert aller_retour == capacites
    assert aller_retour.digitiseur_inscriptible is None
    assert CapacitesAppareil.depuis_dict({}) == CapacitesAppareil()
