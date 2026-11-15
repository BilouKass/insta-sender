"""Les defis de connexion, les jetons de session (JWT) et la limite de debit.

Ecrit le 2026-11-15 (mode distant, W2). Connexion par cle SSH, en deux temps :

1. `POST /auth/defi {"nom": "alice"}` : le serveur tire un nonce aleatoire et rend
   un message a signer, qui nomme le serveur, la personne, le nonce et l'expiration
   (60 s). Le nonce ne sert qu'une fois.
2. `POST /auth/jeton {"nonce", "signature"}` : la signature `ssh-keygen -Y sign` du
   message, verifiee avec les cles publiques de la personne. Le serveur rend un
   JWT signe par `INSTA_API_JWT_SECRET` (HS256), valable 30 minutes.

Un nom inconnu recoit un defi comme un autre : la reponse ne dit pas qui existe.
Tout refus de connexion sort sous le meme code, `auth.refusee`, sans dire si c'est
le nom, la cle, le nonce ou la signature ; la raison va au journal d'audit.

A chaque requete, le jeton est verifie (signature, emetteur, audience, expiration),
puis la personne relue dans le registre : un utilisateur retire, reinitialise ou
dont le role a change n'a plus de jeton valide (`jetons_valides_depuis`), et c'est
son role du moment qui compte, jamais celui ecrit dans le jeton.

Les defis et la limite de debit vivent en memoire : le serveur est un seul
processus, et un redemarrage ne fait qu'obliger a redemander un defi.
"""

from __future__ import annotations

import secrets
import threading
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import jwt

from insta_sender.acces.ssh import SignatureInvalide, verifier_signature
from insta_sender.acces.utilisateurs import ErreurAcces, RegistreUtilisateurs, Utilisateur

EMETTEUR = "insta-sender"
AUDIENCE = "insta-sender"
AUDIENCE_IMAGE = "insta-sender-image"
"""Le ticket d'une image (capture, flux) : une balise `<img>` ne sait pas envoyer
d'en-tete `Authorization`, le ticket passe dans l'URL. Il ne vaut que pour ces
routes, et deux minutes."""
TICKET_S = 120.0
ALGORITHME = "HS256"
DEFI_S = 60.0
"""Duree de vie d'un defi a signer."""
JETON_MINUTES = 30.0
"""Duree de vie d'un jeton de session ; on se reconnecte ensuite."""
SECRET_MIN = 32
"""Longueur minimale de `INSTA_API_JWT_SECRET`, en caracteres."""
TOLERANCE_S = 10
"""Ecart d'horloge tolere a la verification d'un jeton."""


class ConnexionRefusee(ErreurAcces):
    """`auth.refusee`, avec la vraie raison pour le journal d'audit seulement."""

    def __init__(self, raison: str, nom: str | None = None) -> None:
        super().__init__("auth.refusee", "connexion refusee")
        self.raison = raison
        self.nom = nom


def verifier_secret(secret: str | None) -> str:
    """Le secret des jetons, ou `auth.non_configuree` s'il manque ou est trop court."""
    if secret is None or len(secret) < SECRET_MIN:
        raise ErreurAcces(
            "auth.non_configuree",
            f"INSTA_API_JWT_SECRET absent ou trop court ({SECRET_MIN} caracteres au moins) :"
            ' python -c "import secrets; print(secrets.token_urlsafe(48))"',
        )
    return secret


# ---------------------------------------------------------------------------
# Defis
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Defi:
    """Un message a signer, pour un nom, valable jusqu'a `expire` (horloge monotone)."""

    nonce: str
    nom: str
    message: str
    expire: float
    expire_le: datetime


