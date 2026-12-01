"""La table des affectations : quel compte, sur quel telephone, sous quel pseudo.

Chantier du 2026-11-12 (sessions reelles par compte, etape B2).
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from insta_sender.configuration.fichiers import ErreurPersistance
from insta_sender.configuration.parametres import Parametres
from insta_sender.interface import cli
from insta_sender.persistance.affectations import (
    COMPTES_PAR_TELEPHONE_MAX,
    Affectation,
    ErreurAffectation,
    RegistreAffectations,
)
from insta_sender.persistance.depot import DepotFichiers

TEL = "ph_test_1"


def _affectation(
    compte: str = "c1", pseudo: str = "ava.test", telephone: str = TEL
) -> Affectation:
    return Affectation(compte, telephone, pseudo, "Europe/Paris", date(2026, 11, 13))


@pytest.fixture
def registre(tmp_path: Path) -> RegistreAffectations:
    return RegistreAffectations(tmp_path / "affectations.json")


def test_un_registre_neuf_est_vide(registre: RegistreAffectations) -> None:
    assert registre.lister() == []
    assert registre.du_compte("c1") is None
    assert registre.telephones() == []


def test_affecter_puis_relire(registre: RegistreAffectations) -> None:
    registre.affecter(_affectation(pseudo="@Ava.Test"))
    relue = RegistreAffectations(registre.chemin).du_compte("c1")
    assert relue == _affectation(pseudo="ava.test")
    assert registre.du_telephone(TEL) == [relue]
    assert registre.telephones() == [TEL]


def test_le_fichier_est_lisible_par_un_humain(registre: RegistreAffectations) -> None:
    registre.affecter(_affectation())
    donnees = json.loads(registre.chemin.read_text(encoding="utf-8"))
    assert donnees == {
        "version": 1,
        "affectations": [
            {
                "compte": "c1",
                "telephone": TEL,
                "pseudo": "ava.test",
                "fuseau": "Europe/Paris",
                "debut": "2026-11-13",
                "niche": None,
                "modele": None,
            }
        ],
    }


def test_le_numero_du_jour_part_du_jour_0() -> None:
    affectation = _affectation()
    assert affectation.numero_du_jour(date(2026, 11, 13)) == 0
    assert affectation.numero_du_jour(date(2026, 11, 20)) == 7
    assert affectation.numero_du_jour(date(2026, 11, 12)) == -1


@pytest.mark.parametrize(
    "fautive",
    [
        Affectation("c/1", TEL, "ava", "Europe/Paris", date(2026, 11, 13)),
        Affectation("c1", " ", "ava", "Europe/Paris", date(2026, 11, 13)),
        Affectation("c1", TEL, "ava test", "Europe/Paris", date(2026, 11, 13)),
        Affectation("c1", TEL, "a" * 31, "Europe/Paris", date(2026, 11, 13)),
        Affectation("c1", TEL, "ava", "Mars/Olympus", date(2026, 11, 13)),
    ],
)
def test_une_affectation_impropre_est_refusee(
    registre: RegistreAffectations, fautive: Affectation
) -> None:
    with pytest.raises(ErreurAffectation) as erreur:
        registre.affecter(fautive)
    assert erreur.value.code == "affectation.invalide"
    assert registre.lister() == []


def test_un_compte_ne_change_de_telephone_que_sur_demande(
    registre: RegistreAffectations,
) -> None:
    registre.affecter(_affectation())
    with pytest.raises(ErreurAffectation) as erreur:
        registre.affecter(_affectation(telephone="ph_autre"))
    assert erreur.value.code == "affectation.existante"
    registre.affecter(_affectation(telephone="ph_autre"), remplacer=True)
    relue = registre.du_compte("c1")
    assert relue is not None and relue.telephone == "ph_autre"
    assert len(registre.lister()) == 1


def test_un_pseudo_n_appartient_qu_a_un_compte(registre: RegistreAffectations) -> None:
    registre.affecter(_affectation("c1", "ava.test"))
    with pytest.raises(ErreurAffectation) as erreur:
        registre.affecter(_affectation("c2", "AVA.TEST"))
    assert erreur.value.code == "affectation.existante"


def test_pas_plus_de_cinq_comptes_par_telephone(registre: RegistreAffectations) -> None:
    for rang in range(COMPTES_PAR_TELEPHONE_MAX):
        registre.affecter(_affectation(f"c{rang}", f"pseudo{rang}"))
    with pytest.raises(ErreurAffectation) as erreur:
        registre.affecter(_affectation("c9", "pseudo9"))
    assert erreur.value.code == "affectation.telephone_plein"
    # Le meme compte peut toujours etre remplace sur place.
    registre.affecter(_affectation("c0", "pseudo0bis"), remplacer=True)


def test_retirer_un_compte(registre: RegistreAffectations) -> None:
    registre.affecter(_affectation())
    assert registre.retirer("c1").pseudo == "ava.test"
    assert registre.lister() == []
    with pytest.raises(ErreurAffectation) as erreur:
        registre.retirer("c1")
    assert erreur.value.code == "affectation.inconnue"


def test_un_fichier_abime_est_signale(registre: RegistreAffectations) -> None:
    registre.chemin.write_text("{pas du json", encoding="utf-8")
    with pytest.raises(ErreurPersistance):
        registre.lister()


# -- ligne de commande ------------------------------------------------------


def _invoquer(tmp_path: Path, *args: str) -> tuple[int, dict[str, Any]]:
    parametres = Parametres(_env_file=None, dossier_donnees=tmp_path)  # type: ignore[call-arg]

    def fabrique() -> cli.Contexte:
        return cli.Contexte(parametres, DepotFichiers(parametres.dossier_comptes))

    resultat = CliRunner().invoke(cli.application, list(args), obj=fabrique)
    return resultat.exit_code, json.loads(resultat.stdout)


def test_la_commande_affecte_liste_et_retire(tmp_path: Path) -> None:
    code, sortie = _invoquer(
        tmp_path,
        "affectation",
        "ajouter",
        "c1",
        "--telephone",
        TEL,
        "--pseudo",
        "@ava.test",
        "--debut",
        "2026-11-13",
    )
    assert code == 0, sortie
    assert sortie["donnees"]["pseudo"] == "ava.test"
    assert sortie["donnees"]["fuseau"] == "Europe/Paris"

    code, sortie = _invoquer(tmp_path, "affectation", "lister")
    assert code == 0 and [a["compte"] for a in sortie["donnees"]] == ["c1"]

    code, sortie = _invoquer(
        tmp_path, "affectation", "ajouter", "c1", "--telephone", TEL, "--pseudo", "autre"
    )
    assert code == 1
    assert sortie["erreurs"][0]["code"] == "affectation.existante"

    code, sortie = _invoquer(tmp_path, "affectation", "retirer", "c1")
    assert code == 0 and sortie["donnees"]["compte"] == "c1"
    code, sortie = _invoquer(tmp_path, "affectation", "retirer", "c1")
    assert code == 1 and sortie["erreurs"][0]["code"] == "affectation.inconnue"


# -- la niche (recherche thematique, 2026-11-14) ---------------------------------


def test_la_niche_s_enregistre_et_se_relit(registre: RegistreAffectations) -> None:
    affectation = Affectation(
        "c1", TEL, "ava.test", "Europe/Paris", date(2026, 11, 13), "campagne_americaine"
    )
    registre.affecter(affectation)
    relue = registre.du_compte("c1")
    assert relue is not None and relue.niche == "campagne_americaine"


def test_une_affectation_d_avant_la_niche_se_relit_sans_niche(
    registre: RegistreAffectations,
) -> None:
    registre.chemin.write_text(
        json.dumps(
            {
                "version": 1,
                "affectations": [
                    {
                        "compte": "c1",
                        "telephone": TEL,
                        "pseudo": "ava.test",
                        "fuseau": "Europe/Paris",
                        "debut": "2026-11-13",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    relue = registre.du_compte("c1")
    assert relue is not None and relue.niche is None


def test_une_niche_impropre_est_refusee(registre: RegistreAffectations) -> None:
    affectation = Affectation(
        "c1", TEL, "ava.test", "Europe/Paris", date(2026, 11, 13), "Pas Bonne"
    )
    with pytest.raises(ErreurAffectation) as erreur:
        registre.affecter(affectation)
    assert erreur.value.code == "affectation.invalide"


def test_la_commande_refuse_une_niche_absente_du_vocabulaire(tmp_path: Path) -> None:
    base = ["affectation", "ajouter", "c1", "--telephone", TEL, "--pseudo", "ava.test"]
    code, sortie = _invoquer(tmp_path, *base, "--niche", "inconnue")
    assert code == 1
    assert sortie["erreurs"][0]["code"] == "affectation.invalide"
    assert "campagne_americaine" in sortie["erreurs"][0]["message"]

    code, sortie = _invoquer(tmp_path, *base, "--niche", "campagne_americaine")
    assert code == 0, sortie
    assert sortie["donnees"]["niche"] == "campagne_americaine"
