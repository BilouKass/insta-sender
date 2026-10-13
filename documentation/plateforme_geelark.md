# Plateforme GeeLark — faits techniques vérifiés

Source : dépôts officiels `GeeLark/geelark-openapi` et `GeeLark/geelark-cli`, page de tarifs
geelark.com/pricing, note de version v1.8.0. Vérifié le 2026-09-04.
Tout ce qui n'est pas dans ce fichier n'est pas confirmé.

## 1. Ce qui débloque l'architecture

| Question | Réponse | Preuve |
|---|---|---|
| Root disponible ? | **Oui**, activable par téléphone | endpoint `/root/setStatus` (« Set_Root_Status »), CLI `phone set-root --ids ... --open` |
| Root par application ? | **Oui** | endpoint `/app/root` (« Set_Team_App_ROOT_Access ») |
| ADB réel ? | **Oui**, TCP distant par téléphone | `/adb/setStatus` puis `/adb/getData` |
| Shell arbitraire ? | **Oui**, deux voies : API et ADB | `/shell/execute`, et `adb shell` |
| APK arbitraire ? | **Oui** | `/app/upload` puis `/app/install` |
| Masquer le service d'accessibilité à l'app ? | **Oui** | `/phone/hideAccessibility` |

Conséquence directe : la couche geste peut viser **evdev sur `/dev/input`**, pas seulement
uiautomator2. C'était la question ouverte n°1, elle est tranchée.

## 2. Connexion ADB

Séquence exacte :

```bash
# 1. le téléphone doit être démarré (/phone/start)
# 2. activer ADB sur le profil
POST /open/v1/adb/setStatus   {"ids": ["..."], "open": true}
# 3. attendre ~3 s (opération asynchrone) puis lire les coordonnées
POST /open/v1/adb/getData     {"ids": ["..."]}
#    -> data.items[] = { id, ip, port, pwd, code }
# 4. se connecter et s'authentifier
adb connect <ip>:<port>
adb -s <ip>:<port> shell glogin <pwd>
```

`glogin` est une étape d'authentification propre à GeeLark, à rejouer à chaque nouvelle
connexion ADB. Toute la suite est de l'ADB standard : la documentation annonce « all Android
adb commands » (push/pull, install, screencap, screenrecord, input).

Point d'attention non résolu : la note v1.8.0 annonçait ADB pour Android 11 et 12 uniquement,
une source plus récente parle d'Android 9, 11, 12, 13, 14, 15. À revérifier au moment de choisir
`--mobile-type` à la création du profil.

## 3. API

- Base : `https://openapi.geelark.com` (`https://openapi.geelark.cn` pour la Chine)
- Tout est **POST + JSON**, en-tête `traceId` obligatoire (UUID v4)
- Auth : `Authorization: Bearer <token>` ou mode signature (`appId`, `ts`, `nonce`, `sign`)
- Réponse : `{ traceId, code, msg, data }`, `code == 0` = succès
- **Quotas : 200 requêtes/minute, 24 000/heure. Dépassement = blocage 2 heures.**
- Beaucoup d'endpoints acceptent jusqu'à 200 identifiants de téléphone par appel — à exploiter
  pour rester sous le quota quand on pilote des dizaines de comptes.
- Webhooks disponibles (`/webhook/set`) pour recevoir la fin des tâches sans polling.

CLI officiel : `npm install -g geelark-cli` (dépôt `GeeLark/geelark-cli`, écrit en Go).
Utile pour l'exploration manuelle ; le projet appellera l'API directement.

## 4. Endpoints qui nous concernent

Cycle de vie et coût
`/phone/addNew`, `/phone/clone`, `/phone/start`, `/phone/stop`, `/phone/status`, `/phone/delete`

Empreinte et cohérence
`/phone/brand/list` (marques de téléphone simulables), `/phone/detail/update`,
`/phone/serialNum/get`, `/phone/deviceId/get`, `/phone/gps/set`, `/phone/net/set`,
`/phone/netConfig/set`, `/proxy/add` + `/proxy/check`

Contrôle bas niveau
`/root/setStatus`, `/adb/setStatus`, `/adb/getData`, `/shell/execute`,
`/phone/hideAccessibility`, `/phone/screenShot` + `/phone/screenShot/result`

