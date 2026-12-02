"""Le contenu vu du site (T1, 2026-12-02) : bibliotheque, stock, vignettes, stats, medias.

La bibliotheque est rangee sur disque dans un dossier jetable ; les stats viennent
du faux serveur ALI ; les medias se deposent sur le rejeu. Aucun telephone, aucun
credit.
"""

from __future__ import annotations

import io
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from pydantic import SecretStr

from insta_sender.configuration.parametres import Parametres
from insta_sender.contenu.registre import EntreeRegistre, RegistreFichier
from insta_sender.interface import operations
from insta_sender.interface.api import ConfigurationApi, creer_application
from insta_sender.interface.appareils import RegistreAppareils
from insta_sender.interface.operations import Contexte, ErreurOperation
from insta_sender.persistance.affectations import Affectation, RegistreAffectations
from insta_sender.persistance.depot import DepotFichiers
from insta_sender.scenario.schema import TypePublication
from insta_sender.transport import aliremote
from insta_sender.transport.aliremote import depuis_options
from insta_sender.transport.aliremote.client import URL_DEFAUT
from insta_sender.transport.fabrique import ouvrir_plateforme
from tests.aliremote_simule import CLE, ServeurAli


def _image(chemin: Path, couleur: tuple[int, int, int]) -> None:
    chemin.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (1080, 1350), couleur).save(chemin, format="JPEG")


@pytest.fixture
def contexte(tmp_path: Path, chemin_regles: Path) -> Contexte:
    bibliotheque = tmp_path / "bibliotheque"
    for rang in range(3):
        source = bibliotheque / "ava" / "post" / f"plage_{rang:02d}"
        _image(source / "photo.jpg", (40 * rang, 90, 160))
        (source / "legende.txt").write_text(f"legende {rang}", encoding="utf-8")
    _image(bibliotheque / "ava" / "story_modele" / "miroir" / "story.jpg", (200, 30, 30))
    video = bibliotheque / "ava" / "reel" / "danse"
    video.mkdir(parents=True)
    (video / "danse.mp4").write_bytes(b"\x00\x00\x00 ftypisom")
    (video / "legende.txt").write_text("un reel", encoding="utf-8")
    parametres = Parametres(  # type: ignore[call-arg]
        _env_file=None,
        dossier_donnees=tmp_path / "donnees",
        regles=chemin_regles,
        plateforme="rejeu",
        bibliotheque=bibliotheque,
    )
    parametres.aliremote_cle = None
    contexte = Contexte(parametres, DepotFichiers(parametres.dossier_comptes))
    affectations = RegistreAffectations(parametres.fichier_affectations)
    affectations.affecter(
        Affectation(
            "ava_1", "ph_a", "ava.un", "America/Chicago", date(2026, 11, 24), modele="ava"
        )
    )
    affectations.affecter(
        Affectation("ava_2", "ph_a", "ava.deux", "America/Chicago", date(2026, 11, 25))
    )
    parametres.dossier_donnees.mkdir(parents=True, exist_ok=True)
    RegistreFichier(parametres.dossier_donnees / "registre_derivation.json").reserver(
        EntreeRegistre(
            "ava/post/plage_01", "ava", "ava_1", TypePublication.POST, date(2026, 11, 27)
        )
    )
    return contexte


def _client(contexte: Contexte) -> TestClient:
    registre = RegistreAppareils(
        lambda: ouvrir_plateforme("rejeu", imiter="aliremote", appareils=1, dessin=True),
        nettoyage_auto=False,
    )
    application = creer_application(lambda: contexte, ConfigurationApi(), telephones=registre)
    return TestClient(application, base_url="http://localhost")


# -- bibliotheque -----------------------------------------------------------------


def test_la_bibliotheque_dit_ses_sources_et_leurs_publications(contexte: Contexte) -> None:
    rendu = operations.lister_bibliotheque(contexte)
    assert rendu["sources"] == 5
    (modele,) = rendu["modeles"]
    types = {t["type"]: t["sources"] for t in modele["types"]}
    assert list(types) == ["post", "story_modele", "reel"]  # l'ordre de TypePublication
    plage = next(s for s in types["post"] if s["identifiant"] == "ava/post/plage_01")
    assert plage["legende"] == "legende 1" and plage["images"] == [0]
    assert plage["publications"] == [{"compte": "ava_1", "date": "2026-11-27", "issue": None}]
    assert types["reel"][0]["images"] == []  # une video n'a pas de vignette


def test_le_stock_d_un_compte_ne_compte_que_les_sources_jamais_prises(
    contexte: Contexte,
) -> None:
    (stock,) = operations.lister_bibliotheque(contexte)["comptes"]  # ava_2 n'a pas de modele
    assert stock == {
        "compte": "ava_1",
        "modele": "ava",
        "publiees": 1,
        "restantes": {"post": 2, "story_modele": 1, "reel": 1},
    }


