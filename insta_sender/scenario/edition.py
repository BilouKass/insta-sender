"""Edition du fichier de regles : lots d'operations, ecriture chirurgicale, historique.

Ecrit le 2026-11-09, phase 2 du plan de l'API web. Le site, l'agent et la CLI
modifient le fichier par ce module, et par lui seul.

**Un lot d'operations, valide d'un bloc.** Une operation vise un element par un
chemin, dans la langue des surcharges de profil (`chargeur.resoudre_chemin`) :
`definir` remplace une valeur existante, `ajouter` cree une cle ou insere dans
une liste (`-` pour la fin), `supprimer` retire. Le lot est applique en entier
puis valide une fois, comme un fichier ouvert par `charger_regles` : changer un
seul poids d'un choix pondere echouerait toujours, la somme devant valoir un.

**Une ecriture qui ne touche que ce qui change.** ruamel garde les commentaires,
mais reecrit a sa facon quelques lignes que personne n'a touchees : il perd
l'alignement en colonnes des tables et remet sur une ligne les dictionnaires en
ligne coupes a la main. On calcule donc ce qui change entre deux sorties de
ruamel, avant et apres le lot, et on ne reporte que cela dans le texte d'origine.
Le resultat est relu : s'il ne redonne pas le document attendu, on ecrit la
sortie de ruamel telle quelle plutot qu'un fichier faux.

**Une version, une empreinte.** La version d'un fichier est le debut du sha256
de son texte. Une ecriture peut exiger la version qu'elle a lue : si le fichier
a change entre-temps, a la main ou par un autre onglet, elle est refusee.

**Rien ne se perd.** Avant chaque ecriture, le texte remplace est copie dans
l'historique sous le nom de sa version, et une ligne s'ajoute au journal. Aucune
section n'est protegee : decision du 2026-11-09, le client regle lui-meme le
protocole et a les pleins pouvoirs, interdictions comprises.
"""

from __future__ import annotations

import copy
import difflib
import hashlib
import io
import json
import threading
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, ValidationError, model_validator
from ruamel.yaml import YAML

from insta_sender.configuration.journalisation import journal
from insta_sender.scenario.chargeur import (
    index_element,
    morceaux_de,
    regles_depuis_donnees,
    resoudre_chemin,
    texte_chemin,
)
from insta_sender.scenario.schema import ErreurRegles, ReglesWarmup

_journal = journal("scenario.edition")

LONGUEUR_VERSION = 16
"""Caracteres hexadecimaux du sha256 gardes comme version : 64 bits, sans collision
plausible sur l'historique d'un fichier."""

_VERROU = threading.Lock()
"""Une ecriture a la fois dans ce processus : l'API sert ses requetes en parallele."""


class ErreurEdition(ErreurRegles):
    """Une edition refusee, avec son code stable.

    Codes : `regles.chemin` (element introuvable), `regles.operation` (operation
    mal formee ou impossible), `regles.version_perimee` (le fichier a change
    depuis la lecture), `regles.version_inconnue` (absente de l'historique).
    """

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class Operation(BaseModel):
    """Une modification d'un element du fichier, designe par son chemin."""

    model_config = ConfigDict(extra="forbid")

    op: Literal["definir", "ajouter", "supprimer"]
    chemin: str | list[str]
    valeur: Any = None

    @model_validator(mode="after")
    def _valeur_presente(self) -> Operation:
        if self.op != "supprimer" and "valeur" not in self.model_fields_set:
            raise ValueError(f"l'operation {self.op!r} demande une valeur")
        return self

    def vers_dict(self) -> dict[str, Any]:
        """L'operation telle qu'on la journalise."""
        donnees: dict[str, Any] = {"op": self.op, "chemin": self.chemin}
        if self.op != "supprimer":
            donnees["valeur"] = self.valeur
        return donnees


@dataclass(frozen=True)
class Document:
    """Le texte d'un fichier de regles, normalise en fins de ligne LF, et sa version."""

    texte: str
    version: str
    fin_de_ligne: str = "\n"