Fichiers
`/upload/getUrl`, `/phone/uploadFile` + `/phone/uploadFile/result`, `/app/upload`, `/app/install`

## 5. Le concurrent interne : la RPA GeeLark

GeeLark expose déjà `/rpa/task/instagramWarmup` (« Instagram_AI_account_warmup »), plus
`/rpa/task/instagramLogin`, `/rpa/task/instagramEdit`, `/rpa/task/instagramPubReels`,
`/rpa/task/instagramPubReelsImages`, `/rpa/task/instagramMessage`, et un moteur de flux
personnalisés (`/task/rpa/add`, `/task/flow/import`, `/task/flow/export`, `/task/flow/list`).

Vérifié le 2026-09-21 sur le dépôt officiel `GeeLark/geelark-openapi`. `instagramPubReels` publie un
reel à partir d'une à dix vidéos, `instagramPubReelsImages` à partir d'une à dix images. Toutes deux
demandent une légende, 2 200 caractères au plus, et une heure de publication, et savent reprendre le
son d'un reel de référence (`sameStyleUrl`). Aucune ne publie de story ni de story à la une, et aucune
ne choisit la musique dans les suggestions d'Instagram.

À décider explicitement : ce projet **remplace** cette RPA (contrôle total de la cinématique et
des distributions, ce que leur boîte noire ne donne pas) ou **la complète** (on leur laisse le
login et la publication, on ne réécrit que le warmup). Le login Instagram en particulier est la
partie la plus pénible et la plus risquée à réimplémenter.

Tranché pour la publication le 2026-09-21 : **notre exécuteur publie tout**, reels compris. Les
tâches `instagramPubReels` et `instagramPubReelsImages` ne sont pas retenues : elles tourneraient hors
de nos sessions, donc hors de nos règles de placement et du budget du jour, et ne savent ni publier une
story ni choisir une musique dans les suggestions.

## 6. Tarification — contrainte de conception, pas un détail

- Téléphone cloud : **0,007 $ la minute**, soit **0,42 $/heure**. Location mensuelle possible.
- Plan Free : 2 profils, 30 min offertes, **API non incluse**.
- Plan Base : jusqu'à 1 000 profils, **API et ADB inclus**. C'est le minimum viable pour ce projet.
- Plan Pro : jusqu'à 50 000 profils, création en masse, clonage, analytics.

Ordre de grandeur au tarif à la minute, en supposant 30 min d'activité par compte et par jour :

| Comptes | Heures/mois | Coût téléphones/mois |
|---|---|---|
| 10 | 150 | ~63 $ |
| 50 | 750 | ~315 $ |
| 200 | 3 000 | ~1 260 $ |

Trois conséquences sur le code, à traiter dès la conception et non après :

1. **Le temps d'allumage est facturé.** Le planificateur doit démarrer le téléphone juste avant
   la session et l'éteindre juste après. Toute latence inutile (attente d'un élément, dump XML
   trop fréquent) se paie en dollars.
2. **Le batch prime.** Grouper les comptes qui tournent dans la même fenêtre horaire réduit le
   nombre de démarrages, mais dégrade le réalisme si tous les comptes s'allument à la même
   seconde. Compromis à paramétrer, pas à câbler.
3. **Le mode simulation doit être gratuit.** On doit pouvoir échantillonner des milliers de
   sessions hors ligne pour valider un fichier de règles sans allumer un seul téléphone.

## 7. Ce qui reste à vérifier sur un vrai profil

Le script `outils/sonde_appareil.sh` répond à tout ça en une exécution :

- `su -c id` renvoie-t-il réellement uid=0 une fois `/root/setStatus` activé ?
- `/dev/input/eventX` est-il lisible et inscriptible, et `getevent -pl` expose-t-il un digitizer
  avec des bornes ABS crédibles (donc un vrai pilote tactile et pas un stub) ?
- combien de temps coûte un `uiautomator dump` sur un cloud phone (latence réseau incluse) ?
- l'architecture est-elle ARM ou x86 (`ro.product.cpu.abi`) ?
- quelles traces d'automatisation sont visibles avant même qu'on installe quoi que ce soit
  (paquets, services d'accessibilité actifs, ports ouverts) ?
