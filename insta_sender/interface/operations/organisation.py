"""L'organisateur d'un telephone, en ligne de commande : `insta organiser`.

Ajoute le 2026-11-12 (sessions reelles par compte, etape B4). Deux modes :

- **a blanc** : la journee est jouee sur une copie temporaire du depot et des
  journaux, avec une horloge simulee et des sessions simulees. Rien n'est ecrit
  dans les vraies donnees, aucun credit n'est depense : on voit en quelques
  secondes ce que le telephone ferait aujourd'hui ;
- **reel** : les sessions sont jouees sur le telephone, a leur heure, par
  l'executant reel. Le processus vit jusqu'a la fin de la journee (ou des jours
  demandes). Un arret (Ctrl+C) se reprend au lancement suivant.

Les regles sont reduites aux activites que l'executant reel sait jouer, dans les
deux modes : la journee a blanc est celle que le telephone jouera. Tant que le
changement de compte n'est pas ecrit (phase C), le mode reel refuse un telephone
qui porte plusieurs comptes : on ne jouerait pas forcement le bon.
"""

from __future__ import annotations

import itertools
import shutil
import tempfile
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from typing import Literal, TypedDict

from insta_sender.action.reel import Permissions
from insta_sender.contenu.bibliotheque import ErreurBibliotheque
from insta_sender.geste.configuration_humaine import charger_config_gestes
from insta_sender.interface.appareils import plateforme_depuis
from insta_sender.interface.operations.affectations import registre_affectations
from insta_sender.interface.operations.contexte import Contexte
from insta_sender.interface.operations.erreurs import ErreurOperation
from insta_sender.orchestration.contenu import contenu_du_jour
from insta_sender.orchestration.horloges import HorlogeAcceleree, HorlogeReelle, HorlogeSimulee
from insta_sender.orchestration.organisateur import (
    BilanTelephone,
    Horloge,
    PosteSimule,
    ReglagesOrganisateur,
    organiser_jour,
    prochain_minuit,
    verifier_telephone,
)
from insta_sender.orchestration.poste import PosteAppareil
from insta_sender.persistance.affectations import Affectation
from insta_sender.persistance.depot import DepotFichiers
from insta_sender.persistance.journees import RegistreJournees
from insta_sender.scenario.niches import charger_niches
from insta_sender.scenario.restriction import charger_regles_restreintes
from insta_sender.scenario.schema import ReglesWarmup

RESERVE_FERMETURE = 100.0
"""Credits au-dessus du plafond du jour, gardes pour fermer Instagram en fin de session :
une action et deux captures, 22 credits, avec de la marge."""
PLAFOND_PAR_DEFAUT = 6000.0
"""Credits d'un telephone par jour : le forfait d'un iPhone chez ALI, environ 6000."""


class SessionRendue(TypedDict):
    """Une session du jour d'un compte, lisible : heures en HH:MM, durees en minutes."""

    rang: int
    creneau: str
    debut: str | None
    debut_sur_telephone: str | None
    duree_min: float
    duree_jouee_min: float | None
    statut: str
    detail: str


class JourneeRendue(TypedDict):
    """La journee d'un compte : son numero, si elle est close, et ses sessions."""

    numero: int
    close: bool
    sessions: list[SessionRendue]


class BilanJour(TypedDict):
    """Le bilan d'une journee du telephone, et la journee de chacun de ses comptes."""

    jour: str
    faites: int
    manquees: dict[str, str]
    credits_estimes: int
    arret: str | None
    menage: list[str]
    """Ce que le lancement a repare apres un arret brutal (2026-12-10)."""
    quarantaines: dict[str, str]
    """Les comptes mis en quarantaine ce jour-la -> raison (D7, 2026-12-10)."""
    comptes: dict[str, JourneeRendue | None]


class OrganisationRendue(TypedDict):
    """Les journees jouees sur un telephone, a blanc ou reelles."""

    mode: Literal["a_blanc", "reel"]
    telephone: str
    jours: list[BilanJour]


