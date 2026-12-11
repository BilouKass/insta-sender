"""La sante observee de chaque compte, un fichier par compte (2026-12-11).

`statuts/<compte>.json`, sous le dossier des donnees, ecrit par remplacement atomique,
comme le registre des incidents. Le statut d'un compte a deux axes :

- sa **phase** (pas encore commence, warmup, daily) se calcule depuis le calendrier de
  son affectation et le programme des regles : elle n'est jamais stockee, donc ne derive
  pas (voir `interface/operations/statuts.py`) ;
- sa **sante** (inconnue, ok, flagge, deconnecte) est une observation : elle est gardee
  ici, avec sa source, sa date et un detail, et les chiffres de la derniere verification.

Qui ecrit quoi, et quand un compte flagge ou deconnecte est gele, se decide dans
`interface/operations/statuts.py` et `orchestration/incidents.py` ; ce module ne fait que
garder et relire.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path
from typing import Any

from insta_sender.configuration.fichiers import ErreurPersistance, ecrire_atomiquement
from insta_sender.persistance.journees import maintenant_iso

HISTORIQUE_MAX = 50
"""Les derniers changements de sante gardes par compte."""


class Sante(StrEnum):
    """Ce qu'on a observe du compte lui-meme, en dehors de sa phase."""

    INCONNUE = "inconnue"
    """Rien d'observe encore, ou plus rien depuis la levee d'une quarantaine."""
    OK = "ok"
    FLAGGE = "flagge"
    """Instagram a bloque le compte : fenetre de verification, « Try again later »."""
    DECONNECTE = "deconnecte"
    """Le compte n'est plus connecte sur son telephone, ou ALI ne le voit plus."""


SANTES_GRAVES = frozenset({Sante.FLAGGE, Sante.DECONNECTE})
"""Les santes qui gelent le compte : elles attendent une personne."""


class SourceSante(StrEnum):
    """D'ou vient la derniere sante notee."""

    VERIFICATION = "verification"
    """La verification par le suivi d'ALI, journaliere ou lancee a la main."""
    SESSION = "session"
    """Une session interrompue par un compte en difficulte (D7)."""
    LEVEE = "levee"
    """Une personne a leve la quarantaine : la sante repart a inconnue."""


@dataclass
class DossierStatut:
    """Ce que le registre sait de la sante d'un compte."""

    compte: str
    sante: Sante = Sante.INCONNUE
    source: SourceSante | None = None
    depuis: str | None = None
    """Horodatage ISO du dernier changement de sante."""
    detail: str = ""
    indisponibles_de_suite: int = 0
    """Jours de verification de suite ou ALI dit le compte `unavailable`."""
    dernier_jour_indisponible: str | None = None
    """Le dernier jour (ISO) compte : plusieurs verifications le meme jour comptent pour une."""
    verification: dict[str, Any] | None = None
    """Les chiffres de la derniere verification : statut ALI, abonnes, vues..."""
    historique: list[dict[str, Any]] = field(default_factory=list)
    """Les derniers changements de sante, du plus ancien au plus recent."""

    def noter_sante(self, sante: Sante, source: SourceSante, detail: str = "") -> bool:
        """Note une sante ; vrai si elle a change. Une meme sante ne s'inscrit qu'une fois."""
        if sante is self.sante:
            return False
        self.sante = sante
        self.source = source
        self.depuis = maintenant_iso()
        self.detail = detail[:300]
        self.historique.append(
            {
                "sante": sante.value,
                "source": source.value,
                "le": self.depuis,
                "detail": self.detail,
            }
        )
        del self.historique[:-HISTORIQUE_MAX]
        return True

    def noter_indisponible(self, jour: str) -> int:
        """ALI dit le compte `unavailable` ce jour-la ; rend le nombre de jours de suite."""
        if jour != self.dernier_jour_indisponible:
            self.indisponibles_de_suite += 1
            self.dernier_jour_indisponible = jour
        return self.indisponibles_de_suite

    def noter_disponible(self) -> None:
        """ALI voit le compte : le compte des jours `unavailable` repart de zero."""
        self.indisponibles_de_suite = 0
        self.dernier_jour_indisponible = None

    def vers_dict(self) -> dict[str, Any]:
        """Forme JSON, relue par `depuis_dict`."""
        return {
            "compte": self.compte,
            "sante": self.sante.value,
            "source": None if self.source is None else self.source.value,
            "depuis": self.depuis,
            "detail": self.detail,
            "indisponibles_de_suite": self.indisponibles_de_suite,
            "dernier_jour_indisponible": self.dernier_jour_indisponible,
            "verification": self.verification,
            "historique": list(self.historique),
        }

    @classmethod
    def depuis_dict(cls, donnees: dict[str, Any]) -> DossierStatut:
        """Relit la forme JSON."""
        source = donnees.get("source")
        return cls(
            compte=str(donnees["compte"]),
            sante=Sante(donnees.get("sante", Sante.INCONNUE.value)),
            source=None if source is None else SourceSante(source),
            depuis=donnees.get("depuis"),
            detail=str(donnees.get("detail", "")),
            indisponibles_de_suite=int(donnees.get("indisponibles_de_suite", 0)),
            dernier_jour_indisponible=donnees.get("dernier_jour_indisponible"),
            verification=donnees.get("verification"),
            historique=[dict(e) for e in donnees.get("historique", [])],
        )


