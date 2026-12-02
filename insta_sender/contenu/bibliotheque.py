"""La bibliotheque des sources : les medias faits main par le client et sa modele.

Une source est l'unite de la regle "jamais deux fois sur un compte". C'est un
fichier, sauf pour un carrousel, qui en porte plusieurs. Les legendes sont
fournies par le client avec chaque source, le logiciel ne les ecrit pas en V1.

Ce qu'une source doit porter se lit dans `publication.types` du fichier de
regles, pas ici : nombre de fichiers, legende requise, interdite ou facultative.
Changer ces regles ne demande donc aucune ligne de Python.

Sur disque, un dossier par source :

    <dossier>/<modele>/<type>/<source>/<fichier(s)>
    <dossier>/<modele>/<type>/<source>/legende.txt

ou `<type>` est une valeur de `TypePublication` : post, story_modele,
story_lifestyle, reel, carrousel.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path

from insta_sender.scenario.schema import ProprietesType, TypePublication

FICHIER_LEGENDE = "legende.txt"
# Client, 1.5 : jamais de lien. La legende est relue ici, a l'entree.
_MOTIFS_INTERDITS = ("http://", "https://", "www.")

TypesDeclares = Mapping[TypePublication, ProprietesType]
"""`regles.publication.types` : ce que chaque type de publication doit porter."""


class ErreurBibliotheque(ValueError):
    """Source mal formee : nombre de fichiers, legende manquante ou interdite."""


@dataclass(frozen=True)
class Source:
    """Un media fait main, avant la moulinette."""

    identifiant: str
    """Unique dans la bibliotheque, par exemple `modele_a/post/plage_01`."""
    modele: str
    type: TypePublication
    fichiers: tuple[Path, ...]
    legende: str | None = None


def valider_source(source: Source, types: TypesDeclares) -> None:
    """Verifie une source contre les proprietes de son type.

    Raises:
        ErreurBibliotheque: type non declare, nombre de fichiers hors bornes,
            legende manquante, interdite, ou contenant un lien.
    """
    proprietes = types.get(source.type)
    if proprietes is None:
        raise ErreurBibliotheque(
            f"{source.identifiant} : type {source.type.value!r} absent de publication.types"
        )
    minimum, maximum = proprietes.fichiers
    if not minimum <= len(source.fichiers) <= maximum:
        raise ErreurBibliotheque(
            f"{source.identifiant} : {len(source.fichiers)} fichier(s) pour un "
            f"{source.type.value}, attendu entre {minimum} et {maximum}"
        )
    if proprietes.legende == "interdite" and source.legende is not None:
        raise ErreurBibliotheque(
            f"{source.identifiant} : un {source.type.value} ne porte pas de legende"
        )
    if proprietes.legende == "requise" and not source.legende:
        raise ErreurBibliotheque(f"{source.identifiant} : legende manquante")
    if source.legende and any(m in source.legende.lower() for m in _MOTIFS_INTERDITS):
        raise ErreurBibliotheque(f"{source.identifiant} : la legende contient un lien")


class Bibliotheque:
    """Les sources de tous les modeles, rangees par modele et par type.

    Chaque source est verifiee a l'entree contre les proprietes de son type.
    """

    def __init__(self, sources: Iterable[Source], types: TypesDeclares) -> None:
        self._par_identifiant: dict[str, Source] = {}
        self._rangees: dict[tuple[str, TypePublication], list[Source]] = {}
        for source in sources:
            valider_source(source, types)
            if source.identifiant in self._par_identifiant:
                raise ErreurBibliotheque(f"source en double : {source.identifiant}")
            self._par_identifiant[source.identifiant] = source
            self._rangees.setdefault((source.modele, source.type), []).append(source)

    def __len__(self) -> int:
        return len(self._par_identifiant)

    def source(self, identifiant: str) -> Source:
        """La source portant cet identifiant.

        Raises:
            KeyError: si elle n'existe pas.
        """
        return self._par_identifiant[identifiant]

    def modeles(self) -> tuple[str, ...]:
        """Les modeles qui ont au moins une source, dans l'ordre alphabetique."""
        return tuple(sorted({modele for modele, _ in self._rangees}))

    def sources(self, modele: str, type_publication: TypePublication) -> tuple[Source, ...]:
        """Les sources d'un modele pour un type, dans l'ordre de leur identifiant."""
        rangees = self._rangees.get((modele, type_publication), [])
        return tuple(sorted(rangees, key=lambda s: s.identifiant))


def bibliotheque_fictive(
    modele: str,
    types: TypesDeclares,
    par_type: int = 9,
    nombres: Mapping[TypePublication, int] | None = None,
    photos_par_carrousel: int = 3,
) -> Bibliotheque:
    """Une bibliotheque en memoire, sans fichier reel, pour le demonstrateur et les tests.

    Identifiants `<modele>/<type>/NN` et legendes numerotees, toujours les memes :
    un registre enregistre reste valable d'un lancement a l'autre. Les fichiers et
    les legendes suivent les proprietes de chaque type declare.

    Args:
        modele: le modele auquel les sources appartiennent.
        types: `regles.publication.types`.
        par_type: nombre de sources de chaque type, sauf mention dans `nombres`.
        nombres: nombre de sources par type, pour les types a traiter a part.
        photos_par_carrousel: fichiers d'une source a plusieurs fichiers, ramene
            dans les bornes de son type.
    """
    sources = []
    for type_publication, proprietes in types.items():
        minimum, maximum = proprietes.fichiers
        fichiers = max(minimum, min(maximum, photos_par_carrousel)) if maximum > 1 else 1
        for rang in range((nombres or {}).get(type_publication, par_type)):
            identifiant = f"{modele}/{type_publication.value}/{rang:02d}"
            sources.append(
                Source(
                    identifiant=identifiant,
                    modele=modele,
                    type=type_publication,
                    fichiers=tuple(Path(f"{identifiant}_{i}.jpg") for i in range(fichiers)),
                    legende=None
                    if proprietes.legende == "interdite"
                    else f"{type_publication.value} {rang + 1:02d} de {modele}",
                )
            )
    return Bibliotheque(sources, types)


def lire_bibliotheque(dossier: str | Path, types: TypesDeclares) -> Bibliotheque:
    """Lit une bibliotheque rangee sur disque, voir la docstring du module.

    Raises:
        ErreurBibliotheque: sur un dossier de type inconnu ou une source mal formee.
    """
    racine = Path(dossier)
    sources: list[Source] = []
    for dossier_modele in sorted(p for p in racine.iterdir() if p.is_dir()):
        for dossier_type in sorted(p for p in dossier_modele.iterdir() if p.is_dir()):
            try:
                type_publication = TypePublication(dossier_type.name)
            except ValueError as err:
                raise ErreurBibliotheque(f"{dossier_type} : type inconnu") from err
            for dossier_source in sorted(p for p in dossier_type.iterdir() if p.is_dir()):
                legende = dossier_source / FICHIER_LEGENDE
                fichiers = tuple(
                    sorted(
                        p
                        for p in dossier_source.iterdir()
                        if p.is_file() and p.name != FICHIER_LEGENDE
                    )
                )
                sources.append(
                    Source(
                        identifiant=dossier_source.relative_to(racine).as_posix(),
                        modele=dossier_modele.name,
                        type=type_publication,
                        fichiers=fichiers,
                        legende=legende.read_text(encoding="utf-8").strip()
                        if legende.exists()
                        else None,
                    )
                )
    return Bibliotheque(sources, types)
