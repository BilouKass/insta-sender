"""Les incidents de session et la quarantaine des comptes (roadmap V1, D7, 2026-12-10).

**Definition d'un incident**, validee par Baptiste le 2026-12-10 (detail et raisons :
`documentation/conception/incidents_quarantaine.md`). Un incident est une session qui
s'arrete parce que le compte, ou l'ecran d'Instagram, ne permet plus de continuer :

1. **un ecran sans issue** (`FinSession.INTERROMPUE_ECRAN`) : un ecran inconnu, une mise
   a jour d'Instagram typiquement, ou un blocage dans un ecran connu, **apres** l'echec du
   geste de retour (`Application.echapper_par_retour`). Si le retour ramene les onglets,
   ce n'est pas un incident : l'action est echouee, la session continue ;
2. **un compte en difficulte** (`FinSession.INTERROMPUE_COMPTE`) : verification demandee,
   deconnexion, « Try again later ». Incident sans tentative d'echappement, et quarantaine
   tout de suite.

Ne sont jamais des incidents, parce que ce n'est pas le compte : la main reprise, le
canal perdu, une capture illisible, le temps qui saute, le plafond d'un essai, une panne
qui n'est pas un ecran (exception de la plateforme, bogue), une session non jouee.

**La regle** : `seuil` incidents de suite (3 par defaut, `INSTA_INCIDENTS_AVANT_QUARANTAINE`),
d'une journee sur l'autre, mettent le compte en quarantaine ; une session `normale`
remet le compteur a zero ; les autres fins ne le touchent pas. En quarantaine, le compte
ne joue plus rien tant qu'une personne ne l'a pas levee.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

from insta_sender.action.executant import NatureInterruption
from insta_sender.configuration.fichiers import ErreurPersistance
from insta_sender.configuration.journalisation import journal
from insta_sender.persistance.incidents import Quarantaine, RegistreIncidents
from insta_sender.persistance.journees import FinSession, SessionDuJour
from insta_sender.persistance.statuts import RegistreStatuts, Sante, SourceSante

_journal = journal("orchestration.incidents")

SEUIL_PAR_DEFAUT = 3

FINS_PAR_NATURE: dict[NatureInterruption, FinSession] = {
    NatureInterruption.ECRAN: FinSession.INTERROMPUE_ECRAN,
    NatureInterruption.COMPTE: FinSession.INTERROMPUE_COMPTE,
    NatureInterruption.CANAL: FinSession.INTERROMPUE_CANAL,
    NatureInterruption.TEMPS: FinSession.INTERROMPUE_TEMPS,
    NatureInterruption.LIMITE: FinSession.INTERROMPUE_LIMITE,
}

INCIDENTS = frozenset({FinSession.INTERROMPUE_ECRAN, FinSession.INTERROMPUE_COMPTE})
"""Les fins de session qui sont des incidents du compte."""
QUARANTAINE_IMMEDIATE = frozenset({FinSession.INTERROMPUE_COMPTE})
"""Les incidents qui mettent le compte en quarantaine des le premier."""

PAR_ORGANISATEUR = "organisateur"
EN_QUARANTAINE = "compte en quarantaine"


def fin_de_session(interruption: NatureInterruption | None) -> FinSession:
    """La fin d'une session jouee : normale, ou interrompue pour cette raison."""
    return FinSession.NORMALE if interruption is None else FINS_PAR_NATURE[interruption]


def est_incident(fin: FinSession) -> bool:
    """Vrai si cette fin de session est un incident du compte (voir la definition)."""
    return fin in INCIDENTS


