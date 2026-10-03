"""Le client de l'API GeeLark : un appel, une enveloppe, des erreurs nommees.

Tout est POST et JSON, sur `https://openapi.geelark.com/open/v1`, avec un en-tete
`traceId` en UUID v4 et soit un jeton Bearer, soit une signature. La reponse HTTP
est 200 meme quand l'operation echoue : c'est le `code` de l'enveloppe
`{traceId, code, msg, data}` qui dit la verite, zero pour un succes.

Les chemins et les formes de ce module ont ete verifies le 2026-10-01 dans la
documentation Markdown officielle du depot `GeeLark/geelark-openapi`, commit
4abb5516, chaque champ relu par un second agent. Le fichier `openapi.yaml` du
meme depot est faux sur plusieurs chemins et formes ; il n'a pas ete suivi.

Trois choses que le client prend en charge pour que personne au-dessus n'y pense :

- **la limite de debit**, deux cents appels par minute et vingt-quatre mille par
  heure, par API, dont le depassement bloque deux heures. Le limiteur est en
  memoire pour V0 ; il passera en base avant la flotte, parce que la limite est
  globale au compte GeeLark et non au processus ;
- **les reprises**, seulement sur ce qui est transitoire : coupure reseau, 5xx,
  et les codes 40007 et 40017 qui disent de reessayer la minute suivante. Les
  blocages de deux heures, 40014 et 47002, ne se retentent pas ;
- **les lots**, decoupes a la taille maximale de chaque appel.

Le jeton n'apparait jamais dans un journal ni dans une erreur.
"""

from __future__ import annotations

import hashlib
import time
import uuid
from collections import deque
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from enum import IntEnum
from typing import Any, Protocol