class Defis:
    """Les defis en cours, chacun a usage unique."""

    def __init__(
        self,
        duree_s: float = DEFI_S,
        en_cours_max: int = 10_000,
        horloge: Callable[[], float] = time.monotonic,
    ) -> None:
        self.duree_s = duree_s
        self.en_cours_max = en_cours_max
        self.horloge = horloge
        self._defis: dict[str, Defi] = {}
        self._verrou = threading.Lock()

    def creer(self, nom: str, serveur: str) -> Defi:
        """Un nouveau defi pour `nom`, qui nomme `serveur` (le domaine) dans le message."""
        nonce = secrets.token_urlsafe(32)
        expire_le = datetime.now(UTC).replace(microsecond=0) + timedelta(seconds=self.duree_s)
        message = (
            "insta-sender connexion\n"
            f"serveur: {serveur}\n"
            f"nom: {nom}\n"
            f"nonce: {nonce}\n"
            f"expire: {expire_le.isoformat()}\n"
        )
        defi = Defi(nonce, nom, message, self.horloge() + self.duree_s, expire_le)
        with self._verrou:
            self._purger()
            if len(self._defis) >= self.en_cours_max:
                raise ErreurAcces("auth.limite_debit", "trop de defis en cours, reessayer")
            self._defis[nonce] = defi
        return defi

    def consommer(self, nonce: str) -> Defi | None:
        """Le defi de ce nonce, retire ; None s'il est inconnu, deja servi ou expire."""
        with self._verrou:
            defi = self._defis.pop(nonce, None)
        if defi is None or defi.expire <= self.horloge():
            return None
        return defi

    def _purger(self) -> None:
        maintenant = self.horloge()
        for nonce in [n for n, d in self._defis.items() if d.expire <= maintenant]:
            del self._defis[nonce]


LIMITES_PAR_MINUTE = {"ip": 30, "nom": 10}
"""Essais de connexion par minute : 30 par adresse IP (une connexion par passkey en
coute deux, et une equipe peut partager une adresse), 10 par nom (le defi SSH)."""


class Limiteur:
    """Au plus N essais par cle sur une fenetre glissante ; N depend du prefixe de la cle.

    Une cle s'ecrit `ip:203.0.113.5` ou `nom:alice` ; son prefixe choisit la limite.
    """

    def __init__(
        self,
        limites: dict[str, int] | None = None,
        fenetre_s: float = 60.0,
        horloge: Callable[[], float] = time.monotonic,
    ) -> None:
        self.limites = dict(LIMITES_PAR_MINUTE if limites is None else limites)
        self.fenetre_s = fenetre_s
        self.horloge = horloge
        self._essais: dict[str, deque[float]] = {}
        self._verrou = threading.Lock()

    def autoriser(self, *cles: str) -> None:
        """Compte un essai pour chaque cle ; `auth.limite_debit` si l'une deborde."""
        maintenant = self.horloge()
        with self._verrou:
            for cle in cles:
                essais = self._essais.setdefault(cle, deque())
                while essais and essais[0] <= maintenant - self.fenetre_s:
                    essais.popleft()
                if len(essais) >= self.limites.get(cle.split(":", 1)[0], 10):
                    raise ErreurAcces(
                        "auth.limite_debit",
                        f"trop d'essais de connexion : reessayer dans {self.fenetre_s:.0f} s",
                    )
            for cle in cles:
                self._essais[cle].append(maintenant)
            if len(self._essais) > 10_000:
                self._essais = {c: e for c, e in self._essais.items() if e}


# ---------------------------------------------------------------------------
# Jetons
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Session:
    """Un jeton de session emis, et ce qu'il dit."""

    jeton: str
    nom: str
    role: str
    expire: datetime
    methode: str

    def vers_dict(self) -> dict[str, Any]:
        """La reponse de connexion : le jeton n'est rendu qu'ici, a son titulaire."""
        return {
            "jeton": self.jeton,
            "type": "Bearer",
            "nom": self.nom,
            "role": self.role,
            "expire": self.expire.isoformat(timespec="seconds"),
            "methode": self.methode,
        }


