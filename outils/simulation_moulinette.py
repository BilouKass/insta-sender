"""Essai de la moulinette en local : une flotte simulee, de vraies transformations.

    uv run python outils/simulation_moulinette.py
    uv run python outils/simulation_moulinette.py --comptes 3 --preset veryfast
    uv run python outils/simulation_moulinette.py --bibliotheque <dossier> --modele <modele>

Aucun telephone, aucun credit : chaque compte a son telephone et son horloge simules, et
joue J0 a J11 par le meme organisateur que les vraies journees. Seule la moulinette est
la vraie : chaque photo et chaque video publiee est transformee pour de bon.

Sans `--bibliotheque`, une bibliotheque d'essai est fabriquee, avec ce qu'un iPhone
produit (photos couchees a redresser, video avec son) et deux sources refusees, un JPEG
tronque et un HEIC : la journee doit continuer sans elles.

Ecrit dans `donnees/bac_a_sable/moulinette/` (`--sortie`), vide a chaque lancement :

    planche.jpg    la source a gauche, puis sa variante pour quatre comptes
    bilan.json     les controles et les mesures
    medias/        les variantes ; comptes/, journees/, registre.json : l'etat simule

Rend 1 si un controle echoue. Demande `ffmpeg` sur la machine.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import time
from collections import Counter, defaultdict
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw, ImageOps

from insta_sender.contenu.bibliotheque import Bibliotheque, Source, lire_bibliotheque
from insta_sender.contenu.moulinette import ErreurMoulinette
from insta_sender.contenu.publicateur import PublicateurExecutant
from insta_sender.contenu.registre import RegistreFichier
from insta_sender.contenu.source import SourceBibliotheque
from insta_sender.contenu.variantes import EXTENSIONS_VIDEO, MoulinetteLocale
from insta_sender.orchestration.contenu import ContenuDuJour
from insta_sender.orchestration.horloges import HorlogeSimulee
from insta_sender.orchestration.organisateur import (
    PosteSimule,
    ReglagesOrganisateur,
    organiser_jour,
)
from insta_sender.persistance.affectations import Affectation
from insta_sender.persistance.depot import DepotFichiers
from insta_sender.persistance.journees import RegistreJournees
from insta_sender.scenario.chargeur import charger_regles
from insta_sender.scenario.programme import resoudre_programme
from insta_sender.scenario.schema import ReglesWarmup, TypePublication

RACINE = Path(__file__).resolve().parent.parent
REGLES = RACINE / "regles" / "warmup_client.yaml"
SORTIE = RACINE / "donnees" / "bac_a_sable" / "moulinette"
MARQUE = ".simulation_moulinette"
"""Pose dans le dossier de sortie : on ne vide que ce que cet outil a cree."""
DEBUT = date(2026, 11, 2)
JOURS = 12
FUSEAU = "America/Chicago"
MODELE_ESSAI = "essai"


@dataclass
class Mesures:
    """Ce que chaque transformation a coute, et les sources refusees."""

    durees: dict[str, list[float]] = field(default_factory=lambda: defaultdict(list))
    variantes: list[tuple[Source, dict[str, Any], tuple[Path, ...]]] = field(
        default_factory=list
    )
    refus: Counter[str] = field(default_factory=Counter)


class MoulinetteMesuree:
    """La vraie moulinette, chronometree."""

    def __init__(self, vraie: MoulinetteLocale, mesures: Mesures) -> None:
        self._vraie = vraie
        self._mesures = mesures

    def transformer(self, source: Source, parametres: Mapping[str, Any]) -> tuple[Path, ...]:
        """Transforme, et note la duree ou le refus."""
        depart = time.perf_counter()
        try:
            fichiers = self._vraie.transformer(source, parametres)
        except ErreurMoulinette as erreur:
            self._mesures.refus[f"{source.identifiant} : {erreur}"] += 1
            raise
        genre = "video" if _est_video(source.fichiers[0]) else "photo"
        self._mesures.durees[genre].append(time.perf_counter() - depart)
        self._mesures.variantes.append((source, dict(parametres), fichiers))
        return fichiers


def _est_video(fichier: Path) -> bool:
    return fichier.suffix.lower() in EXTENSIONS_VIDEO


# -- la bibliotheque d'essai ------------------------------------------------------------


def fabriquer_bibliotheque(racine: Path, sources: int) -> None:
    """`sources` par type publie pendant le warmup, plus deux posts refuses."""
    tailles = {
        TypePublication.POST: (1080, 1350),
        TypePublication.STORY_MODELE: (1080, 1920),
        TypePublication.STORY_LIFESTYLE: (1080, 1920),
    }
    for type_, taille in tailles.items():
        for rang in range(sources):
            dossier = racine / MODELE_ESSAI / type_.value / f"{rang:02d}"
            dossier.mkdir(parents=True)
            graine = 100 * list(tailles).index(type_) + rang
            # Une sur deux est couchee dans le fichier, comme la range un iPhone.
            _photo_d_essai(dossier / "01.jpg", taille, graine, couchee=rang % 2 == 1)
            if type_ is TypePublication.POST:
                (dossier / "legende.txt").write_text(f"legende {rang}", "utf-8")
    for rang in range(sources):
        dossier = racine / MODELE_ESSAI / TypePublication.REEL.value / f"{rang:02d}"
        dossier.mkdir(parents=True)
        _video_d_essai(dossier / "01.mp4", rang)
        (dossier / "legende.txt").write_text(f"reel {rang}", "utf-8")
    entier = (racine / MODELE_ESSAI / "post" / "00" / "01.jpg").read_bytes()
    for nom, fichier, octets in (
        ("98_tronque", "01.jpg", entier[: len(entier) // 2]),
        ("99_heic", "01.heic", b"\0\0\0\x18ftypheic"),
    ):
        dossier = racine / MODELE_ESSAI / TypePublication.POST.value / nom
        dossier.mkdir(parents=True)
        (dossier / fichier).write_bytes(octets)
        (dossier / "legende.txt").write_text(f"legende {nom}", "utf-8")


def _photo_d_essai(
    chemin: Path, taille: tuple[int, int], graine: int, *, couchee: bool
) -> None:
    """Un degrade, du grain et un repere en haut a gauche : de quoi juger cadre et sens."""
    largeur, hauteur = taille
    y, x = np.mgrid[0:hauteur, 0:largeur]
    phase = graine * 0.7
    couches = [
        128 + 70 * np.sin(x / largeur * 3 + phase + c) * np.cos(y / hauteur * 2 + c)
        for c in (0.0, 2.1, 4.2)
    ]
    grain = np.sin(x * 12.9898 + y * 78.233 + graine) * 43758.5453
    grain = (grain - np.floor(grain) - 0.5) * 12
    pixels = np.clip(np.stack([c + grain for c in couches], axis=2), 0, 255)
    image = Image.fromarray(pixels.astype("uint8"))
    dessin = ImageDraw.Draw(image)
    dessin.ellipse((300, 420, 780, 900), outline="white", width=14)
    dessin.text((60, 60), f"HAUT {graine}", fill="white", font_size=90)
    exif = Image.Exif()
    exif[0x010F] = "Apple"
    if couchee:
        exif[0x0112] = 6
        image = image.transpose(Image.Transpose.ROTATE_90)
    image.save(chemin, quality=95, exif=exif)


def _video_d_essai(chemin: Path, rang: int) -> None:
    duree = 5 + rang % 3
    subprocess.run(
        [
            *("ffmpeg", "-v", "error", "-nostdin", "-y", "-f", "lavfi", "-i"),
            f"testsrc2=s=1080x1920:r=30:d={duree},hue=h={40 * rang},noise=alls=6:allf=t",
            *("-f", "lavfi", "-i", f"sine=f={300 + 40 * rang}:d={duree}"),
            *("-c:v", "libx264", "-preset", "veryfast", "-crf", "20"),
            *("-pix_fmt", "yuv420p", "-c:a", "aac", "-metadata", "title=origine"),
            str(chemin),
        ],
        check=True,
    )


# -- la flotte --------------------------------------------------------------------------


def jouer_la_flotte(
    regles: ReglesWarmup, source: SourceBibliotheque, modele: str, comptes: int, sortie: Path
) -> dict[str, int]:
    """J0 a J11 pour chaque compte, jour apres jour ; rend ce que les journaux disent."""
    affectations = [
        Affectation(f"compte_{n}", f"simule_{n}", f"compte.{n}", FUSEAU, DEBUT, modele=modele)
        for n in range(comptes)
    ]
    horloges = {
        a.compte: HorlogeSimulee(datetime(DEBUT.year, DEBUT.month, DEBUT.day, tzinfo=a.zone))
        for a in affectations
    }
    postes = {compte: PosteSimule(horloge) for compte, horloge in horloges.items()}
    depot = DepotFichiers(sortie / "comptes")
    journees = RegistreJournees(sortie / "journees")
    # Sans plafond de l'agence : ce n'est pas lui qu'on essaie.
    reglages = ReglagesOrganisateur(contenu=ContenuDuJour(source, PublicateurExecutant()))
    bilan: Counter[str] = Counter()
    for rang in range(JOURS):
        jour = DEBUT + timedelta(days=rang)
        for a in affectations:
            horloge, poste = horloges[a.compte], postes[a.compte]
            debut = datetime(jour.year, jour.month, jour.day, tzinfo=a.zone)
            horloge.attendre((debut - horloge.maintenant()).total_seconds())
            poste.credits = 0.0
            organiser_jour(regles, depot, journees, [a], poste, horloge, reglages)
            journal = journees.charger(a.compte, jour)
            bilan["journees"] += 1
            bilan["journees_closes"] += journal is not None and journal.close
            if journal is not None:
                bilan["depots_rates"] += sum(bool(m["echec"]) for m in journal.medias.values())
                bilan["non_retires"] += sum(not m["retire"] for m in journal.medias.values())
        print(f"  J{rang} joue", flush=True)
    bilan["fichiers_deposes"] = sum(len(p.deposes) for p in postes.values())
    return dict(bilan)


# -- les controles ----------------------------------------------------------------------


def _sonde(fichier: Path) -> dict[str, Any]:
    rendu = subprocess.run(
        ["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", fichier],
        check=True,
        capture_output=True,
        text=True,
    )
    donnees: dict[str, Any] = json.loads(rendu.stdout)
    return donnees


def _defaut_photo(source: Path, variante: Path) -> str | None:
    with Image.open(source) as avant, Image.open(variante) as apres:
        attendue = ImageOps.exif_transpose(avant).convert("RGB")
        if attendue.size != apres.size:
            return f"taille {apres.size} au lieu de {attendue.size}"
        if apres.getexif() or "icc_profile" in apres.info:
            return "metadonnees restantes"
        # En tout petit, une photo droite et sa variante se ressemblent ; tournee, non.
        petites = [
            np.asarray(i.convert("RGB").resize((16, 16))).astype(float)
            for i in (attendue, apres)
        ]
        ecart = float(np.abs(petites[0] - petites[1]).mean())
        return f"image trop eloignee de la source ({ecart:.0f})" if ecart > 20 else None


def _defaut_video(source: Path, variante: Path) -> str | None:
    avant, apres = _sonde(source), _sonde(variante)
    image, rendue = (
        next(p for p in s["streams"] if p["codec_type"] == "video") for s in (avant, apres)
    )
    tournee = any(int(d.get("rotation", 0)) % 180 for d in image.get("side_data_list", []))
    attendue = (image["width"] // 2 * 2, image["height"] // 2 * 2)
    if tournee:
        attendue = attendue[::-1]
    if attendue != (rendue["width"], rendue["height"]):
        return f"taille {rendue['width']}x{rendue['height']} au lieu de {attendue}"
    ecart = abs(float(avant["format"]["duration"]) - float(apres["format"]["duration"]))
    if ecart > 0.1:
        return f"duree differente de {ecart:.2f} s"
    etiquettes = set(apres["format"].get("tags", {}))
    restantes = etiquettes - {"major_brand", "minor_version", "compatible_brands", "encoder"}
    return f"metadonnees restantes : {sorted(restantes)}" if restantes else None


def controler(
    mesures: Mesures, source: SourceBibliotheque, flotte: dict[str, int], prevues: int
) -> dict[str, list[str]]:
    """Chaque controle et ses fautes ; une liste vide veut dire qu'il passe."""
    empreintes: dict[str, Path] = {}
    doublons, defauts = [], []
    for origine, _, fichiers in mesures.variantes:
        for avant, apres in zip(origine.fichiers, fichiers, strict=True):
            empreinte = hashlib.sha256(apres.read_bytes()).hexdigest()
            if empreinte in empreintes:
                doublons.append(f"{apres} = {empreintes[empreinte]}")
            empreintes[empreinte] = apres
            examiner = _defaut_video if _est_video(avant) else _defaut_photo
            if defaut := examiner(avant, apres):
                defauts.append(f"{origine.identifiant} -> {apres} : {defaut}")
    entrees = source.registre.entrees()
    recues = Counter((e.compte, e.source) for e in entrees)
    le_jour = Counter((e.date, e.source) for e in entrees)
    return {
        "chaque variante a des octets uniques": doublons,
        "taille, sens, duree et metadonnees corrects": defauts,
        "jamais deux fois la meme source sur un compte": [
            f"{c} {s}" for (c, s), n in recues.items() if n > 1
        ],
        "jamais la meme source le meme jour sur deux comptes": [
            f"{j} {s}" for (j, s), n in le_jour.items() if n > 1
        ],
        "aucune publication ne manque": (
            [] if len(entrees) == prevues else [f"{len(entrees)} sur {prevues}"]
        ),
        "toutes les publications sont conclues": [
            f"{e.compte} {e.source}" for e in entrees if e.issue is None
        ],
        "toutes les journees sont closes, medias retires": [
            f"{cle} : {flotte.get(cle, 0)}"
            for cle in ("depots_rates", "non_retires")
            if flotte.get(cle)
        ]
        + (["journees non closes"] if flotte["journees"] != flotte["journees_closes"] else []),
    }


