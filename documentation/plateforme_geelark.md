# Plateforme GeeLark — faits techniques vérifiés

Source : dépôts officiels `GeeLark/geelark-openapi` et `GeeLark/geelark-cli`, page de tarifs
geelark.com/pricing, note de version v1.8.0. Vérifié le 2026-09-04, revérifié le 2026-10-01 champ
par champ dans la documentation Markdown du dépôt, commit 4abb5516 : voir la section 8.
Tout ce qui n'est pas dans ce fichier n'est pas confirmé. Le fichier `docs/en/openapi.yaml` du même
dépôt est mal formé et contredit la documentation sur plusieurs chemins : il ne fait pas foi.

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
- Webhooks disponibles (`/callback/set`) pour recevoir la fin des tâches sans polling.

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

**Sondé le 2026-10-03** sur le profil Android 15 US, compte rendu dans
`mesures/sonde_2026-10-03.md`. En bref : `su -c id` rend uid 0 ; un seul nœud, `event0`, dont le
masque annonce un digitiseur multipoint, inscriptible par le groupe `input` dont le shell ADB est
membre, écriture non encore testée ; un dump coûte 2,6 s sur le lanceur ; ARM, `arm64-v8a` ;
aucun paquet d'automatisation ni service d'accessibilité visible. Les questions d'origine :

- `su -c id` renvoie-t-il réellement uid=0 une fois `/root/setStatus` activé ?
- `/dev/input/eventX` est-il lisible et inscriptible, et `getevent -pl` expose-t-il un digitizer
  avec des bornes ABS crédibles (donc un vrai pilote tactile et pas un stub) ?