def emettre_jeton(
    utilisateur: Utilisateur,
    secret: str,
    methode: str,
    duree: timedelta = timedelta(minutes=JETON_MINUTES),
    audience: str = AUDIENCE,
) -> Session:
    """Un JWT pour l'utilisateur ; `methode` (`ssh`, `passkey`) va dans `amr`."""
    maintenant = datetime.now(UTC).replace(microsecond=0)
    expire = maintenant + duree
    revendications = {
        "iss": EMETTEUR,
        "aud": audience,
        "sub": utilisateur.nom,
        "role": utilisateur.role,
        "iat": int(maintenant.timestamp()),
        "nbf": int(maintenant.timestamp()),
        "exp": int(expire.timestamp()),
        "jti": secrets.token_urlsafe(12),
        "amr": [methode],
    }
    jeton = jwt.encode(revendications, verifier_secret(secret), algorithm=ALGORITHME)
    return Session(jeton, utilisateur.nom, utilisateur.role, expire, methode)


def emettre_ticket(utilisateur: Utilisateur, secret: str) -> Session:
    """Un ticket d'image de deux minutes, pour `?ticket=` sur la capture et le flux."""
    return emettre_jeton(
        utilisateur, secret, "ticket", timedelta(seconds=TICKET_S), AUDIENCE_IMAGE
    )


def verifier_jeton(
    jeton: str, secret: str, registre: RegistreUtilisateurs, audience: str = AUDIENCE
) -> Utilisateur:
    """L'utilisateur du jeton, tel que le registre le connait maintenant.

    Raises:
        ErreurAcces: `auth.requise` pour un jeton faux, expire, d'une autre audience,
            d'un utilisateur retire, ou emis avant sa derniere revocation.
    """
    try:
        revendications = jwt.decode(
            jeton,
            verifier_secret(secret),
            algorithms=[ALGORITHME],
            audience=audience,
            issuer=EMETTEUR,
            leeway=TOLERANCE_S,
            options={"require": ["exp", "iat", "sub", "iss", "aud"]},
        )
    except jwt.ExpiredSignatureError:
        raise ErreurAcces("auth.requise", "jeton expire : se reconnecter") from None
    except jwt.InvalidTokenError:
        raise ErreurAcces("auth.requise", "jeton invalide") from None
    utilisateur = registre.trouver(str(revendications["sub"]))
    if utilisateur is None:
        raise ErreurAcces("auth.requise", "utilisateur retire")
    if int(revendications["iat"]) < int(utilisateur.jetons_valides_depuis.timestamp()):
        raise ErreurAcces("auth.requise", "jeton revoque : se reconnecter")
    return utilisateur


def connexion_ssh(
    registre: RegistreUtilisateurs,
    defis: Defis,
    nonce: str,
    signature: str,
    secret: str,
) -> Session:
    """Echange un defi signe contre un jeton.

    Raises:
        ConnexionRefusee: nonce inconnu, expire ou rejoue ; nom inconnu ; cle ou
            signature refusee. Le message est le meme dans tous les cas.
        ErreurAcces: `auth.non_configuree` sans secret.
    """
    verifier_secret(secret)
    defi = defis.consommer(nonce)
    if defi is None:
        raise ConnexionRefusee("defi inconnu, deja servi ou expire")
    utilisateur = registre.trouver(defi.nom)
    if utilisateur is None:
        raise ConnexionRefusee("nom inconnu", defi.nom)
    if not utilisateur.cles_ssh:
        raise ConnexionRefusee("aucune cle SSH enregistree", utilisateur.nom)
    try:
        verifier_signature(
            signature,
            defi.message.encode("utf-8"),
            [c.publique() for c in utilisateur.cles_ssh],
        )
    except SignatureInvalide as erreur:
        raise ConnexionRefusee(f"signature refusee : {erreur}", utilisateur.nom) from None
    return emettre_jeton(utilisateur, secret, "ssh")
