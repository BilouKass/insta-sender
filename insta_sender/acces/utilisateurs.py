"""Le registre des utilisateurs du mode distant : nom, role, cles SSH, passkeys.

Ecrit le 2026-11-15 (mode distant, W1). Plusieurs personnes pilotent l'outil a
distance. Chacune a :

- un **nom** (`alice`), qui la designe dans le journal d'audit ;
- un **role** : `lecture` (tout lire), `operateur` (lire, lancer et arreter
  l'organisateur, simuler, piloter un telephone), `admin` (tout, dont les
  parametres, les regles, les affectations et les utilisateurs) ;
- des **cles SSH publiques**, pour la ligne de commande (`insta connexion`) ;
- des **passkeys** WebAuthn, pour le site ; on en conseille deux par personne
  (telephone et ordinateur), pour ne pas rester dehors si l'une se perd ;
- au plus une **invitation** en cours, un lien a usage unique qui inscrit une
  passkey ; seule son empreinte SHA-256 est gardee, jamais le jeton.

`jetons_valides_depuis` revoque d'un coup les jetons de session emis avant :
retirer un utilisateur, le reinitialiser ou changer son role le pose a maintenant.

Un fichier JSON unique, `donnees/utilisateurs.json`, ecrit par remplacement
atomique, comme les affectations. Les ecritures d'un meme processus passent par un
verrou ; la ligne de commande et le serveur ecrivent rarement en meme temps.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import re
import secrets
import threading
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Literal

from insta_sender.acces.ssh import CleInvalide, ClePublique, lire_cle_publique
from insta_sender.configuration.fichiers import ErreurPersistance, ecrire_atomiquement

VERSION = 1

Role = Literal["lecture", "operateur", "admin"]
ROLES: tuple[Role, ...] = ("lecture", "operateur", "admin")
"""Du moins au plus puissant : chaque role peut tout ce que peut le precedent."""

CLES_MAX = 10
PASSKEYS_MAX = 10
INVITATION_HEURES = 24.0
"""Duree de vie d'un lien d'invitation."""

_NOM = re.compile(r"^[a-z][a-z0-9._-]{1,31}$")


def rang(role: str) -> int:
    """Le rang du role, 0 pour `lecture` ; -1 pour un role inconnu."""
    return ROLES.index(role) if role in ROLES else -1


def au_moins(role: str, minimum: str) -> bool:
    """Vrai si `role` peut ce que peut `minimum`."""
    return rang(role) >= rang(minimum) >= 0


class ErreurAcces(ValueError):
    """Un refus du registre ou de la connexion, avec son code stable."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def _maintenant() -> datetime:
    return datetime.now(UTC).replace(microsecond=0)


def _iso(instant: datetime) -> str:
    return instant.astimezone(UTC).isoformat(timespec="seconds")


def _instant(texte: str) -> datetime:
    return datetime.fromisoformat(texte).astimezone(UTC)


def empreinte_jeton(jeton: str) -> str:
    """L'empreinte SHA-256 d'un jeton d'invitation : seule elle est gardee."""
    return hashlib.sha256(jeton.encode("utf-8")).hexdigest()


def b64url(octets: bytes) -> str:
    """Base64 URL sans remplissage, comme WebAuthn."""
    return base64.urlsafe_b64encode(octets).decode("ascii").rstrip("=")


def depuis_b64url(texte: str) -> bytes:
    """L'inverse de `b64url`."""
    return base64.urlsafe_b64decode(texte + "=" * (-len(texte) % 4))


@dataclass(frozen=True)
class CleSsh:
    """Une cle SSH publique de l'utilisateur, pour la ligne de commande."""

    cle: str
    """`type base64`, sans commentaire."""
    commentaire: str
    empreinte: str
    ajoutee_le: datetime

    def publique(self) -> ClePublique:
        """La cle, prete a verifier une signature."""
        return lire_cle_publique(self.cle)

    def vers_dict(self) -> dict[str, Any]:
        """Forme JSON du registre (rien de secret)."""
        return {
            "cle": self.cle,
            "commentaire": self.commentaire,
            "empreinte": self.empreinte,
            "ajoutee_le": _iso(self.ajoutee_le),
        }

    @classmethod
    def depuis_dict(cls, donnees: dict[str, Any]) -> CleSsh:
        """Relit la forme JSON."""
        return cls(
            str(donnees["cle"]),
            str(donnees.get("commentaire", "")),
            str(donnees["empreinte"]),
            _instant(str(donnees["ajoutee_le"])),
        )


