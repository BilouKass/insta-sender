"""Les stats Instagram, lues dans le suivi d'ALI Remote, contre le faux serveur.

Les formes sont celles relevees le 2026-11-30 sur `GET /instagram/accounts` et
`GET /instagram/posts` (compte `avacamroll7` du 1953), chiffres arrondis.
"""

from __future__ import annotations

from typing import Any

import pytest
from pydantic import SecretStr

from insta_sender.configuration.parametres import Parametres
from insta_sender.interface import appareils
from insta_sender.interface.operations import Contexte, ErreurOperation
from insta_sender.transport import aliremote
from insta_sender.transport.aliremote import PlateformeAli, depuis_options
from insta_sender.transport.aliremote.client import URL_DEFAUT
from tests.aliremote_simule import CLE, ServeurAli

COMPTE_ID = "4789867d-3eb4-4bfb-a84f-0f7d67ac04a1"
COMPTE = {
    "id": COMPTE_ID,
    "username": "avacamroll7",
    "full_name": "ava <3",
    "status": "active",
    "tracking": True,
    "followers": 254,
    "followers_change": -10,
    "followers_change_pct": -3.79,
    "sparkline": [254, 253, 253, 256, 254],
    "posts": 7,
    "views": 11265,
    "new_views": 101,
    "device": {"id": "ph_7868eba358664b45ba99", "name": "1953 · avacamroll7"},
    "cadence": "normal",
    "next_check_at": None,
    "last_refreshed_at": "2026-11-28T11:17:01.961Z",
    "added_at": "2026-11-13T08:15:31.457Z",
}


def _post(code: str, vues: int, compte: str = COMPTE_ID) -> dict[str, Any]:
    return {
        "id": f"id-{code}",
        "code": code,
        "kind": "reel",
        "url": f"https://www.instagram.com/reel/{code}/",
        "account_id": compte,
        "username": "avacamroll7",
        "device_name": "1953 · avacamroll7",
        "groups": [],
        "caption": "une legende",
        "taken_at": "2026-11-10T15:33:58.000Z",
        "views": vues,
        "likes": 8,
        "comments": 0,
        "new_views": 4.0,
        "viral": False,
        "engagement": 0.0047,
    }


@pytest.fixture
def serveur() -> ServeurAli:
    serveur = ServeurAli()
    serveur.comptes_instagram = [COMPTE]
    serveur.posts_instagram = [_post("A", 1701), _post("B", 1666), _post("C", 9, "autre")]
    return serveur


def _plateforme(serveur: ServeurAli) -> PlateformeAli:
    return depuis_options(cle=CLE, url=URL_DEFAUT, transport=serveur.transport())


def test_les_comptes_suivis_se_lisent(serveur: ServeurAli) -> None:
    (compte,) = _plateforme(serveur).suivi_instagram().comptes("30d")
    assert (compte.pseudo, compte.abonnes, compte.variation_abonnes) == (
        "avacamroll7",
        254,
        -10,
    )
    assert (compte.publications, compte.vues, compte.appareil) == (
        7,
        11265,
        "ph_7868eba358664b45ba99",
    )
    (requete,) = [r for r in serveur.requetes if r.url.path.endswith("/instagram/accounts")]
    assert requete.url.params["window"] == "30d"


def test_les_publications_d_un_compte_se_lisent_avec_leurs_chiffres(
    serveur: ServeurAli,
) -> None:
    suivi = _plateforme(serveur).suivi_instagram()
    publications, tronque = suivi.publications(compte=COMPTE_ID, limite=1)
    assert tronque
    (premiere,) = publications
    assert (premiere.genre, premiere.vues, premiere.likes, premiere.nouvelles_vues) == (
        "reel",
        1701,
        8,
        4,
    )


@pytest.mark.parametrize(
    "options", [{"fenetre": "2j"}, {"tri": "likes"}, {"limite": 0}, {"limite": 201}]
)
def test_une_demande_invalide_est_refusee_avant_tout_appel(
    serveur: ServeurAli, options: dict[str, Any]
) -> None:
    with pytest.raises(ValueError):
        _plateforme(serveur).suivi_instagram().publications(**options)
    assert serveur.requetes == []


@pytest.fixture
def contexte(serveur: ServeurAli, monkeypatch: pytest.MonkeyPatch) -> Contexte:
    monkeypatch.setattr(aliremote, "depuis_options", lambda **_: _plateforme(serveur))
    parametres = Parametres(_env_file=None)  # type: ignore[call-arg]
    parametres.aliremote_cle = SecretStr(CLE)
    return Contexte(parametres, None)  # type: ignore[arg-type]


def test_la_ligne_de_commande_rend_les_comptes(contexte: Contexte) -> None:
    (compte,) = appareils.stats_comptes(contexte)
    assert compte["pseudo"] == "avacamroll7" and compte["abonnes"] == 254


def test_les_publications_se_filtrent_par_pseudo(contexte: Contexte) -> None:
    donnees = appareils.stats_publications(contexte, pseudo="@avacamroll7")
    assert [p["code"] for p in donnees["publications"]] == ["A", "B"]
    assert donnees["tronque"] is False


def test_un_pseudo_non_suivi_est_un_compte_inconnu(contexte: Contexte) -> None:
    with pytest.raises(ErreurOperation) as erreur:
        appareils.stats_publications(contexte, pseudo="personne")
    assert erreur.value.code == "compte.inconnu"


def test_sans_cle_ali_pas_de_stats() -> None:
    contexte = Contexte(Parametres(_env_file=None), None)  # type: ignore[arg-type,call-arg]
    contexte.parametres.aliremote_cle = None
    with pytest.raises(ErreurOperation) as erreur:
        appareils.stats_comptes(contexte)
    assert erreur.value.code == "argument"


def test_le_suivi_est_une_capacite_du_contrat() -> None:
    """ALI suit les comptes ; le rejeu, non : l'interface le lit par le contrat."""
    from insta_sender.transport.fabrique import ouvrir_plateforme

    assert ouvrir_plateforme("rejeu").suivi_instagram() is None
    assert depuis_options(cle=CLE).suivi_instagram() is not None
