"""Qui joue sur quel telephone : la table des affectations compte, telephone, pseudo.

Chantier du 2026-11-12 (sessions reelles par compte, etape B2). L'organisateur fait
tourner un processus par telephone ; il lui faut, pour chaque telephone, les comptes
qui y vivent, leur pseudo Instagram, le fuseau de leur journee et la date de leur
jour 0. Le moteur, lui, ne connait que l'identifiant du compte.

- `compte` est l'identifiant du moteur, celui du depot et des graines.
- `telephone` est l'identifiant de la plateforme, `ph_...` chez ALI.
- `pseudo` est le nom Instagram, sans @. Il servira au changement de compte, quand
  plusieurs comptes partageront un telephone (voir conception/changement_de_compte.md).
- `fuseau` est un nom IANA : les heures du plan d'une journee sont celles du compte.
- `debut` est la date du jour 0 du protocole.
- `niche` (depuis le 2026-11-14) est une cle de `regles/niches.yaml` : le vocabulaire
  de ses recherches ; None, il ne tape rien.
- `modele` (depuis le 2026-12-01) est le dossier du modele dans la bibliotheque de
  contenu (`INSTA_BIBLIOTHEQUE/<modele>/<type>/<source>/`) : ce que le compte publie ;
  None, il ne publie rien.

Un fichier JSON unique, ecrit par remplacement atomique : il change rarement, par la
main d'un humain, et l'organisateur ne fait que le lire. Il vit a cote du depot,
quel qu'il soit, JSON ou SQLite.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, replace
from datetime import date
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from insta_sender.configuration.fichiers import ErreurPersistance, ecrire_atomiquement

VERSION = 1

COMPTES_PAR_TELEPHONE_MAX = 5
"""Instagram tient cinq comptes connectes par application : pas un de plus par telephone."""

_PSEUDO = re.compile(r"^[a-z0-9._]{1,30}$")
_NICHE = re.compile(r"^[a-z0-9_]{1,40}$")
_INTERDITS_IDENTIFIANT = set('/\\:*?"<>|')


class ErreurAffectation(ValueError):
    """Une affectation refusee, avec son code stable : `affectation.invalide`..."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class Affectation:
    """Un compte, le telephone ou il vit, son pseudo, son fuseau et son jour 0."""

    compte: str
    telephone: str
    pseudo: str
    fuseau: str
    debut: date
    niche: str | None = None
    """La niche du compte, une cle de `regles/niches.yaml` : le vocabulaire de ses
    recherches. None : le compte ne tape rien dans la recherche."""
    modele: str | None = None
    """Le modele du compte dans la bibliotheque de contenu ; None : il ne publie rien."""

    @property
    def zone(self) -> ZoneInfo:
        """Le fuseau du compte, pour lire l'heure de son plan."""
        return ZoneInfo(self.fuseau)

    def numero_du_jour(self, jour: date) -> int:
        """Le numero du jour du protocole a cette date ; negatif avant le jour 0."""
        return (jour - self.debut).days

    def vers_dict(self) -> dict[str, Any]:
        """Forme JSON, relue par `depuis_dict`."""
        return {
            "compte": self.compte,
            "telephone": self.telephone,
            "pseudo": self.pseudo,
            "fuseau": self.fuseau,
            "debut": self.debut.isoformat(),
            "niche": self.niche,
            "modele": self.modele,
        }

    @classmethod
    def depuis_dict(cls, donnees: dict[str, Any]) -> Affectation:
        """Relit la forme JSON, sans la valider : `valider` le fait."""
        return cls(
            compte=str(donnees["compte"]),
            telephone=str(donnees["telephone"]),
            pseudo=str(donnees["pseudo"]),
            fuseau=str(donnees["fuseau"]),
            debut=date.fromisoformat(str(donnees["debut"])),
            # Absente des affectations ecrites avant le 2026-11-14.
            niche=None if donnees.get("niche") is None else str(donnees["niche"]),
            # Absent des affectations ecrites avant le 2026-12-01.
            modele=None if donnees.get("modele") is None else str(donnees["modele"]),
        )


def normaliser_pseudo(pseudo: str) -> str:
    """Le pseudo sans @ ni espaces, en minuscules : Instagram ne distingue pas la casse."""
    return pseudo.strip().removeprefix("@").lower()