def test_sans_bibliotheque_le_site_le_dit(contexte: Contexte) -> None:
    contexte.parametres.bibliotheque = None
    with pytest.raises(ErreurOperation, match="INSTA_BIBLIOTHEQUE"):
        operations.lister_bibliotheque(contexte)


def test_la_vignette_est_un_petit_jpeg(contexte: Contexte) -> None:
    reponse = _client(contexte).get(
        "/bibliotheque/vignette", params={"source": "ava/post/plage_00", "taille": 120}
    )
    assert reponse.status_code == 200 and reponse.headers["content-type"] == "image/jpeg"
    with Image.open(io.BytesIO(reponse.content)) as image:
        assert max(image.size) == 120


@pytest.mark.parametrize(
    ("source", "rang", "attendu"),
    [
        ("ava/reel/danse", 0, "n'est pas une image"),
        ("ava/post/plage_00", 3, "pas de fichier de rang 3"),
        ("../../etc/passwd", 0, "source inconnue"),
    ],
)
def test_une_vignette_impossible_est_refusee(
    contexte: Contexte, source: str, rang: int, attendu: str
) -> None:
    reponse = _client(contexte).get(
        "/bibliotheque/vignette", params={"source": source, "rang": rang}
    )
    assert reponse.status_code == 400
    assert attendu in reponse.json()["erreurs"][0]["message"]


# -- stats ------------------------------------------------------------------------


def test_les_stats_passent_par_l_api(
    contexte: Contexte, monkeypatch: pytest.MonkeyPatch
) -> None:
    serveur = ServeurAli()
    serveur.comptes_instagram = [
        {"id": "x", "username": "ava.un", "status": "active", "tracking": True,
         "followers": 254, "followers_change": 3, "posts": 7, "views": 11265,
         "new_views": 24, "device": {"id": "ph_a"}, "last_refreshed_at": None}
    ]  # fmt: skip
    monkeypatch.setattr(
        aliremote,
        "depuis_options",
        lambda **_: depuis_options(cle=CLE, url=URL_DEFAUT, transport=serveur.transport()),
    )
    contexte.parametres.aliremote_cle = SecretStr(CLE)
    client = _client(contexte)
    comptes = client.get("/stats/comptes", params={"fenetre": "24h"}).json()
    assert comptes["donnees"][0]["abonnes"] == 254
    publications = client.get("/stats/publications", params={"limite": 5}).json()
    assert publications["ok"] and publications["donnees"]["publications"] == []
    assert client.get("/stats/publications", params={"limite": 500}).status_code == 400


def test_sans_cle_ali_les_stats_le_disent(contexte: Contexte) -> None:
    reponse = _client(contexte).get("/stats/comptes")
    assert reponse.status_code == 400
    assert "ALIREMOTE_APIKEY" in reponse.json()["erreurs"][0]["message"]


# -- medias -----------------------------------------------------------------------


def test_un_media_se_depose_se_liste_et_se_retire_par_l_api(contexte: Contexte) -> None:
    client = _client(contexte)
    telephone = client.get("/appareils").json()["donnees"][0]["identifiant"]
    depot = client.post(
        f"/appareils/{telephone}/medias",
        params={"nom": "../../photo.jpg"},
        content=b"\xff\xd8 photo",
        headers={"Content-Type": "application/octet-stream"},
    ).json()
    assert depot["ok"], depot
    reference = depot["donnees"]["reference"]
    assert depot["donnees"]["fichier"].endswith("_photo.jpg")  # le chemin n'est pas garde
    # Le fichier recu n'est garde que le temps de l'envoi.
    assert not list((contexte.parametres.dossier_donnees / "televersements").iterdir())
    medias = client.get(f"/appareils/{telephone}/medias").json()["donnees"]
    assert [m["reference"] for m in medias if m["present"]] == [reference]
    retrait = client.delete(f"/appareils/{telephone}/medias/{reference}").json()
    assert retrait["donnees"] == {"reference": reference, "retire": True}
    assert not [
        m
        for m in client.get(f"/appareils/{telephone}/medias").json()["donnees"]
        if m["present"]
    ]


@pytest.mark.parametrize(("nom", "corps"), [("script.sh", b"x"), ("photo.jpg", b"")])
def test_un_depot_suspect_est_refuse_avant_tout_envoi(
    contexte: Contexte, nom: str, corps: bytes
) -> None:
    client = _client(contexte)
    telephone = client.get("/appareils").json()["donnees"][0]["identifiant"]
    reponse = client.post(f"/appareils/{telephone}/medias", params={"nom": nom}, content=corps)
    assert reponse.status_code == 400
    assert client.get(f"/appareils/{telephone}/medias").json()["donnees"] == []
