"""La moulinette : la recette, les photos et les videos, sur de vrais fichiers fabriques ici.

Tout tourne en local, sans telephone. Les tests de video demandent `ffmpeg` sur la
machine et sont sautes sans lui.
"""

from __future__ import annotations

import io
import json
import shutil
import subprocess
from datetime import date
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from PIL import Image, ImageCms

from insta_sender.contenu import variantes
from insta_sender.contenu.bibliotheque import Bibliotheque, Source
from insta_sender.contenu.moulinette import RECETTE, ErreurMoulinette, tirer_parametres
from insta_sender.contenu.registre import RegistreMemoire
from insta_sender.contenu.source import ESSAIS_MAX, SourceBibliotheque
from insta_sender.contenu.variantes import MoulinetteLocale
from insta_sender.scenario.schema import ReglesWarmup, TypePublication

avec_ffmpeg = pytest.mark.skipif(
    shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None,
    reason="ffmpeg absent de cette machine",
)
NEUTRES: dict[str, Any] = {
    "recette": 1,
    "rognage": 0.0,
    "cadre_x": 0.5,
    "cadre_y": 0.5,
    "luminosite": 0.0,
    "contraste": 1.0,
    "saturation": 1.0,
    "qualite_jpeg": 96,
    "crf": 18,
}
"""Des parametres qui ne changent rien : ce qui reste vient du chemin lui-meme."""


def _source(*fichiers: Path, type_: TypePublication = TypePublication.POST) -> Source:
    return Source(f"ava/{type_.value}/00", "ava", type_, fichiers, "x")


def _ffmpeg(*arguments: str) -> None:
    subprocess.run(["ffmpeg", "-v", "error", "-y", *arguments], check=True)


def _video(chemin: Path, *, son: bool = True, options: tuple[str, ...] = ()) -> Path:
    """Une seconde de mire, 320 x 568, avec un son et un titre a retirer."""
    entrees = ["-f", "lavfi", "-i", "testsrc2=s=320x568:r=30:d=1"]
    if son:
        entrees += ["-f", "lavfi", "-i", "sine=d=1", "-c:a", "aac"]
    _ffmpeg(
        *entrees, "-c:v", "libx264", "-pix_fmt", "yuv420p",
        "-metadata", "title=secret", *options, str(chemin),
    )  # fmt: skip
    return chemin


