"""Le statut de chaque compte : sa phase, sa sante, et la verification par ALI (2026-12-11).

La meme operation sert `insta compte statut ...` et l'API (`GET /flotte/statuts`,
`GET /comptes/{compte}/statut`, `POST /flotte/statuts/verification`).

Le statut a deux axes, conception validee par Baptiste le 2026-12-11 :

- la **phase** se calcule, jamais stockee : `non_demarre` avant le jour 0 de
  l'affectation, `warmup` tant que le jour du protocole est un jour du programme des
  regles (J0 a J11), `daily` ensuite (le maintien) ;
- la **sante** est observee et gardee (`persistance/statuts.py`) : `inconnue`, `ok`,
  `flagge`, `deconnecte`.

Le champ `statut` les resume : la sante si elle est grave, la phase sinon.

**La verification** lit le suivi Instagram d'ALI, gratuit, en un appel pour tous les
comptes. ALI ne connait que `pending`, `active` et `unavailable` : il ne voit pas une
fenetre de verification, donc ne met jamais un compte `flagge` (seule une session le
fait, par `orchestration/incidents.py`). Regles :

- `unavailable` deux jours de suite (`JOURS_INDISPONIBLE_AVANT_DECONNEXION`) : `deconnecte`.
  Un seul jour ne suffit pas, une lecture d'ALI peut etre en retard ; plusieurs
  verifications le meme jour comptent pour une ;
- `active` : `ok` si la sante etait inconnue, et le compte des jours `unavailable` repart
  a zero ;
- `pending`, ou un compte qu'ALI ne suit pas : la sante ne bouge pas.

Une sante grave (`flagge`, `deconnecte`) gele le compte (quarantaine D7, par
`verification` ou `organisateur`) et ne se leve qu'a la main, avec la quarantaine : la
levee remet la sante a `inconnue` jusqu'a la verification suivante.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any, Literal, TypedDict

from insta_sender.interface.operations.affectations import registre_affectations
from insta_sender.interface.operations.contexte import Contexte
from insta_sender.interface.operations.erreurs import ErreurOperation
from insta_sender.interface.operations.quarantaines import registre_incidents
from insta_sender.interface.operations.utilisateurs import LOCAL, journal_audit
from insta_sender.persistance.affectations import Affectation
from insta_sender.persistance.incidents import Quarantaine
from insta_sender.persistance.statuts import (
    SANTES_GRAVES,
    DossierStatut,
    RegistreStatuts,
    Sante,
    SourceSante,
)
from insta_sender.scenario.chargeur import charger_regles
from insta_sender.scenario.programme import resoudre_programme
from insta_sender.transport.appareil import Plateforme
from insta_sender.transport.suivi import CompteSuivi, SuiviComptes

Phase = Literal["non_demarre", "warmup", "daily"]

JOURS_INDISPONIBLE_AVANT_DECONNEXION = 2
"""Jours de suite ou ALI dit le compte `unavailable` avant de le dire `deconnecte`."""
PAR_VERIFICATION = "verification"
"""L'auteur d'une quarantaine posee par la verification."""

OuvrirSuivi = Callable[[Contexte], tuple[Plateforme, SuiviComptes]]


class StatutCompte(TypedDict):
    """Le statut d'un compte affecte : phase, sante, quarantaine, derniers chiffres."""

    compte: str
    pseudo: str
    telephone: str
    statut: str
    """`deconnecte` ou `flagge` si la sante est grave, la phase sinon."""
    phase: Phase
    jour_protocole: int
    sante: str
    source: str | None
    depuis: str | None
    detail: str
    quarantaine: bool
    raison_quarantaine: str | None
    verification: dict[str, Any] | None


class ChangementSante(TypedDict):
    """Une sante que la verification a changee."""

    compte: str
    avant: str
    apres: str


class VerificationRendue(TypedDict):
    """Ce qu'une verification a lu et change."""

    verifie_le: str
    comptes: list[StatutCompte]
    changements: list[ChangementSante]
    non_suivis: list[str]
    """Les comptes affectes qu'ALI ne suit pas : leur sante n'a pas bouge."""


def registre_statuts(contexte: Contexte) -> RegistreStatuts:
    """Le registre que les parametres designent, a cote des incidents."""
    return RegistreStatuts(contexte.parametres.dossier_statuts)


def lister_statuts(
    contexte: Contexte, maintenant: datetime | None = None
) -> list[StatutCompte]:
    """Le statut de chaque compte affecte, dans l'ordre alphabetique."""
    affectations = sorted(registre_affectations(contexte).lister(), key=lambda a: a.compte)
    return _rendre(contexte, affectations, maintenant)


def statut_compte(
    contexte: Contexte, compte: str, maintenant: datetime | None = None
) -> StatutCompte:
    """Le statut d'un compte affecte.

    Raises:
        ErreurOperation: `compte.inconnu` si le compte n'est affecte nulle part.
    """
    return _rendre(contexte, [_affectation(contexte, compte)], maintenant)[0]


