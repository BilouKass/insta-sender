"""Le vocabulaire des niches et le tirage des termes de recherche (R1, 2026-11-14)."""

from __future__ import annotations

from collections import Counter
from pathlib import Path

import pytest

from insta_sender.comportement.aleatoire import Aleatoire
from insta_sender.scenario.niches import (
    LexiqueNiches,
    TermeTire,
    charger_niches,
    tirer_terme,
)
from insta_sender.scenario.schema import ErreurRegles

FICHIER = Path(__file__).resolve().parent.parent / "regles" / "niches.yaml"


def _lexique(**niche: object) -> LexiqueNiches:
    return LexiqueNiches.model_validate(
        {
            "version": 1,
            "parts_types": {"hashtag": 0.5, "mot_cle": 0.35, "compte": 0.15},
            "delai_reprise_jours": 3,
            "niches": {"test": niche},
        }
    )


def test_le_fichier_du_depot_se_charge() -> None:
    lexique = charger_niches(FICHIER)
    assert "campagne_americaine" in lexique.niches
    niche = lexique.niches["campagne_americaine"]
    assert niche.hashtags and niche.mots_cles and niche.comptes


def test_un_terme_nu_vaut_poids_un() -> None:
    lexique = _lexique(hashtags=["a", {"terme": "b", "poids": 3}])
    assert [(t.terme, t.poids) for t in lexique.niches["test"].hashtags] == [
        ("a", 1.0),
        ("b", 3.0),
    ]


@pytest.mark.parametrize("hashtag", ["#nurse", "nurse life", "@nurse"])
def test_un_hashtag_s_ecrit_sans_diese_ni_espace(hashtag: str) -> None:
    with pytest.raises(ValueError, match="hashtag"):
        _lexique(hashtags=[hashtag])


def test_un_compte_est_un_pseudo_sans_arobase() -> None:
    with pytest.raises(ValueError, match="compte"):
        _lexique(comptes=["@quelqu.un"])


def test_un_fichier_invalide_est_une_erreur_de_regles(tmp_path: Path) -> None:
    chemin = tmp_path / "niches.yaml"
    chemin.write_text("version: 2\nniches: {}\n", encoding="utf-8")
    with pytest.raises(ErreurRegles, match=r"niches\.yaml"):
        charger_niches(chemin)


def test_le_hashtag_se_tape_avec_son_diese() -> None:
    assert TermeTire("hashtag", "jeeplife").saisi == "#jeeplife"
    assert TermeTire("mot_cle", "country side girl").saisi == "country side girl"
    assert TermeTire("compte", "musclecars.nyc").saisi == "musclecars.nyc"


def test_le_tirage_suit_les_parts_et_les_poids() -> None:
    lexique = _lexique(
        hashtags=["h1", {"terme": "h2", "poids": 3}], mots_cles=["m1"], comptes=["c1"]
    )
    alea = Aleatoire(1)
    tirages = Counter(tirer_terme(lexique, "test", alea) for _ in range(4000))
    types = Counter(t.type for t in tirages.elements() if t is not None)
    assert types["hashtag"] / 4000 == pytest.approx(0.5, abs=0.03)
    assert types["compte"] / 4000 == pytest.approx(0.15, abs=0.03)
    h2, h1 = tirages[TermeTire("hashtag", "h2")], tirages[TermeTire("hashtag", "h1")]
    assert h2 / h1 == pytest.approx(3.0, rel=0.15)


def test_les_termes_recents_sont_ecartes_tant_qu_il_en_reste() -> None:
    lexique = _lexique(hashtags=["h1", "h2"])
    alea = Aleatoire(2)
    assert {tirer_terme(lexique, "test", alea, exclus={"h1"}) for _ in range(50)} == {
        TermeTire("hashtag", "h2")
    }
    # Tout a ete cherche recemment : on tape quand meme plutot que rien.
    assert tirer_terme(lexique, "test", alea, exclus={"h1", "h2"}) is not None