def valider(affectation: Affectation) -> Affectation:
    """L'affectation normalisee, ou une `ErreurAffectation` `affectation.invalide`."""
    compte = affectation.compte.strip()
    if not compte or _INTERDITS_IDENTIFIANT & set(compte):
        raise ErreurAffectation(
            "affectation.invalide", f"identifiant de compte impropre : {compte!r}"
        )
    telephone = affectation.telephone.strip()
    if not telephone:
        raise ErreurAffectation("affectation.invalide", "identifiant de telephone vide")
    pseudo = normaliser_pseudo(affectation.pseudo)
    if not _PSEUDO.match(pseudo):
        raise ErreurAffectation(
            "affectation.invalide",
            f"pseudo Instagram impropre : {affectation.pseudo!r}"
            " (1 a 30 lettres, chiffres, points ou soulignes)",
        )
    try:
        ZoneInfo(affectation.fuseau)
    except (ZoneInfoNotFoundError, ValueError):
        raise ErreurAffectation(
            "affectation.invalide",
            f"fuseau inconnu : {affectation.fuseau!r} (un nom IANA, Europe/Paris par exemple)",
        ) from None
    niche = (affectation.niche or "").strip() or None
    if niche is not None and not _NICHE.match(niche):
        raise ErreurAffectation(
            "affectation.invalide",
            f"niche impropre : {affectation.niche!r} (minuscules, chiffres, soulignes)",
        )
    modele = (affectation.modele or "").strip() or None
    if modele is not None and (modele.startswith(".") or _INTERDITS_IDENTIFIANT & set(modele)):
        raise ErreurAffectation(
            "affectation.invalide", f"modele impropre : {affectation.modele!r}"
        )
    return replace(
        affectation,
        compte=compte,
        telephone=telephone,
        pseudo=pseudo,
        niche=niche,
        modele=modele,
    )


class RegistreAffectations:
    """Les affectations, dans un fichier JSON. Relu a chaque appel : un autre processus,
    la ligne de commande par exemple, peut l'avoir change."""

    def __init__(self, chemin: str | Path) -> None:
        self.chemin = Path(chemin)

    def lister(self) -> list[Affectation]:
        """Toutes les affectations, triees par telephone puis par compte."""
        if not self.chemin.exists():
            return []
        try:
            donnees = json.loads(self.chemin.read_text(encoding="utf-8"))
            affectations = [Affectation.depuis_dict(a) for a in donnees["affectations"]]
        except (OSError, ValueError, KeyError, TypeError) as erreur:
            raise ErreurPersistance(self.chemin, erreur) from erreur
        return sorted(affectations, key=lambda a: (a.telephone, a.compte))

    def du_compte(self, compte: str) -> Affectation | None:
        """L'affectation du compte, ou None s'il n'est sur aucun telephone."""
        return next((a for a in self.lister() if a.compte == compte), None)

    def du_telephone(self, telephone: str) -> list[Affectation]:
        """Les comptes qui vivent sur ce telephone."""
        return [a for a in self.lister() if a.telephone == telephone]

    def telephones(self) -> list[str]:
        """Les telephones qui portent au moins un compte, tries."""
        return sorted({a.telephone for a in self.lister()})

    def affecter(self, affectation: Affectation, remplacer: bool = False) -> Affectation:
        """Ajoute l'affectation, ou remplace celle du meme compte si `remplacer`.

        Raises:
            ErreurAffectation: `affectation.invalide` pour un champ impropre ;
                `affectation.existante` si le compte est deja affecte sans
                `remplacer`, ou si le pseudo l'est a un autre compte ;
                `affectation.telephone_plein` au-dela de cinq comptes par telephone.
        """
        nouvelle = valider(affectation)
        actuelles = self.lister()
        autres = [a for a in actuelles if a.compte != nouvelle.compte]
        if not remplacer and len(autres) < len(actuelles):
            raise ErreurAffectation(
                "affectation.existante",
                f"le compte {nouvelle.compte!r} est deja affecte ; --remplacer pour changer",
            )
        doublon = next((a for a in autres if a.pseudo == nouvelle.pseudo), None)
        if doublon is not None:
            raise ErreurAffectation(
                "affectation.existante",
                f"le pseudo {nouvelle.pseudo!r} est deja celui du compte {doublon.compte!r}",
            )
        voisins = [a for a in autres if a.telephone == nouvelle.telephone]
        if len(voisins) >= COMPTES_PAR_TELEPHONE_MAX:
            raise ErreurAffectation(
                "affectation.telephone_plein",
                f"le telephone {nouvelle.telephone!r} porte deja"
                f" {COMPTES_PAR_TELEPHONE_MAX} comptes",
            )
        self._ecrire([*autres, nouvelle])
        return nouvelle

    def retirer(self, compte: str) -> Affectation:
        """Retire le compte de son telephone ; son etat, au depot, n'est pas touche.

        Raises:
            ErreurAffectation: `affectation.inconnue` si le compte n'est affecte nulle part.
        """
        actuelles = self.lister()
        retiree = next((a for a in actuelles if a.compte == compte), None)
        if retiree is None:
            raise ErreurAffectation(
                "affectation.inconnue", f"le compte {compte!r} n'est affecte a aucun telephone"
            )
        self._ecrire([a for a in actuelles if a.compte != compte])
        return retiree

    def _ecrire(self, affectations: list[Affectation]) -> None:
        self.chemin.parent.mkdir(parents=True, exist_ok=True)
        tries = sorted(affectations, key=lambda a: (a.telephone, a.compte))
        texte = json.dumps(
            {"version": VERSION, "affectations": [a.vers_dict() for a in tries]},
            ensure_ascii=False,
            indent=2,
        )
        ecrire_atomiquement(self.chemin, texte + "\n")