def _sonde(chemin: Path) -> dict[str, Any]:
    rendu = subprocess.run(
        ["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(chemin)],
        check=True,
        capture_output=True,
        text=True,
    )
    donnees: dict[str, Any] = json.loads(rendu.stdout)
    return donnees


# -- la recette -----------------------------------------------------------------------


def test_les_parametres_restent_dans_la_recette() -> None:
    source = _source(Path("x.jpg"))
    tirages = [tirer_parametres(f"compte_{n}", source) for n in range(500)]
    for p in tirages:
        assert RECETTE.rognage[0] <= p["rognage"] <= RECETTE.rognage[1]
        assert 0 <= p["cadre_x"] <= 1 and 0 <= p["cadre_y"] <= 1
        assert abs(p["luminosite"]) <= 0.03
        assert abs(p["contraste"] - 1) <= 0.0301 and abs(p["saturation"] - 1) <= 0.0301
        assert 88 <= p["qualite_jpeg"] <= 96 and 18 <= p["crf"] <= 22
    assert len({json.dumps(p) for p in tirages}) == 500
    # Les parametres partent au registre, en JSON : rien ne doit s'y perdre.
    assert json.loads(json.dumps(tirages[0])) == tirages[0]


# -- les photos -----------------------------------------------------------------------


def _photo(chemin: Path, taille: tuple[int, int] = (320, 400), **options: Any) -> Path:
    hauteur, largeur = taille[1], taille[0]
    y, x = np.mgrid[0:hauteur, 0:largeur]
    pixels = np.stack([60 + x % 120, 60 + y % 120, 90 + (x + y) % 90], axis=2)
    Image.fromarray(pixels.astype("uint8")).save(chemin, **options)
    return chemin


def test_une_photo_a_des_octets_propres_a_chaque_compte(tmp_path: Path) -> None:
    source = _source(_photo(tmp_path / "a.jpg"))
    moulinette = MoulinetteLocale(tmp_path / "medias")
    (un,) = moulinette.transformer(source, tirer_parametres("compte_1", source))
    octets = un.read_bytes()
    (deux,) = moulinette.transformer(source, tirer_parametres("compte_2", source))
    (encore,) = moulinette.transformer(source, tirer_parametres("compte_1", source))
    assert encore == un and encore.read_bytes() == octets
    assert deux != un and deux.read_bytes() != octets
    with Image.open(un) as image:
        assert image.size == (320, 400)  # rognee, puis remise a sa taille


def test_une_photo_d_iphone_est_redressee_et_sans_metadonnees(tmp_path: Path) -> None:
    # Couchee dans le fichier, avec « tourner de 90 degres » note a part ; le bandeau
    # bleu, en haut du fichier, se voit donc a droite.
    couchee = Image.new("RGB", (400, 300), (200, 0, 0))
    couchee.paste((0, 0, 200), (0, 0, 400, 60))
    exif = Image.Exif()
    exif[0x0112] = 6
    exif[0x010F] = "Apple"
    couchee.save(tmp_path / "a.jpg", exif=exif, quality=95)
    source = _source(tmp_path / "a.jpg")
    (rendue,) = MoulinetteLocale(tmp_path / "m").transformer(source, NEUTRES)
    with Image.open(rendue) as image:
        assert image.size == (300, 400)
        a_droite, a_gauche = image.getpixel((280, 200)), image.getpixel((20, 200))
        assert isinstance(a_droite, tuple) and a_droite[2] > 150
        assert isinstance(a_gauche, tuple) and a_gauche[0] > 150
        assert not image.getexif() and "icc_profile" not in image.info
    assert b"Apple" not in rendue.read_bytes()


def test_le_profil_de_couleur_est_applique_avant_d_etre_retire(tmp_path: Path) -> None:
    # Un profil dont le rouge et le bleu sont echanges : une lecture qui l'ignore se voit.
    profil = bytearray(ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes())
    rouge, bleu = profil.index(b"rXYZ"), profil.index(b"bXYZ")
    profil[rouge : rouge + 4], profil[bleu : bleu + 4] = b"bXYZ", b"rXYZ"
    Image.new("RGB", (64, 64), (220, 30, 30)).save(
        tmp_path / "a.jpg", icc_profile=bytes(profil), quality=95
    )
    source = _source(tmp_path / "a.jpg")
    (rendue,) = MoulinetteLocale(tmp_path / "m").transformer(source, NEUTRES)
    with Image.open(rendue) as image:
        pixel = image.getpixel((32, 32))
        assert isinstance(pixel, tuple) and pixel[2] > pixel[0] + 100


def test_la_transparence_devient_blanche(tmp_path: Path) -> None:
    Image.new("RGBA", (64, 64), (0, 0, 0, 0)).save(tmp_path / "a.png")
    (rendue,) = MoulinetteLocale(tmp_path / "m").transformer(
        _source(tmp_path / "a.png"), NEUTRES
    )
    with Image.open(rendue) as image:
        assert image.getpixel((32, 32)) == (255, 255, 255)


def test_la_luminosite_suit_le_parametre(tmp_path: Path) -> None:
    Image.new("RGB", (64, 64), (128, 128, 128)).save(tmp_path / "a.png")
    (rendue,) = MoulinetteLocale(tmp_path / "m").transformer(
        _source(tmp_path / "a.png"), NEUTRES | {"luminosite": 0.03}
    )
    with Image.open(rendue) as image:
        pixel = image.getpixel((32, 32))
        assert isinstance(pixel, tuple) and abs(pixel[0] - 136) <= 1  # 128 + 3 % de 255


def test_un_carrousel_rend_ses_fichiers_dans_l_ordre(tmp_path: Path) -> None:
    for rang, gris in enumerate((40, 120, 200)):
        Image.new("RGB", (64, 64), (gris, gris, gris)).save(tmp_path / f"{rang}.png")
    source = _source(
        *(tmp_path / f"{r}.png" for r in range(3)), type_=TypePublication.CARROUSEL
    )
    rendus = MoulinetteLocale(tmp_path / "m").transformer(source, NEUTRES)
    assert [f.name for f in rendus] == ["00.jpg", "01.jpg", "02.jpg"]
    niveaux = [np.asarray(Image.open(io.BytesIO(f.read_bytes()))).mean() for f in rendus]
    assert niveaux == sorted(niveaux)


# -- les videos -----------------------------------------------------------------------


@avec_ffmpeg
def test_une_video_garde_sa_taille_sa_duree_et_son_son(tmp_path: Path) -> None:
    source = _source(_video(tmp_path / "a.mp4"), type_=TypePublication.REEL)
    moulinette = MoulinetteLocale(tmp_path / "m", preset="veryfast")
    (un,) = moulinette.transformer(source, tirer_parametres("compte_1", source))
    octets = un.read_bytes()
    (encore,) = moulinette.transformer(source, tirer_parametres("compte_1", source))
    (deux,) = moulinette.transformer(source, tirer_parametres("compte_2", source))
    assert encore.read_bytes() == octets != deux.read_bytes()
    sonde = _sonde(un)
    image, son = sonde["streams"]
    assert (image["width"], image["height"], image["codec_name"]) == (320, 568, "h264")
    assert image["pix_fmt"] == "yuv420p" and image["nb_frames"] == "30"
    assert son["codec_name"] == "aac"
    assert abs(float(sonde["format"]["duration"]) - 1.0) < 0.1
    assert "title" not in sonde["format"]["tags"] and b"secret" not in octets
    assert [f.name for f in un.parent.iterdir()] == ["00.mp4"]  # aucun provisoire laisse


@avec_ffmpeg
def test_une_video_muette_passe(tmp_path: Path) -> None:
    source = _source(_video(tmp_path / "a.mp4", son=False), type_=TypePublication.REEL)
    (rendue,) = MoulinetteLocale(tmp_path / "m").transformer(source, NEUTRES)
    assert [p["codec_type"] for p in _sonde(rendue)["streams"]] == ["video"]


@avec_ffmpeg
def test_une_video_d_iphone_est_redressee(tmp_path: Path) -> None:
    droite = _video(tmp_path / "droite.mp4")
    _ffmpeg("-display_rotation", "90", "-i", str(droite), "-c", "copy", str(tmp_path / "a.mov"))
    assert _sonde(tmp_path / "a.mov")["streams"][0]["width"] == 320
    source = _source(tmp_path / "a.mov", type_=TypePublication.REEL)
    (rendue,) = MoulinetteLocale(tmp_path / "m").transformer(source, NEUTRES)
    image = _sonde(rendue)["streams"][0]
    assert (image["width"], image["height"]) == (568, 320)
    assert not image.get("side_data_list")


@avec_ffmpeg
def test_une_video_hdr_est_refusee(tmp_path: Path) -> None:
    hdr = ("-x264-params", "colorprim=bt2020:transfer=arib-std-b67:colormatrix=bt2020nc")
    source = _source(_video(tmp_path / "a.mp4", options=hdr), type_=TypePublication.REEL)
    with pytest.raises(ErreurMoulinette, match="HDR"):
        MoulinetteLocale(tmp_path / "m").transformer(source, NEUTRES)


@avec_ffmpeg
def test_une_video_trop_longue_a_traiter_ne_laisse_rien(tmp_path: Path) -> None:
    source = _source(_video(tmp_path / "a.mp4"), type_=TypePublication.REEL)
    with pytest.raises(ErreurMoulinette, match="depasse"):
        MoulinetteLocale(tmp_path / "m", delai_max_s=0.001).transformer(source, NEUTRES)
    assert [f for f in (tmp_path / "m").rglob("*") if f.is_file()] == []


# -- les refus ------------------------------------------------------------------------


@pytest.mark.parametrize(("nom", "motif"), [("a.jpg", "a.jpg"), ("a.heic", "refuse")])
def test_un_fichier_illisible_ou_inconnu_est_refuse(
    tmp_path: Path, nom: str, motif: str
) -> None:
    (tmp_path / nom).write_bytes(b"pas une image")
    with pytest.raises(ErreurMoulinette, match=motif):
        MoulinetteLocale(tmp_path / "m").transformer(_source(tmp_path / nom), NEUTRES)


def test_une_photo_tronquee_est_refusee(tmp_path: Path) -> None:
    entiere = _photo(tmp_path / "entiere.jpg").read_bytes()
    (tmp_path / "a.jpg").write_bytes(entiere[: len(entiere) // 2])
    with pytest.raises(ErreurMoulinette):
        MoulinetteLocale(tmp_path / "m").transformer(_source(tmp_path / "a.jpg"), NEUTRES)


def test_sans_ffmpeg_l_erreur_le_dit(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / "a.mp4").write_bytes(b"x")
    monkeypatch.setenv("PATH", str(tmp_path))
    with pytest.raises(ErreurMoulinette, match="installer ffmpeg"):
        MoulinetteLocale(tmp_path / "m").transformer(_source(tmp_path / "a.mp4"), NEUTRES)


class _Refuse:
    """Une moulinette en panne, qui compte ses appels."""

    def __init__(self) -> None:
        self.appels = 0

    def transformer(self, source: Source, parametres: object) -> tuple[Path, ...]:
        self.appels += 1
        raise ErreurMoulinette("panne")


def test_une_panne_generale_ne_parcourt_pas_toute_la_bibliotheque(
    regles: ReglesWarmup,
) -> None:
    assert regles.publication is not None
    sources = [
        Source(f"ava/post/{n}", "ava", TypePublication.POST, (Path("x.jpg"),), f"legende {n}")
        for n in range(9)
    ]
    registre, moulinette = RegistreMemoire(), _Refuse()
    choix = SourceBibliotheque(
        Bibliotheque(sources, regles.publication.types),
        registre,
        moulinette,
        regles.publication.sources,
    )
    assert choix.proposer("c1", "ava", TypePublication.POST, date(2026, 12, 19)) is None
    assert moulinette.appels == ESSAIS_MAX
    assert registre.entrees() == ()


class _RefuseCertaines:
    """Refuse les sources dont l'identifiant finit par `casse`, rend les autres."""

    def transformer(self, source: Source, parametres: object) -> tuple[Path, ...]:
        if source.identifiant.endswith("casse"):
            raise ErreurMoulinette("abime")
        return source.fichiers


def test_des_sources_cassees_n_affament_aucun_compte(regles: ReglesWarmup) -> None:
    # Neuf posts valables pour neuf comptes et neuf jours : juste assez, si la rotation
    # saute les sources cassees sans se melanger.
    assert regles.publication is not None
    noms = [f"{n}" for n in range(9)] + ["3_casse", "9_casse"]
    sources = [
        Source(f"ava/post/{n}", "ava", TypePublication.POST, (Path("x.jpg"),), f"legende {n}")
        for n in noms
    ]
    choix = SourceBibliotheque(
        Bibliotheque(sources, regles.publication.types),
        RegistreMemoire(),
        _RefuseCertaines(),
        regles.publication.sources,
    )
    for jour in range(1, 10):
        for compte in range(9):
            media = choix.proposer(
                f"compte_{compte}", "ava", TypePublication.POST, date(2026, 12, jour)
            )
            assert media is not None, f"compte_{compte} sans post le jour {jour}"


def test_les_extensions_ne_se_recouvrent_pas() -> None:
    assert not variantes.EXTENSIONS_IMAGE & variantes.EXTENSIONS_VIDEO