@dataclass(frozen=True)
class ResultatEdition:
    """Ce qu'une edition a produit, ecrite ou a blanc."""

    version_avant: str
    version: str
    diff: str
    ecrit: bool
    regles: ReglesWarmup


# ---------------------------------------------------------------------------
# Lecture
# ---------------------------------------------------------------------------


def version_de(texte: str) -> str:
    """La version d'un texte : le debut de son sha256, fins de ligne normalisees."""
    normalise = texte.replace("\r\n", "\n")
    return hashlib.sha256(normalise.encode("utf-8")).hexdigest()[:LONGUEUR_VERSION]


def lire_fichier(chemin: Path) -> Document:
    """Lit le fichier et retient ses fins de ligne, pour les rendre a l'ecriture."""
    brut = chemin.read_bytes().decode("utf-8")
    fin = "\r\n" if "\r\n" in brut else "\n"
    texte = brut.replace("\r\n", "\n")
    return Document(texte, version_de(texte), fin)


def _yaml() -> YAML:
    """Le lecteur-ecrivain unique : guillemets gardes, indentation du fichier du client."""
    yaml = YAML(typ="rt")
    yaml.preserve_quotes = True
    yaml.width = 4096
    yaml.indent(mapping=2, sequence=4, offset=2)
    return yaml


def charger_texte(texte: str) -> Any:
    """Le document ruamel d'un texte YAML, commentaires et positions compris.

    Raises:
        ErreurEdition: `regles.operation` si le texte n'est pas du YAML lisible.
    """
    try:
        return _yaml().load(texte)
    except Exception as erreur:  # ruamel leve plusieurs familles d'erreurs
        raise ErreurEdition("regles.operation", f"YAML illisible : {erreur}") from erreur


def charger_brut(texte: str) -> Any:
    """Le document en dictionnaires et listes simples, sans commentaires ni positions.

    Plus rapide a lire et a copier que le document ruamel : il sert a verifier et
    a valider. Les messages d'erreur avec numeros de ligne demandent `charger_texte`.

    Raises:
        ErreurEdition: `regles.operation` si le texte n'est pas du YAML lisible.
    """
    try:
        return YAML(typ="safe").load(texte)
    except Exception as erreur:  # ruamel leve plusieurs familles d'erreurs
        raise ErreurEdition("regles.operation", f"YAML illisible : {erreur}") from erreur


def _rendre(donnees: Any) -> str:
    tampon = io.StringIO()
    _yaml().dump(donnees, tampon)
    return tampon.getvalue()


def vers_json(donnees: Any) -> Any:
    """Le document en types JSON simples, pour l'API : les cles deviennent du texte."""
    return json.loads(json.dumps(donnees, ensure_ascii=False, default=str))


def element(donnees: Any, chemin: str | Sequence[str]) -> Any:
    """La valeur designee par un chemin.

    Raises:
        ErreurEdition: `regles.chemin` si le chemin ne designe rien.
    """
    try:
        return resoudre_chemin(donnees, chemin)
    except ErreurRegles as erreur:
        raise ErreurEdition("regles.chemin", str(erreur)) from erreur


# ---------------------------------------------------------------------------
# Operations
# ---------------------------------------------------------------------------


def lire_operations(brutes: Sequence[Any]) -> list[Operation]:
    """Valide des operations venues du JSON d'une requete ou d'un fichier.

    Raises:
        ErreurEdition: `regles.operation`, en nommant l'operation fautive.
    """
    operations: list[Operation] = []
    for rang, brute in enumerate(brutes):
        try:
            operations.append(Operation.model_validate(brute))
        except ValueError as erreur:  # ValidationError en herite
            raise ErreurEdition(
                "regles.operation", f"operation {rang} mal formee : {erreur}"
            ) from erreur
    return operations


