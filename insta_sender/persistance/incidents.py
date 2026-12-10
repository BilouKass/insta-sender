"""Le registre des incidents et des quarantaines, un fichier par compte (D7, 2026-12-10).

`incidents/<compte>.json`, sous le dossier des donnees, ecrit par remplacement atomique.
Un fichier par compte, comme les journaux de journee : un compte n'est ecrit que par
l'organisateur de son telephone, et par une personne qui gele ou leve sa quarantaine.
La quarantaine releve de l'exploitation : elle ne touche pas a l'etat du compte (sa
« personnalite ») range dans le depot.

Ce qui est un incident, et quand un compte entre en quarantaine, se decide dans
`orchestration/incidents.py` ; ce module ne fait que garder et relire.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

from insta_sender.configuration.fichiers import ErreurPersistance, ecrire_atomiquement
from insta_sender.persistance.journees import maintenant_iso

HISTORIQUE_MAX = 50
"""Les derniers evenements gardes par compte : incidents, gels et levees."""


@dataclass(frozen=True)
class Quarantaine:
    """Un compte gele : plus aucune session tant qu'une personne ne l'a pas levee."""

    depuis: str
    """Horodatage ISO de la mise en quarantaine."""
    raison: str
    par: str
    """`organisateur`, ou le nom de la personne qui l'a gele."""

    def vers_dict(self) -> dict[str, str]:
        """Forme JSON."""
        return {"depuis": self.depuis, "raison": self.raison, "par": self.par}


@dataclass
class DossierIncidents:
    """Ce que le registre sait d'un compte."""

    compte: str
    incidents_de_suite: int = 0
    quarantaine: Quarantaine | None = None
    historique: list[dict[str, Any]] = field(default_factory=list)
    """Les derniers evenements, du plus ancien au plus recent ; `HISTORIQUE_MAX` au plus."""

    def noter_incident(self, jour: date, session: int, fin: str, detail: str) -> None:
        """Un incident de plus, de suite."""
        self.incidents_de_suite += 1
        self._garder(
            {
                "type": "incident",
                "le": maintenant_iso(),
                "jour": jour.isoformat(),
                "session": session,
                "fin": fin,
                "detail": detail[:300],
            }
        )

    def mettre_en_quarantaine(self, raison: str, par: str) -> Quarantaine:
        """Gele le compte ; sans effet s'il l'est deja (rend la quarantaine en cours)."""
        if self.quarantaine is not None:
            return self.quarantaine
        self.quarantaine = Quarantaine(maintenant_iso(), raison, par)
        self._garder({"type": "quarantaine", **self.quarantaine.vers_dict()})
        return self.quarantaine

    def lever(self, raison: str, par: str) -> Quarantaine | None:
        """Leve la quarantaine et remet le compteur a zero ; rend celle qui etait en cours."""
        levee = self.quarantaine
        self.quarantaine = None
        self.incidents_de_suite = 0
        self._garder({"type": "levee", "le": maintenant_iso(), "raison": raison, "par": par})
        return levee

    def derniers_incidents(self, nombre: int = 3) -> list[dict[str, Any]]:
        """Les `nombre` derniers incidents, du plus ancien au plus recent."""
        incidents = [e for e in self.historique if e.get("type") == "incident"]
        return incidents[-nombre:]

    def _garder(self, evenement: dict[str, Any]) -> None:
        self.historique.append(evenement)
        del self.historique[:-HISTORIQUE_MAX]

    def vers_dict(self) -> dict[str, Any]:
        """Forme JSON, relue par `depuis_dict`."""
        return {
            "compte": self.compte,
            "incidents_de_suite": self.incidents_de_suite,
            "quarantaine": None if self.quarantaine is None else self.quarantaine.vers_dict(),
            "historique": list(self.historique),
        }

    @classmethod
    def depuis_dict(cls, donnees: dict[str, Any]) -> DossierIncidents:
        """Relit la forme JSON."""
        quarantaine = donnees.get("quarantaine")
        return cls(
            compte=str(donnees["compte"]),
            incidents_de_suite=int(donnees.get("incidents_de_suite", 0)),
            quarantaine=(
                None
                if quarantaine is None
                else Quarantaine(
                    str(quarantaine["depuis"]),
                    str(quarantaine["raison"]),
                    str(quarantaine["par"]),
                )
            ),
            historique=[dict(e) for e in donnees.get("historique", [])],
        )


class RegistreIncidents:
    """Les dossiers d'incidents, un fichier par compte, sous un dossier."""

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

    def charger(self, compte: str) -> DossierIncidents:
        """Le dossier du compte ; un dossier vide s'il n'a jamais eu d'incident.

        Raises:
            ErreurPersistance: si le fichier existe mais ne se relit pas.
        """
        chemin = self.chemin(compte)
        if not chemin.exists():
            return DossierIncidents(compte)
        try:
            return DossierIncidents.depuis_dict(json.loads(chemin.read_text(encoding="utf-8")))
        except (OSError, ValueError, KeyError, TypeError) as erreur:
            raise ErreurPersistance(chemin, erreur) from erreur

    def enregistrer(self, dossier: DossierIncidents) -> None:
        """Ecrit le dossier, en remplacant le precedent d'un coup."""
        self.dossier.mkdir(parents=True, exist_ok=True)
        texte = json.dumps(dossier.vers_dict(), ensure_ascii=False, indent=2)
        ecrire_atomiquement(self.chemin(dossier.compte), texte + "\n")

    def comptes(self) -> list[str]:
        """Les comptes qui ont un dossier, dans l'ordre alphabetique."""
        if not self.dossier.is_dir():
            return []
        return sorted(chemin.stem for chemin in self.dossier.glob("*.json"))

    def quarantaine(self, compte: str) -> Quarantaine | None:
        """La quarantaine en cours du compte, ou None."""
        return self.charger(compte).quarantaine

    def mettre_en_quarantaine(self, compte: str, raison: str, par: str) -> DossierIncidents:
        """Gele le compte a la main ; rend son dossier a jour."""
        dossier = self.charger(compte)
        dossier.mettre_en_quarantaine(raison, par)
        self.enregistrer(dossier)
        return dossier

    def lever(self, compte: str, raison: str, par: str) -> DossierIncidents:
        """Leve la quarantaine du compte et remet son compteur a zero ; rend son dossier."""
        dossier = self.charger(compte)
        dossier.lever(raison, par)
        self.enregistrer(dossier)
        return dossier
