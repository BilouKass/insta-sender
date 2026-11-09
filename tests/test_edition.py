"""Edition du fichier de regles : lots valides d'un bloc, ecriture chirurgicale, versions."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from insta_sender.scenario import edition
from insta_sender.scenario.chargeur import charger_regles
from insta_sender.scenario.edition import ErreurEdition, Operation
from insta_sender.scenario.schema import ErreurRegles

TRANSITIONS = "plans_journee.standard.enchainement.transitions.parcourir_reels"


@pytest.fixture
def fichier(tmp_path: Path, chemin_regles: Path) -> Path:
    """Une copie du fichier du client, en fins de ligne CRLF comme sous Windows."""
    texte = chemin_regles.read_bytes().decode("utf-8").replace("\r\n", "\n")
    copie = tmp_path / "regles.yaml"
    copie.write_bytes(texte.replace("\n", "\r\n").encode("utf-8"))
    return copie


@pytest.fixture
def historique(tmp_path: Path) -> Path:
    """Le dossier d'historique de la copie."""
    return tmp_path / "historique"


def _ops(*brutes: dict[str, object]) -> list[Operation]:
    return edition.lire_operations(list(brutes))


def _lignes_changees(diff: str) -> list[str]:
    return [
        ligne
        for ligne in diff.splitlines()
        if ligne[:1] in "+-" and not ligne.startswith(("+++", "---"))
    ]


def test_un_lot_vide_ne_change_rien(fichier: Path, historique: Path) -> None:
    avant = fichier.read_bytes()
    resultat = edition.modifier(fichier, [], historique=historique)
    assert resultat.ecrit is False and resultat.diff == ""
    assert resultat.version == resultat.version_avant == edition.lire_fichier(fichier).version
    assert fichier.read_bytes() == avant and not historique.exists()


def test_definir_ne_touche_que_la_ligne_modifiee(fichier: Path, historique: Path) -> None:
    avant = edition.lire_fichier(fichier)
    resultat = edition.modifier(
        fichier,
        _ops({"op": "definir", "chemin": "creneaux_horaires.soir.poids", "valeur": 2.0}),
        version_attendue=avant.version,
        historique=historique,
    )
    assert resultat.ecrit is True and resultat.version != avant.version
    assert _lignes_changees(resultat.diff) == [
        '-  - {nom: soir,        debut: "19:30", fin: "22:45", poids: 1.8}',
        '+  - {nom: soir, debut: "19:30", fin: "22:45", poids: 2.0}',
    ]
    brut = fichier.read_bytes()
    assert b"\r\n" in brut and b"\n" not in brut.replace(b"\r\n", b"")
    apres = edition.lire_fichier(fichier)
    assert apres.texte.count("#") == avant.texte.count("#")
    assert '  - {nom: midi,        debut: "11:30"' in apres.texte
    soir = next(c for c in charger_regles(fichier).creneaux_horaires if c.nom == "soir")
    assert soir.poids == 2.0


def test_l_historique_garde_la_version_remplacee(fichier: Path, historique: Path) -> None:
    avant = edition.lire_fichier(fichier)
    resultat = edition.modifier(
        fichier,
        _ops({"op": "definir", "chemin": "personnalite.humeur.memoire", "valeur": 0.5}),
        historique=historique,
    )
    copie = historique / f"{avant.version}.yaml"
    assert copie.read_text(encoding="utf-8") == avant.texte
    (ligne,) = edition.lister_historique(historique)
    assert ligne["avant"] == avant.version and ligne["apres"] == resultat.version
    assert ligne["nature"] == "operations" and ligne["avant_disponible"] is True
    assert ligne["operations"] == [
        {"op": "definir", "chemin": "personnalite.humeur.memoire", "valeur": 0.5}
    ]

    restauree = edition.restaurer(fichier, avant.version, historique=historique)
    assert restauree.version == avant.version
    assert edition.lire_fichier(fichier).texte == avant.texte
    assert [e["nature"] for e in edition.lister_historique(historique)] == [
        "restauration",
        "operations",
    ]


