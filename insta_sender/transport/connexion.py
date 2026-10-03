"""Connecter un compte Instagram sur un telephone, derriere une interface interchangeable.

Decision du 2026-10-01 : le premier login passe par la tache RPA GeeLark
`instagramLogin`, que Baptiste juge solide, et l'interface `ConnexionInstagram`
garde une implementation maison branchable sans toucher a l'executeur, si la leur
se revele insuffisante. `ConnexionMaison` est ce point de branchement ; elle n'est
pas ecrite.

Deux contraintes de la tache GeeLark, verifiees dans leur documentation :

- elle tourne sur leur infrastructure, le telephone ne doit pas etre tenu par une
  session ADB a nous pendant ce temps, sinon « 20002 The machine is performing
  other tasks » ;
- une tache creee par API n'est jamais relancee automatiquement. Decider d'une
  relance est notre affaire, et `relancer_taches` la permet, cinq fois au plus.

Aucun champ de double authentification n'existe sur cette tache. Un compte qui
en demande une echouera ici, et c'est l'un des cas qui justifient `ConnexionMaison`.
Le mot de passe transite vers l'API et n'apparait dans aucun journal.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol

from insta_sender.configuration.journalisation import journal
from insta_sender.transport.client_geelark import ClientGeelark, ErreurIncertaine, StatutTache

_journal = journal("transport.connexion")


class IssueConnexion(StrEnum):
    """Ce qu'une tentative de connexion a donne."""

    CONNECTE = "connecte"
    ECHEC = "echec"
    EXPIREE = "expiree"
    ANNULEE = "annulee"
    INDETERMINEE = "indeterminee"
    """La demande de tache est peut-etre arrivee chez GeeLark, sans identifiant en retour.

    Ne jamais relancer a l'aveugle : une seconde tache ferait deux logins de suite sur un
    compte neuf. Verifier d'abord les taches recentes du telephone.
    """


@dataclass(frozen=True)
class ResultatConnexion:
    """Issue, tache GeeLark eventuelle, raison d'echec et duree."""

    issue: IssueConnexion
    tache: str | None
    code_echec: int | None
    description: str | None
    duree_s: float

    @property
    def reussie(self) -> bool:
        """Le compte est connecte."""
        return self.issue is IssueConnexion.CONNECTE


class ConnexionInstagram(Protocol):
    """Ce que l'executeur attend pour connecter un compte, quelle que soit l'implementation."""

    @property
    def nom(self) -> str:
        """Le nom de l'implementation, journalise avec chaque tentative."""
        ...

    def connecter(
        self, telephone: str, compte: str, mot_de_passe: str, delai_s: float = 600.0
    ) -> ResultatConnexion:
        """Tente la connexion et attend son issue, au plus `delai_s`."""
        ...


class ConnexionGeelark:
    """La tache RPA `instagramLogin`, suivie jusqu'a son issue par `/task/query`."""

    nom = "geelark"

    def __init__(
        self,
        client: ClientGeelark,
        pas_s: float = 10.0,
        horloge: Callable[[], float] = time.monotonic,
        dormir: Callable[[float], None] = time.sleep,
        maintenant_s: Callable[[], float] = time.time,
    ) -> None:
        self._client = client
        self._pas_s = pas_s
        self._horloge = horloge
        self._dormir = dormir
        self._maintenant_s = maintenant_s

    def connecter(
        self, telephone: str, compte: str, mot_de_passe: str, delai_s: float = 600.0
    ) -> ResultatConnexion:
        """Lance la tache, puis interroge son statut jusqu'a une issue finale ou au delai."""
        debut = self._horloge()
        try:
            tache = self._client.lancer_login_instagram(
                telephone,
                compte,
                mot_de_passe,
                planifie_a_s=int(self._maintenant_s()),
                nom=f"login {compte}"[:128],
            )
        except ErreurIncertaine as erreur:
            _journal.error(
                "connexion.indeterminee",
                implementation=self.nom,
                telephone=telephone,
                erreur=str(erreur),
            )
            return ResultatConnexion(
                IssueConnexion.INDETERMINEE,
                None,
                None,
                "tache peut-etre creee, verifier les taches recentes du telephone",
                round(self._horloge() - debut, 1),
            )
        _journal.info(
            "connexion.lancee", implementation=self.nom, telephone=telephone, tache=tache
        )
        while True:
            etat = self._client.interroger_taches([tache]).get(tache)
            if etat is not None and etat.statut.finale:
                issue = {
                    StatutTache.TERMINEE: IssueConnexion.CONNECTE,
                    StatutTache.ECHOUEE: IssueConnexion.ECHEC,
                    StatutTache.ANNULEE: IssueConnexion.ANNULEE,
                }[etat.statut]
                resultat = ResultatConnexion(
                    issue=issue,
                    tache=tache,
                    code_echec=etat.code_echec,
                    description=etat.description_echec,
                    duree_s=round(self._horloge() - debut, 1),
                )
                break
            if self._horloge() - debut > delai_s:
                resultat = ResultatConnexion(
                    IssueConnexion.EXPIREE, tache, None, None, round(self._horloge() - debut, 1)
                )
                break
            self._dormir(self._pas_s)
        _journal.info(
            "connexion.issue",
            implementation=self.nom,
            telephone=telephone,
            tache=tache,
            issue=resultat.issue.value,
            code_echec=resultat.code_echec,
            duree_s=resultat.duree_s,
        )
        return resultat


class ConnexionMaison:
    """Le point de branchement de notre propre parcours de connexion. Pas encore ecrit.

    Il deroulera le parcours de login d'Instagram avec nos gestes et notre
    perception, double authentification comprise, quand les phases 3 et 4 de
    `premier_contact.md` existeront.
    """

    nom = "maison"

    def connecter(
        self, telephone: str, compte: str, mot_de_passe: str, delai_s: float = 600.0
    ) -> ResultatConnexion:
        """Pas encore ecrit : leve pour ne jamais passer pour un login reussi."""
        raise NotImplementedError(
            "ConnexionMaison n'est pas ecrite : utiliser 'geelark', voir premier_contact.md"
        )


def connexion_par_nom(nom: str, client: ClientGeelark) -> ConnexionInstagram:
    """`geelark` ou `maison`. Le nom vient de la ligne de commande ou de la configuration.

    Raises:
        ValueError: nom inconnu.
    """
    if nom == ConnexionGeelark.nom:
        return ConnexionGeelark(client)
    if nom == ConnexionMaison.nom:
        return ConnexionMaison()
    raise ValueError(f"connexion inconnue : {nom!r}, attendu 'geelark' ou 'maison'")