def noter_fin(
    registre: RegistreIncidents,
    compte: str,
    jour: date,
    session: int,
    fin: FinSession,
    detail: str,
    seuil: int = SEUIL_PAR_DEFAUT,
) -> Quarantaine | None:
    """Tient le compteur du compte apres une session ; rend la quarantaine si elle commence.

    Une session normale remet le compteur a zero ; un incident l'augmente et, au seuil
    (ou tout de suite pour un compte en difficulte), met le compte en quarantaine. Les
    autres fins ne changent rien, et rien n'est ecrit pour elles.
    """
    dossier = registre.charger(compte)
    if fin is FinSession.NORMALE:
        if dossier.incidents_de_suite:
            dossier.incidents_de_suite = 0
            registre.enregistrer(dossier)
        return None
    if not est_incident(fin):
        return None
    dossier.noter_incident(jour, session, fin.value, detail)
    _journal.warning(
        "organisateur.incident",
        compte=compte,
        session=session,
        fin=fin.value,
        detail=detail,
        incidents_de_suite=dossier.incidents_de_suite,
    )
    nouvelle: Quarantaine | None = None
    if dossier.quarantaine is None and (
        fin in QUARANTAINE_IMMEDIATE or dossier.incidents_de_suite >= seuil
    ):
        raison = (
            f"compte en difficulte : {detail}"
            if fin in QUARANTAINE_IMMEDIATE
            else f"{dossier.incidents_de_suite} incidents de suite, le dernier : {detail}"
        )
        nouvelle = dossier.mettre_en_quarantaine(raison[:300], PAR_ORGANISATEUR)
        _journal.warning("organisateur.quarantaine", compte=compte, raison=nouvelle.raison)
    registre.enregistrer(dossier)
    return nouvelle


class SuiviIncidents:
    """La regle de quarantaine telle que l'organisateur l'applique a un registre."""

    def __init__(
        self,
        registre: RegistreIncidents,
        seuil: int = SEUIL_PAR_DEFAUT,
        statuts: RegistreStatuts | None = None,
    ) -> None:
        self.registre = registre
        self.seuil = seuil
        self.statuts = statuts
        """Ou noter la sante `flagge` d'un compte en difficulte ; None : nulle part."""

    @classmethod
    def dans(cls, dossier: Path, seuil: int = SEUIL_PAR_DEFAUT) -> SuiviIncidents:
        """Le suivi sur le registre de ce dossier (`donnees/incidents` en production).

        Les statuts sont a cote, dans `statuts/` : `Parametres.dossier_statuts`.
        """
        return cls(
            RegistreIncidents(dossier), seuil, RegistreStatuts(dossier.parent / "statuts")
        )

    def gel(self, compte: str) -> str | None:
        """Pourquoi le compte ne doit pas jouer ; None : il joue.

        Un registre illisible ne laisse pas jouer : mieux vaut une session manquee
        qu'un compte gele qui repart.
        """
        try:
            quarantaine = self.registre.quarantaine(compte)
        except ErreurPersistance as erreur:
            _journal.error(
                "organisateur.incidents_illisibles", compte=compte, erreur=str(erreur)
            )
            return f"{EN_QUARANTAINE} : registre des incidents illisible ({erreur})"[:300]
        if quarantaine is None:
            return None
        return f"{EN_QUARANTAINE} depuis {quarantaine.depuis} : {quarantaine.raison}"[:300]

    def noter(self, compte: str, jour: date, session: SessionDuJour) -> Quarantaine | None:
        """Porte la fin d'une session au registre ; rend la quarantaine si elle commence."""
        if session.fin is None:
            return None
        if self.statuts is not None and session.fin in QUARANTAINE_IMMEDIATE:
            _noter_flagge(self.statuts, compte, session.detail)
        return noter_fin(
            self.registre, compte, jour, session.index, session.fin, session.detail, self.seuil
        )


def _noter_flagge(statuts: RegistreStatuts, compte: str, detail: str) -> None:
    """Un compte en difficulte est `flagge` : la verification d'ALI ne le voit pas.

    Une sante qui ne s'ecrit pas n'arrete pas la session : la quarantaine, elle, est
    tenue par le registre des incidents juste apres.
    """
    try:
        statuts.noter_sante(compte, Sante.FLAGGE, SourceSante.SESSION, detail)
    except (ErreurPersistance, OSError) as erreur:
        _journal.error("organisateur.statut_non_ecrit", compte=compte, erreur=str(erreur))