def test_des_poids_qui_doivent_sommer_a_un_se_changent_en_lot(
    fichier: Path, historique: Path
) -> None:
    seul = _ops({"op": "definir", "chemin": f"{TRANSITIONS}.parcourir_reels", "valeur": 0.40})
    with pytest.raises(ErreurRegles, match="somme des poids"):
        edition.modifier(fichier, seul, historique=historique)
    assert not historique.exists()

    lot = _ops(
        {"op": "definir", "chemin": f"{TRANSITIONS}.parcourir_reels", "valeur": 0.40},
        {"op": "definir", "chemin": f"{TRANSITIONS}.parcourir_fil", "valeur": 0.31},
    )
    resultat = edition.modifier(fichier, lot, historique=historique)
    assert resultat.ecrit is True
    plan = charger_regles(fichier).plans_journee["standard"]
    assert plan.enchainement.transitions["parcourir_reels"]["parcourir_fil"] == 0.31
    # Le dictionnaire coupe a la main sur deux lignes est le seul a changer.
    assert len(_lignes_changees(resultat.diff)) <= 3


def test_aucune_section_n_est_protegee_mais_la_semantique_tient(
    fichier: Path, historique: Path
) -> None:
    supprimer = _ops({"op": "supprimer", "chemin": "interdictions.0"})
    assert edition.modifier(fichier, supprimer, historique=historique).ecrit is True
    assert "commenter_publication_autrui" not in charger_regles(fichier).interdictions

    interdire_le_visionnage = _ops(
        {"op": "ajouter", "chemin": "interdictions.-", "valeur": "regarder_reel"}
    )
    with pytest.raises(ErreurRegles, match="figure dans interdictions"):
        edition.modifier(fichier, interdire_le_visionnage, historique=historique)


def test_ajouter_en_fin_de_bloc_reste_avant_l_en_tete_suivant(
    fichier: Path, historique: Path
) -> None:
    edition.modifier(
        fichier,
        _ops(
            {"op": "ajouter", "chemin": "interdictions.-", "valeur": "nouvelle_interdite"},
            {
                "op": "ajouter",
                "chemin": "profils.audacieux",
                "valeur": {"description": "plus vite", "surcharges": {}},
            },
        ),
        historique=historique,
    )
    lignes = edition.lire_fichier(fichier).texte.splitlines()
    assert lignes.index("  - nouvelle_interdite") < lignes.index("creneaux_horaires:")
    entete_creneaux = next(
        i for i, ligne in enumerate(lignes) if ligne.startswith("# Creneaux")
    )
    assert lignes.index("  - nouvelle_interdite") < entete_creneaux
    entete_variantes = next(
        i for i, ligne in enumerate(lignes) if ligne.startswith("# Declarees")
    )
    assert lignes.index("  audacieux:") < entete_variantes
    assert set(charger_regles(fichier).profils) == {"prudent", "audacieux"}


def test_supprimer_le_dernier_element_garde_l_en_tete_suivant(
    fichier: Path, historique: Path
) -> None:
    edition.modifier(
        fichier, _ops({"op": "supprimer", "chemin": "profils.prudent"}), historique=historique
    )
    texte = edition.lire_fichier(fichier).texte
    assert "# Declarees pour les versions suivantes" in texte
    assert charger_regles(fichier).profils == {}


def test_une_cle_qui_contient_un_point_se_vise_par_morceaux(
    fichier: Path, historique: Path
) -> None:
    chemin = ["profils", "prudent", "surcharges", "distributions.follows_par_jour.valeurs"]
    edition.modifier(
        fichier,
        _ops({"op": "definir", "chemin": chemin, "valeur": {1: 0.6, 2: 0.4}}),
        historique=historique,
    )
    regles = charger_regles(fichier, profil="prudent")
    assert regles.distributions["follows_par_jour"].valeurs == {1: 0.6, 2: 0.4}  # type: ignore[union-attr]


def test_casser_une_surcharge_de_profil_est_refuse(fichier: Path, historique: Path) -> None:
    lot = _ops(
        {
            "op": "definir",
            "chemin": "modeles_probabilite.p_aimer_contenu",
            "valeur": {"type": "constante", "valeur": 0.3},
        }
    )
    with pytest.raises(ErreurRegles, match="profil 'prudent'"):
        edition.modifier(fichier, lot, historique=historique)


def test_les_operations_impossibles_nomment_leur_rang(fichier: Path) -> None:
    avant = fichier.read_bytes()
    cas = [
        (
            {"op": "definir", "chemin": "creneaux_horaires.nuit.poids", "valeur": 1},
            "regles.chemin",
        ),
        ({"op": "ajouter", "chemin": "meta.nom", "valeur": "x"}, "regles.operation"),
        ({"op": "ajouter", "chemin": "interdictions.99", "valeur": "x"}, "regles.operation"),
        ({"op": "supprimer", "chemin": "programme.42"}, "regles.chemin"),
    ]
    for brute, code in cas:
        with pytest.raises(ErreurEdition) as capture:
            edition.modifier(
                fichier, _ops({"op": "definir", "chemin": "meta.nom", "valeur": "a"}, brute)
            )
        assert capture.value.code == code and "operation 1" in capture.value.message
    assert fichier.read_bytes() == avant


