"""Ecrire la variante d'une source : les photos par Pillow, les videos par ffmpeg.

Les deux appliquent la meme recette (`contenu.moulinette`) avec les memes formules :
un cadre rogne aux proportions de la source puis remis a sa taille, la luminosite et
le contraste par `(x - 0,5) * contraste + 0,5 + luminosite`, puis la saturation.

Photos. L'orientation EXIF est appliquee avant d'etre retiree : un iPhone tenu droit
enregistre une image couchee et note la rotation a part (la moulinette d'avant le
2026-12-19 perdait cette note et publiait la photo couchee). Les couleurs passent en
sRGB avant que le profil soit retire, sinon une photo Display P3 sort delavee.

Videos. `typed-ffmpeg` ecrit la commande, nous la lancons : il nous faut un delai
maximal et le message de ffmpeg. Le son est copie tel quel s'il est deja en AAC.

Les memes parametres rendent les memes octets sur une meme machine, pas d'une version
de ffmpeg a l'autre. Chaque fichier est ecrit a part puis renomme.

Refuses, a exporter autrement par le client : les videos HDR (les convertir demande
`zscale`, absent du ffmpeg du Mac ; sans conversion elles sortent ternes) et les photos
HEIC, que Pillow ne lit pas.
"""

from __future__ import annotations

import hashlib
import io
import json
import subprocess
from collections.abc import Mapping
from contextlib import suppress
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

from insta_sender.configuration.fichiers import ecrire_atomiquement
from insta_sender.contenu.bibliotheque import Source
from insta_sender.contenu.moulinette import ErreurMoulinette, ParametresVariante

if TYPE_CHECKING:
    from PIL import Image

EXTENSIONS_IMAGE = frozenset({".jpg", ".jpeg", ".png", ".webp"})
EXTENSIONS_VIDEO = frozenset({".mp4", ".mov", ".m4v"})
TRANSFERTS_HDR = frozenset({"arib-std-b67", "smpte2084"})
"""HLG (les iPhone) et PQ."""
DELAI_SONDE_S = 30.0


@dataclass(frozen=True)
class _Cadre:
    """Le rectangle garde, dans l'image telle qu'on la voit."""

    x: int
    y: int
    largeur: int
    hauteur: int


@dataclass(frozen=True)
class _Video:
    """Ce que la sonde dit d'une video, rotation comprise."""

    largeur: int
    hauteur: int
    son: str | None
    """Codec de la premiere piste son, None si la video est muette."""


class MoulinetteLocale:
    """La vraie moulinette, sur la machine qui orchestre ; jamais de reseau."""

    def __init__(
        self, dossier: Path, *, preset: str = "medium", delai_max_s: float = 600.0
    ) -> None:
        self.dossier = dossier
        """Ou ecrire les variantes, un sous-dossier par variante."""
        self.preset = preset
        """Vitesse de x264 : `veryfast` si la machine est trop lente."""
        self.delai_max_s = delai_max_s

    def transformer(self, source: Source, parametres: Mapping[str, Any]) -> tuple[Path, ...]:
        """Ecrit la variante de chaque fichier de la source.

        Raises:
            ErreurMoulinette: un fichier illisible ou refuse, ffmpeg absent, en echec ou
                trop long.
        """
        try:
            variante = ParametresVariante(**parametres)
        except TypeError as erreur:
            raise ErreurMoulinette(f"parametres inconnus : {erreur}") from erreur
        sortie = self.dossier / _nom_de_variante(source, variante)
        fichiers: list[Path] = []
        for rang, fichier in enumerate(source.fichiers):
            extension = fichier.suffix.lower()
            try:
                sortie.mkdir(parents=True, exist_ok=True)
                if extension in EXTENSIONS_IMAGE:
                    cible = sortie / f"{rang:02d}.jpg"
                    ecrire_atomiquement(cible, _photo(fichier, variante))
                elif extension in EXTENSIONS_VIDEO:
                    cible = sortie / f"{rang:02d}.mp4"
                    self._video(fichier, variante, cible)
                else:
                    raise ErreurMoulinette(
                        f"{fichier.name} : format {extension or 'sans extension'} refuse, "
                        "attendu JPEG, PNG, WebP, MP4 ou MOV"
                    )
            except OSError as erreur:
                raise ErreurMoulinette(f"{fichier.name} : {erreur}") from erreur
            fichiers.append(cible)
        return tuple(fichiers)

    def _video(self, fichier: Path, variante: ParametresVariante, cible: Path) -> None:
        """Encode la variante dans un fichier a part, puis la met en place."""
        video = _sonder(fichier)
        provisoire = cible.with_name(f".{cible.stem}.tmp.mp4")
        try:
            _lancer(
                _commande_video(fichier, provisoire, video, variante, self.preset),
                self.delai_max_s,
                fichier,
            )
            provisoire.replace(cible)
        finally:
            with suppress(OSError):
                provisoire.unlink(missing_ok=True)