def organiser(
    contexte: Contexte,
    telephone: str,
    a_blanc: bool = False,
    depuis: str | None = None,
    plafond_credits: float | None = PLAFOND_PAR_DEFAUT,
    jours: int = 1,
    accelere: bool = False,
) -> OrganisationRendue:
    """Joue la journee des comptes du telephone ; a blanc, sur une copie, en un instant.

    `depuis` (HH:MM, a blanc ou accelere) fait partir la journee de cette heure, au
    lieu de maintenant. `accelere` (reel seulement, un jour) joue les sessions pour de
    vrai mais saute les attentes entre elles : pour un essai.

    Raises:
        ErreurOperation: `affectation.inconnue` si le telephone ne porte aucun compte ;
            `argument` pour une heure ou un nombre de jours impropre ; `non_ecrit` si
            le mode reel trouve plusieurs comptes sur le telephone.
    """
    affectations = registre_affectations(contexte).du_telephone(telephone)
    if not affectations:
        raise ErreurOperation(
            "affectation.inconnue", f"aucun compte affecte au telephone {telephone!r}"
        )
    try:
        verifier_telephone(affectations)
    except ValueError as erreur:
        raise ErreurOperation("argument", str(erreur)) from None
    if jours < 0 or (jours == 0 and (a_blanc or accelere)):
        raise ErreurOperation(
            "argument", "--jours : au moins 1 ; 0 (sans fin) seulement en reel, sans --accelere"
        )
    regles = charger_regles_restreintes(contexte.parametres.regles)
    fichier_niches = contexte.parametres.fichier_niches
    reglages = ReglagesOrganisateur(
        plafond_credits=plafond_credits,
        plafond_agence=contexte.parametres.plafond_agence,
        lexique=charger_niches(fichier_niches) if fichier_niches.exists() else None,
        dossier_incidents=contexte.parametres.dossier_incidents,
        incidents_avant_quarantaine=contexte.parametres.incidents_avant_quarantaine,
    )
    if a_blanc:
        if accelere:
            raise ErreurOperation("argument", "--accelere ne sert qu'en reel")
        return _a_blanc(contexte, regles, affectations, reglages, depuis, jours)
    if depuis is not None and not accelere:
        raise ErreurOperation("argument", "--depuis ne sert qu'a blanc ou avec --accelere")
    if accelere and jours != 1:
        raise ErreurOperation("argument", "--accelere joue une seule journee")
    if len(affectations) > 1:
        raise ErreurOperation(
            "non_ecrit",
            f"{len(affectations)} comptes sur {telephone} : le changement de compte n'est"
            " pas encore ecrit (phase C, conception/changement_de_compte.md)",
        )
    horloge: Horloge = (
        HorlogeAcceleree(_depart(affectations[0], depuis)) if accelere else HorlogeReelle()
    )
    return _reel(contexte, regles, affectations, reglages, jours, horloge)


def _depart(affectation: Affectation, depuis: str | None) -> datetime:
    """Maintenant, dans le fuseau du telephone, ou aujourd'hui a l'heure `depuis`."""
    depart = datetime.now(affectation.zone)
    if depuis is None:
        return depart
    try:
        heure = datetime.strptime(depuis, "%H:%M")
    except ValueError:
        raise ErreurOperation("argument", f"--depuis : HH:MM, pas {depuis!r}") from None
    return depart.replace(hour=heure.hour, minute=heure.minute, second=0, microsecond=0)


def _a_blanc(
    contexte: Contexte,
    regles: ReglesWarmup,
    affectations: list[Affectation],
    reglages: ReglagesOrganisateur,
    depuis: str | None,
    jours: int,
) -> OrganisationRendue:
    """La journee sur une copie : depot et journaux recopies dans un dossier jetable."""
    horloge = HorlogeSimulee(_depart(affectations[0], depuis))
    reelles = RegistreJournees(contexte.parametres.dossier_journees)
    with tempfile.TemporaryDirectory(prefix="insta_a_blanc_") as dossier:
        depot = DepotFichiers(Path(dossier) / "comptes")
        journees = RegistreJournees(Path(dossier) / "journees")
        for affectation in affectations:
            etat = contexte.depot.charger(affectation.compte)
            if etat is not None:
                depot.enregistrer(etat)
            source = reelles.dossier / affectation.compte
            if source.is_dir():
                shutil.copytree(source, journees.dossier / affectation.compte)
        # Une quarantaine reelle vaut aussi a blanc ; les incidents joues ici ne
        # s'ecrivent que dans la copie.
        incidents = Path(dossier) / "incidents"
        incidents.mkdir()
        for affectation in affectations:
            reel = contexte.parametres.dossier_incidents / f"{affectation.compte}.json"
            if reel.is_file():
                shutil.copy(reel, incidents / reel.name)
        reglages = replace(reglages, dossier_incidents=incidents)
        poste = PosteSimule(horloge, reglages.credits_par_minute)
        rendus: list[BilanJour] = []
        for rang in range(jours):
            if rang:
                maintenant = horloge.maintenant()
                horloge.attendre((prochain_minuit(maintenant) - maintenant).total_seconds())
                poste.credits = 0.0
            bilan = organiser_jour(
                regles, depot, journees, affectations, poste, horloge, reglages
            )
            rendus.append(_rendre(bilan, journees, affectations))
    return {"mode": "a_blanc", "telephone": affectations[0].telephone, "jours": rendus}


