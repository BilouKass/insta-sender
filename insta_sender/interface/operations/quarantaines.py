"""La quarantaine des comptes : la voir, geler un compte, la lever (D7, 2026-12-10).

La meme operation sert `insta compte quarantaine ...` et l'API (`GET /flotte/quarantaines`,
`PUT` et `DELETE /comptes/{compte}/quarantaine`). Ce qui met un compte en quarantaine
tout seul, et la definition d'un incident, sont dans `orchestration/incidents.py` ;
ici, ce sont les gestes d'une personne. Chaque geste est inscrit au journal d'audit.
"""

from __future__ import annotations

from typing import Any, TypedDict

from insta_sender.interface.operations.affectations import registre_affectations
from insta_sender.interface.operations.contexte import Contexte
from insta_sender.interface.operations.erreurs import ErreurOperation
from insta_sender.interface.operations.utilisateurs import LOCAL, journal_audit
from insta_sender.persistance.incidents import DossierIncidents, RegistreIncidents
from insta_sender.persistance.statuts import RegistreStatuts


class QuarantaineRendue(TypedDict):
    """Une quarantaine en cours."""

    depuis: str
    raison: str
    par: str


class DossierRendu(TypedDict):
    """L'etat d'un compte au registre des incidents."""

    compte: str
    incidents_de_suite: int
    seuil: int
    quarantaine: QuarantaineRendue | None
    derniers_incidents: list[dict[str, Any]]


def registre_incidents(contexte: Contexte) -> RegistreIncidents:
    """Le registre que les parametres designent, a cote des journaux."""
    return RegistreIncidents(contexte.parametres.dossier_incidents)


def rendre_dossier(dossier: DossierIncidents, seuil: int) -> DossierRendu:
    """La forme rendue d'un dossier : compteur, seuil, quarantaine, trois derniers incidents."""
    quarantaine = dossier.quarantaine
    return {
        "compte": dossier.compte,
        "incidents_de_suite": dossier.incidents_de_suite,
        "seuil": seuil,
        "quarantaine": (
            None
            if quarantaine is None
            else {
                "depuis": quarantaine.depuis,
                "raison": quarantaine.raison,
                "par": quarantaine.par,
            }
        ),
        "derniers_incidents": dossier.derniers_incidents(),
    }


def lister_quarantaines(contexte: Contexte) -> list[DossierRendu]:
    """Chaque compte affecte, son compteur d'incidents et sa quarantaine eventuelle."""
    registre = registre_incidents(contexte)
    seuil = contexte.parametres.incidents_avant_quarantaine
    comptes = sorted(
        {a.compte for a in registre_affectations(contexte).lister()} | set(registre.comptes())
    )
    return [rendre_dossier(registre.charger(compte), seuil) for compte in comptes]


def mettre_en_quarantaine(
    contexte: Contexte, compte: str, raison: str, par: str = LOCAL
) -> DossierRendu:
    """Gele le compte a la main : plus aucune session tant qu'on ne l'a pas levee.

    Raises:
        ErreurOperation: `compte.inconnu` si le compte n'est affecte nulle part ;
            `argument` sans raison.
    """
    _verifier(contexte, compte, raison)
    dossier = registre_incidents(contexte).mettre_en_quarantaine(compte, raison.strip(), par)
    journal_audit(contexte).noter(
        par, "compte.quarantaine", detail={"compte": compte, "raison": raison.strip()}
    )
    return rendre_dossier(dossier, contexte.parametres.incidents_avant_quarantaine)


def lever_quarantaine(
    contexte: Contexte, compte: str, raison: str, par: str = LOCAL
) -> DossierRendu:
    """Leve la quarantaine du compte, remet son compteur d'incidents a zero et sa sante a
    inconnue.

    Raises:
        ErreurOperation: `compte.inconnu` si le compte n'est affecte nulle part ;
            `argument` sans raison.
    """
    _verifier(contexte, compte, raison)
    dossier = registre_incidents(contexte).lever(compte, raison.strip(), par)
    # Une sante grave ne se leve qu'avec la quarantaine : inconnue jusqu'a la verification
    # suivante (statuts, 2026-12-11).
    RegistreStatuts(contexte.parametres.dossier_statuts).remettre(
        compte, f"quarantaine levee par {par} : {raison.strip()}"
    )
    journal_audit(contexte).noter(
        par, "compte.quarantaine_levee", detail={"compte": compte, "raison": raison.strip()}
    )
    return rendre_dossier(dossier, contexte.parametres.incidents_avant_quarantaine)


def _verifier(contexte: Contexte, compte: str, raison: str) -> None:
    """Un compte affecte, et une raison : le geste d'une personne se justifie."""
    if registre_affectations(contexte).du_compte(compte) is None:
        raise ErreurOperation("compte.inconnu", f"compte non affecte : {compte!r}")
    if not raison.strip():
        raise ErreurOperation("argument", "une raison est demandee pour geler ou lever")
