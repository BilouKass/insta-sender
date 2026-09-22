"""Le demonstrateur imprime ce que le simulateur fait : publications comprises.

Un test de fumee, pas un test de mise en page. Il verifie que l'outil tourne sur
les jours qui portent une nouveaute, jour 8, jour 11 et premier jour de maintien,
et que ce qu'il imprime dit ce que les tests du simulateur verifient.
"""

from __future__ import annotations

import re
import runpy
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from insta_sender.compte.etat import nouvel_etat
from insta_sender.contenu.bibliotheque import bibliotheque_fictive
from insta_sender.contenu.registre import RegistreMemoire
from insta_sender.persistance.depot import DepotFichiers
from insta_sender.scenario.schema import ReglesWarmup

OUTIL = Path(__file__).resolve().parent.parent / "outils" / "demonstration_journee.py"
DEBUT = date(2026, 9, 12)


def _total(sortie: str, libelle: str) -> int:
    """La valeur d'une ligne de total, quelle que soit la largeur des colonnes."""
    for ligne in sortie.splitlines():
        morceaux = ligne.strip().rsplit(maxsplit=1)
        if len(morceaux) == 2 and morceaux[0].strip() == libelle:
            return int(morceaux[1])
    raise AssertionError(f"ligne de total absente : {libelle}")


@pytest.fixture(scope="module")
def outil() -> dict[str, Any]:
    """Les fonctions du demonstrateur, charge comme un script sans l'executer."""
    return runpy.run_path(str(OUTIL), run_name="demonstrateur")


def test_le_demonstrateur_montre_les_publications(
    outil: dict[str, Any], regles: ReglesWarmup, capsys: pytest.CaptureFixture[str]
) -> None:
    contenu = outil["construire_chaine"](
        regles,
        "modele_a",
        bibliotheque_fictive("modele_a", regles.publication.types),
        RegistreMemoire(),
    )
    etat = nouvel_etat(regles, "compte_demo")
    outil["simuler"](regles, etat, [8, 11, 12], DEBUT, False, None, contenu)
    sortie = capsys.readouterr().out

    assert ">> publier_post" in sortie
    assert sortie.count("epinglee a la une") >= 4  # placement et sessions du jour 8
    assert ">> publier_reel" in sortie
    assert ">> publier_carrousel" in sortie
    assert "(3 photos)" in sortie
    assert "modele_a/post/" in sortie
    assert "repartition post@" in sortie
    assert _total(sortie, "stories epinglees a la une") == 2
    assert ">> consulter_stats" in sortie
    assert "stats           : session" in sortie
    assert "COUT ESTIME" in sortie
    assert "ajoutees pour publier" in sortie


def test_sans_medias_le_demonstrateur_ne_choisit_aucune_source(
    outil: dict[str, Any], regles: ReglesWarmup, capsys: pytest.CaptureFixture[str]
) -> None:
    outil["simuler"](regles, nouvel_etat(regles, "compte_demo"), [3], DEBUT, False, None)
    sortie = capsys.readouterr().out

    assert "seul le temps passe a publier est simule" in sortie
    assert ">> publier_post" in sortie
    assert "modele_a/" not in sortie


def test_le_registre_du_depot_survit_a_deux_lancements(
    outil: dict[str, Any],
    regles: ReglesWarmup,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Deux lancements sur le meme depot : aucune source n'est republiee."""
    for jours in ([3, 4], [5, 6]):
        depot = DepotFichiers(tmp_path)
        etat = depot.charger("compte_demo") or nouvel_etat(regles, "compte_demo")
        registre = outil["_registre"](str(tmp_path), [etat.identifiant])
        contenu = outil["construire_chaine"](
            regles,
            "modele_a",
            bibliotheque_fictive("modele_a", regles.publication.types),
            registre,
        )
        outil["simuler"](regles, etat, jours, DEBUT, False, depot, contenu)
    capsys.readouterr()

    assert DepotFichiers(tmp_path).identifiants() == ["compte_demo"]
    entrees = outil["_registre"](str(tmp_path), ["compte_demo"]).entrees()
    assert len(entrees) == 12
    assert len({e.source for e in entrees}) == 12


def test_la_vue_de_flotte_verifie_les_deux_regles(
    outil: dict[str, Any], regles: ReglesWarmup, capsys: pytest.CaptureFixture[str]
) -> None:
    contenu = outil["construire_chaine"](
        regles,
        "modele_a",
        bibliotheque_fictive("modele_a", regles.publication.types),
        RegistreMemoire(),
    )
    outil["simuler_flotte"](
        regles, ["c_1", "c_2", "c_3"], list(range(0, 12)), DEBUT, 0, contenu
    )
    sortie = capsys.readouterr().out

    assert _total(sortie, "meme source deux fois sur un compte") == 0
    assert _total(sortie, "meme source le meme jour sur deux comptes") == 0
    assert _total(sortie, "publications sans source") == 0
    assert _total(sortie, "publications") == 84  # 28 par compte, de J3 a J11


def test_chaque_action_faite_a_sa_couleur(
    outil: dict[str, Any], regles: ReglesWarmup, capsys: pytest.CaptureFixture[str]
) -> None:
    """Vert publication, rouge like, bleu abonnement, blanc visite de profil, gris le reste."""
    outil["activer_couleurs"](True)
    try:
        outil["simuler"](regles, nouvel_etat(regles, "compte_demo"), [8], DEBUT, False, None)
    finally:
        outil["activer_couleurs"](False)
    lignes = capsys.readouterr().out.splitlines()

    def couleurs_de(action: str) -> set[str]:
        """Le debut des lignes de session, horodatees, qui portent l'action."""
        return {
            ligne[:5]
            for ligne in lignes
            if re.search(r"\d\d:\d\d:\d\d", ligne)
            and (f" {action} " in ligne or f">> {action}" in ligne)
        }

    assert couleurs_de("publier_post") == {"\033[92m"}
    assert couleurs_de("aimer_contenu") == {"\033[91m"}
    assert couleurs_de("suivre_compte") == {"\033[94m"}
    assert couleurs_de("ouvrir_profil_auteur") == {"\033[97m"}
    assert couleurs_de("regarder_reel") == {"\033[90m"}
    assert any(ligne.startswith(" couleurs : ") for ligne in lignes)


def test_sans_couleur_la_sortie_reste_du_texte_brut(
    outil: dict[str, Any], regles: ReglesWarmup, capsys: pytest.CaptureFixture[str]
) -> None:
    outil["simuler"](regles, nouvel_etat(regles, "compte_demo"), [8], DEBUT, False, None)
    assert "\033[" not in capsys.readouterr().out
