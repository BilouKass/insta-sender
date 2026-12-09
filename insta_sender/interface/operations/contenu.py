"""La bibliotheque de contenu vue du site : ce qu'il y a, ce qui est parti, ce qui reste.

Chantier du 2026-12-02 (T1). La bibliotheque (`INSTA_BIBLIOTHEQUE`) est rangee en
`<modele>/<type>/<source>/` ; le registre de derivation (`donnees/registre_derivation.json`)
dit quelle source a ete reservee ou publiee, par quel compte, quel jour. On en tire :

- par modele et par type, chaque source : ses fichiers, sa legende, ses publications ;
- par compte affecte (avec un modele), ce qu'il peut encore publier de chaque type :
  les sources qu'il n'a jamais prises. Le jour meme, une source prise par un compte
  frere ne lui est pas offerte, mais elle le redevient le lendemain : on ne la retire
  pas du stock ;
- une vignette JPEG d'un fichier image, pour le site. Une video n'en a pas (il faudrait
  ffmpeg) : `vignette.video`.

Rien n'est ecrit : la lecture seule de la bibliotheque et du registre.
"""

from __future__ import annotations

import io
from pathlib import Path
from typing import TypedDict

from insta_sender.contenu.bibliotheque import (
    Bibliotheque,
    ErreurBibliotheque,
    lire_bibliotheque,
)
from insta_sender.contenu.registre import EntreeRegistre, RegistreFichier
from insta_sender.interface.operations.affectations import registre_affectations
from insta_sender.interface.operations.contexte import Contexte
from insta_sender.interface.operations.erreurs import ErreurOperation
from insta_sender.scenario.restriction import charger_regles_restreintes
from insta_sender.scenario.schema import TypePublication

EXTENSIONS_IMAGE = frozenset({".jpg", ".jpeg", ".png", ".webp", ".heic"})
TAILLE_VIGNETTE_MAX = 640


def _bibliotheque(contexte: Contexte) -> Bibliotheque:
    parametres = contexte.parametres
    if parametres.bibliotheque is None:
        raise ErreurOperation(
            "argument", "aucune bibliotheque : INSTA_BIBLIOTHEQUE n'est pas defini"
        )
    regles = charger_regles_restreintes(parametres.regles)
    if regles.publication is None:
        raise ErreurOperation("argument", "les regles ne declarent pas de publication")
    try:
        return lire_bibliotheque(parametres.bibliotheque, regles.publication.types)
    except (OSError, ErreurBibliotheque) as erreur:
        raise ErreurOperation("argument", f"bibliotheque illisible : {erreur}") from erreur


def _entrees(contexte: Contexte) -> tuple[EntreeRegistre, ...]:
    chemin = contexte.parametres.dossier_donnees / "registre_derivation.json"
    return RegistreFichier(chemin).entrees() if chemin.exists() else ()


class PublicationSource(TypedDict):
    """Une publication d'une source : par quel compte, quel jour, avec quelle issue."""

    compte: str
    date: str
    issue: str | None


class SourceRendue(TypedDict):
    """Une source de la bibliotheque : ses fichiers, sa legende, ses publications."""

    identifiant: str
    fichiers: list[str]
    images: list[int]
    legende: str | None
    publications: list[PublicationSource]


class TypeRendu(TypedDict):
    """Les sources d'un type de publication pour un modele."""

    type: str
    sources: list[SourceRendue]


class ModeleRendu(TypedDict):
    """Un modele de la bibliotheque et ses sources, par type."""

    modele: str
    types: list[TypeRendu]


class StockCompte(TypedDict):
    """Ce qu'un compte affecte a un modele a publie, et ce qui lui reste par type."""

    compte: str
    modele: str
    publiees: int
    restantes: dict[str, int]


class BibliothequeRendue(TypedDict):
    """La bibliotheque vue du site : ses modeles, ses sources, le stock des comptes."""

    dossier: str
    sources: int
    modeles: list[ModeleRendu]
    comptes: list[StockCompte]