# -- la planche -------------------------------------------------------------------------


def _vignette(fichier: Path, dossier: Path, hauteur: int = 420) -> Image.Image:
    if _est_video(fichier):
        extraite = dossier / "extraite.png"
        subprocess.run(
            [
                *("ffmpeg", "-v", "error", "-nostdin", "-y", "-ss", "1", "-i", str(fichier)),
                *("-frames:v", "1", "-update", "1", str(extraite)),
            ],
            check=True,
        )
        fichier = extraite
    with Image.open(fichier) as ouverte:
        image = ImageOps.exif_transpose(ouverte).convert("RGB")
    if fichier.name == "extraite.png":
        fichier.unlink()
    return image.resize((round(image.width * hauteur / image.height), hauteur))


def ecrire_planche(mesures: Mesures, chemin: Path, par_source: int = 4) -> None:
    """Une rangee par type : la source, puis ses variantes sur plusieurs comptes."""
    par_type: dict[str, dict[str, list[tuple[Source, tuple[Path, ...]]]]] = {}
    for origine, _, fichiers in mesures.variantes:
        groupe = par_type.setdefault(origine.type.value, {})
        groupe.setdefault(origine.identifiant, []).append((origine, fichiers))
    rangees: list[tuple[str, list[Image.Image]]] = []
    for type_, groupes in par_type.items():
        identifiant, choisies = max(groupes.items(), key=lambda g: (len(g[1]), g[0]))
        images = [_vignette(choisies[0][0].fichiers[0], chemin.parent)]
        images += [_vignette(f[0], chemin.parent) for _, f in choisies[:par_source]]
        rangees.append((f"{type_} : {identifiant}, source puis variantes", images))
    marge, titre = 12, 34
    largeur = max(sum(i.width + marge for i in images) for _, images in rangees) + marge
    hauteur = sum(images[0].height + titre + marge for _, images in rangees) + marge
    planche = Image.new("RGB", (largeur, hauteur), "white")
    dessin = ImageDraw.Draw(planche)
    y = marge
    for texte, images in rangees:
        dessin.text((marge, y), texte, fill="black", font_size=22)
        x = marge
        for image in images:
            planche.paste(image, (x, y + titre))
            x += image.width + marge
        y += images[0].height + titre + marge
    planche.save(chemin, quality=92)