class RegistreStatuts:
    """Les dossiers de sante, un fichier par compte, sous un dossier."""

    def __init__(self, dossier: str | Path) -> None:
        self.dossier = Path(dossier)

    def chemin(self, compte: str) -> Path:
        """Le fichier de ce compte.

        Raises:
            ValueError: si le nom sortirait du dossier (`/`, `..`, vide).
        """
        if not compte or "/" in compte or "\\" in compte or compte.startswith("."):
            raise ValueError(f"nom de compte refuse pour le registre : {compte!r}")
        return self.dossier / f"{compte}.json"

    def charger(self, compte: str) -> DossierStatut:
        """Le dossier du compte ; un dossier `inconnue` s'il n'a jamais rien eu.

        Raises:
            ErreurPersistance: si le fichier existe mais ne se relit pas.
        """
        chemin = self.chemin(compte)
        if not chemin.exists():
            return DossierStatut(compte)
        try:
            return DossierStatut.depuis_dict(json.loads(chemin.read_text(encoding="utf-8")))
        except (OSError, ValueError, KeyError, TypeError) as erreur:
            raise ErreurPersistance(chemin, erreur) from erreur

    def enregistrer(self, dossier: DossierStatut) -> None:
        """Ecrit le dossier, en remplacant le precedent d'un coup."""
        self.dossier.mkdir(parents=True, exist_ok=True)
        texte = json.dumps(dossier.vers_dict(), ensure_ascii=False, indent=2)
        ecrire_atomiquement(self.chemin(dossier.compte), texte + "\n")

    def comptes(self) -> list[str]:
        """Les comptes qui ont un dossier, dans l'ordre alphabetique."""
        if not self.dossier.is_dir():
            return []
        return sorted(chemin.stem for chemin in self.dossier.glob("*.json"))

    def noter_sante(
        self, compte: str, sante: Sante, source: SourceSante, detail: str = ""
    ) -> DossierStatut:
        """Note la sante du compte et l'enregistre si elle a change ; rend son dossier."""
        dossier = self.charger(compte)
        if dossier.noter_sante(sante, source, detail):
            self.enregistrer(dossier)
        return dossier

    def remettre(self, compte: str, detail: str) -> DossierStatut:
        """Apres la levee d'une quarantaine : sante inconnue, jours `unavailable` oublies."""
        dossier = self.charger(compte)
        dossier.noter_sante(Sante.INCONNUE, SourceSante.LEVEE, detail)
        dossier.noter_disponible()
        self.enregistrer(dossier)
        return dossier
