"""Le role minimal de chaque route en mode distant.

Ecrit le 2026-11-15 (mode distant, W3). Une route absente de la table exige
`admin` : une route ajoutee sans y penser est fermee, pas ouverte. Un test verifie
que chaque route servie y figure.

- `None` : publique, sans jeton (se connecter, savoir si le serveur repond) ;
- `lecture` : lire les regles, les comptes, les affectations, les parametres sans
  leurs secrets, les simulations et l'organisateur, le rapport de flotte, la
  bibliotheque de contenu et les stats du suivi d'ALI ;
- `operateur` : en plus, simuler, lancer et arreter l'organisateur, geler ou lever la
  quarantaine d'un compte, verifier le statut des comptes, et tout ce qui touche un
  telephone (meme lire : chaque etat, capture ou flux coute des credits) ;
- `admin` : en plus, ecrire les regles, les affectations, les parametres (`.env`),
  gerer les utilisateurs et lire le journal d'audit.

En mode local, rien n'est exige : l'API n'ecoute que sur la machine.
"""

from __future__ import annotations

from insta_sender.acces.utilisateurs import Role

PUBLIQUES = frozenset(
    {
        "GET /sante",
        "POST /auth/defi",
        "POST /auth/jeton",
        "POST /auth/passkey/options",
        "POST /auth/passkey/jeton",
        "POST /auth/invitation/options",
        "POST /auth/invitation/inscription",
    }
)
"""Les routes sans jeton : la connexion elle-meme, et la sante du serveur."""

DROITS: dict[str, Role] = {
    # lecture
    "GET /moi": "lecture",
    "POST /auth/ticket": "lecture",
    "GET /etat": "lecture",
    "GET /regles": "lecture",
    "GET /regles/schema": "lecture",
    "GET /regles/historique": "lecture",
    "POST /regles/valider": "lecture",
    "GET /comptes": "lecture",
    "GET /flotte/rapport": "lecture",
    "GET /flotte/quarantaines": "lecture",
    "GET /flotte/statuts": "lecture",
    "GET /comptes/{compte}/statut": "lecture",
    "GET /bibliotheque": "lecture",
    "GET /bibliotheque/vignette": "lecture",
    "GET /stats/comptes": "lecture",
    "GET /stats/publications": "lecture",
    "GET /comptes/{identifiant}": "lecture",
    "GET /affectations": "lecture",
    "GET /parametres": "lecture",
    "GET /simulations": "lecture",
    "GET /simulations/{identifiant}": "lecture",
    "GET /organisateur": "lecture",
    # operateur
    "POST /simulations": "operateur",
    "GET /appareils": "operateur",
    "GET /appareils/{identifiant}": "operateur",
    "GET /appareils/{identifiant}/capture": "operateur",
    "GET /appareils/{identifiant}/flux": "operateur",
    "POST /appareils/{identifiant}/session": "operateur",
    "DELETE /appareils/{identifiant}/session": "operateur",
    "POST /appareils/{identifiant}/actions": "operateur",
    "GET /appareils/{identifiant}/medias": "operateur",
    "POST /appareils/{identifiant}/medias": "operateur",
    "DELETE /appareils/{identifiant}/medias/{reference}": "operateur",
    "POST /organisateur/{telephone}": "operateur",
    "DELETE /organisateur/{telephone}": "operateur",
    "PUT /comptes/{compte}/quarantaine": "operateur",
    "DELETE /comptes/{compte}/quarantaine": "operateur",
    "POST /flotte/statuts/verification": "operateur",
    # admin
    "PATCH /regles": "admin",
    "PUT /regles/texte": "admin",
    "POST /regles/restaurer": "admin",
    "PUT /affectations/{compte}": "admin",
    "DELETE /affectations/{compte}": "admin",
    "PATCH /parametres": "admin",
    "GET /utilisateurs": "admin",
    "PUT /utilisateurs/{nom}": "admin",
    "DELETE /utilisateurs/{nom}": "admin",
    "POST /utilisateurs/{nom}/cles": "admin",
    "POST /utilisateurs/{nom}/invitation": "admin",
    "POST /utilisateurs/{nom}/reinitialisation": "admin",
    "GET /audit": "admin",
}
"""Le role minimal de chaque route qui exige un jeton."""

ROUTES_IMAGE = frozenset(
    {
        "GET /appareils/{identifiant}/capture",
        "GET /appareils/{identifiant}/flux",
        "GET /bibliotheque/vignette",
    }
)
"""Les routes qu'une balise `<img>` ouvre : elle ne sait pas envoyer d'en-tete
`Authorization`, alors elles acceptent aussi un ticket court, `?ticket=...`, que
`POST /auth/ticket` delivre. La vignette de la bibliotheque aussi (2026-12-02)."""


def role_exige(route: str) -> Role | None:
    """Le role qu'exige `METHODE /chemin` ; None si publique ; `admin` si inconnue."""
    if route in PUBLIQUES:
        return None
    return DROITS.get(route, "admin")