def test_les_comptes_attendent_leur_capacite() -> None:
    lexique = _lexique(comptes=["c1"], mots_cles=["m1"])
    alea = Aleatoire(3)
    tires = {
        tirer_terme(lexique, "test", alea, types_permis=("hashtag", "mot_cle"))
        for _ in range(50)
    }
    assert tires == {TermeTire("mot_cle", "m1")}
    seul_compte = _lexique(comptes=["c1"])
    assert tirer_terme(seul_compte, "test", alea, types_permis=("hashtag",)) is None


def test_un_hashtag_exclu_n_est_jamais_tape() -> None:
    lexique = _lexique(hashtags=["nurse", "cosplay"], exclus=["cosplay"])
    alea = Aleatoire(4)
    assert {tirer_terme(lexique, "test", alea) for _ in range(50)} == {
        TermeTire("hashtag", "nurse")
    }


def test_une_niche_inconnue_leve_keyerror() -> None:
    with pytest.raises(KeyError):
        tirer_terme(_lexique(hashtags=["a"]), "autre", Aleatoire(5))


# -- le moteur tire les termes (R2) ------------------------------------------------

from datetime import date, timedelta  # noqa: E402

from insta_sender.action.executant import DemandeAction, ResultatAction  # noqa: E402
from insta_sender.action.simule import ExecutantSimule  # noqa: E402
from insta_sender.compte.etat import nouvel_etat  # noqa: E402
from insta_sender.scenario.niches import RechercheNiche  # noqa: E402
from insta_sender.scenario.schema import ReglesWarmup  # noqa: E402
from insta_sender.simulation.parcours import (  # noqa: E402
    clore_journee,
    jouer_session,
    preparer_journee,
)


class Notant(ExecutantSimule):
    """L'executant simule, qui note chaque demande."""

    def __init__(self) -> None:
        self.demandes: list[DemandeAction] = []

    def executer(self, demande: DemandeAction) -> ResultatAction:
        self.demandes.append(demande)
        return super().executer(demande)


def _journee_avec_recherche(
    regles: ReglesWarmup, lexique: LexiqueNiches, jours: int
) -> tuple[list[list[str]], dict[str, str]]:
    """Les termes tapes chaque jour par un compte de la niche `test`, du jour 9 au 9 + jours."""
    etat = nouvel_etat(regles, "chercheur")
    debut = date(2026, 11, 1)
    par_jour: list[list[str]] = []
    for numero in range(9, 9 + jours):
        jour = debut + timedelta(days=numero)
        en_cours = preparer_journee(regles, etat, numero, jour)
        en_cours.recherche = RechercheNiche(lexique, "test")
        notant = Notant()
        for session in en_cours.a_jouer():
            jouer_session(regles, etat, en_cours, session, executant=notant)
        clore_journee(regles, etat, en_cours)
        par_jour.append(
            [d.terme for d in notant.demandes if d.nom == "saisir_terme_recherche" and d.terme]
        )
    return par_jour, etat.recherches_recentes


def test_le_moteur_tape_les_termes_de_la_niche(regles: ReglesWarmup) -> None:
    lexique = _lexique(
        hashtags=[f"h{i}" for i in range(12)], mots_cles=[f"mot {i}" for i in range(8)]
    )
    par_jour, recents = _journee_avec_recherche(regles, lexique, 6)
    tapes = [terme for jour in par_jour for terme in jour]
    assert tapes, "aucune recherche en six jours de maintien"
    attendus = {f"#h{i}" for i in range(12)} | {f"mot {i}" for i in range(8)}
    assert set(tapes) <= attendus
    assert set(recents) <= {t.removeprefix("#") for t in attendus}


def test_un_terme_ne_revient_pas_avant_le_delai(regles: ReglesWarmup) -> None:
    lexique = _lexique(hashtags=[f"h{i}" for i in range(40)])
    par_jour, _ = _journee_avec_recherche(regles, lexique, 8)
    delai = lexique.delai_reprise_jours
    for rang, termes in enumerate(par_jour):
        assert len(termes) == len(set(termes)), "un terme tape deux fois le meme jour"
        # Cherche le jour J, un terme peut revenir a J + delai, pas avant.
        precedents = {t for jour in par_jour[max(0, rang - delai + 1) : rang] for t in jour}
        assert not precedents & set(termes), f"jour {rang} : terme repris trop tot"
