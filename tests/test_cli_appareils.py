"""Les commandes `insta appareil` et `insta appareil media`, sur la plateforme de rejeu.

Depuis le 2026-12-06, elles passent par le meme `RegistreAppareils` que l'API, ouvert
le temps d'une commande (`registre_ponctuel`). Aucun telephone, aucun credit.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from typer.testing import CliRunner

from insta_sender.configuration.parametres import Parametres
from insta_sender.interface import cli
from insta_sender.persistance.depot import DepotFichiers

TELEPHONE = "rejeu-01"


def _commande(tmp_path: Path, *args: str) -> tuple[int, dict[str, Any]]:
    parametres = Parametres(  # type: ignore[call-arg]
        _env_file=None, dossier_donnees=tmp_path, plateforme="rejeu"
    )

    def fabrique() -> cli.Contexte:
        return cli.Contexte(parametres, DepotFichiers(parametres.dossier_comptes))

    resultat = CliRunner().invoke(cli.application, list(args), obj=fabrique)
    return resultat.exit_code, json.loads(resultat.stdout)


def test_la_liste_donne_les_telephones_de_la_plateforme(tmp_path: Path) -> None:
    code, sortie = _commande(tmp_path, "appareil", "lister")
    assert code == 0
    assert [t["identifiant"] for t in sortie["donnees"]] == ["rejeu-01", "rejeu-02"]
    assert set(sortie["donnees"][0]) == {
        "identifiant",
        "nom",
        "plateforme",
        "en_ligne",
        "diffuse",
        "version_ios",
    }


def test_l_etat_est_celui_que_rend_l_api(tmp_path: Path) -> None:
    code, sortie = _commande(tmp_path, "appareil", "etat", TELEPHONE)
    assert code == 0
    donnees = sortie["donnees"]
    assert donnees["identifiant"] == TELEPHONE
    assert donnees["session"] is None
    assert donnees["flux"]["spectateurs"] == 0
    assert "capacites" in donnees and "consommation" in donnees


def test_la_capture_est_ecrite_dans_le_fichier_demande(tmp_path: Path) -> None:
    sortie_jpeg = tmp_path / "ecran.jpg"
    code, sortie = _commande(
        tmp_path, "appareil", "capture", TELEPHONE, "--sortie", str(sortie_jpeg)
    )
    assert code == 0
    assert sortie["donnees"]["fichier"] == str(sortie_jpeg)
    assert sortie_jpeg.read_bytes()[:2] == b"\xff\xd8"


def test_une_action_prend_la_main_et_la_rend(tmp_path: Path) -> None:
    code, sortie = _commande(
        tmp_path, "appareil", "action", TELEPHONE, '{"type": "tap", "x": 10, "y": 20}'
    )
    assert code == 0
    assert sortie["donnees"]["primitive"] == "Tap"


def test_une_action_a_blanc_n_ouvre_rien(tmp_path: Path) -> None:
    code, sortie = _commande(
        tmp_path,
        "appareil",
        "action",
        "telephone-inconnu",
        '{"type": "tap", "x": 10, "y": 20}',
        "--a-blanc",
    )
    assert code == 0
    assert sortie["donnees"]["a_blanc"] is True


def test_un_media_s_envoie_et_un_fichier_absent_est_refuse(tmp_path: Path) -> None:
    photo = tmp_path / "photo.jpg"
    photo.write_bytes(b"\xff\xd8 photo")
    code, sortie = _commande(tmp_path, "appareil", "media", "envoyer", TELEPHONE, str(photo))
    assert code == 0
    assert sortie["donnees"]["fichier"] == "photo.jpg"

    code, sortie = _commande(
        tmp_path, "appareil", "media", "envoyer", TELEPHONE, str(tmp_path / "rien")
    )
    assert code == 1
    assert sortie["erreurs"][0]["code"] == "argument"


def test_les_medias_se_listent_et_se_retirent(tmp_path: Path) -> None:
    code, sortie = _commande(tmp_path, "appareil", "media", "lister", TELEPHONE)
    assert code == 0 and sortie["donnees"] == []
    code, sortie = _commande(tmp_path, "appareil", "media", "retirer", TELEPHONE, "rejeu-1")
    assert code == 0 and sortie["donnees"] == {"reference": "rejeu-1", "retire": True}