def _appliquer(donnees: Any, operation: Operation) -> None:
    morceaux = morceaux_de(operation.chemin)
    texte = texte_chemin(operation.chemin)
    parent = resoudre_chemin(donnees, morceaux[:-1]) if len(morceaux) > 1 else donnees
    dernier = morceaux[-1]
    precedent = morceaux[-2] if len(morceaux) > 1 else None

    if operation.op == "ajouter":
        if isinstance(parent, list):
            position = (
                len(parent) if dernier == "-" else int(dernier) if dernier.isdigit() else -1
            )
            if 0 <= position <= len(parent):
                parent.insert(position, operation.valeur)
            else:
                raise ErreurEdition(
                    "regles.operation",
                    f"{texte} : position d'insertion {dernier!r} invalide, "
                    f"attendu 0 a {len(parent)} ou -",
                )
        elif isinstance(parent, dict):
            existe = dernier in parent or (dernier.isdigit() and int(dernier) in parent)
            if existe:
                raise ErreurEdition(
                    "regles.operation", f"{texte} existe deja : utiliser definir"
                )
            parent[dernier] = operation.valeur
        else:
            raise ErreurEdition(
                "regles.operation",
                f"{texte} : on n'ajoute que dans un dictionnaire ou une liste",
            )
        return

    if not isinstance(parent, dict | list):
        raise ErreurEdition("regles.chemin", f"{texte} : {dernier!r} introuvable")
    cle = index_element(parent, dernier, precedent, texte)
    if operation.op == "definir":
        parent[cle] = operation.valeur
    else:
        del parent[cle]


def appliquer_operations(donnees: Any, operations: Sequence[Operation]) -> None:
    """Applique le lot dans l'ordre, sur le document lui-meme.

    Raises:
        ErreurEdition: a la premiere operation impossible, en la nommant.
    """
    for rang, operation in enumerate(operations):
        try:
            _appliquer(donnees, operation)
        except ErreurEdition as erreur:
            raise ErreurEdition(erreur.code, f"operation {rang} : {erreur.message}") from erreur
        except ErreurRegles as erreur:
            raise ErreurEdition("regles.chemin", f"operation {rang} : {erreur}") from erreur


# ---------------------------------------------------------------------------
# Ecriture chirurgicale
# ---------------------------------------------------------------------------


Opcode = tuple[str, int, int, int, int]


def _debut(opcodes: Sequence[Opcode], position: int, longueur_cible: int) -> int:
    """Position cible d'une frontiere, en y incluant les lignes inserees a cet endroit."""
    for _tag, a1, a2, b1, _b2 in opcodes:
        if a1 == position:
            return b1
        if a1 < position < a2:
            return b1 + position - a1
    return longueur_cible


def _fin(opcodes: Sequence[Opcode], position: int) -> int:
    """Position cible d'une frontiere, apres les lignes inserees a cet endroit."""
    resultat = 0
    for _tag, a1, a2, b1, b2 in opcodes:
        if a2 == position:
            resultat = b2
        elif a1 < position < a2:
            return b1 + position - a1
        elif a1 > position:
            break
    return resultat


def _sans_alignement(ligne: str) -> str:
    """La ligne avec son indentation, mais chaque suite d'espaces reduite a un seul."""
    corps = ligne.lstrip(" ")
    return ligne[: len(ligne) - len(corps)] + " ".join(corps.split())


def _ouverture(texte: str) -> int:
    """Crochets et accolades ouverts et pas encore fermes, commentaire de fin exclu."""
    code = texte.split(" #", 1)[0]
    return code.count("{") + code.count("[") - code.count("}") - code.count("]")


