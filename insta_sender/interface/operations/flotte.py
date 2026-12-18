"""Le rapport de flotte : ce que la journee d'hier a donne, compte par compte, en une commande.

Chantier du 2026-12-01 (phase 4). Le rapport du matin du jalon D : tout au vert, ou la
liste de ce qui ne l'est pas. Il lit, sans rien toucher :

- les journaux de journee (`donnees/journees/`) : sessions faites, manquees et
  pourquoi, minutes jouees, publications emises, medias deposes, rates ou restes sur
  le telephone ;
- l'etat de chaque compte au depot : jour du protocole, actions uniques faites ;
- les captures d'echecs gardees (`donnees/echecs/<telephone>/<jour>/<compte>/`) ;
- chez ALI, s'il y a une cle : les credits du jour de chaque telephone et de toute
  l'agence face au forfait inclus, et le suivi Instagram (abonnes et leur variation
  sur 24 h, vues, statut du suivi). Une panne du reseau ne fait pas tomber le rapport :
  elle s'y note.

Les credits sont ceux d'aujourd'hui, au moment du rapport : ALI ne garde pas ceux
d'un jour passe.
"""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path
from typing import NotRequired, TypedDict

from insta_sender.configuration.fichiers import ErreurPersistance
from insta_sender.interface.operations.affectations import registre_affectations
from insta_sender.interface.operations.contexte import Contexte
from insta_sender.interface.operations.quarantaines import (
    QuarantaineRendue,
    registre_incidents,
    rendre_dossier,
)
from insta_sender.interface.operations.ressemblance import SessionsProches, sessions_proches
from insta_sender.orchestration.incidents import est_incident
from insta_sender.persistance.affectations import Affectation
from insta_sender.persistance.journees import (
    JournalJournee,
    RegistreJournees,
    StatutSession,
)
from insta_sender.transport.consommation import ConsommationAgence
from insta_sender.transport.erreurs import ErreurPlateforme
from insta_sender.transport.fabrique import ouvrir_plateforme

ECHECS_ALERTE = 5
"""Au-dela de tant de captures d'echecs gardees dans la journee d'un compte : alerte."""


class SessionsJour(TypedDict):
    """Les sessions d'une journee, comptees par statut."""

    prevues: int
    faites: int
    manquees: int
    a_venir: int


class MediaJour(TypedDict):
    """Un media du jour : sa source, ce qui en a ete depose, et s'il est reste."""

    source: str | None
    deposes: int
    echec: str | None
    reste_sur_le_telephone: bool


class LigneFlotte(TypedDict):
    """Un compte dans le rapport de flotte ; sans journal, seulement `journee`."""

    compte: str
    pseudo: str
    telephone: str
    jour_protocole: int
    actions_uniques_faites: list[str]
    incidents_de_suite: int
    """Les incidents de suite du compte (D7) ; au seuil, il passe en quarantaine."""
    quarantaine: QuarantaineRendue | None
    """La quarantaine en cours : le compte ne joue plus tant qu'on ne l'a pas levee."""
    journee: NotRequired[str]
    """Toujours presente au rendu : posee apres coup."""
    sessions: NotRequired[SessionsJour]
    minutes_jouees: NotRequired[float]
    publications_emises: NotRequired[int]
    manquees: NotRequired[dict[str, str]]
    medias: NotRequired[dict[str, MediaJour]]
    captures_d_echec: NotRequired[int]


class CreditsTelephone(TypedDict):
    """Les credits du jour d'un telephone, chez ALI."""

    credits_du_jour: int


class CreditsAgence(TypedDict):
    """Les credits du jour de toute l'agence face au forfait inclus."""

    credits_du_jour: int
    forfait_inclus: int
    remise_a_zero: str | None


class SuiviDuCompte(TypedDict):
    """Le suivi Instagram d'un compte chez ALI, sur 24 h."""

    abonnes: int
    variation_24h: int
    vues: int
    nouvelles_vues_24h: int
    statut: str
    lu_le: str | None