def test_une_operation_mal_formee_est_refusee() -> None:
    for brute in (
        {"op": "definir", "chemin": "meta.nom"},
        {"op": "renommer", "chemin": "meta.nom", "valeur": "x"},
        {"op": "supprimer", "chemin": "meta.nom", "inconnu": 1},
    ):
        with pytest.raises(ErreurEdition) as capture:
            edition.lire_operations([brute])
        assert capture.value.code == "regles.operation"


def test_un_chemin_mal_forme_est_refuse(fichier: Path) -> None:
    with pytest.raises(ErreurEdition) as capture:
        edition.modifier(fichier, _ops({"op": "supprimer", "chemin": "meta..nom"}))
    assert capture.value.code == "regles.chemin"


def test_une_version_perimee_n_ecrase_rien(fichier: Path, historique: Path) -> None:
    lue = edition.lire_fichier(fichier).version
    fichier.write_bytes(fichier.read_bytes() + b"# ajout a la main\r\n")
    with pytest.raises(ErreurEdition) as capture:
        edition.modifier(
            fichier,
            _ops({"op": "definir", "chemin": "meta.nom", "valeur": "x"}),
            version_attendue=lue,
            historique=historique,
        )
    assert capture.value.code == "regles.version_perimee"
    assert edition.lire_fichier(fichier).texte.endswith("# ajout a la main\n")


def test_a_blanc_rend_le_diff_sans_ecrire(fichier: Path, historique: Path) -> None:
    avant = fichier.read_bytes()
    resultat = edition.modifier(
        fichier,
        _ops({"op": "definir", "chemin": "meta.nom", "valeur": "essai"}),
        a_blanc=True,
        historique=historique,
    )
    assert resultat.ecrit is False and "+  nom: essai" in resultat.diff
    assert fichier.read_bytes() == avant and not historique.exists()


def test_remplacer_le_texte_valide_avant_d_ecrire(fichier: Path, historique: Path) -> None:
    texte = edition.lire_fichier(fichier).texte
    with pytest.raises(ValidationError):
        edition.remplacer_texte(fichier, "version_schema: '2.0'\n", historique=historique)
    with pytest.raises(ErreurEdition) as capture:
        edition.remplacer_texte(fichier, "a: [\n", historique=historique)
    assert capture.value.code == "regles.operation"

    nouveau = texte.replace("nom: warmup_client_modele_us", "nom: warmup_client_v2")
    resultat = edition.remplacer_texte(fichier, nouveau, historique=historique)
    assert resultat.ecrit and charger_regles(fichier).meta.nom == "warmup_client_v2"
    assert b"\r\n" in fichier.read_bytes()


def test_restaurer_une_version_inconnue(fichier: Path, historique: Path) -> None:
    with pytest.raises(ErreurEdition) as capture:
        edition.restaurer(fichier, "0" * 16, historique=historique)
    assert capture.value.code == "regles.version_inconnue"


def test_une_erreur_de_validation_donne_la_ligne(fichier: Path) -> None:
    lot = _ops({"op": "definir", "chemin": f"{TRANSITIONS}.parcourir_reels", "valeur": 0.9})
    with pytest.raises(ErreurRegles, match=r"ligne \d+"):
        edition.modifier(fichier, lot)


def test_un_report_rate_retombe_sur_la_sortie_de_ruamel(
    fichier: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for rate in ("a: [\n", "meta: {}\n"):
        monkeypatch.setattr(edition, "reporter_modifications", lambda *_args, r=rate: r)
        texte = edition.texte_modifie(
            edition.lire_fichier(fichier).texte,
            _ops({"op": "definir", "chemin": "meta.nom", "valeur": "repli"}),
        )
        assert "  nom: repli\n" in texte and texte != rate
        assert edition.valider_texte(texte).meta.nom == "repli"


def test_le_journal_est_du_json_par_ligne(fichier: Path, historique: Path) -> None:
    for valeur in ("a", "b"):
        edition.modifier(
            fichier,
            _ops({"op": "definir", "chemin": "meta.nom", "valeur": valeur}),
            historique=historique,
        )
    lignes = (historique / "journal.jsonl").read_text(encoding="utf-8").splitlines()
    assert [json.loads(ligne)["operations"][0]["valeur"] for ligne in lignes] == ["a", "b"]