def verifier_statuts(
    contexte: Contexte,
    compte: str | None = None,
    *,
    par: str = LOCAL,
    ouvrir: OuvrirSuivi | None = None,
    maintenant: datetime | None = None,
) -> VerificationRendue:
    """Lit le suivi d'ALI et met a jour la sante d'un compte affecte, ou de tous.

    `ouvrir` rend la plateforme et son suivi (ALI par defaut, il faut sa cle) ; la
    plateforme est fermee ici.

    Raises:
        ErreurOperation: `compte.inconnu` pour un compte affecte nulle part ;
            `argument` sans cle ALI.
        ErreurPlateforme: ALI ne repond pas.
    """
    if compte is not None:
        affectations = [_affectation(contexte, compte)]
    else:
        affectations = sorted(registre_affectations(contexte).lister(), key=lambda a: a.compte)
    if ouvrir is None:
        from insta_sender.interface.appareils import ouvrir_suivi_instagram

        ouvrir = ouvrir_suivi_instagram
    plateforme, suivi = ouvrir(contexte)
    try:
        lus = {c.pseudo: c for c in suivi.comptes("24h")}
    finally:
        plateforme.fermer()

    instant = maintenant or datetime.now(UTC)
    registre = registre_statuts(contexte)
    changements: list[ChangementSante] = []
    for affectation in affectations:
        changement = _verifier(
            contexte, registre, affectation, lus.get(affectation.pseudo), instant
        )
        if changement is not None:
            changements.append(changement)
    journal_audit(contexte).noter(
        par,
        "compte.verification",
        detail={"comptes": [a.compte for a in affectations], "changements": changements},
    )
    return {
        "verifie_le": instant.isoformat(timespec="seconds"),
        "comptes": _rendre(contexte, affectations, instant),
        "changements": changements,
        "non_suivis": [a.compte for a in affectations if a.pseudo not in lus],
    }


def _verifier(
    contexte: Contexte,
    registre: RegistreStatuts,
    affectation: Affectation,
    lu: CompteSuivi | None,
    instant: datetime,
) -> ChangementSante | None:
    """Porte la lecture d'ALI au dossier du compte ; rend le changement de sante s'il y en a."""
    dossier = registre.charger(affectation.compte)
    avant = dossier.sante
    dossier.verification = _chiffres(lu, instant)
    if lu is not None and lu.statut == "unavailable":
        jours = dossier.noter_indisponible(instant.date().isoformat())
        if jours >= JOURS_INDISPONIBLE_AVANT_DECONNEXION and avant not in SANTES_GRAVES:
            dossier.noter_sante(
                Sante.DECONNECTE,
                SourceSante.VERIFICATION,
                f"ALI ne voit plus @{affectation.pseudo} depuis {jours} jours de verification",
            )
    elif lu is not None and lu.statut == "active":
        dossier.noter_disponible()
        if avant is Sante.INCONNUE:
            dossier.noter_sante(Sante.OK, SourceSante.VERIFICATION, "ALI voit le compte")
    registre.enregistrer(dossier)
    if dossier.sante is avant:
        return None
    if dossier.sante in SANTES_GRAVES:
        registre_incidents(contexte).mettre_en_quarantaine(
            affectation.compte, dossier.detail, PAR_VERIFICATION
        )
    return {"compte": affectation.compte, "avant": avant.value, "apres": dossier.sante.value}


def _chiffres(lu: CompteSuivi | None, instant: datetime) -> dict[str, Any]:
    """Ce que la verification garde de la lecture d'ALI."""
    verifie_le = instant.isoformat(timespec="seconds")
    if lu is None:
        return {"suivi_ali": False, "verifie_le": verifie_le}
    return {
        "suivi_ali": True,
        "verifie_le": verifie_le,
        "statut_ali": lu.statut,
        "lu_le": lu.lu_le,
        "abonnes": lu.abonnes,
        "variation_abonnes_24h": lu.variation_abonnes,
        "publications": lu.publications,
        "vues": lu.vues,
        "nouvelles_vues_24h": lu.nouvelles_vues,
    }


def _affectation(contexte: Contexte, compte: str) -> Affectation:
    affectation = registre_affectations(contexte).du_compte(compte)
    if affectation is None:
        raise ErreurOperation("compte.inconnu", f"compte non affecte : {compte!r}")
    return affectation


def _rendre(
    contexte: Contexte, affectations: list[Affectation], maintenant: datetime | None
) -> list[StatutCompte]:
    instant = maintenant or datetime.now(UTC)
    jours_warmup = frozenset(resoudre_programme(charger_regles(contexte.parametres.regles)))
    statuts = registre_statuts(contexte)
    incidents = registre_incidents(contexte)
    return [
        _ligne(
            a,
            a.numero_du_jour(instant.astimezone(a.zone).date()),
            jours_warmup,
            statuts.charger(a.compte),
            incidents.quarantaine(a.compte),
        )
        for a in affectations
    ]


def phase_du_jour(numero: int, jours_warmup: frozenset[int]) -> Phase:
    """La phase d'un compte au jour `numero` du protocole (negatif avant le jour 0)."""
    if numero < 0:
        return "non_demarre"
    return "warmup" if numero in jours_warmup else "daily"


def _ligne(
    affectation: Affectation,
    numero: int,
    jours_warmup: frozenset[int],
    dossier: DossierStatut,
    quarantaine: Quarantaine | None,
) -> StatutCompte:
    phase = phase_du_jour(numero, jours_warmup)
    return {
        "compte": affectation.compte,
        "pseudo": affectation.pseudo,
        "telephone": affectation.telephone,
        "statut": dossier.sante.value if dossier.sante in SANTES_GRAVES else phase,
        "phase": phase,
        "jour_protocole": numero,
        "sante": dossier.sante.value,
        "source": None if dossier.source is None else dossier.source.value,
        "depuis": dossier.depuis,
        "detail": dossier.detail,
        "quarantaine": quarantaine is not None,
        "raison_quarantaine": None if quarantaine is None else quarantaine.raison,
        "verification": dossier.verification,
    }