@dataclass(frozen=True)
class Passkey:
    """Une passkey WebAuthn inscrite : son identifiant, sa cle publique COSE, son compteur."""

    identifiant: str
    """L'identifiant du credential, base64url."""
    cle_publique: str
    """La cle publique COSE, base64url."""
    compteur: int
    nom: str
    ajoutee_le: datetime

    def vers_dict(self) -> dict[str, Any]:
        """Forme JSON du registre (une cle publique n'est pas un secret)."""
        return {
            "identifiant": self.identifiant,
            "cle_publique": self.cle_publique,
            "compteur": self.compteur,
            "nom": self.nom,
            "ajoutee_le": _iso(self.ajoutee_le),
        }

    @classmethod
    def depuis_dict(cls, donnees: dict[str, Any]) -> Passkey:
        """Relit la forme JSON."""
        return cls(
            str(donnees["identifiant"]),
            str(donnees["cle_publique"]),
            int(donnees.get("compteur", 0)),
            str(donnees.get("nom", "")),
            _instant(str(donnees["ajoutee_le"])),
        )


@dataclass(frozen=True)
class Invitation:
    """Un lien d'inscription de passkey en cours : l'empreinte du jeton et son expiration."""

    empreinte: str
    expire: datetime


@dataclass(frozen=True)
class Utilisateur:
    """Une personne qui peut se connecter, et ce qu'elle a le droit de faire."""

    nom: str
    role: Role
    cree_le: datetime
    jetons_valides_depuis: datetime
    identifiant_webauthn: str
    """Le `user.id` WebAuthn, aleatoire, base64url : jamais le nom."""
    cles_ssh: tuple[CleSsh, ...] = ()
    passkeys: tuple[Passkey, ...] = ()
    invitation: Invitation | None = None

    def vers_dict(self) -> dict[str, Any]:
        """La forme du fichier, empreinte d'invitation comprise."""
        return {
            "nom": self.nom,
            "role": self.role,
            "cree_le": _iso(self.cree_le),
            "jetons_valides_depuis": _iso(self.jetons_valides_depuis),
            "identifiant_webauthn": self.identifiant_webauthn,
            "cles_ssh": [c.vers_dict() for c in self.cles_ssh],
            "passkeys": [p.vers_dict() for p in self.passkeys],
            "invitation": None
            if self.invitation is None
            else {
                "empreinte": self.invitation.empreinte,
                "expire": _iso(self.invitation.expire),
            },
        }

    def resume(self) -> dict[str, Any]:
        """Ce que l'API et la CLI montrent : ni empreinte d'invitation, ni cle COSE."""
        return {
            "nom": self.nom,
            "role": self.role,
            "cree_le": _iso(self.cree_le),
            "cles_ssh": [
                {
                    "empreinte": c.empreinte,
                    "commentaire": c.commentaire,
                    "type": c.cle.split()[0],
                }
                for c in self.cles_ssh
            ],
            "passkeys": [
                {"nom": p.nom, "ajoutee_le": _iso(p.ajoutee_le)} for p in self.passkeys
            ],
            "invitation_expire": None
            if self.invitation is None
            else _iso(self.invitation.expire),
        }

    @classmethod
    def depuis_dict(cls, donnees: dict[str, Any]) -> Utilisateur:
        """Relit la forme du fichier."""
        role = str(donnees["role"])
        if role not in ROLES:
            raise ValueError(f"role inconnu : {role!r}")
        invitation = donnees.get("invitation")
        return cls(
            nom=str(donnees["nom"]),
            role=role,
            cree_le=_instant(str(donnees["cree_le"])),
            jetons_valides_depuis=_instant(str(donnees["jetons_valides_depuis"])),
            identifiant_webauthn=str(donnees["identifiant_webauthn"]),
            cles_ssh=tuple(CleSsh.depuis_dict(c) for c in donnees.get("cles_ssh", [])),
            passkeys=tuple(Passkey.depuis_dict(p) for p in donnees.get("passkeys", [])),
            invitation=None
            if not invitation
            else Invitation(str(invitation["empreinte"]), _instant(str(invitation["expire"]))),
        )