def _unites_logiques(lignes: Sequence[str]) -> tuple[list[int], list[str]]:
    """Regroupe les lignes qu'une valeur en ligne coupee a la main etale sur plusieurs.

    `cle:` suivie d'une ligne qui ouvre `{` ou `[`, puis toute ligne tant que les
    crochets restent ouverts, forment une unite, normalisee comme ruamel l'ecrirait
    sur une seule ligne. Renvoie la ligne de debut de chaque unite, plus une
    sentinelle egale au nombre de lignes, et le texte normalise de chaque unite.
    """
    debuts: list[int] = []
    unites: list[str] = []
    i = 0
    while i < len(lignes):
        debut = i
        texte = lignes[i].rstrip("\n")
        i += 1
        suivante = lignes[i].strip() if i < len(lignes) else ""
        if texte.rstrip().endswith(":") and suivante.startswith(("{", "[")):
            texte += " " + suivante
            i += 1
        while _ouverture(texte) > 0 and i < len(lignes):
            texte += " " + lignes[i].strip()
            i += 1
        debuts.append(debut)
        unites.append(_sans_alignement(texte + "\n"))
    debuts.append(len(lignes))
    return debuts, unites


def _touche(intervalle: tuple[int, int], region: list[int]) -> bool:
    debut, fin = intervalle
    if debut == fin:
        return region[0] <= debut <= region[1]
    if region[0] == region[1]:
        return debut < region[0] < fin
    return debut < region[1] and region[0] < fin


def reporter_modifications(source: str, avant: str, apres: str) -> str:
    """Reporte dans `source` ce qui change de `avant` a `apres`.

    `avant` et `apres` sont deux sorties de ruamel, sans et avec le lot ; `source`
    est le texte d'origine. Les lignes que ruamel reecrit pour rien ne changent
    pas, sauf si une modification les touche : on prend alors sa version.
    """
    lignes_source = source.splitlines(keepends=True)
    lignes_avant = avant.splitlines(keepends=True)
    lignes_apres = apres.splitlines(keepends=True)

    # Une ligne que ruamel ne fait que desaligner, ou qu'il recolle sur une seule
    # ligne, reste la meme ligne : on compare la source par unites logiques, sans les
    # espaces repetes, pour que seule l'unite modifiee perde sa mise en page.
    # Les positions dans la source se calculent en unites, puis se convertissent en
    # lignes par `debuts` : une unite peut couvrir plusieurs lignes.
    debuts, unites = _unites_logiques(lignes_source)
    vers_source = difflib.SequenceMatcher(
        None, [_sans_alignement(ligne) for ligne in lignes_avant], unites, autojunk=False
    ).get_opcodes()
    vers_apres = difflib.SequenceMatcher(
        None, lignes_avant, lignes_apres, autojunk=False
    ).get_opcodes()

    cosmetiques = [(a1, a2) for tag, a1, a2, _b1, _b2 in vers_source if tag != "equal"]
    changements = [(a1, a2) for tag, a1, a2, _b1, _b2 in vers_apres if tag != "equal"]
    if not changements:
        return source

    # Chaque modification s'etend aux zones cosmetiques et aux autres modifications
    # qu'elle touche, jusqu'a stabilite : une region a des frontieres propres des
    # deux cotes, que l'on sait placer dans la source comme dans la sortie apres.
    regions: list[list[int]] = []
    for a1, a2 in changements:
        region = [a1, a2]
        stable = False
        while not stable:
            stable = True
            for intervalle in (*cosmetiques, *changements):
                if _touche(intervalle, region) and (
                    intervalle[0] < region[0] or intervalle[1] > region[1]
                ):
                    region = [min(region[0], intervalle[0]), max(region[1], intervalle[1])]
                    stable = False
        regions.append(region)
    regions.sort()
    fusionnees: list[list[int]] = []
    for region in regions:
        if fusionnees and region[0] <= fusionnees[-1][1]:
            fusionnees[-1][1] = max(fusionnees[-1][1], region[1])
        else:
            fusionnees.append(region)

    # Les lignes que la source a en plus de ruamel restent hors des regions : on
    # lit la frontiere de debut apres elles, celle de fin avant elles.
    resultat: list[str] = []
    curseur = 0
    for debut, fin in fusionnees:
        debut_source = debuts[_fin(vers_source, debut)]
        fin_source = debuts[_debut(vers_source, fin, len(unites))]
        resultat.extend(lignes_source[curseur:debut_source])
        resultat.extend(
            lignes_apres[_debut(vers_apres, debut, len(lignes_apres)) : _fin(vers_apres, fin)]
        )
        curseur = max(curseur, fin_source)
    resultat.extend(lignes_source[curseur:])
    return "".join(resultat)


