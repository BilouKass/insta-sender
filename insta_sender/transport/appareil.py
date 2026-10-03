"""Le contrat d'un telephone pilotable, et le verdict de la sonde qu'il porte.

`Appareil` est l'interface que l'executeur, les capteurs et les pilotes
utilisent. Sa seule implementation prevue est `AppareilGeelark`, mais le faux
Instagram du simulateur et les tests en ecrivent d'autres : rien au-dessus de
cette couche ne doit importer GeeLark.

`CapacitesAppareil` est ce que la sonde a mesure sur un telephone. Un champ a
`None` n'a pas ete mesure, ce qui n'est pas la meme chose que faux : un pilote ne
se choisit jamais sur une capacite non mesuree.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Protocol


@dataclass(frozen=True)
class CapacitesAppareil:
    """Ce que la sonde a mesure. Decide du pilote et du capteur, voir `premier_contact.md`."""

    version_android: str | None = None
    abi: str | None = None
    largeur: int | None = None
    hauteur: int | None = None
    densite: int | None = None
    root_effectif: bool | None = None
    """`su -c id` a repondu uid 0."""
    digitiseur_inscriptible: bool | None = None
    """`/dev/input` du digitiseur est ouvrable en ecriture depuis le shell root."""
    bornes_abs: dict[str, tuple[int, int]] | None = None
    """Bornes ABS du digitiseur relevees par getevent : position X et Y, pression, taille."""
    dump_uiautomator_ms: float | None = None
    """Cout d'un dump de hierarchie sur le lanceur, en millisecondes."""
    version_instagram: str | None = None

    def vers_dict(self) -> dict[str, Any]:
        """Forme JSON, telle qu'enregistree dans le depot du telephone."""
        return asdict(self)

    @classmethod
    def depuis_dict(cls, donnees: dict[str, Any]) -> CapacitesAppareil:
        """Relit la forme JSON. Les bornes reviennent en couples."""
        bornes = donnees.get("bornes_abs")
        return cls(
            version_android=donnees.get("version_android"),
            abi=donnees.get("abi"),
            largeur=donnees.get("largeur"),
            hauteur=donnees.get("hauteur"),
            densite=donnees.get("densite"),
            root_effectif=donnees.get("root_effectif"),
            digitiseur_inscriptible=donnees.get("digitiseur_inscriptible"),
            bornes_abs=None
            if bornes is None
            else {nom: (int(b[0]), int(b[1])) for nom, b in bornes.items()},
            dump_uiautomator_ms=donnees.get("dump_uiautomator_ms"),
            version_instagram=donnees.get("version_instagram"),
        )


class Appareil(Protocol):
    """Un telephone pilotable. Contrat de `specifications.md`, section 2."""

    @property
    def identifiant(self) -> str:
        """L'identifiant du telephone chez son fournisseur."""
        ...

    def demarrer(self) -> None:
        """Allume le telephone et ouvre le lien de commande. La facturation part ici."""
        ...

    def arreter(self) -> None:
        """Eteint le telephone, quoi qu'il arrive. Idempotent."""
        ...

    def shell(self, commande: str, delai_s: float = 30.0) -> str:
        """Execute une commande dans le shell du telephone et rend sa sortie."""
        ...

    def pousser(self, local: Path, distant: str) -> None:
        """Copie un fichier local sur le telephone."""
        ...

    def tirer(self, distant: str, local: Path) -> None:
        """Copie un fichier du telephone en local."""
        ...

    def capture_ecran(self) -> bytes:
        """Une capture PNG de l'ecran."""
        ...

    def capacites(self) -> CapacitesAppareil:
        """Le verdict de la sonde pour ce telephone, mesure ou relu."""
        ...

    def minutes_facturees(self) -> float:
        """Minutes ecoulees depuis l'allumage, ou duree totale si le telephone est eteint."""
        ...
