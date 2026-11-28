"""Ecrire un fichier d'etat sans jamais le laisser a moitie ecrit, ni le lire de travers.

Chantier fiabilite du 2026-11-10 : un fichier temporaire au nom unique, vide sur
disque avant le remplacement, et un fichier illisible qui se dit corrompu plutot
qu'une faute de l'appelant.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from insta_sender.configuration.fichiers import ErreurPersistance, ecrire_atomiquement
from insta_sender.contenu.registre import RegistreFichier
from insta_sender.interface.operations import traduire_erreur
from insta_sender.persistance.depot import DepotFichiers


def test_l_ecriture_remplace_le_fichier_sans_laisser_de_temporaire(tmp_path: Path) -> None:
    cible = tmp_path / "etat.json"
    cible.write_text("ancien", encoding="utf-8")
    ecrire_atomiquement(cible, "nouveau")
    assert cible.read_text(encoding="utf-8") == "nouveau"
    assert [p.name for p in tmp_path.iterdir()] == ["etat.json"]


def test_les_donnees_sont_poussees_sur_le_disque_avant_le_remplacement(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ordre: list[str] = []
    vrai_fsync, vrai_replace = os.fsync, os.replace
    monkeypatch.setattr(os, "fsync", lambda fd: (ordre.append("fsync"), vrai_fsync(fd))[1])
    monkeypatch.setattr(
        os, "replace", lambda a, b: (ordre.append("replace"), vrai_replace(a, b))[1]
    )
    ecrire_atomiquement(tmp_path / "etat.json", b"{}")
    assert ordre == ["fsync", "replace"]


def test_un_echec_laisse_l_ancien_fichier_intact_et_aucun_temporaire(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cible = tmp_path / "etat.json"
    cible.write_text("ancien", encoding="utf-8")

    def remplacement_en_panne(_a: object, _b: object) -> None:
        raise OSError("disque plein")

    monkeypatch.setattr(os, "replace", remplacement_en_panne)
    with pytest.raises(OSError):
        ecrire_atomiquement(cible, "nouveau")
    assert cible.read_text(encoding="utf-8") == "ancien"
    assert [p.name for p in tmp_path.iterdir()] == ["etat.json"]


def test_un_etat_de_compte_illisible_se_dit_corrompu(tmp_path: Path) -> None:
    depot = DepotFichiers(tmp_path)
    (tmp_path / "compte_01.json").write_text('{"identifiant": "compte_01", ', encoding="utf-8")
    with pytest.raises(ErreurPersistance) as erreur:
        depot.charger("compte_01")
    assert "compte_01.json" in str(erreur.value)
    echec = traduire_erreur(erreur.value)
    assert echec.erreurs[0]["code"] == "persistance.corrompue"
    assert echec.statut_http == 500
    assert echec.donnees == {"fichier": str(tmp_path / "compte_01.json")}


def test_un_etat_de_compte_incomplet_se_dit_corrompu(tmp_path: Path) -> None:
    depot = DepotFichiers(tmp_path)
    (tmp_path / "compte_01.json").write_text('{"identifiant": "compte_01"}', encoding="utf-8")
    with pytest.raises(ErreurPersistance):
        depot.charger("compte_01")


def test_un_registre_illisible_se_dit_corrompu(tmp_path: Path) -> None:
    chemin = tmp_path / "registre.json"
    chemin.write_text("pas du json", encoding="utf-8")
    with pytest.raises(ErreurPersistance) as erreur:
        RegistreFichier(chemin)
    assert "registre.json" in str(erreur.value)