def _indentation(ligne: str) -> int:
    return len(ligne) - len(ligne.lstrip(" "))


def _intercalaire(ligne: str, seuil: int) -> bool:
    """Ligne vide, ou commentaire pas plus indente que le code qui le suit."""
    corps = ligne.strip()
    return not corps or (corps.startswith("#") and _indentation(ligne) <= seuil)


def _indentation_suivante(lignes: Sequence[str], depuis: int) -> int:
    """L'indentation de la premiere ligne de code a partir de `depuis`, 0 a la fin."""
    for ligne in lignes[depuis:]:
        corps = ligne.strip()
        if corps and not corps.startswith("#"):
            return _indentation(ligne)
    return 0


def recaler_intercalaires(avant: str, apres: str) -> str:
    """Remet a leur place les en-tetes de section que ruamel deplace ou perd.

    ruamel range ce qui suit le dernier element d'un bloc, lignes vides et en-tete
    de la section suivante, sur cet element. D'ou deux defauts, corriges ici sur
    sa sortie : un element ajoute en fin de bloc s'ecrit apres l'en-tete suivant,
    on le remonte au-dessus ; un dernier element supprime ou remplace emporte
    l'en-tete, on le rend. Un commentaire appartient a ce qui le suit s'il n'est
    pas plus indente que la ligne de code suivante.
    """
    lignes_avant = avant.splitlines(keepends=True)
    resultat = apres.splitlines(keepends=True)
    opcodes = difflib.SequenceMatcher(
        None, lignes_avant, resultat, autojunk=False
    ).get_opcodes()
    for tag, a1, a2, b1, b2 in reversed(opcodes):
        if tag == "insert":
            seuil = _indentation_suivante(lignes_avant, a1)
            debut = a1
            while debut > 0 and _intercalaire(lignes_avant[debut - 1], seuil):
                debut -= 1
            recul = a1 - debut
            if any(ligne.strip() for ligne in lignes_avant[debut:a1]):
                bloc = resultat[b1:b2]
                del resultat[b1:b2]
                resultat[b1 - recul : b1 - recul] = bloc
        elif tag in ("delete", "replace"):
            seuil = _indentation_suivante(lignes_avant, a2)
            fin = a2
            while fin > a1 and _intercalaire(lignes_avant[fin - 1], seuil):
                fin -= 1
            traine = lignes_avant[fin:a2]
            if (
                any(ligne.strip() for ligne in traine)
                and resultat[b2 - len(traine) : b2] != traine
            ):
                resultat[b2:b2] = traine
    return "".join(resultat)


def texte_modifie(source: str, operations: Sequence[Operation]) -> str:
    """Le texte de `source` apres le lot, ecrit en ne touchant que ce qui change.

    Raises:
        ErreurEdition: si une operation est impossible.
    """
    return _texte_et_brut(source, operations)[0]


def _texte_et_brut(source: str, operations: Sequence[Operation]) -> tuple[str, Any]:
    """Le texte apres le lot, et ce texte relu en donnees simples, verifie au passage.

    La relecture prouve que le texte ecrit redonne bien le document modifie ; elle
    sert ensuite a la validation, ce qui evite de lire le texte une fois de plus.
    """
    donnees = charger_texte(source)
    avant = _rendre(donnees)
    appliquer_operations(donnees, operations)
    apres = recaler_intercalaires(avant, _rendre(donnees))
    candidat = reporter_modifications(source, avant, apres)
    try:
        brut = charger_brut(candidat)
    except ErreurEdition:
        brut = None
    if brut is None or brut != donnees:
        _journal.warning("edition.report_impossible", repli="sortie ruamel complete")
        return apres, charger_brut(apres)
    return candidat, brut


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------


