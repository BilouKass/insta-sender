"""Un telephone GeeLark derriere le contrat `Appareil`.

`demarrer` est la sequence verifiee le 2026-10-01 : allumer, attendre que le
statut dise « demarre », ouvrir le root, ouvrir l'ADB, attendre les coordonnees
(l'ouverture est asynchrone, environ trois secondes), lancer le serveur adb local,
se connecter, `glogin`. `arreter` fait l'inverse et ne leve jamais pour un
telephone deja eteint.

L'horloge de facturation part a l'allumage et s'arrete a l'extinction : c'est ce
que `minutes_facturees` rend, et ce que le journal de session enregistre.

Le bail est pris AVANT l'appel de demarrage, et rendu seulement quand l'arret est
confirme. Entre les deux, un processus tue laisse un bail orphelin, et c'est le
balayage de la commande suivante qui eteint le telephone. Un bail rendu trop tot
serait un telephone oublie, dix dollars par jour.

Sans ADB, `shell` et `capture_ecran` passent par l'API GeeLark : c'est plus lent,
mais c'est ce qui permet de sonder un profil dont l'ADB ne s'ouvre pas.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from pathlib import Path

import httpx

from insta_sender.configuration.journalisation import journal
from insta_sender.persistance.baux import DepotBaux
from insta_sender.transport.appareil import CapacitesAppareil
from insta_sender.transport.client_geelark import (
    CODES_DEJA_ETEINT,
    ClientGeelark,
    CoordonneesAdb,
    ErreurGeelark,
    StatutTelephone,
)
from insta_sender.transport.session_adb import SessionAdb, demarrer_serveur_adb

_journal = journal("transport.appareil")

CODE_ROOT_NON_SUPPORTE = 43016
CODES_DEJA_ALLUME = frozenset({43009, 43010})
"""« already opened » ou « is starting » : demarrer deux fois n'est pas une erreur.

Observe le 2026-10-03 : un second `/phone/start` sur un telephone allume est un succes
ordinaire, `chargingMethod` vide, et non 43009. Ces deux codes, qui sont ceux de
`/phone/delete` dans la doc, restent toleres par prudence, sans cout.
"""
CODES_ADB_DEFINITIFS = frozenset({42001, 49002})
"""`/adb/getData` : telephone inconnu, ou modele sans ADB. Attendre n'y changera rien.

