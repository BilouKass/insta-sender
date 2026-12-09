"""Les utilisateurs du mode distant et le journal d'audit, pour la CLI et l'API.

Ajoute le 2026-11-15 (mode distant, W1). Chaque changement laisse une ligne au
journal d'audit, au nom de celui qui l'a fait : `local` pour la ligne de commande
lancee sur la machine, le nom de la personne connectee pour l'API. Les reponses ne
portent jamais d'empreinte d'invitation ni de cle COSE ; le jeton d'une invitation
n'est rendu qu'une fois, a sa creation.
"""

from __future__ import annotations

from typing import Any, TypedDict

from insta_sender.acces.audit import JournalAudit
from insta_sender.acces.utilisateurs import RegistreUtilisateurs
from insta_sender.interface.operations.contexte import Contexte

LOCAL = "local"
"""L'auteur d'un changement fait en ligne de commande sur la machine."""


def registre_utilisateurs(contexte: Contexte) -> RegistreUtilisateurs:
    """Le registre que les parametres designent, a cote du depot."""
    return RegistreUtilisateurs(contexte.parametres.fichier_utilisateurs)


def journal_audit(contexte: Contexte) -> JournalAudit:
    """Le journal d'audit, a cote du depot."""
    return JournalAudit(contexte.parametres.fichier_audit)


def adresse_du_site(contexte: Contexte) -> str:
    """L'adresse du site : `https://<domaine>` en distant, l'adresse locale sinon."""
    parametres = contexte.parametres
    if parametres.api_domaine:
        return f"https://{parametres.api_domaine}"
    hote = parametres.api_hote
    hote = f"[{hote}]" if ":" in hote else hote
    return f"http://{hote}:{parametres.api_port}"


def lister_utilisateurs(contexte: Contexte) -> list[dict[str, Any]]:
    """Tous les utilisateurs, par nom : role, empreintes des cles, passkeys."""
    return [u.resume() for u in registre_utilisateurs(contexte).lister()]


def ajouter_utilisateur(
    contexte: Contexte,
    nom: str,
    role: str,
    cles: list[str] | None = None,
    remplacer: bool = False,
    par: str = LOCAL,
) -> dict[str, Any]:
    """Cree un utilisateur, ou change son role et ajoute des cles avec `remplacer`.

    Raises:
        ErreurAcces: `utilisateur.invalide`, `utilisateur.existant`.
    """
    registre = registre_utilisateurs(contexte)
    avant = registre.trouver(nom)
    utilisateur = registre.ajouter(nom, role, cles or [], remplacer)
    journal_audit(contexte).noter(
        par,
        "utilisateur.ajouter" if avant is None else "utilisateur.modifier",
        detail={
            "nom": utilisateur.nom,
            "role": utilisateur.role,
            "role_avant": None if avant is None else avant.role,
            "cles": [c.empreinte for c in utilisateur.cles_ssh],
        },
    )
    return utilisateur.resume()


def retirer_utilisateur(contexte: Contexte, nom: str, par: str = LOCAL) -> dict[str, Any]:
    """Supprime l'utilisateur : ses jetons tombent a sa requete suivante.

    Raises:
        ErreurAcces: `utilisateur.inconnu`.
    """
    utilisateur = registre_utilisateurs(contexte).retirer(nom)
    journal_audit(contexte).noter(par, "utilisateur.retirer", detail={"nom": utilisateur.nom})
    return utilisateur.resume()


def ajouter_cle_utilisateur(
    contexte: Contexte, nom: str, cle: str, par: str = LOCAL
) -> dict[str, Any]:
    """Ajoute une cle SSH publique (le contenu du `.pub`) a l'utilisateur.

    Raises:
        ErreurAcces: `utilisateur.inconnu`, `utilisateur.invalide`, `utilisateur.existant`.
    """
    utilisateur = registre_utilisateurs(contexte).ajouter_cle(nom, cle)
    journal_audit(contexte).noter(
        par,
        "utilisateur.cle",
        detail={"nom": utilisateur.nom, "cles": [c.empreinte for c in utilisateur.cles_ssh]},
    )
    return utilisateur.resume()


class InvitationRendue(TypedDict):
    """Le lien d'invitation, rendu une seule fois : nom, jeton, lien et expiration."""

    nom: str
    jeton: str
    lien: str
    expire: str


def inviter_utilisateur(contexte: Contexte, nom: str, par: str = LOCAL) -> InvitationRendue:
    """Un lien a usage unique, valable 24 h, qui inscrit une passkey pour l'utilisateur.

    Le jeton n'est rendu qu'ici : le registre n'en garde que l'empreinte. Un nouveau
    lien remplace le precedent.

    Raises:
        ErreurAcces: `utilisateur.inconnu`.
    """
    jeton, utilisateur = registre_utilisateurs(contexte).inviter(nom)
    journal_audit(contexte).noter(par, "utilisateur.inviter", detail={"nom": utilisateur.nom})
    assert utilisateur.invitation is not None
    return {
        "nom": utilisateur.nom,
        "jeton": jeton,
        "lien": f"{adresse_du_site(contexte)}/demo/#invitation={jeton}",
        "expire": utilisateur.invitation.expire.isoformat(timespec="seconds"),
    }


def reinitialiser_utilisateur(contexte: Contexte, nom: str, par: str = LOCAL) -> dict[str, Any]:
    """Retire cles SSH, passkeys et invitation de l'utilisateur, et revoque ses jetons.

    Raises:
        ErreurAcces: `utilisateur.inconnu`.
    """
    utilisateur = registre_utilisateurs(contexte).reinitialiser(nom)
    journal_audit(contexte).noter(
        par, "utilisateur.reinitialiser", detail={"nom": utilisateur.nom}
    )
    return utilisateur.resume()


def lire_audit(
    contexte: Contexte, limite: int = 100, qui: str | None = None
) -> list[dict[str, Any]]:
    """Les dernieres lignes du journal d'audit, les plus recentes en dernier."""
    if limite < 1 or limite > 10_000:
        raise ValueError(f"limite : de 1 a 10000, pas {limite}")
    return journal_audit(contexte).lire(limite, qui)