def _prefixer(erreur: ErreurRegles, prefixe: str) -> ErreurRegles:
    lignes = [ligne.strip(" -") for ligne in str(erreur).splitlines() if ligne.strip(" -")]
    if lignes and lignes[0].startswith("Validation semantique"):
        lignes = lignes[1:]
    return ErreurRegles("\n".join(f"{prefixe} : {ligne}" for ligne in lignes))


def valider_texte(texte: str) -> ReglesWarmup:
    """Valide un texte comme `charger_regles`, puis chaque profil et chaque bras.

    Une modification qui casse une surcharge de profil, en supprimant la cle
    qu'elle vise par exemple, est refusee ici plutot qu'a la premiere simulation
    qui demande ce profil.

    La validation tourne sur le document simple, rapide ; en cas d'echec, elle est
    refaite sur le document ruamel pour que les messages donnent les lignes.

    Raises:
        pydantic.ValidationError: si la structure est invalide.
        ErreurRegles: si la semantique est invalide, sans profil ou avec l'un d'eux.
    """
    return _valider_relu(texte, charger_brut(texte))


def _valider_relu(texte: str, brut: Any) -> ReglesWarmup:
    """Valide `brut`, deja relu de `texte` ; refait sur ruamel en cas d'echec."""
    try:
        return _valider_declinaisons(brut)
    except (ValidationError, ErreurRegles) as erreur_rapide:
        if isinstance(erreur_rapide, ErreurEdition):
            raise
        _valider_declinaisons(charger_texte(texte))
        raise


def _valider_declinaisons(donnees: Any) -> ReglesWarmup:
    regles = regles_depuis_donnees(copy.deepcopy(donnees))
    for profil in regles.profils:
        try:
            regles_depuis_donnees(copy.deepcopy(donnees), profil=profil)
        except ErreurRegles as erreur:
            raise _prefixer(erreur, f"profil {profil!r}") from erreur
    for bras in regles.variantes.bras:
        try:
            regles_depuis_donnees(copy.deepcopy(donnees), variante=bras.nom)
        except ErreurRegles as erreur:
            raise _prefixer(erreur, f"variante {bras.nom!r}") from erreur
    return regles


# ---------------------------------------------------------------------------
# Ecriture, historique, journal
# ---------------------------------------------------------------------------


def _diff(avant: str, apres: str) -> str:
    return "".join(
        difflib.unified_diff(
            avant.splitlines(keepends=True),
            apres.splitlines(keepends=True),
            fromfile="avant",
            tofile="apres",
            n=2,
        )
    )


def _verifier_version(actuelle: str, attendue: str | None) -> None:
    if attendue is not None and attendue != actuelle:
        raise ErreurEdition(
            "regles.version_perimee",
            f"le fichier est en version {actuelle}, la modification partait de {attendue} : "
            "relire puis recommencer",
        )


def _ecrire_atomiquement(chemin: Path, texte: str, fin_de_ligne: str) -> None:
    temporaire = chemin.with_name(chemin.name + ".tmp")
    temporaire.write_bytes(texte.replace("\n", fin_de_ligne).encode("utf-8"))
    temporaire.replace(chemin)


