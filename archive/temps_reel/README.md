# Mis de côté : les trajectoires point par point et le canal live d'ALI

Mis de côté le 2026-12-10, sur décision de Baptiste : on reste sur les balayages REST. **Ces fichiers ne
servent plus.** Ils ne sont ni importés par `insta_sender`, ni lancés par `pytest`, ni vérifiés par ruff
ou mypy. Ils sont gardés pour mémoire, au cas où un canal temps réel plus rapide apparaîtrait chez ALI
ou ailleurs (iRemotech annonce 120 messages par seconde).

| Fichier | Ce qu'il faisait |
|---|---|
| `geste/trajectoire.py` | un geste complet (instants et positions normalisées), calculé avant le premier envoi |
| `geste/reduction.py` | la traduction d'une trajectoire en positions temps réel ou en primitives REST |
| `geste/pilotes.py` | `PiloteTempsReel`, `PiloteRest`, `PiloteRejeu` et `choisir_pilote` |
| `transport/live.py` | `CanalLiveAli` : la session live d'ALI, ses trames `mouse` et le renouvellement du jeton |
| `tests/test_reduction.py` | les tests de la réduction |

## Pourquoi

Le canal live d'ALI (`POST /devices/{id}/live`, trames `mouse` bouton tenu) a été sondé sur le 1953 le
2026-12-10, dans l'app Photos et sans Instagram (`documentation/api_aliremote_implementee.md`,
section 8) :

- le canal s'ouvre, et un **glissé lent** courbe est suivi fidèlement : 400 px de doigt en 0,8 s font
  défiler la grille d'environ 380 px ;
- un **lancer** (200 px en 0,15 s, doigt levé en pleine vitesse) ne bouge la grille que de 37 px,
  sans élan. Le pointeur voyage vers chaque position à sa propre vitesse, et le relâché arrive avant
  lui.

Or les balayages des sessions sont surtout des lancers : le Reel suivant ne vient qu'avec un doigt
levé en mouvement. Le canal live les aurait cassés, et coûté 20 crédits de plus par minute.

## Ce qui a été retiré en même temps

Le branchement qui ne servait qu'à ce code : l'ouverture du live dans `AppareilAli.ouvrir`,
`Appareil.pointeur_temps_reel` et le protocole `CanalPointeur`, le canal du rejeu, l'option
`temps_reel` de la plateforme ALI et le paramètre `INSTA_ALIREMOTE_LIVE`. Les capacités qui décrivent
une plateforme (`CapacitesAppareil.pointeur_hz`, `chemin_max_points`, la primitive `Chemin`) restent
dans le contrat : elles décrivent iRemotech, et le site les affiche.

## Pour les reprendre

Le dernier commit où ce code était branché est `07dfb88`. Les remettre en place demande de rétablir
ce qui est listé ci-dessus, et de les redéplacer sous `insta_sender/`.