def lister_bibliotheque(contexte: Contexte) -> BibliothequeRendue:
    """Les sources par modele et par type, leurs publications, et le stock de chaque compte."""
    bibliotheque = _bibliotheque(contexte)
    entrees = _entrees(contexte)
    par_source: dict[str, list[EntreeRegistre]] = {}
    for entree in entrees:
        par_source.setdefault(entree.source, []).append(entree)
    rendu_modeles: list[ModeleRendu] = []
    for modele in bibliotheque.modeles():
        types: list[TypeRendu] = []
        for type_publication in TypePublication:
            sources = bibliotheque.sources(modele, type_publication)
            if not sources:
                continue
            types.append(
                {
                    "type": type_publication.value,
                    "sources": [
                        {
                            "identifiant": source.identifiant,
                            "fichiers": [f.name for f in source.fichiers],
                            "images": [
                                rang
                                for rang, f in enumerate(source.fichiers)
                                if f.suffix.lower() in EXTENSIONS_IMAGE
                            ],
                            "legende": source.legende,
                            "publications": [
                                {
                                    "compte": e.compte,
                                    "date": e.date.isoformat(),
                                    "issue": e.issue.value if e.issue else None,
                                }
                                for e in sorted(
                                    par_source.get(source.identifiant, []),
                                    key=lambda e: (e.date, e.compte),
                                )
                            ],
                        }
                        for source in sources
                    ],
                }
            )
        rendu_modeles.append({"modele": modele, "types": types})
    return {
        "dossier": str(contexte.parametres.bibliotheque),
        "sources": len(bibliotheque),
        "modeles": rendu_modeles,
        "comptes": _stock_des_comptes(contexte, bibliotheque, entrees),
    }


def _stock_des_comptes(
    contexte: Contexte, bibliotheque: Bibliotheque, entrees: tuple[EntreeRegistre, ...]
) -> list[StockCompte]:
    """Par compte affecte a un modele : les sources de chaque type qu'il n'a jamais prises."""
    rendu: list[StockCompte] = []
    for affectation in registre_affectations(contexte).lister():
        if affectation.modele is None:
            continue
        prises = {e.source for e in entrees if e.compte == affectation.compte}
        restantes: dict[str, int] = {}
        for type_publication in TypePublication:
            sources = bibliotheque.sources(affectation.modele, type_publication)
            if sources:
                restantes[type_publication.value] = sum(
                    s.identifiant not in prises for s in sources
                )
        rendu.append(
            {
                "compte": affectation.compte,
                "modele": affectation.modele,
                "publiees": len(prises),
                "restantes": restantes,
            }
        )
    return rendu


def vignette_source(contexte: Contexte, source: str, rang: int = 0, taille: int = 240) -> bytes:
    """Une vignette JPEG du fichier `rang` de la source, au plus `taille` pixels de cote."""
    from PIL import Image, ImageOps

    bibliotheque = _bibliotheque(contexte)
    try:
        trouvee = bibliotheque.source(source)
    except KeyError:
        raise ErreurOperation("argument", f"source inconnue : {source}") from None
    if not 0 <= rang < len(trouvee.fichiers):
        raise ErreurOperation("argument", f"{source} n'a pas de fichier de rang {rang}")
    fichier: Path = trouvee.fichiers[rang]
    if fichier.suffix.lower() not in EXTENSIONS_IMAGE:
        raise ErreurOperation(
            "argument", f"{fichier.name} n'est pas une image (vignette.video)"
        )
    taille = max(32, min(taille, TAILLE_VIGNETTE_MAX))
    try:
        with Image.open(fichier) as image:
            vignette = ImageOps.exif_transpose(image).convert("RGB")
            vignette.thumbnail((taille, taille))
            tampon = io.BytesIO()
            vignette.save(tampon, format="JPEG", quality=80)
    except OSError as erreur:
        raise ErreurOperation("argument", f"{fichier.name} illisible : {erreur}") from erreur
    return tampon.getvalue()