def _nom_de_variante(source: Source, variante: ParametresVariante) -> str:
    """Un dossier par source et par jeu de parametres, toujours le meme."""
    cle = json.dumps([source.identifiant, asdict(variante)], sort_keys=True)
    return hashlib.sha256(cle.encode("utf-8")).hexdigest()[:16]


def _cadre(largeur: int, hauteur: int, variante: ParametresVariante, pas: int = 1) -> _Cadre:
    """Le cadre garde ; `pas` vaut 2 pour une video, dont la couleur va par paires."""

    def arrondir(valeur: float) -> int:
        return int(valeur / pas) * pas

    garde_l = max(pas, arrondir(largeur * (1 - variante.rognage)))
    garde_h = max(pas, arrondir(hauteur * (1 - variante.rognage)))
    return _Cadre(
        arrondir((largeur - garde_l) * variante.cadre_x),
        arrondir((hauteur - garde_h) * variante.cadre_y),
        garde_l,
        garde_h,
    )


# -- les photos -----------------------------------------------------------------------


def _photo(fichier: Path, variante: ParametresVariante) -> bytes:
    """Les octets JPEG de la variante d'une photo."""
    from PIL import Image, ImageCms, ImageEnhance, ImageOps

    try:
        with Image.open(fichier) as ouverte:
            image = _en_srgb(ImageOps.exif_transpose(ouverte))
        cadre = _cadre(*image.size, variante)
        boite = (cadre.x, cadre.y, cadre.x + cadre.largeur, cadre.y + cadre.hauteur)
        rendue = image.resize(image.size, Image.Resampling.LANCZOS, box=boite)
        rendue = rendue.point(_table_de_tons(variante) * 3)
        rendue = ImageEnhance.Color(rendue).enhance(variante.saturation)
        tampon = io.BytesIO()
        rendue.save(tampon, format="JPEG", quality=variante.qualite_jpeg, optimize=True)
    except (ValueError, SyntaxError, Image.DecompressionBombError, ImageCms.PyCMSError) as err:
        raise ErreurMoulinette(f"{fichier.name} : photo illisible, {err}") from err
    return tampon.getvalue()


def _en_srgb(image: Image.Image) -> Image.Image:
    """L'image en RGB, sans transparence, ses couleurs ramenees au sRGB."""
    from PIL import Image, ImageCms

    profil = image.info.get("icc_profile")
    if image.mode in ("RGBA", "LA", "PA", "P"):
        avec_alpha = image.convert("RGBA")
        fond = Image.new("RGBA", avec_alpha.size, "white")
        image = Image.alpha_composite(fond, avec_alpha).convert("RGB")
    if profil:
        convertie = ImageCms.profileToProfile(
            image,
            ImageCms.ImageCmsProfile(io.BytesIO(profil)),
            ImageCms.createProfile("sRGB"),
            outputMode="RGB",
        )
        assert convertie is not None  # None seulement si `inPlace`
        image = convertie
    rgb = image.convert("RGB")
    rgb.info.clear()  # ni EXIF, ni profil, ni commentaire dans le JPEG ecrit
    return rgb


