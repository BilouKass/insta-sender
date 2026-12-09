"""Les stats des comptes Instagram, lues dans le suivi d'ALI Remote : rien a l'ecran.

ALI lit lui-meme, une fois par jour (plus souvent pour les comptes actifs), les comptes
qu'on lui fait suivre : abonnes et leur evolution, vues, et chaque post ou reel avec
ses vues, likes et commentaires. C'est la page « Instagram » du tableau de bord, servie
par `GET /instagram/accounts` et `GET /instagram/posts` (portee `instagram.read`,
gratuites). Lire ces chiffres a l'ecran demanderait de lire du texte, captures payantes
en plus ; ALI les a deja.

Releve du 2026-11-30 : `avacamroll7` (le 1953) est suivi, `active`, relu le 28.

Lecture seule : suivre un nouveau compte (`POST /instagram/accounts`) ou couper le suivi
changent la configuration de l'agence, et se font dans le tableau de bord d'ALI.
"""

from __future__ import annotations

from typing import Any

from insta_sender.transport.aliremote.client import ClientAli, reponse_lisible
from insta_sender.transport.suivi import CompteSuivi, PublicationSuivie

FENETRES = ("24h", "7d", "30d", "90d", "all")
"""Jusqu'ou les variations comptent : abonnes gagnes, nouvelles vues, nouveaux posts."""
TRIS = ("newest", "views", "new_views", "engagement")
LIMITE_MAX = 200


def _entier(valeur: Any) -> int | None:
    return None if valeur is None else round(float(valeur))


class SuiviInstagram:
    """Le suivi Instagram d'ALI, en lecture : comptes, posts et reels."""

    def __init__(self, client: ClientAli) -> None:
        self._client = client

    @staticmethod
    def _fenetre(fenetre: str) -> str:
        if fenetre not in FENETRES:
            raise ValueError(f"fenetre inconnue : {fenetre} (attendu : {', '.join(FENETRES)})")
        return fenetre

    def comptes(self, fenetre: str = "7d") -> list[CompteSuivi]:
        """Les comptes suivis que la cle atteint, et leurs chiffres sur la fenetre."""
        fenetre_api = self._fenetre(fenetre)
        with reponse_lisible("GET /instagram/accounts"):
            return self._lire_comptes(fenetre_api)

    def _lire_comptes(self, fenetre_api: str) -> list[CompteSuivi]:
        reponse = self._client.lire("/instagram/accounts", {"window": fenetre_api})
        return [
            CompteSuivi(
                identifiant=str(compte["id"]),
                pseudo=str(compte.get("username") or ""),
                statut=str(compte.get("status") or ""),
                suivi=bool(compte.get("tracking")),
                abonnes=_entier(compte.get("followers")) or 0,
                variation_abonnes=_entier(compte.get("followers_change")) or 0,
                publications=_entier(compte.get("posts")) or 0,
                vues=_entier(compte.get("views")) or 0,
                nouvelles_vues=_entier(compte.get("new_views")) or 0,
                appareil=(compte.get("device") or {}).get("id"),
                lu_le=compte.get("last_refreshed_at"),
            )
            for compte in reponse.get("accounts", [])
        ]

    def publications(
        self,
        *,
        compte: str | None = None,
        fenetre: str = "7d",
        tri: str = "newest",
        limite: int = 60,
    ) -> tuple[list[PublicationSuivie], bool]:
        """Les posts et reels, du compte `compte` (son identifiant ALI) ou de tous.

        Rend aussi `tronque` : vrai s'il y en avait plus que `limite` (200 au plus).
        """
        if tri not in TRIS:
            raise ValueError(f"tri inconnu : {tri} (attendu : {', '.join(TRIS)})")
        if not 1 <= limite <= LIMITE_MAX:
            raise ValueError(f"limite hors de 1 a {LIMITE_MAX} : {limite}")
        params: dict[str, Any] = {
            "window": self._fenetre(fenetre),
            "sort": tri,
            "limit": limite,
        }
        if compte:
            params["account_id"] = compte
        reponse = self._client.lire("/instagram/posts", params)
        publications = [
            PublicationSuivie(
                identifiant=str(post["id"]),
                code=str(post.get("code") or ""),
                genre=str(post.get("kind") or ""),
                url=str(post.get("url") or ""),
                pseudo=str(post.get("username") or ""),
                legende=post.get("caption"),
                publiee_le=post.get("taken_at"),
                vues=_entier(post.get("views")),
                likes=_entier(post.get("likes")),
                commentaires=_entier(post.get("comments")),
                nouvelles_vues=_entier(post.get("new_views")) or 0,
            )
            for post in reponse.get("posts", [])
        ]
        return publications, bool(reponse.get("truncated"))