class RapportFlotte(TypedDict):
    """Le rapport de flotte d'une journee, compte par compte, et ses alertes."""

    jour: str
    comptes: list[LigneFlotte]
    telephones: dict[str, CreditsTelephone]
    agence: CreditsAgence | None
    instagram: dict[str, SuiviDuCompte | None]
    erreurs: list[str]
    sessions_proches: list[SessionsProches]
    """Les debuts de session a moins de 25 min entre deux comptes d'une niche (D6m) : une
    mesure, jamais une alerte."""
    alertes: NotRequired[list[str]]
    """Les trois dernieres cles sont toujours presentes au rendu : posees apres coup."""
    au_vert: NotRequired[bool]
    resume: NotRequired[list[str]]


def rapport_flotte(
    contexte: Contexte, jour: date | None = None, reseau: bool = True
) -> RapportFlotte:
    """Le rapport de la journee `jour` (hier par defaut) pour toute la flotte.

    `reseau` faux : rien n'est demande a ALI (credits et suivi Instagram absents).
    """
    jour = jour or date.today() - timedelta(days=1)
    parametres = contexte.parametres
    journees = RegistreJournees(parametres.dossier_journees)
    affectations = registre_affectations(contexte).lister()
    alertes: list[str] = []
    comptes = [
        _compte(contexte, journees, affectation, jour, alertes) for affectation in affectations
    ]
    for ligne in comptes:
        _noter_incidents(contexte, ligne, alertes)
    rapport: RapportFlotte = {
        "jour": jour.isoformat(),
        "comptes": comptes,
        "telephones": {},
        "agence": None,
        "instagram": {},
        "erreurs": [],
        "sessions_proches": sessions_proches(
            (a, journal)
            for a in affectations
            if (journal := journees.charger(a.compte, jour)) is not None
        ),
    }
    if reseau and parametres.aliremote_cle is not None and affectations:
        _depuis_ali(contexte, affectations, rapport, alertes)
    rapport["alertes"] = alertes
    rapport["au_vert"] = not alertes
    rapport["resume"] = _resume(rapport)
    return rapport


def _compte(
    contexte: Contexte,
    journees: RegistreJournees,
    affectation: Affectation,
    jour: date,
    alertes: list[str],
) -> LigneFlotte:
    compte = affectation.compte
    etat = contexte.depot.charger(compte)
    ligne: LigneFlotte = {
        "compte": compte,
        "pseudo": affectation.pseudo,
        "telephone": affectation.telephone,
        "jour_protocole": affectation.numero_du_jour(jour),
        "actions_uniques_faites": list(etat.actions_uniques_faites or [])
        if etat is not None
        else [],
        "incidents_de_suite": 0,
        "quarantaine": None,
    }
    if affectation.numero_du_jour(jour) < 0:
        ligne["journee"] = "pas encore commencee"
        return ligne
    journal = journees.charger(compte, jour)
    if journal is None:
        ligne["journee"] = "aucune"
        alertes.append(f"{compte} : aucune journee le {jour.isoformat()}")
        return ligne
    _noter_journee(ligne, journal)
    echecs = _echecs(contexte.parametres.dossier_donnees, affectation, jour)
    ligne["captures_d_echec"] = echecs
    if not journal.close:
        alertes.append(f"{compte} : journee pas close")
    for session in journal.sessions:
        if session.fin is not None and est_incident(session.fin):
            alertes.append(f"{compte} : session {session.index}, incident ({session.detail})")
        if session.statut == StatutSession.MANQUEE:
            alertes.append(f"{compte} : session {session.index} manquee ({session.detail})")
        elif session.statut == StatutSession.EN_COURS:
            alertes.append(f"{compte} : session {session.index} restee en cours")
    for rang, media in sorted(ligne["medias"].items()):
        if media["echec"]:
            alertes.append(f"{compte} : publication {rang}, depot rate ({media['echec']})")
        if media["reste_sur_le_telephone"]:
            alertes.append(f"{compte} : publication {rang}, media reste sur le telephone")
    if echecs > ECHECS_ALERTE:
        alertes.append(f"{compte} : {echecs} captures d'echec")
    return ligne


