"""Ce que la session retient de ses echecs : captures gardees et garde-fous.

Appele par `ExecutantReel.executer` apres chaque action.
"""

from __future__ import annotations

from pathlib import Path

from insta_sender.action.executant import (
    DemandeAction,
    IssueAction,
    ResultatAction,
    SessionInterrompue,
)
from insta_sender.action.reel.constantes import (
    ECHECS_A_VIDE_MAX,
    ECHECS_GARDES_MAX,
    ECHECS_SANS_PROGRES_MAX,
    PUBLICITE,
    PUBS_GARDEES_MAX,
    RAISONS_CHOISIES,
)
from insta_sender.action.reel.pilote import Pilote
from insta_sender.configuration.journalisation import journal

_journal = journal("action.reel")


class Suivi:
    """Les captures d'echecs gardees et les compteurs qui arretent une session bloquee."""

    def __init__(self, pilote: Pilote, dossier_echecs: Path | None = None) -> None:
        self._p = pilote
        self.dossier_echecs = dossier_echecs
        """Ou garder la capture de chaque echec et de chaque effet incertain, pour les
        comprendre apres coup (2026-11-15) ; None : rien n'est garde."""
        self._echecs_gardes = 0
        self._pubs_gardees = 0
        self._echec_a_vide: tuple[str, str] | None = None
        """La derniere action echouee sans geste, et sa raison."""
        self._echecs_a_vide = 0
        """Combien de fois de suite elle a echoue ainsi."""
        self._sans_progres: dict[tuple[str, str], int] = {}
        """Les echecs sans geste depuis le dernier geste reussi, par action et raison."""

    def garder_l_echec(self, demande: DemandeAction, resultat: ResultatAction) -> None:
        """Ecrit la derniere capture d'un echec ou d'un effet incertain, s'il y a un dossier.

        Rien de plus a payer : la capture a deja ete prise. Au plus `ECHECS_GARDES_MAX`
        par executant ; une erreur d'ecriture n'arrete jamais une session.

        Une pub refusee est un choix, mais sa capture est gardee, au plus
        `PUBS_GARDEES_MAX` fois : la regle du fil n'est calee que sur une seule pub, ces
        captures diront si elle se trompe (2026-11-18).
        """
        pub = resultat.issue is IssueAction.ECHOUEE and resultat.raison == PUBLICITE
        if pub:
            if self._pubs_gardees >= PUBS_GARDEES_MAX:
                return
            self._pubs_gardees += 1
        utile = (
            pub
            or resultat.issue is IssueAction.INCERTAINE
            or (
                resultat.issue is IssueAction.ECHOUEE
                and resultat.raison not in RAISONS_CHOISIES
            )
        )
        capture = self._p.derniere_capture
        if self.dossier_echecs is None or capture is None or not utile:
            return
        if self._echecs_gardes >= ECHECS_GARDES_MAX:
            return
        self._echecs_gardes += 1
        raison = "".join(c if c.isalnum() else "_" for c in resultat.raison)[:40]
        nom = f"{self._echecs_gardes:03d}_{demande.nom}_{raison}.jpg"
        # Un effet incertain : la capture d'apres montre ce que le geste a ouvert, celle
        # d'avant ou il visait (2026-11-18 : un like tombe sur un compteur, sans l'ecran
        # d'avant on ne sait pas pourquoi).
        avant = self._p.capture_avant_geste
        if resultat.issue is not IssueAction.INCERTAINE or avant is capture:
            avant = None
        try:
            self.dossier_echecs.mkdir(parents=True, exist_ok=True)
            (self.dossier_echecs / nom).write_bytes(capture.donnees)
            if avant is not None:
                (self.dossier_echecs / nom.replace(".jpg", "_avant.jpg")).write_bytes(
                    avant.donnees
                )
        except OSError as erreur:
            _journal.warning("reel.echec_non_garde", fichier=nom, erreur=str(erreur))

    def compter_les_echecs(self, demande: DemandeAction, resultat: ResultatAction) -> None:
        """Arrete la session apres `ECHECS_A_VIDE_MAX` echecs identiques d'affilee.

        Une action non supportee n'en est pas un : c'est un choix, pas un blocage. Toute
        autre issue entre deux echecs remet le compte a zero.

        Et apres `ECHECS_SANS_PROGRES_MAX` fois le meme echec sans geste, sans aucun geste
        reussi entre deux : les attentes, qui reussissent sans rien toucher, ne remettent
        pas ce second compte a zero (un ecran non reconnu entre des « regarder »).
        """
        echec = (
            resultat.issue is IssueAction.ECHOUEE and resultat.raison not in RAISONS_CHOISIES
        )
        if resultat.issue is not IssueAction.ECHOUEE and self._p.dernier_geste is not None:
            self._sans_progres.clear()
        elif echec and self._p.dernier_geste is None:
            cle_sans_progres = (demande.nom, resultat.raison)
            fois = self._sans_progres.get(cle_sans_progres, 0) + 1
            self._sans_progres[cle_sans_progres] = fois
            if fois >= ECHECS_SANS_PROGRES_MAX:
                raise SessionInterrompue.ecran(
                    f"{demande.nom} : {resultat.raison}, {fois} fois sans geste reussi"
                    " entre deux"
                )
        if not echec:
            self._echec_a_vide, self._echecs_a_vide = None, 0
            return
        cle = (demande.nom, resultat.raison)
        self._echecs_a_vide = self._echecs_a_vide + 1 if cle == self._echec_a_vide else 1
        self._echec_a_vide = cle
        if self._echecs_a_vide >= ECHECS_A_VIDE_MAX:
            sans_geste = " sans geste" if self._p.dernier_geste is None else ""
            raise SessionInterrompue.ecran(
                f"{demande.nom} : {resultat.raison}, {self._echecs_a_vide} fois de suite"
                + sans_geste
            )