42002 (pas encore en marche) et 49001 (ADB pas encore ouvert) se resolvent en attendant.
"""

FabriqueSession = Callable[[CoordonneesAdb], SessionAdb]


class ErreurAppareil(RuntimeError):
    """Le telephone n'a pas atteint l'etat demande dans le delai, ou refuse une operation."""


def fabrique_session_adbutils(delai_s: float = 30.0) -> FabriqueSession:
    """Des sessions ADB sur le vrai client `adbutils`, construit a la demande."""

    def fabrique(coordonnees: CoordonneesAdb) -> SessionAdb:
        from adbutils import AdbClient

        return SessionAdb(
            coordonnees.adresse, coordonnees.mot_de_passe, AdbClient(), delai_s=delai_s
        )

    return fabrique


def _telecharger(lien: str) -> bytes:
    return httpx.get(lien, timeout=60.0, follow_redirects=True).content


class AppareilGeelark:
    """Un cloud phone GeeLark : cycle de vie, lien ADB, minutes facturees."""

    def __init__(
        self,
        identifiant: str,
        client: ClientGeelark,
        baux: DepotBaux,
        fabrique_session: FabriqueSession | None = None,
        delai_demarrage_s: float = 180.0,
        delai_adb_s: float = 60.0,
        pas_s: float = 3.0,
        avec_root: bool = True,
        avec_adb: bool = True,
        horloge: Callable[[], float] = time.monotonic,
        dormir: Callable[[float], None] = time.sleep,
        preparer_serveur_adb: Callable[[], None] = demarrer_serveur_adb,
        telecharger: Callable[[str], bytes] = _telecharger,
    ) -> None:
        self._identifiant = identifiant
        self._client = client
        self._baux = baux
        self._fabrique_session = fabrique_session or fabrique_session_adbutils()
        self._delai_demarrage_s = delai_demarrage_s
        self._delai_adb_s = delai_adb_s
        self._pas_s = pas_s
        self._avec_root = avec_root
        self._avec_adb = avec_adb
        self._horloge = horloge
        self._dormir = dormir
        self._preparer_serveur_adb = preparer_serveur_adb
        self._telecharger = telecharger
        self._session: SessionAdb | None = None
        self._debut: float | None = None
        self._fin: float | None = None
        self._capacites = CapacitesAppareil()
        self.root_refuse = False
        """Le telephone a repondu 43016 : pas de root sur ce modele."""

    @property
    def identifiant(self) -> str:
        """L'identifiant GeeLark du telephone."""
        return self._identifiant

    @property
    def allume(self) -> bool:
        """Un demarrage a ete lance et aucun arret n'a ete confirme."""
        return self._debut is not None and self._fin is None

    @property
    def session(self) -> SessionAdb | None:
        """Le lien ADB ouvert, ou None si l'ADB n'a pas ete demande ou a echoue."""
        return self._session

    # -- cycle de vie ---------------------------------------------------------

    def demarrer(self) -> None:
        """Allume, attend, root, ADB, glogin. En cas d'echec, eteint avant de lever.

        Raises:
            ErreurAppareil: statut jamais « demarre », coordonnees ADB jamais pretes.
            ErreurGeelark: refus de l'API, hors codes « deja allume ».
            ErreurAdb: lien ADB refuse.
        """
        if self.allume:
            return
        self._baux.prendre(self._identifiant)
        self._debut = self._horloge()
        self._fin = None
        _journal.info("appareil.demarrage", telephone=self._identifiant)
        try:
            resultat = self._client.demarrer_telephones([self._identifiant])
            try:
                resultat.exiger(self._identifiant, "/phone/start")
            except ErreurGeelark as erreur:
                if erreur.code not in CODES_DEJA_ALLUME:
                    raise
            self._attendre_demarre()
            if self._avec_root:
                self._ouvrir_root()
            if self._avec_adb:
                self._ouvrir_adb()
        except BaseException:
            # L'erreur d'origine est celle qui compte. Un arret qui echoue a son tour
            # est journalise, garde son bail pour le balayage suivant, et ne la masque
            # pas. `Exception` et non `BaseException` : un second Ctrl+C pendant le
            # nettoyage doit encore pouvoir interrompre.
            try:
                self.arreter()
            except Exception as erreur_arret:
                _journal.error(
                    "appareil.arret_apres_echec",
                    telephone=self._identifiant,
                    erreur=str(erreur_arret),
                )
            raise
        _journal.info(
            "appareil.pret",
            telephone=self._identifiant,
            adb=self._session is not None,
            root_refuse=self.root_refuse,
            duree_s=round(self._horloge() - self._debut, 1),
        )

    def arreter(self) -> None:
        """Eteint le telephone et rend le bail. Idempotent, ne leve que si l'arret est refuse.

        Raises:
            ErreurGeelark: l'API refuse l'arret pour une autre raison qu'un telephone
                deja eteint ou inconnu. Le bail est alors conserve, pour le balayage
                suivant.
        """
        if self._debut is None or self._fin is not None:
            return
        if self._session is not None:
            self._session.deconnecter()
            self._session = None
        try:
            self._client.arreter_telephones([self._identifiant]).exiger(
                self._identifiant, "/phone/stop"
            )
        except ErreurGeelark as erreur:
            if erreur.code not in CODES_DEJA_ETEINT:
                _journal.error(
                    "appareil.arret_refuse", telephone=self._identifiant, code=erreur.code
                )
                raise
        self._fin = self._horloge()
        self._baux.rendre(self._identifiant)
        _journal.info(
            "appareil.eteint",
            telephone=self._identifiant,
            minutes_facturees=round(self.minutes_facturees(), 2),
        )

    def __enter__(self) -> AppareilGeelark:
        self.demarrer()
        return self

    def __exit__(self, *_: object) -> None:
        self.arreter()

    # -- commandes ------------------------------------------------------------

    def shell(self, commande: str, delai_s: float = 30.0) -> str:
        """Par ADB si le lien est ouvert, sinon par l'API `/shell/execute`.

        Raises:
            ErreurAppareil: l'API dit que la commande a echoue.
        """
        if self._session is not None:
            return self._session.shell(commande, delai_s)
        reussi, sortie = self._client.executer_shell(self._identifiant, commande)
        if not reussi:
            raise ErreurAppareil(
                f"shell par API echoue sur {self._identifiant} : {sortie[:200]}"
            )
        return sortie

    def pousser(self, local: Path, distant: str) -> None:
        """Copie un fichier sur le telephone. Demande le lien ADB."""
        self._exiger_session().pousser(local, distant)

    def tirer(self, distant: str, local: Path) -> None:
        """Copie un fichier depuis le telephone. Demande le lien ADB."""
        self._exiger_session().tirer(distant, local)

    def capture_ecran(self) -> bytes:
        """`screencap` par ADB, sinon la capture en deux temps de l'API GeeLark.

        Raises:
            ErreurAppareil: la capture par API echoue ou n'aboutit pas dans le delai.
        """
        if self._session is not None:
            return self._session.capture_ecran()
        tache = self._client.demander_capture(self._identifiant)
        echeance = self._horloge() + self._delai_adb_s
        while True:
            statut, lien = self._client.resultat_capture(tache)
            if statut == 2 and lien:
                return self._telecharger(lien)
            if statut in (0, 3):
                raise ErreurAppareil(f"capture par API echouee sur {self._identifiant}")
            if self._horloge() > echeance:
                raise ErreurAppareil(f"capture par API sans resultat sur {self._identifiant}")
            self._dormir(self._pas_s)

    def capacites(self) -> CapacitesAppareil:
        """Le verdict de la sonde, tel que `noter_capacites` l'a pose. Vide sinon."""
        return self._capacites

    def noter_capacites(self, capacites: CapacitesAppareil) -> None:
        """Enregistre le verdict de la sonde pour ce telephone."""
        self._capacites = capacites

    def minutes_facturees(self) -> float:
        """Minutes entre l'allumage et l'extinction, ou jusqu'a maintenant si allume."""
        if self._debut is None:
            return 0.0
        fin = self._fin if self._fin is not None else self._horloge()
        return max(0.0, (fin - self._debut) / 60.0)

    # -- internes -------------------------------------------------------------

    def _exiger_session(self) -> SessionAdb:
        if self._session is None:
            raise ErreurAppareil(f"pas de lien ADB sur {self._identifiant}")
        return self._session

    def _attendre_demarre(self) -> None:
        echeance = self._horloge() + self._delai_demarrage_s
        dernier: StatutTelephone | None = None
        while self._horloge() <= echeance:
            dernier = self._client.statuts([self._identifiant]).get(self._identifiant)
            if dernier is StatutTelephone.DEMARRE:
                return
            if dernier is StatutTelephone.EXPIRE:
                raise ErreurAppareil(f"telephone {self._identifiant} expire")
            self._dormir(self._pas_s)
        raise ErreurAppareil(
            f"telephone {self._identifiant} jamais demarre apres {self._delai_demarrage_s} s, "
            f"dernier statut {dernier.name if dernier else 'inconnu'}"
        )

    def _ouvrir_root(self) -> None:
        try:
            self._client.activer_root([self._identifiant]).exiger(
                self._identifiant, "/root/setStatus"
            )
        except ErreurGeelark as erreur:
            if erreur.code != CODE_ROOT_NON_SUPPORTE:
                raise
            self.root_refuse = True
            _journal.warning("appareil.root_non_supporte", telephone=self._identifiant)

    def _ouvrir_adb(self) -> None:
        self._client.activer_adb([self._identifiant])
        self._dormir(self._pas_s)
        coordonnees = self._attendre_adb()
        self._preparer_serveur_adb()
        session = self._fabrique_session(coordonnees)
        try:
            session.connecter()
        except Exception:
            session.deconnecter()
            raise
        self._session = session

    def _attendre_adb(self) -> CoordonneesAdb:
        echeance = self._horloge() + self._delai_adb_s
        dernier_code: int | None = None
        while self._horloge() <= echeance:
            etat = self._client.coordonnees_adb([self._identifiant])
            if self._identifiant in etat.coordonnees:
                return etat.coordonnees[self._identifiant]
            dernier_code = etat.en_attente.get(self._identifiant)
            if dernier_code in CODES_ADB_DEFINITIFS:
                # Sans cette sortie, un modele sans ADB brulait tout le delai, facture.
                raise ErreurAppareil(
                    f"ADB impossible sur {self._identifiant} : code {dernier_code}"
                )
            self._dormir(self._pas_s)
        raise ErreurAppareil(
            f"coordonnees ADB jamais pretes pour {self._identifiant} apres "
            f"{self._delai_adb_s} s, dernier code {dernier_code}"
        )