# -- la commande ------------------------------------------------------------------------


def _preparer_sortie(sortie: Path) -> None:
    """Vide le dossier d'un essai precedent ; refuse un dossier qui n'est pas le notre."""
    if sortie.exists() and any(sortie.iterdir()):
        if not (sortie / MARQUE).exists():
            raise SystemExit(f"{sortie} n'est pas vide et ne vient pas de cet outil")
        shutil.rmtree(sortie)
    sortie.mkdir(parents=True, exist_ok=True)
    (sortie / MARQUE).touch()


def _bibliotheque(args: argparse.Namespace, regles: ReglesWarmup) -> tuple[Bibliotheque, str]:
    assert regles.publication is not None
    if args.bibliotheque is None:
        print("bibliotheque d'essai...", flush=True)
        fabriquer_bibliotheque(args.sortie / "bibliotheque", max(9, args.comptes))
        dossier, modele = args.sortie / "bibliotheque", MODELE_ESSAI
    else:
        dossier, modele = args.bibliotheque, args.modele
    bibliotheque = lire_bibliotheque(dossier, regles.publication.types)
    modele = modele or bibliotheque.modeles()[0]
    if modele not in bibliotheque.modeles():
        raise SystemExit(f"modele {modele} absent ; connus : {bibliotheque.modeles()}")
    return bibliotheque, modele