def valider_nom(nom: str) -> str:
    """Le nom normalise, ou `utilisateur.invalide`."""
    propre = nom.strip().lower()
    if not _NOM.match(propre):
        raise ErreurAcces(
            "utilisateur.invalide",
            f"nom impropre : {nom!r} (2 a 32 caracteres : minuscules, chiffres, . _ -,"
            " en commencant par une lettre)",
        )
    return propre


def valider_role(role: str) -> Role:
    """Le role, ou `utilisateur.invalide`."""
    if role not in ROLES:
        raise ErreurAcces(
            "utilisateur.invalide", f"role inconnu : {role!r} (connus : {', '.join(ROLES)})"
        )
    return role


def lire_cle(texte: str) -> CleSsh:
    """Une cle SSH publique a enregistrer, ou `utilisateur.invalide`."""
    try:
        cle = lire_cle_publique(texte)
    except CleInvalide as erreur:
        raise ErreurAcces("utilisateur.invalide", str(erreur)) from None
    return CleSsh(cle.texte, cle.commentaire, cle.empreinte, _maintenant())


def _garder_un_admin(tous: list[Utilisateur], partant: Utilisateur) -> None:
    """Refuse de retirer ou de retrograder le dernier admin : personne ne gererait plus rien."""
    if not any(u.role == "admin" and u.nom != partant.nom for u in tous):
        raise ErreurAcces(
            "utilisateur.invalide",
            f"{partant.nom!r} est le dernier admin : en nommer un autre d'abord",
        )


_VERROUS: dict[Path, threading.RLock] = {}
_VERROU_DES_VERROUS = threading.Lock()


def _verrou(chemin: Path) -> threading.RLock:
    with _VERROU_DES_VERROUS:
        return _VERROUS.setdefault(chemin.resolve(), threading.RLock())


