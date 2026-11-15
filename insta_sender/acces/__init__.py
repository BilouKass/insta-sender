"""Qui peut piloter l'outil a distance, avec quoi, et ce qu'il a fait.

Ecrit le 2026-11-15, chantier du mode distant (decisions de Baptiste) :

- `utilisateurs` : le registre des personnes, leur role, leurs cles SSH publiques,
  leurs passkeys et leurs invitations ;
- `audit` : le journal de qui a fait quoi, quand ;
- `ssh` : la lecture des cles publiques OpenSSH et la verification des signatures
  `ssh-keygen -Y sign` (format SSHSIG) ;
- `jetons` : les defis a signer et les jetons de session (JWT) ;
- `passkeys` : l'inscription et la connexion WebAuthn du site.

Le serveur ne voit jamais de cle privee : la CLI signe un defi avec `ssh-keygen`,
le navigateur signe avec la passkey ; le serveur ne garde que des cles publiques.
Ce paquet ne sait rien de HTTP : l'API et la CLI l'appellent.
"""