def _reel(
    contexte: Contexte,
    regles: ReglesWarmup,
    affectations: list[Affectation],
    reglages: ReglagesOrganisateur,
    jours: int,
    horloge: Horloge,
) -> OrganisationRendue:
    """Les journees sur le telephone, a l'heure reelle ; la plateforme rouverte chaque jour.

    La chaine de contenu n'est branchee qu'ici : a blanc, la journee simulee
    « publierait » dans le vrai registre de derivation.
    """
    try:
        contenu = contenu_du_jour(contexte.parametres, regles)
    except (OSError, ErreurBibliotheque) as erreur:
        raise ErreurOperation("argument", f"bibliotheque illisible : {erreur}") from erreur
    reglages = replace(reglages, contenu=contenu)
    journees = RegistreJournees(contexte.parametres.dossier_journees)
    config = charger_config_gestes()
    parametres = contexte.parametres
    if reglages.plafond_credits is not None:
        # La butee de la plateforme laisse de quoi fermer Instagram : une session plus
        # chere que son estimation ne doit pas le laisser ouvert (sonde du 2026-11-15).
        parametres = parametres.model_copy(
            update={"aliremote_plafond_credits": reglages.plafond_credits + RESERVE_FERMETURE}
        )
    rendus: list[BilanJour] = []
    # jours == 0 : sans fin, jour apres jour, pour le service systemd du serveur
    # (2026-11-15) ; on ne garde que les sept derniers bilans.
    for rang in itertools.count() if jours == 0 else range(jours):
        if rang:
            rendus = rendus[-6:]
            maintenant = horloge.maintenant().astimezone(affectations[0].zone)
            horloge.attendre((prochain_minuit(maintenant) - maintenant).total_seconds())
        plateforme = plateforme_depuis(parametres)
        try:
            telephone = affectations[0].telephone
            poste = PosteAppareil(
                plateforme.appareil(telephone),
                config,
                dossier_echecs=contexte.parametres.dossier_donnees / "echecs" / telephone,
                permissions=Permissions(
                    publier=contexte.parametres.publier,
                    publication_a_blanc=contexte.parametres.publication_a_blanc,
                    partager_les_notes=contexte.parametres.partager_les_notes,
                ),
            )
            bilan = organiser_jour(
                regles, contexte.depot, journees, affectations, poste, horloge, reglages
            )
        finally:
            plateforme.fermer()
        rendus.append(_rendre(bilan, journees, affectations))
    return {"mode": "reel", "telephone": affectations[0].telephone, "jours": rendus}


def _heure(minutes: float | None) -> str | None:
    if minutes is None:
        return None
    total = round(minutes)
    return f"{total // 60:02d}:{total % 60:02d}"


def _rendre(
    bilan: BilanTelephone, journees: RegistreJournees, affectations: list[Affectation]
) -> BilanJour:
    """Le bilan du jour et les sessions de chaque compte, lisibles."""
    comptes: dict[str, JourneeRendue | None] = {}
    for affectation in affectations:
        journal_jour = journees.charger(affectation.compte, bilan.jour)
        comptes[affectation.compte] = (
            None
            if journal_jour is None
            else {
                "numero": journal_jour.numero,
                "close": journal_jour.close,
                "sessions": [
                    {
                        "rang": s.index,
                        "creneau": s.creneau,
                        "debut": _heure(s.debut_minutes),
                        "debut_sur_telephone": _heure(s.debut_sur_telephone),
                        "duree_min": round(s.duree_minutes, 1),
                        "duree_jouee_min": (
                            None
                            if s.duree_jouee_minutes is None
                            else round(s.duree_jouee_minutes, 1)
                        ),
                        "statut": s.statut,
                        "detail": s.detail,
                    }
                    for s in journal_jour.sessions
                ],
            }
        )
    return {
        "jour": bilan.jour.isoformat(),
        "faites": len(bilan.faites),
        "manquees": bilan.manquees,
        "credits_estimes": round(bilan.credits_estimes),
        "arret": bilan.arret,
        "menage": bilan.menage,
        "quarantaines": bilan.quarantaines,
        "comptes": comptes,
    }