def _table_de_tons(variante: ParametresVariante) -> list[int]:
    """Luminosite et contraste pour les 256 niveaux, comme le filtre `eq` de ffmpeg."""
    return [
        min(
            255,
            max(
                0,
                round(255 * ((n / 255 - 0.5) * variante.contraste + 0.5 + variante.luminosite)),
            ),
        )
        for n in range(256)
    ]


# -- les videos -----------------------------------------------------------------------


def _sonder(fichier: Path) -> _Video:
    """Dimensions affichees et son d'une video ; refuse le HDR."""
    brut = _lancer(
        ["ffprobe", "-v", "error", "-show_streams", "-of", "json", str(fichier)],
        DELAI_SONDE_S,
        fichier,
    )
    pistes: list[dict[str, Any]] = json.loads(brut).get("streams", [])
    image = next((p for p in pistes if p.get("codec_type") == "video"), None)
    if image is None:
        raise ErreurMoulinette(f"{fichier.name} : aucune image dans cette video")
    if image.get("color_transfer") in TRANSFERTS_HDR:
        raise ErreurMoulinette(
            f"{fichier.name} : video HDR refusee, a exporter en SDR (Rec. 709)"
        )
    largeur, hauteur = int(image["width"]), int(image["height"])
    rotation = next(
        (int(d["rotation"]) for d in image.get("side_data_list", []) if "rotation" in d), 0
    )
    if rotation % 180:
        # ffmpeg redresse l'image avant nos filtres : le cadre se calcule redresse.
        largeur, hauteur = hauteur, largeur
    son = next((p.get("codec_name") for p in pistes if p.get("codec_type") == "audio"), None)
    return _Video(largeur, hauteur, son)


def _commande_video(
    fichier: Path, cible: Path, video: _Video, variante: ParametresVariante, preset: str
) -> list[str]:
    """La commande ffmpeg de la variante."""
    import ffmpeg

    cadre = _cadre(video.largeur, video.hauteur, variante, pas=2)
    entree = ffmpeg.input(str(fichier))
    image = (
        entree.video_stream(0)
        .crop(
            out_w=str(cadre.largeur), out_h=str(cadre.hauteur), x=str(cadre.x), y=str(cadre.y)
        )
        .scale(w=str(video.largeur // 2 * 2), h=str(video.hauteur // 2 * 2), flags="lanczos")
        .setsar(sar="1")
        .eq(
            brightness=str(variante.luminosite),
            contrast=str(variante.contraste),
            saturation=str(variante.saturation),
        )
    )
    pistes = [image] if video.son is None else [image, entree.audio_stream(0)]
    commande = ffmpeg.output(
        *pistes,
        filename=str(cible),
        vcodec="libx264",
        acodec=None if video.son is None else ("copy" if video.son == "aac" else "aac"),
        pix_fmt="yuv420p",
        map_metadata="-1",
        map_chapters="-1",
        extra_options={
            "crf": variante.crf,
            "preset": preset,
            "movflags": "+faststart",
            # Sans date ni version : les memes parametres rendent les memes octets.
            "fflags": "+bitexact",
            "flags:v": "+bitexact",
        },
    ).compile(overwrite_output=True)
    return [commande[0], "-hide_banner", "-loglevel", "error", "-nostdin", *commande[1:]]


def _lancer(commande: list[str], delai_s: float, fichier: Path) -> str:
    """Lance ffmpeg ou ffprobe et rend sa sortie ; toute panne dit de quel fichier."""
    try:
        fini = subprocess.run(
            commande, capture_output=True, text=True, errors="replace", timeout=delai_s
        )
    except FileNotFoundError as erreur:
        raise ErreurMoulinette(f"{commande[0]} introuvable : installer ffmpeg") from erreur
    except subprocess.TimeoutExpired as erreur:
        raise ErreurMoulinette(
            f"{fichier.name} : {commande[0]} depasse {delai_s:.0f} s"
        ) from erreur
    if fini.returncode != 0:
        message = fini.stderr.strip()[-300:]
        raise ErreurMoulinette(f"{fichier.name} : {commande[0]} echoue, {message}")
    return fini.stdout