def _editer(
    chemin: Path,
    produire: Callable[[Document], tuple[str, Any]],
    *,
    version_attendue: str | None,
    a_blanc: bool,
    historique: Path | None,
    entree_journal: dict[str, Any],
) -> ResultatEdition:
    """Lit, produit le nouveau texte et sa relecture, valide, puis ecrit sous verrou.

    La version est verifiee a la lecture puis de nouveau juste avant d'ecrire :
    une modification faite a la main pendant la validation n'est pas ecrasee.
    """
    avant = lire_fichier(chemin)
    _verifier_version(avant.version, version_attendue)
    nouveau, brut = produire(avant)
    regles = _valider_relu(nouveau, brut)
    version = version_de(nouveau)
    diff = _diff(avant.texte, nouveau)
    if a_blanc or version == avant.version:
        return ResultatEdition(avant.version, version, diff, False, regles)

    with _VERROU:
        _verifier_version(lire_fichier(chemin).version, avant.version)
        if historique is not None:
            historique.mkdir(parents=True, exist_ok=True)
            copie = historique / f"{avant.version}.yaml"
            if not copie.exists():
                copie.write_text(avant.texte, encoding="utf-8", newline="\n")
        _ecrire_atomiquement(chemin, nouveau, avant.fin_de_ligne)
        if historique is not None:
            ligne = {
                "horodatage": datetime.now(UTC).isoformat(),
                "fichier": str(chemin),
                "avant": avant.version,
                "apres": version,
            } | entree_journal
            with (historique / "journal.jsonl").open("a", encoding="utf-8") as sortie:
                sortie.write(json.dumps(ligne, ensure_ascii=False, default=str) + "\n")
    _journal.info(
        "edition.ecrite",
        fichier=str(chemin),
        avant=avant.version,
        apres=version,
        nature=entree_journal.get("nature"),
    )
    return ResultatEdition(avant.version, version, diff, True, regles)


def modifier(
    chemin: Path,
    operations: Sequence[Operation],
    *,
    version_attendue: str | None = None,
    a_blanc: bool = False,
    historique: Path | None = None,
) -> ResultatEdition:
    """Applique un lot d'operations au fichier, valide, puis ecrit.

    Raises:
        ErreurEdition: operation impossible, ou version perimee.
        pydantic.ValidationError, ErreurRegles: si le resultat est invalide ;
            rien n'est alors ecrit.
    """
    return _editer(
        chemin,
        lambda avant: _texte_et_brut(avant.texte, operations),
        version_attendue=version_attendue,
        a_blanc=a_blanc,
        historique=historique,
        entree_journal={
            "nature": "operations",
            "operations": [operation.vers_dict() for operation in operations],
        },
    )


def remplacer_texte(
    chemin: Path,
    texte: str,
    *,
    version_attendue: str | None = None,
    a_blanc: bool = False,
    historique: Path | None = None,
) -> ResultatEdition:
    """Remplace tout le fichier par un texte YAML, apres la meme validation.

    Pour un editeur de texte sur le site : les commentaires sont ceux du texte
    envoye, rien n'est regenere.
    """
    nouveau = texte.replace("\r\n", "\n")
    return _editer(
        chemin,
        lambda _avant: (nouveau, charger_brut(nouveau)),
        version_attendue=version_attendue,
        a_blanc=a_blanc,
        historique=historique,
        entree_journal={"nature": "texte"},
    )


def lister_historique(historique: Path) -> list[dict[str, Any]]:
    """Le journal des ecritures, la plus recente d'abord, avec les copies disponibles."""
    journal_ecritures = historique / "journal.jsonl"
    if not journal_ecritures.exists():
        return []
    lignes = [
        json.loads(ligne)
        for ligne in journal_ecritures.read_text(encoding="utf-8").splitlines()
        if ligne.strip()
    ]
    for ligne in lignes:
        ligne["avant_disponible"] = (historique / f"{ligne['avant']}.yaml").exists()
    return lignes[::-1]


def restaurer(
    chemin: Path,
    version_cible: str,
    *,
    version_attendue: str | None = None,
    a_blanc: bool = False,
    historique: Path,
) -> ResultatEdition:
    """Remet le fichier dans une version de l'historique ; c'est une ecriture comme une autre.

    Raises:
        ErreurEdition: `regles.version_inconnue` si l'historique n'a pas cette version.
    """
    copie = historique / f"{version_cible}.yaml"
    if len(version_cible) != LONGUEUR_VERSION or not copie.exists():
        raise ErreurEdition(
            "regles.version_inconnue", f"aucune version {version_cible!r} dans l'historique"
        )
    texte = copie.read_text(encoding="utf-8")
    return _editer(
        chemin,
        lambda _avant: (texte, charger_brut(texte)),
        version_attendue=version_attendue,
        a_blanc=a_blanc,
        historique=historique,
        entree_journal={"nature": "restauration", "version_restauree": version_cible},
    )