def main() -> int:
    """Joue l'essai et rend 0 si tous les controles passent."""
    analyseur = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    analyseur.add_argument("--comptes", type=int, default=9)
    analyseur.add_argument("--bibliotheque", type=Path, help="une vraie bibliotheque")
    analyseur.add_argument("--modele", help="le modele a jouer, le premier par defaut")
    analyseur.add_argument("--preset", default="medium", help="vitesse de x264")
    analyseur.add_argument("--sortie", type=Path, default=SORTIE)
    args = analyseur.parse_args()

    if shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None:
        raise SystemExit("ffmpeg introuvable : l'installer d'abord")
    regles = charger_regles(REGLES)
    assert regles.publication is not None
    _preparer_sortie(args.sortie)
    bibliotheque, modele = _bibliotheque(args, regles)
    mesures = Mesures()
    source = SourceBibliotheque(
        bibliotheque,
        RegistreFichier(args.sortie / "registre.json"),
        MoulinetteMesuree(
            MoulinetteLocale(args.sortie / "medias", preset=args.preset), mesures
        ),
        regles.publication.sources,
    )
    depart = time.perf_counter()
    flotte = jouer_la_flotte(regles, source, modele, args.comptes, args.sortie)
    duree = time.perf_counter() - depart
    if not mesures.variantes:
        raise SystemExit("aucune publication : verifier le modele et la bibliotheque")
    programme = resoudre_programme(regles)
    prevues = args.comptes * sum(len(programme[n].publications) for n in range(JOURS))
    controles = controler(mesures, source, flotte, prevues)
    ecrire_planche(mesures, args.sortie / "planche.jpg")

    entrees = source.registre.entrees()
    par_type = Counter(e.type.value for e in entrees)
    octets = sum(f.stat().st_size for _, _, fs in mesures.variantes for f in fs)
    bilan = {
        "comptes": args.comptes,
        "preset": args.preset,
        "duree_s": round(duree, 1),
        "publications": dict(par_type),
        "publications_prevues": prevues,
        "flotte": flotte,
        "traitement_s": {
            genre: {
                "nombre": len(d),
                "moyenne": round(sum(d) / len(d), 2),
                "max": round(max(d), 2),
            }
            for genre, d in mesures.durees.items()
        },
        "variantes_mo": round(octets / 1e6, 1),
        "refus": dict(mesures.refus),
        "controles": controles,
    }
    (args.sortie / "bilan.json").write_text(
        json.dumps(bilan, ensure_ascii=False, indent=2), "utf-8"
    )
    print(json.dumps({k: v for k, v in bilan.items() if k != "controles"}, indent=2))
    for nom, fautes in controles.items():
        print(f"{'ECHEC' if fautes else 'ok   '} {nom}")
        for faute in fautes[:5]:
            print(f"        {faute}")
    print(f"planche : {args.sortie / 'planche.jpg'}")
    return 1 if any(controles.values()) else 0


if __name__ == "__main__":
    sys.exit(main())