def _noter_incidents(contexte: Contexte, ligne: LigneFlotte, alertes: list[str]) -> None:
    """Le compteur d'incidents et la quarantaine du compte (D7) ; une quarantaine alerte."""
    compte = ligne["compte"]
    try:
        dossier = registre_incidents(contexte).charger(compte)
    except ErreurPersistance as erreur:
        alertes.append(f"{compte} : registre des incidents illisible ({erreur})")
        return
    rendu = rendre_dossier(dossier, contexte.parametres.incidents_avant_quarantaine)
    ligne["incidents_de_suite"] = rendu["incidents_de_suite"]
    ligne["quarantaine"] = rendu["quarantaine"]
    if rendu["quarantaine"] is not None:
        alertes.append(f"{compte} : EN QUARANTAINE ({rendu['quarantaine']['raison']})")


def _noter_journee(ligne: LigneFlotte, journal: JournalJournee) -> None:
    """Ce que le journal du jour dit du compte : sessions, minutes, medias."""
    sessions = journal.sessions
    ligne["journee"] = "close" if journal.close else "ouverte"
    ligne["sessions"] = {
        "prevues": len(sessions),
        "faites": sum(s.statut == StatutSession.FAITE for s in sessions),
        "manquees": sum(s.statut == StatutSession.MANQUEE for s in sessions),
        "a_venir": sum(s.statut == StatutSession.PREVUE for s in sessions),
    }
    ligne["minutes_jouees"] = round(sum(s.duree_jouee_minutes or 0.0 for s in sessions), 1)
    ligne["publications_emises"] = sum(len(s.emises) for s in sessions)
    ligne["manquees"] = {
        str(s.index): s.detail for s in sessions if s.statut == StatutSession.MANQUEE
    }
    ligne["medias"] = {
        rang: {
            "source": media.get("source"),
            "deposes": len(media.get("references") or []),
            "echec": media.get("echec"),
            "reste_sur_le_telephone": bool(media.get("references"))
            and not media.get("retire")
            and journal.close,
        }
        for rang, media in journal.medias.items()
    }


def _echecs(dossier_donnees: Path, affectation: Affectation, jour: date) -> int:
    dossier = dossier_donnees / "echecs" / affectation.telephone / jour.isoformat()
    dossier = dossier / affectation.compte
    return sum(1 for f in dossier.glob("*.jpg") if not f.name.endswith("_avant.jpg"))


def _noter_agence(
    agence: ConsommationAgence | None,
    plateforme: str,
    rapport: RapportFlotte,
    alertes: list[str],
) -> None:
    """Les credits de toute l'agence, et l'alerte si le forfait inclus est depasse."""
    if agence is None:
        rapport["erreurs"].append(f"credits de l'agence : {plateforme} ne les donne pas")
        return
    rapport["agence"] = {
        "credits_du_jour": round(agence.utilises),
        "forfait_inclus": round(agence.inclus),
        "remise_a_zero": agence.remise_a_zero,
    }
    if agence.utilises > agence.inclus:
        alertes.append(
            f"agence : {agence.utilises:.0f} credits, au-dela du forfait de {agence.inclus:.0f}"
        )