import httpx
from tenacity import (
    RetryCallState,
    Retrying,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from insta_sender.configuration.journalisation import journal

_journal = journal("transport.geelark")

URL_PAR_DEFAUT = "https://openapi.geelark.com/open/v1"


class Chemins:
    """Les chemins de l'API, relatifs a `/open/v1`. Un seul endroit a corriger."""

    TELEPHONES_LISTER = "/phone/list"
    TELEPHONES_DEMARRER = "/phone/start"
    TELEPHONES_ARRETER = "/phone/stop"
    TELEPHONES_STATUT = "/phone/status"
    ROOT_REGLER = "/root/setStatus"
    ADB_REGLER = "/adb/setStatus"
    ADB_COORDONNEES = "/adb/getData"
    SHELL_EXECUTER = "/shell/execute"
    CAPTURE_DEMANDER = "/phone/screenShot"
    CAPTURE_RESULTAT = "/phone/screenShot/result"
    FICHIER_URL_ENVOI = "/upload/getUrl"
    FICHIER_POUSSER = "/phone/uploadFile"
    FICHIER_RESULTAT = "/phone/uploadFile/result"
    TACHE_LOGIN_INSTAGRAM = "/rpa/task/instagramLogin"
    TACHES_INTERROGER = "/task/query"
    TACHE_DETAIL = "/task/detail"
    TACHES_ANNULER = "/task/cancel"
    TACHES_RELANCER = "/task/restart"
    RAPPEL_DEFINIR = "/callback/set"
    RAPPEL_LIRE = "/callback/get"


LOT_MAX_TELEPHONES = 200
"""Taille maximale d'un lot pour start, stop et ADB. Pour root, la doc ne dit rien : 200
est un choix prudent calque sur l'ADB."""
LOT_MAX_STATUTS = 100
"""Taille maximale d'un lot pour status, list, task/query et task/cancel."""
PAGES_MAX = 100
"""Pages lues au plus par une liste paginee : dix mille telephones a cent par page."""

CODES_TRANSITOIRES = frozenset({40007, 40017})
"""Trop de requetes, levees a la minute suivante : on attend une minute et on reessaie."""
ATTENTE_DEBIT_S = 60.0
"""L'attente apres un 40007 ou un 40017. Plus court, la reprise tombe dans la meme minute."""
CODES_QUOTA = frozenset({40014})
"""Blocage de deux heures : reessayer aggraverait les choses.

47002 n'y est pas, bien que la page generique des requetes le decrive comme un verrou
de deux heures : la page de `/phone/start` et la table des codes le donnent pour
« ressources insuffisantes » et « tous les appareils sont occupes ». Ambigu, il n'est
ni retente ni traite comme un blocage du compte : il remonte en erreur ordinaire.
"""
CODES_DEJA_ETEINT = frozenset({42001, 42002})
"""Telephone inconnu du compte ou deja eteint : il n'y a rien a eteindre, le bail se rend.

Observe le 2026-10-03 : `/phone/stop` sur un telephone deja eteint rend un succes, pas
42002. Le code reste tolere par prudence ; 42001 est documente pour un id inconnu.
"""
CODE_PARTIEL = 40006
CODE_LOT_ECHOUE = 40009

CHEMINS_NON_IDEMPOTENTS = frozenset(
    {
        Chemins.TACHE_LOGIN_INSTAGRAM,
        Chemins.FICHIER_POUSSER,
        Chemins.CAPTURE_DEMANDER,
        Chemins.TACHES_RELANCER,
        Chemins.SHELL_EXECUTER,
    }
)
"""Appels qui creent quelque chose a chaque envoi : une tache, un envoi, une execution.

Une requete partie dont la reponse s'est perdue ne se renvoie pas : on ne sait pas si
GeeLark l'a recue, et la renvoyer creerait par exemple deux taches de connexion pour
le meme compte. Seule une erreur de connexion, ou la requete n'est jamais partie, se
retente sur ces chemins.
"""
ERREURS_AVANT_ENVOI = (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout)
"""Erreurs de transport qui garantissent que la requete n'a pas quitte la machine."""


# ---------------------------------------------------------------------------
# Erreurs
# ---------------------------------------------------------------------------


class ErreurGeelark(RuntimeError):
    """L'API a repondu autre chose qu'un succes. Porte le code stable de GeeLark."""

    def __init__(
        self,
        chemin: str,
        code: int,
        msg: str,
        trace_id: str | None = None,
        donnees: Any = None,
    ) -> None:
        super().__init__(
            f"{chemin} : code {code}, {msg}" + (f" [{trace_id}]" if trace_id else "")
        )
        self.chemin = chemin
        self.code = code
        self.msg = msg
        self.trace_id = trace_id
        self.donnees = donnees


class ErreurTransitoire(ErreurGeelark):
    """Reseau coupe, serveur en erreur ou debit depasse pour une minute : se retente."""


class ErreurQuota(ErreurGeelark):
    """Le compte est bloque pour deux heures. Ne se retente pas, se journalise, s'arrete."""


class ErreurPartielle(ErreurGeelark):
    """Un lot a partiellement echoue : `donnees` porte le detail par identifiant."""


class ErreurIncertaine(ErreurGeelark):
    """Une requete qui cree quelque chose est peut-etre arrivee, sans qu'on sache son issue.

    Ne se retente jamais : il faut d'abord verifier, par exemple dans les taches recentes
    du telephone, que rien n'a ete cree.
    """


# ---------------------------------------------------------------------------
# Authentification
# ---------------------------------------------------------------------------


class Authentification(Protocol):
    """Les en-tetes d'authentification d'un appel, pour un `traceId` donne."""

    def entetes(self, trace_id: str) -> dict[str, str]:
        """Les en-tetes a joindre, `traceId` exclu."""
        ...


class AuthJeton:
    """Mode jeton : `Authorization: Bearer <jeton>`. Le mode du plan Base."""

    def __init__(self, jeton: str) -> None:
        self._jeton = jeton

    def entetes(self, trace_id: str) -> dict[str, str]:
        """Le jeton en Bearer. Le `traceId` est ajoute par le client."""
        return {"Authorization": f"Bearer {self._jeton}"}

    def __repr__(self) -> str:
        return "AuthJeton(***)"


class AuthCle:
    """Mode cle : `appId`, `ts`, `nonce`, `sign`.

    `sign` est le SHA-256 hexadecimal en majuscules de `appId + traceId + ts + nonce + cle`,
    sans separateur, `nonce` etant les six premiers caracteres du `traceId`. Le vecteur
    de test officiel est dans `tests/test_client_geelark.py`.
    """

    def __init__(
        self,
        app_id: str,
        cle_api: str,
        horloge_ms: Callable[[], int] = lambda: int(time.time() * 1000),
    ) -> None:
        self._app_id = app_id
        self._cle = cle_api
        self._horloge_ms = horloge_ms

    def entetes(self, trace_id: str) -> dict[str, str]:
        """Les quatre en-tetes du mode cle, calcules pour ce `traceId`."""
        ts = str(self._horloge_ms())
        nonce = trace_id[:6]
        empreinte = hashlib.sha256(
            (self._app_id + trace_id + ts + nonce + self._cle).encode("utf-8")
        ).hexdigest()
        return {"appId": self._app_id, "ts": ts, "nonce": nonce, "sign": empreinte.upper()}

    def __repr__(self) -> str:
        return f"AuthCle(app_id={self._app_id!r}, cle=***)"


# ---------------------------------------------------------------------------
# Limite de debit
# ---------------------------------------------------------------------------


class Limiteur(Protocol):
    """Bloque un appel tant qu'il ferait depasser la limite de debit."""

    def attendre(self, chemin: str) -> None:
        """Rend la main quand l'appel peut partir."""
        ...


class LimiteurMemoire:
    """Fenetres glissantes par chemin, dans la memoire du processus.

    La doc dit « per API », donc une fenetre par chemin. Une marge garde de la
    place pour les appels qu'un autre processus ferait sur le meme compte : c'est
    insuffisant pour la flotte, qui aura un limiteur en base, et suffisant pour V0.
    """

    def __init__(
        self,
        par_minute: int = 200,
        par_heure: int = 24_000,
        marge: float = 0.9,
        horloge: Callable[[], float] = time.monotonic,
        dormir: Callable[[float], None] = time.sleep,
    ) -> None:
        self._plafond_minute = max(1, int(par_minute * marge))
        self._plafond_heure = max(1, int(par_heure * marge))
        self._horloge = horloge
        self._dormir = dormir
        self._fenetres: dict[str, deque[float]] = {}

    def attendre(self, chemin: str) -> None:
        """Dort juste ce qu'il faut pour que l'appel reste sous les deux plafonds."""
        fenetre = self._fenetres.setdefault(chemin, deque())
        while True:
            maintenant = self._horloge()
            while fenetre and maintenant - fenetre[0] >= 3600:
                fenetre.popleft()
            derniere_minute = [t for t in fenetre if maintenant - t < 60]
            if len(derniere_minute) >= self._plafond_minute:
                self._dormir(60 - (maintenant - derniere_minute[0]) + 0.01)
                continue
            if len(fenetre) >= self._plafond_heure:
                self._dormir(3600 - (maintenant - fenetre[0]) + 0.01)
                continue
            fenetre.append(maintenant)
            return


class SansLimite:
    """Pour les tests : ne bloque jamais."""

    def attendre(self, chemin: str) -> None:
        """Rien."""
        return


# ---------------------------------------------------------------------------
# Formes typees
# ---------------------------------------------------------------------------


class StatutTelephone(IntEnum):
    """`status` de `/phone/status` et `/phone/list`."""

    DEMARRE = 0
    EN_DEMARRAGE = 1
    ETEINT = 2
    EXPIRE = 3


class StatutTache(IntEnum):
    """`status` d'une tache RPA. Les valeurs 5 et 6 n'existent pas dans la doc."""

    EN_ATTENTE = 1
    EN_COURS = 2
    TERMINEE = 3
    ECHOUEE = 4
    ANNULEE = 7

    @property
    def finale(self) -> bool:
        """La tache ne bougera plus."""
        return self in (StatutTache.TERMINEE, StatutTache.ECHOUEE, StatutTache.ANNULEE)


@dataclass(frozen=True)
class EchecLot:
    """Un identifiant qu'un appel par lot n'a pas pu traiter."""

    identifiant: str
    code: int
    msg: str


@dataclass(frozen=True)
class ResultatLot:
    """Ce qu'un appel par lot a reussi et rate, par identifiant."""

    reussis: tuple[str, ...]
    echecs: tuple[EchecLot, ...]

    def exiger(self, identifiant: str, chemin: str) -> None:
        """Leve si cet identifiant n'a pas ete traite avec succes.

        Raises:
            ErreurGeelark: avec le code propre a cet identifiant.
        """
        if identifiant in self.reussis:
            return
        for echec in self.echecs:
            if echec.identifiant == identifiant:
                raise ErreurGeelark(chemin, echec.code, echec.msg)
        raise ErreurGeelark(chemin, -1, f"{identifiant} absent de la reponse")


@dataclass(frozen=True)
class Telephone:
    """Un telephone tel que `/phone/list` le decrit."""

    identifiant: str
    nom: str
    statut: StatutTelephone | None
    version_android: str | None
    pays: str | None
    brut: Mapping[str, Any]


@dataclass(frozen=True)
class CoordonneesAdb:
    """De quoi faire `adb connect` puis `glogin`."""

    identifiant: str
    ip: str
    port: int
    mot_de_passe: str

    @property
    def adresse(self) -> str:
        """`ip:port`, la forme attendue par `adb connect`."""
        return f"{self.ip}:{self.port}"


@dataclass(frozen=True)
class EtatAdb:
    """Reponse de `/adb/getData` : les telephones prets, et le code des autres."""

    coordonnees: Mapping[str, CoordonneesAdb]
    en_attente: Mapping[str, int]


@dataclass(frozen=True)
class Tache:
    """Une tache RPA telle que `/task/query` la rend."""

    identifiant: str
    statut: StatutTache
    code_echec: int | None
    description_echec: str | None
    cout_s: int | None
    brut: Mapping[str, Any]


def _par_lots(identifiants: Sequence[str], taille: int) -> Iterator[list[str]]:
    for debut in range(0, len(identifiants), taille):
        yield list(identifiants[debut : debut + taille])


def _echecs(donnees: Any) -> tuple[EchecLot, ...]:
    return tuple(
        EchecLot(str(d.get("id", "")), int(d.get("code", -1)), str(d.get("msg", "")))
        for d in (donnees or {}).get("failDetails") or []
    )


def _lot(donnees: Any) -> ResultatLot:
    donnees = donnees or {}
    reussis = tuple(str(d["id"]) for d in donnees.get("successDetails") or [] if "id" in d)
    return ResultatLot(reussis, _echecs(donnees))


def _lot_complement(donnees: Any, lot: Sequence[str]) -> ResultatLot:
    """Les reussites sont le lot envoye, moins les identifiants de `failDetails`."""
    echecs = _echecs(donnees)
    rates = {e.identifiant for e in echecs}
    return ResultatLot(tuple(i for i in lot if i not in rates), echecs)


def _lot_items(donnees: Any) -> ResultatLot:
    """Forme de `/root/setStatus` : `data.items[]` avec un code par identifiant."""
    items = (donnees or {}).get("items") or []
    reussis = tuple(str(d["id"]) for d in items if int(d.get("code", -1)) == 0)
    echecs = tuple(
        EchecLot(str(d.get("id", "")), int(d.get("code", -1)), str(d.get("msg", "")))
        for d in items
        if int(d.get("code", -1)) != 0
    )
    return ResultatLot(reussis, echecs)


# ---------------------------------------------------------------------------
# Le client
# ---------------------------------------------------------------------------


class ClientGeelark:
    """Appelle l'API GeeLark, et rend des formes typees pour ce dont la phase 1 a besoin."""

    def __init__(
        self,
        auth: Authentification,
        url: str = URL_PAR_DEFAUT,
        delai_s: float = 30.0,
        limiteur: Limiteur | None = None,
        transport: httpx.BaseTransport | None = None,
        tentatives: int = 4,
        attente_max_s: float = 8.0,
        attente_debit_s: float = ATTENTE_DEBIT_S,
        dormir: Callable[[float], None] = time.sleep,
    ) -> None:
        self._auth = auth
        self._limiteur: Limiteur = limiteur if limiteur is not None else LimiteurMemoire()
        self._http = httpx.Client(
            base_url=url.rstrip("/"),
            timeout=delai_s,
            transport=transport,
            headers={"Content-Type": "application/json"},
        )
        exponentielle = wait_exponential(multiplier=0.5, max=attente_max_s)

        def attente(etat: RetryCallState) -> float:
            """Une minute apres un debit depasse, l'exponentielle courte sinon."""
            erreur = etat.outcome.exception() if etat.outcome is not None else None
            if isinstance(erreur, ErreurGeelark) and erreur.code in CODES_TRANSITOIRES:
                _journal.warning(
                    "geelark.debit_depasse", chemin=erreur.chemin, attente_s=attente_debit_s
                )
                return attente_debit_s
            return float(exponentielle(etat))

        self._reprises = Retrying(
            retry=retry_if_exception_type(ErreurTransitoire),
            stop=stop_after_attempt(max(1, tentatives)),
            wait=attente,
            sleep=dormir,
            reraise=True,
        )

    def fermer(self) -> None:
        """Ferme le client HTTP."""
        self._http.close()

    def __enter__(self) -> ClientGeelark:
        return self

    def __exit__(self, *_: object) -> None:
        self.fermer()

    # -- appel brut -----------------------------------------------------------

    def appeler(self, chemin: str, corps: Mapping[str, Any] | None = None) -> Any:
        """POST `chemin` avec `corps`, et rend `data` si `code == 0`.

        Raises:
            ErreurTransitoire: apres epuisement des reprises sur une erreur transitoire.
            ErreurIncertaine: un appel qui cree quelque chose est peut-etre arrive ;
                jamais retente.
            ErreurQuota: blocage de deux heures, aucune reprise.
            ErreurPartielle: lot partiellement traite, `donnees` porte le detail.
            ErreurGeelark: tout autre code non nul, ou une reponse illisible.
        """
        return self._reprises(self._appel_unique, chemin, dict(corps or {}))

    def _appel_unique(self, chemin: str, corps: dict[str, Any]) -> Any:
        self._limiteur.attendre(chemin)
        trace_id = str(uuid.uuid4()).upper()
        entetes = {"traceId": trace_id, **self._auth.entetes(trace_id)}
        tentative = int(self._reprises.statistics.get("attempt_number", 1))
        idempotent = chemin not in CHEMINS_NON_IDEMPOTENTS
        debut = time.perf_counter()
        try:
            reponse = self._http.post(chemin, json=corps, headers=entetes)
        except httpx.TransportError as erreur:
            _journal.warning(
                "geelark.reseau", chemin=chemin, trace_id=trace_id, erreur=str(erreur)
            )
            if idempotent or isinstance(erreur, ERREURS_AVANT_ENVOI):
                raise ErreurTransitoire(chemin, -1, str(erreur), trace_id) from erreur
            raise ErreurIncertaine(
                chemin, -1, f"peut-etre recue, issue inconnue : {erreur}", trace_id
            ) from erreur
        duree_ms = round((time.perf_counter() - debut) * 1000)

        if reponse.status_code >= 500:
            if not idempotent:
                raise ErreurIncertaine(
                    chemin, reponse.status_code, f"HTTP {reponse.status_code}", trace_id
                )
            raise ErreurTransitoire(
                chemin, reponse.status_code, f"HTTP {reponse.status_code}", trace_id
            )
        if reponse.status_code != 200:
            raise ErreurGeelark(
                chemin, reponse.status_code, f"HTTP {reponse.status_code}", trace_id
            )
        try:
            enveloppe = reponse.json()
        except ValueError as erreur:
            raise ErreurGeelark(chemin, -1, "reponse non JSON", trace_id) from erreur
        if not isinstance(enveloppe, dict):
            raise ErreurGeelark(chemin, -1, "enveloppe inattendue", trace_id)

        code = int(enveloppe.get("code", -1))
        msg = str(enveloppe.get("msg", ""))
        donnees = enveloppe.get("data")
        _journal.info(
            "geelark.appel",
            chemin=chemin,
            trace_id=trace_id,
            code=code,
            duree_ms=duree_ms,
            tentative=tentative,
        )
        if code == 0:
            return donnees
        if code in CODES_TRANSITOIRES:
            raise ErreurTransitoire(chemin, code, msg, trace_id, donnees)
        if code in CODES_QUOTA:
            raise ErreurQuota(chemin, code, msg, trace_id, donnees)
        if code == CODE_PARTIEL:
            raise ErreurPartielle(chemin, code, msg, trace_id, donnees)
        raise ErreurGeelark(chemin, code, msg, trace_id, donnees)

    def _appeler_lot(
        self, chemin: str, identifiants: Sequence[str], taille: int, **reste: Any
    ) -> Any:
        """Un appel par lot qui tolere le partiel : rend `data` meme quand le code est 40006."""
        try:
            return self.appeler(chemin, {"ids": list(identifiants), **reste})
        except ErreurPartielle as erreur:
            return erreur.donnees
        except ErreurGeelark as erreur:
            if erreur.code == CODE_LOT_ECHOUE and erreur.donnees:
                return erreur.donnees
            raise

    # -- telephones -----------------------------------------------------------

    def lister_telephones(
        self,
        identifiants: Sequence[str] | None = None,
        allumes: bool | None = None,
        taille: int = 100,
    ) -> list[Telephone]:
        """`/phone/list`, tout le compte : sans `identifiants`, lit toutes les pages.

        Avec `identifiants`, decoupes par cent, une page suffit a chaque lot. Sans, la
        lecture continue tant que `total` n'est pas atteint et que la page est pleine :
        `eteindre-tout` doit voir le cent unieme telephone allume comme le premier.
        """
        base: dict[str, Any] = {"page": 1, "pageSize": min(max(taille, 1), 100)}
        if allumes is not None:
            base["openStatus"] = 1 if allumes else 0
        bruts: list[Any] = []
        if identifiants:
            for lot in _par_lots(identifiants, LOT_MAX_STATUTS):
                corps = {**base, "ids": lot}
                bruts.extend(
                    (self.appeler(Chemins.TELEPHONES_LISTER, corps) or {}).get("items") or []
                )
        else:
            bruts = self._toutes_les_pages(Chemins.TELEPHONES_LISTER, base)
        telephones = []
        for brut in bruts:
            equipement = brut.get("equipmentInfo") or {}
            statut_brut = brut.get("status")
            telephones.append(
                Telephone(
                    identifiant=str(brut.get("id", "")),
                    nom=str(brut.get("serialName", "")),
                    statut=StatutTelephone(int(statut_brut))
                    if statut_brut is not None
                    else None,
                    version_android=equipement.get("osVersion"),
                    pays=equipement.get("countryName"),
                    brut=brut,
                )
            )
        return telephones

    def demarrer_telephones(self, identifiants: Sequence[str]) -> ResultatLot:
        """`/phone/start`. Succes = demarrage accepte : attendre ensuite `DEMARRE`."""
        return self._lots(Chemins.TELEPHONES_DEMARRER, identifiants, LOT_MAX_TELEPHONES)

    def arreter_telephones(self, identifiants: Sequence[str]) -> ResultatLot:
        """`/phone/stop`. Sans `successDetails`, les reussites sont le complement des echecs."""
        return self._lots(
            Chemins.TELEPHONES_ARRETER,
            identifiants,
            LOT_MAX_TELEPHONES,
            complement_si_absent=True,
        )

    def statuts(self, identifiants: Sequence[str]) -> dict[str, StatutTelephone]:
        """`/phone/status`, par lots de cent. Un identifiant inconnu est absent du resultat."""
        statuts: dict[str, StatutTelephone] = {}
        for lot in _par_lots(identifiants, LOT_MAX_STATUTS):
            donnees = self._appeler_lot(Chemins.TELEPHONES_STATUT, lot, LOT_MAX_STATUTS) or {}
            for detail in donnees.get("successDetails") or []:
                statuts[str(detail["id"])] = StatutTelephone(int(detail["status"]))
            for echec in donnees.get("failDetails") or []:
                _journal.warning(
                    "geelark.statut_inconnu", telephone=echec.get("id"), code=echec.get("code")
                )
        return statuts

    def activer_root(self, identifiants: Sequence[str], ouvert: bool = True) -> ResultatLot:
        """`/root/setStatus`. Telephone demarre, Android 12 a 16 ; 43016 : pas de root."""
        resultats = [
            _lot_items(
                self._appeler_lot(Chemins.ROOT_REGLER, lot, LOT_MAX_TELEPHONES, open=ouvert)
            )
            for lot in _par_lots(identifiants, LOT_MAX_TELEPHONES)
        ]
        return _fusionner(resultats)

    def activer_adb(self, identifiants: Sequence[str], ouvert: bool = True) -> None:
        """`/adb/setStatus`. Asynchrone : attendre trois secondes avant `coordonnees_adb`.

        La doc anglaise est muette, la doc chinoise du meme commit le dit : l'ouverture
        de l'ADB est asynchrone, et il faut laisser passer quelques secondes avant de
        demander le port et le mot de passe.
        """
        for lot in _par_lots(identifiants, LOT_MAX_TELEPHONES):
            self.appeler(Chemins.ADB_REGLER, {"ids": lot, "open": ouvert})

    def coordonnees_adb(self, identifiants: Sequence[str]) -> EtatAdb:
        """`/adb/getData`. Pret quand le code vaut 0 et que le port n'est pas vide."""
        coordonnees: dict[str, CoordonneesAdb] = {}
        en_attente: dict[str, int] = {}
        for lot in _par_lots(identifiants, LOT_MAX_TELEPHONES):
            donnees = self.appeler(Chemins.ADB_COORDONNEES, {"ids": lot}) or {}
            for item in donnees.get("items") or []:
                identifiant = str(item.get("id", ""))
                code = int(item.get("code", -1))
                port = str(item.get("port") or "")
                if code == 0 and port:
                    coordonnees[identifiant] = CoordonneesAdb(
                        identifiant=identifiant,
                        ip=str(item.get("ip", "")),
                        port=int(port),
                        mot_de_passe=str(item.get("pwd", "")),
                    )
                else:
                    en_attente[identifiant] = code
        return EtatAdb(coordonnees, en_attente)

    def executer_shell(self, identifiant: str, commande: str) -> tuple[bool, str]:
        """`/shell/execute`, par l'API et non par ADB. Android 10 et 12 a 15 seulement."""
        donnees = (
            self.appeler(Chemins.SHELL_EXECUTER, {"id": identifiant, "cmd": commande}) or {}
        )
        return bool(donnees.get("status", False)), str(donnees.get("output", ""))

    def demander_capture(self, identifiant: str) -> str:
        """`/phone/screenShot`. Rend l'identifiant de tache a passer a `resultat_capture`."""
        donnees = self.appeler(Chemins.CAPTURE_DEMANDER, {"id": identifiant}) or {}
        return str(donnees.get("taskId", ""))

    def resultat_capture(self, tache: str) -> tuple[int, str | None]:
        """`/phone/screenShot/result` : statut 0 echec, 1 en cours, 2 reussi, 3 echoue."""
        donnees = self.appeler(Chemins.CAPTURE_RESULTAT, {"taskId": tache}) or {}
        lien = donnees.get("downloadLink")
        return int(donnees.get("status", 0)), (str(lien) if lien else None)

    # -- taches RPA -----------------------------------------------------------

    def lancer_login_instagram(
        self,
        telephone: str,
        compte: str,
        mot_de_passe: str,
        planifie_a_s: int,
        nom: str | None = None,
        remarque: str | None = None,
    ) -> str:
        """`/rpa/task/instagramLogin`. Rend l'identifiant de la tache.

        Aucun champ de double authentification n'existe sur cet appel. Une tache creee
        par API n'est jamais relancee automatiquement par GeeLark : c'est a nous de
        decider d'un `relancer_taches`, cinq fois au plus.
        """
        corps: dict[str, Any] = {
            "id": telephone,
            "scheduleAt": int(planifie_a_s),
            "account": compte,
            "password": mot_de_passe,
        }
        if nom:
            corps["name"] = nom[:128]
        if remarque:
            corps["remark"] = remarque[:200]
        donnees = self.appeler(Chemins.TACHE_LOGIN_INSTAGRAM, corps) or {}
        return str(donnees.get("taskId", ""))

    def interroger_taches(self, identifiants: Sequence[str]) -> dict[str, Tache]:
        """`/task/query`, par lots de cent."""
        taches: dict[str, Tache] = {}
        for lot in _par_lots(identifiants, LOT_MAX_STATUTS):
            donnees = self.appeler(Chemins.TACHES_INTERROGER, {"ids": lot}) or {}
            for brut in donnees.get("items") or []:
                identifiant = str(brut.get("id", ""))
                code = brut.get("failCode")
                taches[identifiant] = Tache(
                    identifiant=identifiant,
                    statut=StatutTache(int(brut.get("status", 1))),
                    code_echec=int(code) if code not in (None, 0) else None,
                    description_echec=brut.get("failDesc") or None,
                    cout_s=int(brut["cost"]) if brut.get("cost") is not None else None,
                    brut=brut,
                )
        return taches

    def detail_tache(self, identifiant: str) -> Mapping[str, Any]:
        """`/task/detail` : journal d'execution et captures de fin, pour un diagnostic."""
        donnees = self.appeler(Chemins.TACHE_DETAIL, {"id": identifiant}) or {}
        return dict(donnees)

    def annuler_taches(self, identifiants: Sequence[str]) -> ResultatLot:
        """`/task/cancel`, taches en attente ou en cours seulement."""
        return self._lots_taches(Chemins.TACHES_ANNULER, identifiants)

    def relancer_taches(self, identifiants: Sequence[str]) -> ResultatLot:
        """`/task/restart`, taches echouees ou annulees, cinq relances au plus."""
        return self._lots_taches(Chemins.TACHES_RELANCER, identifiants)

    # -- rappels --------------------------------------------------------------

    def definir_rappel(self, url: str) -> None:
        """`/callback/set` : une seule URL pour tout le compte."""
        self.appeler(Chemins.RAPPEL_DEFINIR, {"url": url})

    def lire_rappel(self) -> str | None:
        """`/callback/get`, ou None si aucune URL n'est posee (code 51001)."""
        try:
            donnees = self.appeler(Chemins.RAPPEL_LIRE, {}) or {}
        except ErreurGeelark as erreur:
            if erreur.code == 51001:
                return None
            raise
        return donnees.get("url") or None

    # -- internes -------------------------------------------------------------

    def _toutes_les_pages(self, chemin: str, base: Mapping[str, Any]) -> list[Any]:
        """Les `items` de chaque page, de la premiere a la derniere.

        S'arrete sur une page vide ou incomplete, ou quand `total` est atteint. La borne
        `PAGES_MAX` protege d'une API qui ignorerait `page` et rendrait toujours la meme.
        """
        taille = int(base["pageSize"])
        items: list[Any] = []
        for page in range(1, PAGES_MAX + 1):
            donnees = self.appeler(chemin, {**base, "page": page}) or {}
            lus = donnees.get("items") or []
            items.extend(lus)
            total = donnees.get("total")
            if len(lus) < taille or (total is not None and len(items) >= int(total)):
                return items
        _journal.warning("geelark.pagination_tronquee", chemin=chemin, pages=PAGES_MAX)
        return items

    def _lots(
        self,
        chemin: str,
        identifiants: Sequence[str],
        taille: int,
        complement_si_absent: bool = False,
    ) -> ResultatLot:
        """Avec `complement_si_absent`, une reponse sans `successDetails` se lit en complement.

        C'est le cas de `/phone/stop` : sa description officielle ne liste que
        `failDetails`, son exemple montre aussi `successDetails`, et la reponse reelle
        du 2026-10-03 n'a ni l'un ni l'autre, seulement les trois compteurs. Sans ce
        repli, chaque arret reussi passait pour « absent de la reponse », et le bail
        restait coince, chaque balayage relancant l'arret.
        """
        resultats = []
        for lot in _par_lots(identifiants, taille):
            donnees = self._appeler_lot(chemin, lot, taille)
            if complement_si_absent and "successDetails" not in (donnees or {}):
                resultats.append(_lot_complement(donnees, lot))
            else:
                resultats.append(_lot(donnees))
        return _fusionner(resultats)

    def _lots_taches(self, chemin: str, identifiants: Sequence[str]) -> ResultatLot:
        """Cancel et restart ne listent que les echecs : les reussites sont le complement."""
        return _fusionner(
            [
                _lot_complement(self._appeler_lot(chemin, lot, LOT_MAX_STATUTS), lot)
                for lot in _par_lots(identifiants, LOT_MAX_STATUTS)
            ]
        )


def _fusionner(resultats: Sequence[ResultatLot]) -> ResultatLot:
    return ResultatLot(
        tuple(i for r in resultats for i in r.reussis),
        tuple(e for r in resultats for e in r.echecs),
    )
