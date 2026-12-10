"""Le menage d'un telephone apres un arret brutal de son organisateur (roadmap V1, D4).

Un arret propre (Ctrl+C, `systemctl stop`, qui envoie SIGINT) ferme Instagram et
relache le telephone par les `finally` de la seance. Un arret brutal (SIGKILL, panne
de courant, plantage de la machine) ne laisse rien faire. Il peut donc rester :

- Instagram ouvert, si la mort a eu lieu pendant une session : le journal du jour, ou
  de la veille, garde alors une session `en_cours` ;
- des medias dans la galerie, si la journee n'a pas ete close avant minuit : ceux du
  jour se reprennent avec la journee, ceux d'un jour passe ne serviront plus.

Au lancement de chaque journee, l'organisateur lit les journaux de ses comptes et
repare ce qu'il y trouve. Rien n'est touche sur le telephone si rien n'a ete coupe :
un lancement normal ne coute ni geste ni credit. La journee du jour, elle, n'est pas
modifiee ici : `ouvrir_journee` marque deja ses sessions coupees.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date
from typing import Protocol

from insta_sender.configuration.fichiers import ErreurPersistance
from insta_sender.configuration.journalisation import journal
from insta_sender.orchestration.contenu import Depositaire, retirer_medias_du_journal
from insta_sender.orchestration.journee import COUPEE
from insta_sender.persistance.journees import FinSession, RegistreJournees, StatutSession

_journal = journal("orchestration.menage")

INSTAGRAM_FERME = "Instagram ferme apres un arret brutal"


class PosteAuMenage(Depositaire, Protocol):
    """Ce que le menage demande au telephone : retirer des medias, fermer Instagram."""

    def remettre_en_ordre(self) -> str | None:
        """Ferme Instagram, qu'un arret brutal a pu laisser ouvert ; None si c'est fait,
        sinon pourquoi le telephone n'a pas pu etre remis en ordre."""
        ...


def faire_le_menage(
    journees: RegistreJournees,
    comptes: Sequence[str],
    poste: PosteAuMenage,
    jour: date,
) -> list[str]:
    """Repare ce qu'un arret brutal a laisse ; rend une ligne par chose faite.

    Pour chaque journal passe d'un compte : les sessions restees `en_cours` passent
    `manquee` (coupee), les medias deposes et pas retires sont retires. Si une session
    a ete coupee, aujourd'hui ou avant, le telephone est remis en ordre (Instagram
    ferme). Un journal illisible est signale et saute : il ne doit pas bloquer le
    telephone.
    """
    lignes: list[str] = []
    coupee = False
    for compte in comptes:
        for jour_journal in journees.jours(compte):
            if jour_journal > jour:
                continue
            try:
                journal_jour = journees.charger(compte, jour_journal)
            except ErreurPersistance as erreur:
                lignes.append(f"{compte} {jour_journal} : journal illisible ({erreur})")
                continue
            if journal_jour is None:
                continue
            en_cours = journal_jour.a_statut(StatutSession.EN_COURS)
            coupee = coupee or bool(en_cours)
            if jour_journal == jour:
                continue
            for session in en_cours:
                journal_jour.marquer(
                    session.index, StatutSession.MANQUEE, COUPEE, FinSession.COUPEE
                )
            if en_cours:
                journees.enregistrer(journal_jour)
                lignes.append(f"{compte} {jour_journal} : {len(en_cours)} session(s) coupee(s)")
            if any(not e.get("retire") for e in journal_jour.medias.values()):
                retires = retirer_medias_du_journal(journees, journal_jour, poste)
                lignes.append(
                    f"{compte} {jour_journal} : {retires} media(s) retire(s) de la galerie"
                )
    if coupee:
        raison = poste.remettre_en_ordre()
        lignes.append(
            INSTAGRAM_FERME if raison is None else f"telephone pas remis en ordre : {raison}"
        )
    for ligne in lignes:
        _journal.warning("organisateur.menage", detail=ligne)
    return lignes
