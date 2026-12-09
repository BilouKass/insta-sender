"""Les organisateurs des telephones : etat du jour, lancement, arret (W4, 2026-11-15).

`GET /organisateur` dit, pour chaque telephone qui porte un compte, si son
organisateur tourne et ou en est la journee de chaque compte (sessions faites,
manquees, a venir, a l'heure du compte). `POST /organisateur/{telephone}` le lance
sans fin (`insta organiser --jours 0`) ; `DELETE` l'arrete comme un Ctrl+C. Le
pilote (processus fils ou service systemd) est choisi par
`INSTA_API_PILOTE_ORGANISATEUR`, voir `interface/organisateurs.py`.
"""

from __future__ import annotations

from datetime import datetime
from typing import TypedDict

from fastapi import APIRouter, Response
from pydantic import Field

from insta_sender.interface.operations import Contexte, ErreurOperation
from insta_sender.interface.operations.affectations import registre_affectations
from insta_sender.interface.organisateurs import (
    OrganisateurDecrit,
    PiloteOrganisateurs,
    valider_telephone,
)
from insta_sender.interface.routes.commun import Corps, Services, ServicesApi, repondre
from insta_sender.persistance.journees import RegistreJournees

routeur = APIRouter()


class CorpsOrganisateur(Corps):
    """Le plafond de credits du telephone par jour."""

    plafond_credits: float = Field(6000.0, gt=0, le=50_000)


def _heure(minutes: float | None) -> str | None:
    if minutes is None:
        return None
    total = round(minutes)
    return f"{total // 60:02d}:{total % 60:02d}"


def _pilote(services: Services) -> PiloteOrganisateurs:
    pilote: PiloteOrganisateurs | None = services.organisateurs
    if pilote is None:
        raise ErreurOperation("non_ecrit", "aucun pilote d'organisateur sur ce serveur")
    return pilote


class SessionJournee(TypedDict):
    """Une session de la journee d'un compte : creneau, heure, duree, statut."""

    rang: int
    creneau: str
    debut: str | None
    duree_min: float
    statut: str
    detail: str


class JourneeCompte(TypedDict):
    """La journee du jour d'un compte affecte, et ses sessions."""

    compte: str
    fuseau: str
    jour: str
    numero: int
    journee_ouverte: bool
    close: bool
    sessions: list[SessionJournee]


class OrganisateurTelephone(TypedDict):
    """L'organisateur d'un telephone et la journee de chacun de ses comptes.

    `organisateur` a la forme `OrganisateurDecrit` de `interface.organisateurs`.
    """

    organisateur: OrganisateurDecrit
    comptes: list[JourneeCompte]


def etat_des_organisateurs(
    contexte: Contexte, pilote: PiloteOrganisateurs
) -> list[OrganisateurTelephone]:
    """Chaque telephone affecte : son organisateur, et la journee de chacun de ses comptes."""
    registre = registre_affectations(contexte)
    journees = RegistreJournees(contexte.parametres.dossier_journees)
    rendu: list[OrganisateurTelephone] = []
    for telephone in registre.telephones():
        comptes: list[JourneeCompte] = []
        for affectation in registre.du_telephone(telephone):
            jour = datetime.now(affectation.zone).date()
            journal = journees.charger(affectation.compte, jour)
            sessions = [] if journal is None else journal.sessions
            comptes.append(
                {
                    "compte": affectation.compte,
                    "fuseau": affectation.fuseau,
                    "jour": jour.isoformat(),
                    "numero": affectation.numero_du_jour(jour),
                    "journee_ouverte": journal is not None,
                    "close": bool(journal and journal.close),
                    "sessions": [
                        {
                            "rang": s.index,
                            "creneau": s.creneau,
                            "debut": _heure(s.debut_minutes),
                            "duree_min": round(s.duree_minutes, 1),
                            "statut": s.statut,
                            "detail": s.detail,
                        }
                        for s in sessions
                    ],
                }
            )
        rendu.append({"organisateur": pilote.etat(telephone).vers_dict(), "comptes": comptes})
    return rendu


@routeur.get("/organisateur")
def lire_organisateurs(services: ServicesApi) -> Response:
    """Par telephone : l'organisateur tourne-t-il, et la journee du jour de chaque compte."""
    return repondre(
        services.avec_contexte(
            lambda contexte: etat_des_organisateurs(contexte, _pilote(services))
        ),
        etag=False,
    )


@routeur.post("/organisateur/{telephone}")
def lancer_organisateur(
    services: ServicesApi, telephone: str, corps: CorpsOrganisateur | None = None
) -> Response:
    """Lance l'organisateur du telephone, sans fin ; il joue chaque session a son heure."""
    plafond = 6000.0 if corps is None else corps.plafond_credits

    def operation(contexte: Contexte) -> OrganisateurDecrit:
        valider_telephone(telephone)
        if services.reglages.bac_a_sable:
            raise ErreurOperation(
                "argument", "pas d'organisateur reel depuis le bac a sable de demonstration"
            )
        if not registre_affectations(contexte).du_telephone(telephone):
            raise ErreurOperation(
                "affectation.inconnue", f"aucun compte affecte au telephone {telephone!r}"
            )
        return _pilote(services).lancer(telephone, plafond).vers_dict()

    return repondre(services.avec_contexte(operation), etag=False)


@routeur.delete("/organisateur/{telephone}")
def arreter_organisateur(services: ServicesApi, telephone: str) -> Response:
    """Arrete l'organisateur comme un Ctrl+C : il ferme Instagram et reprendra sa journee."""
    return repondre(
        services.avec_contexte(
            lambda _contexte: _pilote(services).arreter(telephone).vers_dict()
        ),
        etag=False,
    )