def _depuis_ali(
    contexte: Contexte,
    affectations: list[Affectation],
    rapport: RapportFlotte,
    alertes: list[str],
) -> None:
    """Credits du jour et suivi Instagram ; une panne est notee, jamais levee."""
    cle = contexte.parametres.aliremote_cle
    assert cle is not None
    plateforme = ouvrir_plateforme(
        "aliremote", cle=cle.get_secret_value(), url=contexte.parametres.aliremote_url
    )
    try:
        telephones = sorted({a.telephone for a in affectations})
        for telephone in telephones:
            try:
                appareil = plateforme.appareil(telephone)
                credits = appareil.consommation().compteurs.get("credits", 0.0)
                rapport["telephones"][telephone] = {"credits_du_jour": round(credits)}
            except ErreurPlateforme as erreur:
                rapport["erreurs"].append(f"credits de {telephone} : {erreur}")
        try:
            agence = plateforme.appareil(telephones[0]).consommation_agence()
        except ErreurPlateforme as erreur:
            rapport["erreurs"].append(f"credits de l'agence : {erreur}")
        else:
            _noter_agence(agence, plateforme.nom, rapport, alertes)
        suivi_instagram = plateforme.suivi_instagram()
        if suivi_instagram is None:
            rapport["erreurs"].append(f"suivi Instagram : {plateforme.nom} n'en a pas")
            return
        try:
            suivis = {c.pseudo: c for c in suivi_instagram.comptes("24h")}
        except ErreurPlateforme as erreur:
            rapport["erreurs"].append(f"suivi Instagram : {erreur}")
            return
        for affectation in affectations:
            suivi = suivis.get(affectation.pseudo)
            if suivi is None:
                rapport["instagram"][affectation.compte] = None
                continue
            rapport["instagram"][affectation.compte] = {
                "abonnes": suivi.abonnes,
                "variation_24h": suivi.variation_abonnes,
                "vues": suivi.vues,
                "nouvelles_vues_24h": suivi.nouvelles_vues,
                "statut": suivi.statut,
                "lu_le": suivi.lu_le,
            }
            if suivi.statut == "unavailable":
                alertes.append(f"{affectation.compte} : le suivi d'ALI ne lit plus le compte")
            if suivi.variation_abonnes < 0:
                alertes.append(
                    f"{affectation.compte} : {suivi.variation_abonnes} abonnes en 24 h"
                )
    finally:
        plateforme.fermer()


def _resume(rapport: RapportFlotte) -> list[str]:
    """Le rapport en quelques lignes lisibles, pour le matin."""
    lignes = [f"Rapport de flotte du {rapport['jour']}"]
    for compte in rapport["comptes"]:
        sessions = compte.get("sessions")
        texte = f"- {compte['compte']} (J{compte['jour_protocole']}) : "
        if sessions is None:
            texte += f"journee {compte.get('journee')}"
        else:
            texte += (
                f"{sessions['faites']}/{sessions['prevues']} sessions,"
                f" {compte['minutes_jouees']} min,"
                f" {compte['publications_emises']} publication(s)"
            )
        instagram = rapport["instagram"].get(compte["compte"])
        if instagram:
            texte += f", {instagram['abonnes']} abonnes ({instagram['variation_24h']:+d})"
        if compte["quarantaine"] is not None:
            texte += ", EN QUARANTAINE"
        elif compte["incidents_de_suite"]:
            texte += f", {compte['incidents_de_suite']} incident(s) de suite"
        lignes.append(texte)
    if rapport["agence"]:
        agence = rapport["agence"]
        lignes.append(
            f"Agence : {agence['credits_du_jour']} / {agence['forfait_inclus']}"
            " credits aujourd'hui"
        )
    if rapport["sessions_proches"]:
        proche = rapport["sessions_proches"][0]
        lignes.append(
            f"{len(rapport['sessions_proches'])} debut(s) de session proches dans une meme"
            f" niche, le plus serre : {' et '.join(proche['comptes'])},"
            f" {proche['ecart_min']} min"
        )
    if rapport["alertes"]:
        lignes.append(f"{len(rapport['alertes'])} alerte(s) :")
        lignes.extend(f"  ! {alerte}" for alerte in rapport["alertes"])
    else:
        lignes.append("Tout est au vert.")
    return lignes