@dataclass
class RegistreUtilisateurs:
    """Les utilisateurs, dans un fichier JSON relu a chaque appel."""

    chemin: Path
    horloge: Callable[[], datetime] = field(default=_maintenant)

    def __post_init__(self) -> None:
        self.chemin = Path(self.chemin)

    # -- lecture ------------------------------------------------------------

    def lister(self) -> list[Utilisateur]:
        """Tous les utilisateurs, par nom."""
        if not self.chemin.exists():
            return []
        try:
            donnees = json.loads(self.chemin.read_text(encoding="utf-8"))
            utilisateurs = [Utilisateur.depuis_dict(u) for u in donnees["utilisateurs"]]
        except (OSError, ValueError, KeyError, TypeError) as erreur:
            raise ErreurPersistance(self.chemin, erreur) from erreur
        return sorted(utilisateurs, key=lambda u: u.nom)

    def trouver(self, nom: str) -> Utilisateur | None:
        """L'utilisateur de ce nom, ou None."""
        propre = nom.strip().lower()
        return next((u for u in self.lister() if u.nom == propre), None)

    def exiger(self, nom: str) -> Utilisateur:
        """L'utilisateur de ce nom, ou `utilisateur.inconnu`."""
        utilisateur = self.trouver(nom)
        if utilisateur is None:
            raise ErreurAcces("utilisateur.inconnu", f"aucun utilisateur {nom!r}")
        return utilisateur

    def par_passkey(self, identifiant: str) -> tuple[Utilisateur, Passkey] | None:
        """L'utilisateur et la passkey de cet identifiant de credential, ou None."""
        for utilisateur in self.lister():
            for passkey in utilisateur.passkeys:
                if hmac.compare_digest(passkey.identifiant, identifiant):
                    return utilisateur, passkey
        return None

    def par_invitation(self, jeton: str) -> Utilisateur:
        """L'utilisateur que le jeton invite, sans le consommer.

        Raises:
            ErreurAcces: `invitation.invalide` si le jeton est inconnu ou expire.
        """
        empreinte = empreinte_jeton(jeton)
        maintenant = self.horloge()
        for utilisateur in self.lister():
            invitation = utilisateur.invitation
            if invitation is not None and hmac.compare_digest(invitation.empreinte, empreinte):
                if invitation.expire <= maintenant:
                    break
                return utilisateur
        raise ErreurAcces("invitation.invalide", "lien d'invitation inconnu, utilise ou expire")

    # -- ecriture -----------------------------------------------------------

    def ajouter(
        self,
        nom: str,
        role: str,
        cles: Iterable[str] = (),
        remplacer: bool = False,
    ) -> Utilisateur:
        """Cree l'utilisateur, ou change son role et lui ajoute des cles si `remplacer`.

        Changer le role revoque ses jetons : le nouveau role vaut a la connexion suivante.

        Raises:
            ErreurAcces: `utilisateur.invalide` (nom, role ou cle), `utilisateur.existant`
                (nom pris sans `remplacer`, ou cle deja a quelqu'un d'autre).
        """
        propre, role_valide = valider_nom(nom), valider_role(role)
        nouvelles = [lire_cle(c) for c in cles]
        with _verrou(self.chemin):
            tous = self.lister()
            existant = next((u for u in tous if u.nom == propre), None)
            if existant is not None and not remplacer:
                raise ErreurAcces(
                    "utilisateur.existant", f"{propre!r} existe deja ; --remplacer pour changer"
                )
            maintenant = self.horloge()
            if existant is None:
                utilisateur = Utilisateur(
                    nom=propre,
                    role=role_valide,
                    cree_le=maintenant,
                    jetons_valides_depuis=maintenant,
                    identifiant_webauthn=b64url(secrets.token_bytes(16)),
                )
            else:
                utilisateur = existant
                if existant.role != role_valide:
                    if existant.role == "admin":
                        _garder_un_admin(tous, existant)
                    utilisateur = replace(
                        existant, role=role_valide, jetons_valides_depuis=maintenant
                    )
            utilisateur = self._avec_cles(tous, utilisateur, nouvelles)
            self._ecrire([u for u in tous if u.nom != propre] + [utilisateur])
            return utilisateur

    def ajouter_cle(self, nom: str, cle: str) -> Utilisateur:
        """Ajoute une cle SSH publique a l'utilisateur.

        Raises:
            ErreurAcces: `utilisateur.inconnu`, `utilisateur.invalide` (cle refusee,
                trop de cles), `utilisateur.existant` (cle deja a quelqu'un d'autre).
        """
        nouvelle = lire_cle(cle)
        return self._changer(nom, lambda tous, u: self._avec_cles(tous, u, [nouvelle]))

    def retirer(self, nom: str) -> Utilisateur:
        """Supprime l'utilisateur ; ses jetons tombent a la requete suivante.

        Raises:
            ErreurAcces: `utilisateur.inconnu`.
        """
        with _verrou(self.chemin):
            tous = self.lister()
            utilisateur = next((u for u in tous if u.nom == nom.strip().lower()), None)
            if utilisateur is None:
                raise ErreurAcces("utilisateur.inconnu", f"aucun utilisateur {nom!r}")
            if utilisateur.role == "admin":
                _garder_un_admin(tous, utilisateur)
            self._ecrire([u for u in tous if u.nom != utilisateur.nom])
            return utilisateur

    def reinitialiser(self, nom: str) -> Utilisateur:
        """Retire cles SSH, passkeys et invitation, et revoque les jetons.

        Pour une personne qui a perdu une cle, ou dont un appareil a pu etre vole :
        l'admin la reinvite ensuite.
        """
        return self._changer(
            nom,
            lambda _tous, u: replace(
                u,
                cles_ssh=(),
                passkeys=(),
                invitation=None,
                jetons_valides_depuis=self.horloge(),
            ),
        )

    def revoquer_jetons(self, nom: str) -> Utilisateur:
        """Invalide les jetons deja emis, sans toucher aux cles : une deconnexion partout."""
        return self._changer(
            nom, lambda _tous, u: replace(u, jetons_valides_depuis=self.horloge())
        )

    def inviter(
        self, nom: str, duree: timedelta = timedelta(hours=INVITATION_HEURES)
    ) -> tuple[str, Utilisateur]:
        """Cree un lien d'inscription de passkey, a usage unique ; remplace le precedent.

        Rend le jeton en clair, a transmettre une seule fois : le registre n'en garde
        que l'empreinte.
        """
        jeton = secrets.token_urlsafe(32)
        invitation = Invitation(empreinte_jeton(jeton), self.horloge() + duree)
        utilisateur = self._changer(nom, lambda _tous, u: replace(u, invitation=invitation))
        return jeton, utilisateur

    def inscrire_passkey(self, jeton: str, passkey: Passkey) -> Utilisateur:
        """Consomme l'invitation et ajoute la passkey a l'utilisateur invite.

        Raises:
            ErreurAcces: `invitation.invalide`, `utilisateur.existant` pour une passkey
                deja inscrite, `utilisateur.invalide` au-dela de dix passkeys.
        """
        with _verrou(self.chemin):
            invite = self.par_invitation(jeton)
            if len(invite.passkeys) >= PASSKEYS_MAX:
                raise ErreurAcces("utilisateur.invalide", f"{PASSKEYS_MAX} passkeys au plus")
            if self.par_passkey(passkey.identifiant) is not None:
                raise ErreurAcces("utilisateur.existant", "cette passkey est deja inscrite")
            return self._changer(
                invite.nom,
                lambda _tous, u: replace(u, passkeys=(*u.passkeys, passkey), invitation=None),
            )

    def noter_usage_passkey(self, nom: str, identifiant: str, compteur: int) -> None:
        """Retient le compteur de signatures, qui doit croitre (passkey clonee sinon)."""
        self._changer(
            nom,
            lambda _tous, u: replace(
                u,
                passkeys=tuple(
                    replace(p, compteur=compteur) if p.identifiant == identifiant else p
                    for p in u.passkeys
                ),
            ),
        )

    # -- interne ------------------------------------------------------------

    def _avec_cles(
        self, tous: list[Utilisateur], utilisateur: Utilisateur, nouvelles: list[CleSsh]
    ) -> Utilisateur:
        cles = list(utilisateur.cles_ssh)
        for nouvelle in nouvelles:
            proprietaire = next(
                (u for u in tous for c in u.cles_ssh if c.cle == nouvelle.cle), None
            )
            if proprietaire is not None and proprietaire.nom != utilisateur.nom:
                raise ErreurAcces(
                    "utilisateur.existant",
                    f"la cle {nouvelle.empreinte} est deja celle de {proprietaire.nom!r}",
                )
            if all(c.cle != nouvelle.cle for c in cles):
                cles.append(nouvelle)
        if len(cles) > CLES_MAX:
            raise ErreurAcces("utilisateur.invalide", f"{CLES_MAX} cles SSH au plus")
        return replace(utilisateur, cles_ssh=tuple(cles))

    def _changer(
        self, nom: str, changement: Callable[[list[Utilisateur], Utilisateur], Utilisateur]
    ) -> Utilisateur:
        with _verrou(self.chemin):
            tous = self.lister()
            propre = nom.strip().lower()
            actuel = next((u for u in tous if u.nom == propre), None)
            if actuel is None:
                raise ErreurAcces("utilisateur.inconnu", f"aucun utilisateur {nom!r}")
            nouveau = changement(tous, actuel)
            self._ecrire([u for u in tous if u.nom != propre] + [nouveau])
            return nouveau

    def _ecrire(self, utilisateurs: list[Utilisateur]) -> None:
        self.chemin.parent.mkdir(parents=True, exist_ok=True)
        texte = json.dumps(
            {
                "version": VERSION,
                "utilisateurs": [
                    u.vers_dict() for u in sorted(utilisateurs, key=lambda u: u.nom)
                ],
            },
            ensure_ascii=False,
            indent=2,
        )
        ecrire_atomiquement(self.chemin, texte + "\n")
