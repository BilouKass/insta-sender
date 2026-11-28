"""L'outil d'essai reel des Reels, joue a blanc : `--rejeu`, sans reseau ni attente.

On verifie le journal ecrit, les captures enregistrees et le plafond de likes ;
le vrai telephone n'est jamais appele ici.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path
from types import ModuleType

import pytest

OUTIL = Path(__file__).resolve().parent.parent / "outils" / "essai_reel.py"


def _outil() -> ModuleType:
    spec = importlib.util.spec_from_file_location("essai_reel", OUTIL)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # les dataclasses relisent leur module
    spec.loader.exec_module(module)
    return module


def test_l_essai_a_blanc_va_au_bout_et_ecrit_son_journal(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = _outil().principal(
        ["--rejeu", "--reels", "4", "--aimer", "2", "--graine", "7", "--dossier", str(tmp_path)]
    )
    assert code == 0
    journal = json.loads((tmp_path / "journal.json").read_text(encoding="utf-8"))
    assert journal["mode"] == "rejeu"
    assert journal["arret"] is None
    assert journal["graine"] == 7

    etapes = journal["etapes"]
    actions = [etape["action"] for etape in etapes]
    assert actions.count("regarder_reel") == 4
    assert actions.count("scroller_reel_suivant") == 3
    assert actions.count("aimer_contenu") == 2
    assert all(etape["issue"] == "faite" for etape in etapes)
    assert journal["likes"] == 2
    for etape in etapes:
        if etape["action"] == "regarder_reel":
            assert 4.0 <= etape["duree_s"] <= 10.0
            assert etape["captures"] == []
        else:
            assert len(etape["captures"]) == 2  # avant et apres le geste

    # Une capture initiale, puis deux par geste ; toutes sur le disque, en JPEG.
    # Plus une capture en fin de session : la remise en ordre verifie les Reels.
    assert len(journal["captures"]) == 1 + 2 * (3 + 2) + 1
    assert journal["remise_en_ordre"] is True
    for nom in journal["captures"]:
        assert (tmp_path / nom).read_bytes().startswith(b"\xff\xd8")
    assert journal["captures"][0].endswith("_initiale.jpg")

    # Le rejeu decompte au bareme : 12 captures a 10, 5 gestes a 2.
    assert journal["credits"]["consommes"] == pytest.approx(12 * 10 + 5 * 2)
    sortie = capsys.readouterr().out
    assert "session allee au bout" in sortie
    assert "likes : 2" in sortie


def test_la_meme_graine_donne_la_meme_session(tmp_path: Path) -> None:
    outil = _outil()
    for nom in ("a", "b"):
        outil.principal(["--rejeu", "--graine", "11", "--dossier", str(tmp_path / nom)])

    def plan(nom: str) -> list[tuple[str, float]]:
        journal = json.loads((tmp_path / nom / "journal.json").read_text(encoding="utf-8"))
        return [(e["action"], e["duree_prevue_s"]) for e in journal["etapes"]]

    assert plan("a") == plan("b")


def test_sans_like_demande_aucun_coeur_n_est_touche(tmp_path: Path) -> None:
    _outil().principal(["--rejeu", "--aimer", "0", "--graine", "3", "--dossier", str(tmp_path)])
    journal = json.loads((tmp_path / "journal.json").read_text(encoding="utf-8"))
    assert journal["likes"] == 0
    assert "aimer_contenu" not in {etape["action"] for etape in journal["etapes"]}


# -- le vrai moteur aux commandes ------------------------------------------------


def _moteur(tmp_path: Path, *options: str) -> dict[str, object]:
    arguments = ["--rejeu", "--moteur", "--minutes", "3", "--dossier", str(tmp_path)]
    arguments += ["--plafond-credits", "5000"]
    code = _outil().principal([*arguments, *options])
    journal: dict[str, object] = json.loads(
        (tmp_path / "journal.json").read_text(encoding="utf-8")
    )
    journal["code"] = code
    return journal


def test_le_moteur_joue_une_session_de_reels_a_blanc(tmp_path: Path) -> None:
    journal = _moteur(tmp_path, "--aimer", "2", "--graine", "7")
    assert journal["code"] == 0
    assert journal["arret"] is None
    moteur = journal["moteur"]
    assert isinstance(moteur, dict) and moteur["jour"] == 7
    etapes = journal["etapes"]
    assert isinstance(etapes, list)
    actions = [etape["action"] for etape in etapes]
    # La session entre par l'onglet Reels, puis regarde et fait defiler.
    assert (actions[0], etapes[0]["issue"]) == ("aller_onglet_reels", "faite")
    assert "regarder_reel" in actions
    assert "scroller_reel_suivant" in actions
    assert all(etape["issue"] != "interrompue" for etape in etapes)
    # Ce que l'executant ne joue pas encore echoue sans capture ni geste.
    for etape in etapes:
        if etape["raison"] == "non supportee":
            assert etape["issue"] == "echouee" and etape["captures"] == []
    assert isinstance(journal["likes"], int) and journal["likes"] <= 2
    # Le journal du moteur dit aussi ce qu'il a decide de ne pas faire.
    evenements = moteur["evenements"]
    assert evenements and {"minute", "activite", "libelle", "issue"} <= set(evenements[0])
    assert {e["issue"] for e in evenements} - {"faite", "echouee", "effet incertain"}


def test_les_gestes_de_l_essai_sont_ceux_de_la_main_du_compte(tmp_path: Path) -> None:
    journal = _moteur(tmp_path, "--aimer", "2", "--graine", "7")
    geste = journal["geste"]
    assert isinstance(geste, dict)
    assert {"doigt", "biais_mm", "precision", "depart_x"} <= set(geste["style"])
    etapes = journal["etapes"]
    assert isinstance(etapes, list)
    joues = [e["geste"] for e in etapes if e["captures"]]
    assert joues and all(g.startswith(("Tap(", "Balayage(")) for g in joues)
    # Aucun geste ne se repete : la main du compte ne rejoue pas un trait.
    assert len(set(joues)) == len(joues)
    # Une attente pure ne joue aucun geste.
    assert all(e["geste"] == "" for e in etapes if e["action"] == "regarder_reel")


def test_provoquer_exerce_la_remontee_et_le_profil(tmp_path: Path) -> None:
    journal = _moteur(
        tmp_path, "--minutes", "5", "--graine", "4", "--provoquer", "profil", "retour"
    )
    assert journal["provoquer"] == ["profil", "retour"]
    etapes = journal["etapes"]
    assert isinstance(etapes, list)
    issues = {(e["action"], e["issue"]) for e in etapes}
    # Le peintre de rejeu revient au reel quitte : remonter puis repasser marchent.
    assert ("scroller_reel_precedent", "faite") in issues
    assert ("repasser_reel_deja_vu", "faite") in issues
    # Il ne dessine pas de pseudo : le profil ne s'ouvre pas, et rien n'est tape.
    profils = [e for e in etapes if e["action"] == "ouvrir_profil_auteur"]
    assert profils and all(e["raison"] == "pseudo introuvable" for e in profils)
    assert all(e["geste"] == "" for e in profils)


def test_la_probabilite_provoquee_se_regle() -> None:
    # Pour valider un chemin precis sans attendre le tirage : 1,0 le force.
    outil = _outil()
    regles, _ = outil.regles_reels_seuls(outil.REGLES, 7, ["stories", "abonnements"], 1.0)
    for nom in ("p_regarder_stories_a_la_une", "p_consulter_abonnements"):
        modele = regles.modeles_probabilite[nom]
        assert (modele.type, modele.valeur) == ("constante", 1.0)
    defaut, _ = outil.regles_reels_seuls(outil.REGLES, 7, ["stories"])
    assert defaut.modeles_probabilite["p_regarder_stories_a_la_une"].valeur == 0.35


def test_forcer_la_visite_de_profil_la_tente_plus_souvent(tmp_path: Path) -> None:
    def visites(nom: str, *options: str) -> int:
        journal = _moteur(tmp_path / nom, "--graine", "4", "--provoquer", "profil", *options)
        etapes = journal["etapes"]
        assert isinstance(etapes, list)
        return sum(e["action"] == "ouvrir_profil_auteur" for e in etapes)

    forcees = visites("forcee", "--probabilite-provoquee", "1.0")
    assert forcees > visites("tiree")
    journal = json.loads((tmp_path / "forcee" / "journal.json").read_text(encoding="utf-8"))
    assert journal["probabilite_provoquee"] == 1.0


@pytest.mark.parametrize("valeur", ["-0.1", "1.5"])
def test_une_probabilite_provoquee_hors_de_0_a_1_est_refusee(
    tmp_path: Path, valeur: str
) -> None:
    with pytest.raises(SystemExit) as sortie:
        options = ["--rejeu", "--moteur", "--probabilite-provoquee", valeur]
        _outil().principal([*options, "--dossier", str(tmp_path)])
    assert sortie.value.code == 2


def test_le_moteur_respecte_le_plafond_de_likes_de_l_essai(tmp_path: Path) -> None:
    journal = _moteur(tmp_path, "--aimer", "0", "--graine", "7")
    etapes = journal["etapes"]
    assert isinstance(etapes, list)
    likes = [etape for etape in etapes if etape["action"] == "aimer_contenu"]
    assert all(etape["issue"] == "echouee" for etape in likes)
    assert all(etape["raison"] == "plafond de l'essai" for etape in likes)
    assert all(etape["captures"] == [] for etape in likes)
    assert journal["likes"] == 0


def test_le_moteur_avec_la_meme_graine_rejoue_la_meme_session(tmp_path: Path) -> None:
    def plan(nom: str) -> list[tuple[str, str]]:
        journal = _moteur(tmp_path / nom, "--graine", "5")
        etapes = journal["etapes"]
        assert isinstance(etapes, list)
        return [(etape["action"], etape["issue"]) for etape in etapes]

    assert plan("a") == plan("b")


def test_hors_rejeu_l_appareil_est_obligatoire(tmp_path: Path) -> None:
    with pytest.raises(SystemExit) as sortie:
        _outil().principal(["--dossier", str(tmp_path)])
    assert sortie.value.code == 2
    assert not (tmp_path / "journal.json").exists()


def test_au_plafond_le_moteur_garde_une_reserve_pour_la_remise_en_ordre(
    tmp_path: Path,
) -> None:
    journal = _moteur(tmp_path, "--graine", "7", "--plafond-credits", "250")
    assert isinstance(journal["arret"], str) and "plafond" in journal["arret"]
    # La reserve a servi : le telephone est revenu sur les Reels, sous le plafond.
    assert journal["remise_en_ordre"] is True
    credits = journal["credits"]
    assert isinstance(credits, dict) and credits["consommes"] <= 250