- combien de temps coûte un `uiautomator dump` sur un cloud phone (latence réseau incluse) ?
- l'architecture est-elle ARM ou x86 (`ro.product.cpu.abi`) ?
- quelles traces d'automatisation sont visibles avant même qu'on installe quoi que ce soit
  (paquets, services d'accessibilité actifs, ports ouverts) ?

## 8. Formes vérifiées le 2026-10-01

Dix agents ont relu chaque page Markdown concernée et un second agent a tenté de réfuter chaque
champ. Ce qui suit est ce que `insta_sender/transport/client_geelark.py` implémente.

| Appel | Corps | Réponse `data` | À savoir |
|---|---|---|---|
| `/phone/start` | `{ids}` (200 max) | `totalAmount, successAmount, failAmount, successDetails[{id, url, chargingMethod}], failDetails[{code, id, msg}]` | asynchrone : attendre `status == 0` par `/phone/status`. Allumage en 36 s le 2026-10-03. Sur un téléphone **déjà allumé** : un succès ordinaire, `chargingMethod` vide, **observé le 2026-10-03** ; la doc ne le disait pas. Le client tolère encore 43009 et 43010, codes de `/phone/delete`, par prudence |
| `/phone/stop` | `{ids}` (200 max) | `totalAmount, successAmount, failAmount, failDetails[{code, id, msg}]`, **sans `successDetails`** dans la réponse réelle du 2026-10-03, bien que l'exemple officiel en montre un | le client lit les réussites en complément des échecs. Sur un téléphone **déjà éteint** : un succès, pas 42002 (observé le 2026-10-03). Statut `ETEINT` lu 0,2 s après. 42001 téléphone inconnu (documenté) |
| `/phone/status` | `{ids}` (**100** max) | `successDetails[{id, serialName, status}]` | 0 démarré, 1 en démarrage, 2 éteint, 3 expiré. Pendant l'allumage, le téléphone est un temps **absent** de `successDetails` comme de `failDetails` (observé le 2026-10-03) |
| `/phone/list` | `{page, pageSize, ids, openStatus...}` | `items[{id, serialName, status, equipmentInfo{osVersion, countryName...}}]` | seul appel de lecture qui expose la version d'Android et le pays ; sans `ids`, le client lit toutes les pages jusqu'à `total` (cent au plus par page) |
| `/root/setStatus` | `{ids, open}` | `items[{code, msg, id}]` | téléphone démarré d'abord ; Android 12 à 16 ; 43016 pas de root |
| `/adb/setStatus` | `{ids, open}` (200 max) | aucune | téléphone démarré d'abord ; **asynchrone** selon la doc chinoise ; le 2026-10-03, coordonnées prêtes dès la première lecture, 0,3 s après ; `adb connect` + `glogin` en 1,7 s |
| `/adb/getData` | `{ids}` (200 max) | `items[{code, id, ip, pwd, port}]` | `port` est une **chaîne** ; codes par item, enveloppe code 0 : 42001 inconnu, 42002 pas en marche, 49001 ADB pas ouvert, 49002 modèle sans ADB. 42002 et 49001 vus sur le vrai compte le 2026-10-02, sur deux téléphones éteints. 42001 et 49002 sont définitifs : le client cesse d'attendre |
| `/shell/execute` | `{id, cmd}` | `{status: bool, output}` | un seul id ; Android 10 et 12 à 15 ; 50001 modèle sans shell. S'exécute **en root**, 1,3 s par commande contre 0,3 s par ADB (2026-10-03) |
| `/phone/screenShot` puis `/phone/screenShot/result` | `{id}` puis `{taskId}` | `{taskId}` puis `{status, downloadLink}` | statut 0 échec, 1 en cours, 2 réussi, 3 échoué ; résultat disponible 30 min |
| `/upload/getUrl` | `{fileType}` | `{uploadUrl, resourceUrl}` | PUT du binaire sur `uploadUrl`, valable 30 min, fichier gardé 3 jours ; types jpg, png, mp4, apk... |
| `/phone/uploadFile` puis `/phone/uploadFile/result` | `{id, fileUrl}` puis `{taskId}` | `{taskId}` puis `{status}` | le fichier arrive dans `Downloads` ; résultat disponible une heure |
| `/rpa/task/instagramLogin` | `{id, scheduleAt (secondes), account, password, name?, remark?}` | `{taskId}` | **aucun champ de double authentification** ; le téléphone ne doit pas exécuter autre chose (20002) |
| `/task/query` | `{ids}` (100 max) | `items[{id, status, failCode, failDesc, cost...}]` | statut 1 attente, 2 en cours, 3 terminée, 4 échouée, 7 annulée |
| `/task/detail` | `{id}` | journal d'exécution, captures de fin | pour comprendre un login refusé |
| `/task/cancel`, `/task/restart` | `{ids}` | `failDetails` seulement | **une tâche créée par API n'est jamais relancée automatiquement** ; cinq relances au plus |
| `/callback/set`, `/callback/get` | `{url}` | `{url}` | une seule URL par compte ; type 6 = fin de tâche `{type, taskId, result}` ; sans URL, la doc annonce 51001, le vrai compte a rendu code 0 et `url` vide le 2026-10-02 : le client traite les deux comme « aucune URL » |

Transverse : tout est POST et JSON ; `traceId` en UUID v4 dans les deux modes ; mode jeton
`Authorization: Bearer <jeton>` ; mode clé `appId`, `ts` en millisecondes, `nonce` = six premiers
caractères du `traceId`, `sign` = SHA-256 hexadécimal majuscule de `appId + traceId + ts + nonce +
clé`, vecteur officiel reproduit dans `tests/test_client_geelark.py`. Limite **par API** de 200 par
minute et 24 000 par heure ; 40007 et 40017 se retentent la minute suivante, 40014 bloque deux heures.
**47002 est ambigu** : la page générique des requêtes en fait un verrou de deux heures, la page de
`/phone/start` « Cloud phone resources are insufficient » et la table des codes « All devices are in
use ». Le client ne le retente pas et ne le traite pas non plus comme un blocage du compte. Le code
HTTP est 200 même en erreur : seul le `code` de l'enveloppe fait foi.

Deux bornes oubliées dans le tableau : `/phone/list` accepte cent `ids` au plus, et `/phone/stop`
répond 42001 « Cloud phone does not exist » pour un identifiant inconnu, ce qui veut dire, pour
nous, rien à éteindre.
