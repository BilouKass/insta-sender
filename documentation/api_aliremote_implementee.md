# L'API ALI Remote implémentée dans insta-sender

Écrite le 2026-11-30 à partir du code de `main` au commit `b0ac7b9`. Elle décrit **exactement** ce
que l'application appelle chez ALI Remote, comment, et ce qu'elle laisse de côté. La référence
d'ALI elle-même est `documentation/reference/aliremoteapiv1.json` (OpenAPI) et la documentation en
ligne d'ALI (`read_docs` du MCP, chemin `api`). Les faits mesurés sur le parc sont dans
`sonde_aliremote.md` et `plateforme_aliremote.md`.

En une phrase : l'application recode **20 routes** de l'API ALI v1 (16 au départ, plus le retrait
et la liste des médias, puis la lecture du suivi Instagram, le 2026-11-30). Presque toutes servent
la conduite d'un téléphone pendant une session (le voir, le toucher, le prendre et le rendre,
compter ce qu'il coûte) ; les deux dernières lisent les stats que le suivi d'ALI relève. Tout ce
qui relève de l'administration de l'agence reste chez ALI.

---

## 1. Où vit le code

| Fichier | Rôle |
|---|---|
| `insta_sender/transport/aliremote/__init__.py` | `depuis_options(...)` : construit la plateforme à partir de la clé, de l'URL, du plafond, du live et de la cadence du flux. |
| `insta_sender/transport/aliremote/client.py` | `ClientAli` : HTTP, clé en en-tête, traduction des erreurs, reprises sûres, idempotence, dépôt vers le stockage. |
| `insta_sender/transport/aliremote/appareil.py` | `PlateformeAli` (le parc) et `AppareilAli` (un iPhone) : le contrat `Plateforme` / `Appareil` du projet. |
| `insta_sender/transport/aliremote/traduction.py` | Fonctions pures : nos primitives vers le corps de `POST /actions`, la réponse vers un `Accuse`. |
| `insta_sender/transport/aliremote/flux.py` | `FluxAli` : le WebSocket d'images `GET /devices/{id}/stream`. |
| `insta_sender/transport/aliremote/live.py` | `CanalLiveAli` : la session live et son WebSocket de contrôle. |
| `insta_sender/transport/aliremote/instagram.py` | `SuiviInstagram` : les stats des comptes que le suivi Instagram d'ALI lit chaque jour (2026-11-30). Il satisfait le contrat `SuiviComptes` (`transport/suivi.py`, 2026-12-09), rendu par `Plateforme.suivi_instagram()`. |
| `insta_sender/transport/profils.py` | `CAPACITES_ALIREMOTE` et `MODELE_COUT_ALIREMOTE` : ce que sait faire un iPhone ALI et ce qu'il coûte. |
| `insta_sender/transport/erreurs.py` | Les erreurs du projet, à code stable, vers lesquelles les codes ALI sont traduits. |
| `insta_sender/interface/appareils.py` | `plateforme_depuis(parametres)` : la racine de composition qui lit `.env` et ouvre la plateforme. |
| `tests/aliremote_simule.py` | Un faux serveur ALI (REST et WebSockets) pour les tests sans réseau. |
| `tests/test_aliremote.py`, `test_aliremote_fiabilite.py`, `test_aliremote_reel.py` | Tests du contrat, des pannes réseau, et un test réel sous garde. |

Le transport ne lit jamais la configuration lui-même : c'est `plateforme_depuis` qui lit
`Parametres` et passe les valeurs à `depuis_options`.

---

## 2. Configuration

Lue dans `.env` par `insta_sender/configuration/parametres.py` :

| Paramètre | Variable | Défaut | Effet |
|---|---|---|---|
| `plateforme` | `INSTA_PLATEFORME` | `rejeu` | `aliremote` pour parler au vrai parc ; `rejeu` ne touche aucun téléphone. |
| `aliremote_cle` | `INSTA_ALIREMOTE_CLE` ou `ALIREMOTE_APIKEY` | aucune | Clé `ali_live_<id>_<secret>`. Sans clé, `AccesRefuse` avant tout appel. **Jamais affichée ni commitée.** |
| `aliremote_url` | `INSTA_ALIREMOTE_URL` | `https://api.aliremote.com/api/v1` | Base de l'API ; les tests y branchent le faux serveur. |
| `aliremote_plafond_credits` | `INSTA_ALIREMOTE_PLAFOND_CREDITS` | `300` | Plafond de dépense d'une session (voir 5.2). |
| `aliremote_appareil` | `INSTA_ALIREMOTE_APPAREIL` | aucun | Le seul téléphone que les tests réels ont le droit de toucher. |

`uv run insta parametres` liste et écrit ces valeurs.

---

## 3. Les routes appelées

Toutes relatives à `https://api.aliremote.com/api/v1`, avec `Authorization: Bearer <clé>`.

| # | Méthode et route | Appelée par | Quand | Coût compté localement |
|---|---|---|---|---|
| 1 | `GET /devices?limit=200&cursor=…` | `PlateformeAli.lister_appareils` | `insta appareil lister`, choix d'un téléphone | — (lecture via `lire`, non débitée) |
| 2 | `GET /devices/{id}` | `AppareilAli.__init__`, `AppareilAli.etat` | Ouverture d'un appareil (taille d'écran, `public_id`), lecture d'état | 1 (requête) |
| 3 | `GET /devices/{id}/control-session` | `AppareilAli.etat` | Qui tient le téléphone | 1 |
| 4 | `POST /devices/{id}/control-session` | `AppareilAli.ouvrir` | Début de session, `{"label": <étiquette ≤ 64>}` | 1 |
| 5 | `DELETE /devices/{id}/control-session` | `AppareilAli.fermer` | Fin de session, même en échec | — |
| 6 | `GET /devices/{id}/snapshot` | `AppareilAli.capture` | Chaque lecture d'écran hors flux | 10 |
| 7 | `POST /devices/{id}/actions` | `AppareilAli.executer` | Chaque geste ou touche | 2 |
| 8 | `GET /devices/{id}/stream?fps=N` (WSS) | `FluxAli` | Perception sur flux, page live de l'API web | 20 par minute entamée |
| 9 | `POST /devices/{id}/live` | *(mis de côté le 2026-12-10, `archive/temps_reel/`)* | Plus jamais | 20 (première minute) |
| 10 | `POST /devices/{id}/live/{session_id}/renew` | fil de `CanalLiveAli` | Avant chaque `renew_after` | 1 + 10 |
| 11 | `DELETE /devices/{id}/live/{session_id}` | `CanalLiveAli.fermer` | Fin du canal | — |
| 12 | `POST /devices/{id}/media` | `AppareilAli.envoyer_media` | Réserver un envoi de fichier | 50 |
| 13 | `POST /devices/{id}/media/{asset_id}/complete` | `AppareilAli.envoyer_media` | Après le dépôt du fichier | 1 |
| 14 | `GET /devices/{id}/media/{asset_id}` | `AppareilAli.envoyer_media` | Attente de la livraison, toutes les 5 s | 1 par lecture |
| 15 | `GET /usage` | `AppareilAli.consommation`, `AppareilAli.consommation_agence`, `PlateformeAli.modele_cout` | Crédits réels du jour du téléphone et de toute l'agence (`agency_credits_used`, `included_credits`, 2026-12-01), grille de prix | — (gratuit chez ALI) |
| 16 | `PUT <upload_url signée>` | `ClientAli.deposer` | Dépôt du fichier au stockage, **sans** la clé | — |
| 17 | `DELETE /devices/{id}/media/{asset_id}` | `AppareilAli.retirer_media` | Retirer un média de la galerie, puis sonder `GET …/{asset_id}` jusqu'à `removed` (2026-11-30) | 1 + 1 par lecture |
| 18 | `GET /devices/{id}/media?limit=60&cursor=…` | `AppareilAli.lister_medias` | Ce que nous avons déposé sur le téléphone, et où en est chaque livraison (2026-11-30) | 1 par page |
| 19 | `GET /instagram/accounts?window=…` | `SuiviInstagram.comptes` | Les comptes suivis : abonnés et leur variation, vues, posts, dernière lecture (2026-11-30) | — (lecture du suivi) |
| 20 | `GET /instagram/posts?window=…&sort=…&limit=…&account_id=…` | `SuiviInstagram.publications` | Les posts et reels suivis, avec vues, likes, commentaires (2026-11-30) | — (lecture du suivi) |

La route 16 n'est pas une route ALI à proprement parler : c'est l'URL de stockage signée rendue
par la route 12.

---

## 4. Le détail de chaque bloc

### 4.1 Le parc et un téléphone

- **Lister** (`GET /devices`) : pagination par `next_cursor`, 200 par page. Chaque entrée devient
  une `DescriptionAppareil` : `public_id`, `name` (ou le `public_id`), `status == "online"`,
  `casting`, `ios_version`.
- **Ouvrir un appareil** (`GET /devices/{id}`) : accepte le `public_id` ou l'autocollant
  (`inventory_id`), retient le `public_id` rendu, et règle la taille de capture sur `screen.width`
  et `screen.height` s'ils sont présents (750 × 1334 sur le 1953).
- **État** (`etat()`) : deux lectures, `GET /devices/{id}` puis
  `GET /devices/{id}/control-session`. `yours: true` donne `Controle.NOUS` ; sinon `held_by`
  vaut `free` → `LIBRE`, `person` → `PERSONNE`, `automation` → `AUTOMATE` (valeur inconnue :
  `AUTOMATE`, par prudence).

### 4.2 La session de contrôle

- `ouvrir(etiquette)` déclare la session (`POST control-session`, `label` tronqué à 64 caractères)
  pour que l'équipe voie qui tient le téléphone. Une personne qui prend la main fait répondre
  `device_in_use` à l'appel suivant, traduit en `ControleRepris` : l'exécutant s'arrête.
- `fermer()` ferme dans l'ordre le flux, le canal live, puis rend le téléphone
  (`DELETE control-session`). Le `DELETE` est repris après 2, 5 puis 10 s si le réseau manque
  (cas d'un réveil de veille, vu le 2026-11-12). `fermer` ne lève jamais : un échec est
  journalisé (`aliremote.liberation_echouee`), car un téléphone que l'on croit rendu et qui reste
  tenu se verrait plus tard, loin de sa cause.

### 4.3 La capture

`GET /devices/{id}/snapshot` rend un JPEG brut. Il devient une `Capture(octets, largeur, hauteur,
horodatage)`. 10 crédits, 2 par seconde au plus chez ALI.

### 4.4 Les actions (`POST /devices/{id}/actions`)

Chaque action est d'abord vérifiée contre `CAPACITES_ALIREMOTE` (`PrimitiveNonSupportee` levée
**avant** tout appel réseau), traduite par `traduction.vers_action`, puis envoyée avec une
`Idempotency-Key` neuve.

| Primitive du projet | JSON de la CLI (`insta appareil action`) | Corps envoyé à ALI |
|---|---|---|
| `Tap(x, y)` | `{"type":"tap","x":…,"y":…}` | `{"type":"tap","x","y"}` |
| `Tap(x, y, appui_ms)` | — | refusé : ALI ne règle pas la durée d'un tap |
| `AppuiLong(x, y, appui_ms)` | `{"type":"appui_long",…}` | `{"type":"long_press","x","y","hold_ms"}` (0 à 10 000 ms) |
| `Balayage(x1, y1, x2, y2)` | `{"type":"balayage",…}` | `{"type":"swipe","x1","y1","x2","y2","precise":true}` |
| `Chemin(points)` | — | refusé : ALI n'a pas d'action de chemin |
| `Defilement(x, y, dy)` | `{"type":"defilement",…}` | `{"type":"scroll","x","y","dy","precise":true}` |
| `Texte(texte)` | `{"type":"texte",…}` | `{"type":"text","text"}` (4 096 caractères au plus) |
| `Touche(nom)` | `{"type":"touche","nom":…}` | `{"type":"press","name"}` avec `accueil`→`home`, `multitache`→`appswitcher`, `verrouillage`→`lock`, `entree`→`enter`, `effacer`→`backspace` |
| `OuvrirApplication("instagram")` | — (pas exposé) | `{"type":"app_launch","url":"instagram://"}` ; toute autre application est refusée |
| `FermerApplication()` | `{"type":"fermer_application"}` | `{"type":"app_close"}` |
| `Recentrer()` | `{"type":"recentrer"}` | `{"type":"calibrate"}` |

Deux choix délibérés :

- **`precise: true` sur tout balayage et défilement.** La variation « main » d'ALI est une gigue
  uniforme de 5 à 15 % commune à tout le parc, donc une signature de flotte. La variation est la
  nôtre, tirée par compte dans l'étage `geste`.
- **`app_launch` n'est jamais utilisé par l'exécutant réel.** Il passe par l'application d'aide
  « ALI Remote », qu'Instagram verrait comme application source. Les capacités le déclarent dans
  `signaux_a_eviter` : Instagram s'ouvre par un tap sur son icône de l'écran d'accueil.

**L'accusé** (`traduction.accuse_depuis`) :

- `confirme` vaut `device_ack is True`, et **faux sur toute réponse 202**, quoi que dise le corps
  (boîtier en mise à jour, issue inconnue). Un corps illisible (portail captif en HTML) vaut aussi
  non confirmé.
- `effet_observe` reprend `effect_observed` (toujours `false` sur un geste chez ALI : seule une
  capture dit si l'écran a bougé).
- Le reste du corps est gardé dans `donnees`.

### 4.5 Le flux d'images (`WSS /devices/{id}/stream`)

- Connexion `wss://…/devices/{id}/stream?fps=N`, N de 1 à 5 (2 par défaut ; la minute coûte le
  même prix à 2 ou à 5), clé en en-tête de la poignée de main.
- Le serveur envoie une trame `ready` (avec la taille de l'écran, reprise si elle change), puis
  une image JPEG par message binaire. Un fil de lecture garde **la dernière** image et renvoie
  `{"type":"ack"}` après chacune, pour que le boîtier cadence au rythme réel.
- `ouvrir()` attend la première image 10 s au plus.
- Une trame `closing` avec `reconnect: true` (plafond de durée côté serveur) ou une coupure
  déclenche une reconnexion, trois tentatives espacées au plus. Au-delà, le flux est perdu et
  `derniere_trame()` lève `DiffusionCoupee` plutôt que de servir une image périmée.
- `fermer()` débite les minutes entamées (au moins une).
- Utilisé par `perception/perception.py` et par la page live de l'API web
  (`interface/appareils.py`).

### 4.6 Le canal live (`POST /devices/{id}/live`) : mis de côté

**Mis de côté le 2026-12-10** sur décision de Baptiste, après la sonde de la section 8 : le code
(`CanalLiveAli`) est dans `archive/temps_reel/transport/live.py`, hors du paquet, et plus rien ne
l'ouvre. Ce qui suit décrit ce qu'il faisait, pour mémoire.

- `POST /devices/{id}/live` avec `{"control": true, "label": …}`. Si la réponse n'a pas
  `control` ou `control_url`, quelqu'un tient le téléphone : la session est supprimée et
  `ControleRepris` est levée (avec `control_holder.name`).
- Sinon : socket vers `control_url`, message `{"type":"auth","token":…}`, puis des messages
  `{"type":"mouse","device_id":<device_ref>,"data":{"x","y","buttons":1|0}}` (1 = appuyé,
  0 = relevé). Cadence que l'on s'autorise : 30 Hz (`CADENCE_LIVE_HZ`, non publiée par ALI).
- Le jeton vit 60 s : un fil appelle `POST …/live/{session_id}/renew` à `renew_after` et renvoie
  `auth` avec le nouveau jeton. Si `control_url` change (téléphone passé sur un autre boîtier),
  nouvelle socket.
- Deux pertes distinctes : `ControleRepris` (quelqu'un a pris la main : s'arrêter) et
  `CanalPerdu` (la connexion a lâché : retomber sur le REST).
- Un refus `live_unavailable` ou `limit_reached` à l'ouverture n'est pas une erreur : l'appareil
  retombe sur le pilote REST sans bruit.
- Ouvert, il passe `capacites.pointeur_hz` à 30 ; l'étage `geste` (`geste/pilotes.py`) l'utilise
  alors via `pointeur_temps_reel()`.

### 4.7 L'envoi de média

`envoyer_media(chemin)` :

1. `POST /devices/{id}/media` avec `{"filename","mime","size_bytes"}` (idempotent) → `asset_id`
   et `upload_url` signée ;
2. `PUT upload_url` avec le fichier, sans la clé ;
3. `POST /devices/{id}/media/{asset_id}/complete` ;
4. `GET /devices/{id}/media/{asset_id}` toutes les 5 s jusqu'à `status == "delivered"` (rend un
   `MediaEnvoye`) ou 300 s (`AppareilSansReponse`). Un `failed` n'est cru qu'après
   `grace_echec_s` (90 s) de suite : ALI dit revérifier lui-même et qu'un envoi en échec a pu
   arriver. L'erreur porte alors la référence, pour retirer un fichier arrivé quand même.

**Retrait** (`retirer_media`, 2026-11-30) : `DELETE` idempotent, puis lecture jusqu'à `removed`.
`404 not_found` vaut « déjà parti ». Un retrait non confirmé revient `delivered` avec une erreur,
ou `failed` : `ErreurPlateforme`, le fichier est tenu pour présent. Rien au bout de 300 s :
`AppareilSansReponse`. Le **premier** retrait sur un téléphone attend que quelqu'un réponde, sur
l'iPhone, à la fenêtre d'iOS « Allow "ALI Remote relay26" to delete 1 photo? » (Cancel, Delete,
**Delete Always**) ; tant que ce n'est pas fait, la livraison revient `delivered` avec
`error_code: approval_needed_on_phone`. **Sur le 1953, « Delete Always » a été accepté le
2026-11-30** (avec l'accord de Baptiste) : les retraits passent désormais seuls.

**Liste** (`lister_medias`) : chaque élément réel est `{"asset": {…}, "delivery": {"asset_id",
"status", "error", "error_code", …}}`, et non une `MediaDelivery` à plat comme le laisse lire la
documentation. Un média retiré disparaît de la liste.

**Ce qu'on a appris sur le 1953 le 2026-11-30** :

- Un envoi prend environ 13 s, livré dans « Recents » en tête de galerie.
- **Renvoyer un fichier identique à un fichier déjà envoyé puis retiré échoue** : `failed`, « we
  could not confirm the result on the phone yet », et cela dure (trois essais). Un fichier au
  contenu neuf passe du premier coup. Chaque média publié doit donc être unique : c'est déjà le
  cas des sources du client, et la moulinette le garantira pour leurs variantes.

Appelants : `insta appareil media lister|envoyer|retirer` et `outils/essai_publication.py`.

### 4.8 Les stats Instagram (`transport/aliremote/instagram.py`)

ALI suit lui-même les comptes Instagram de nos téléphones : une lecture par jour à l'heure de
l'agence (`GET /instagram/settings`), plus souvent pour les comptes actifs. On ne fait que lire ce
suivi, portée `instagram.read` ; aucune capture, aucun geste. Lire ces chiffres à l'écran
demanderait de lire du texte, captures payantes en plus.

- `comptes(fenetre)` : `GET /instagram/accounts` rend `CompteSuivi` (pseudo, statut `pending` /
  `active` / `unavailable`, abonnés, variation sur la fenêtre, posts, vues, nouvelles vues,
  `public_id` du téléphone, dernière lecture).
- `publications(compte, fenetre, tri, limite)` : `GET /instagram/posts` rend `PublicationSuivie`
  (genre `post` / `reel`, URL, légende, date, vues, likes, commentaires, nouvelles vues) et
  `truncated`. Fenêtres `24h`, `7d`, `30d`, `90d`, `all` ; tris `newest`, `views`, `new_views`,
  `engagement` ; 200 au plus. Une valeur hors de ces listes est refusée avant tout appel.
- Relevé du 2026-11-30 : `avacamroll7` (le 1953) est suivi, `active`, 254 abonnés, 7 posts
  suivis (des reels), relu le 28.
- Lecture seule : suivre un compte (`POST /instagram/accounts`), couper le suivi ou changer ses
  réglages modifient la configuration de l'agence et se font dans le tableau de bord d'ALI.

Appelants : `insta stats comptes [--fenetre 7d]` et `insta stats publications [--pseudo …]
[--tri …] [--limite …]`, qui ont besoin de la clé ALI quelle que soit `INSTA_PLATEFORME`.

### 4.9 Les crédits

- `consommation()` lit `GET /usage` (gratuit) et additionne les `credits` de chaque poste du
  téléphone dans `devices[<public_id>]` ; rend aussi `resets_at`. Sert à `insta appareil etat` et
  au plafond de l'organisateur (`interface/operations/organisation.py`).
- `PlateformeAli.modele_cout` lit la grille `price` de `GET /usage` (`requests`, `actions`,
  `snapshots`, `uploads`, `stream_minutes`) et la retient. Sur une panne passagère
  (`PlateformeInjoignable`, `LimiteDebit`), il sert le profil de référence **sans le retenir**,
  pour relire les vrais prix au prochain appel ; une clé refusée, elle, remonte.

---

## 5. Comportements transverses du client

### 5.1 Erreurs, reprises, idempotence (`client.py`)

- La clé n'est **jamais** dans l'URL (qui finit dans les journaux), seulement en en-tête.
- Seul un 2xx est un succès. Un échec est lu comme un document RFC 7807 (`code`, `detail`) et
  traduit :

| Code ALI | Erreur du projet | Code du projet |
|---|---|---|
| `device_offline`, `device_unprovisioned`, `device_blocked` | `AppareilHorsLigne` | `appareil.hors_ligne` |
| `device_in_use` | `ControleRepris` | `appareil.controle_repris` |
| `rate_limited` | `LimiteDebit` | `plateforme.limite_debit` |
| `quota_exceeded`, `credits_exhausted` | `ForfaitEpuise` | `plateforme.forfait_epuise` |
| `unauthorized`, `forbidden`, `scope_required`, `key_unscoped`, `key_orphaned`, `agency_disabled` | `AccesRefuse` | `plateforme.acces_refuse` |
| `device_not_found` | `AppareilInconnu` | `appareil.inconnu` |
| `invalid_action` | `PrimitiveNonSupportee` | `primitive.non_supportee` |
| `kernel_timeout`, `device_not_provisioned_for_action` | `AppareilSansReponse` | `appareil.sans_reponse` |
| tout autre code, en 5xx | `PlateformeInjoignable` | `plateforme.injoignable` |
| tout autre code, hors 5xx | `ErreurPlateforme` | `plateforme.erreur` |

  Le message de chaque erreur garde le `X-Request-Id` (ce que demande le support d'ALI), le
  `Retry-After` va dans `reessayer_dans_s`, le code d'origine dans `code_plateforme`.
- **Reprises sûres** : `rate_limited` et `kernel_timeout` (ALI garantit que rien n'est parti au
  téléphone) sont repris **une fois**, après le `Retry-After` s'il ne dépasse pas 60 s.
- **`device_not_provisioned_for_action` n'est jamais repris** par le client : ALI demande une
  seule nouvelle tentative une minute plus tard, c'est une décision de l'exécutant.
- **Coupure réseau** (aucune réponse) : reprise une fois sur une lecture ou un appel idempotent,
  avec la même `Idempotency-Key` (ALI rejoue alors la première réponse sans retoucher le
  téléphone). Sinon `PlateformeInjoignable` avec `effet_incertain=True` si la requête modifiait :
  l'appelant doit relire l'écran avant de rejouer.
- Délai par appel : 40 s (120 s pour le dépôt au stockage).

### 5.2 Le plafond de session (`appareil.py`)

Le forfait inclus est partagé par toute l'agence, et le plafond d'ALI (35 000 crédits par
téléphone et par clé) est trop haut pour protéger d'un test qui boucle. `AppareilAli` tient donc
sa propre estimation (`estimation`) avec `MODELE_COUT_ALIREMOTE` ou la grille lue dans `/usage`,
et **refuse avant l'envoi** toute opération qui ferait dépasser `plafond_credits`
(`ForfaitEpuise`, « rien n'a été envoyé »). Coûts de référence : requête 1, action 2, capture 10,
envoi 50, minute de flux 20 ; 6 000 crédits inclus par téléphone et par jour, plus 2 500 par
agence ; 27 $ les 60 000 au-delà.

L'organisateur (`insta organiser`) ajoute sa propre butée au-dessus : plafond + 100, pour toujours
pouvoir fermer Instagram.

---

## 6. Ce que le profil ALI déclare (`CAPACITES_ALIREMOTE`)

- Capture 750 × 1334 par défaut (relue sur l'appareil).
- Pas de chemin (`chemin_max_points=0`) : `swipe` marche en 8 pas et 0,33 s, rythme non
  réglable (`duree_balayage_fixe_ms=330`).
- Pas de pointeur temps réel tant que le live n'est pas ouvert (`pointeur_hz=0`, 30 une fois
  ouvert).
- Tap sans durée réglable ; appui long de 0 à 10 000 ms ; défilement oui ; texte 4 096 caractères.
- Application ouvrable : `instagram` seulement ; fermeture d'application oui.
- `variation_serveur=True` (ALI sait varier, on la coupe par `precise`).
- Artefacts à masquer en perception : le curseur gris (~40 px, transitoire) et le bouton
  AssistiveTouch.
- Signal à éviter : `ouverture_par_application_tierce`.

---

## 7. Ce qui n'est pas implémenté

La documentation d'ALI compte plusieurs centaines de routes. Ne sont pas appelées :

| Bloc ALI | Routes | Pourquoi / quand y venir |
|---|---|---|
| Autres actions de `POST /actions` | `drag`, `hold_drag`, `swipe_direction`, `open_url`, `recast`, `clipboard_get/set`, `wifi`, `cellular`, `airplane`, `torch`, `brightness`, `device_ip` | Inutiles ou interdites (aucun réglage système du téléphone ; `open_url` passe par l'application d'aide). `recast` (relancer une diffusion coupée) serait utile pour `DiffusionCoupee`. |
| Touches de `press` | `screenshot`, `keyboard`, `controlcenter`, `notifications`, `volumeup/down`, `mute`, `tab`, flèches | Non nommées dans `NomTouche`. |
| Option `times` de `press` | — | Une touche par requête. |
| Reprise de contrôle | `POST /devices/{id}/control-session/takeover` | Volontairement absent : on ne prend pas la main à une personne. |
| Fiche du téléphone | `PATCH /devices/{id}`, valeurs gardées `GET/PUT/DELETE /devices/{id}/values…` | Pas besoin. |
| Rotation d'IP | `POST/GET /devices/{id}/ip-rotation` (avec `fraud_score`) | Question du proxy encore ouverte côté client. |
| Automatisations | `/automations…`, `/automation-blocks`, `/automation-runs…`, `/automation-catalogue…` | Nécessaires pour plusieurs comptes par téléphone (`warmup_switch_account`, PASSATION 7.3) ; en créer une demande l'accord de Baptiste. |
| Warm-ups ALI | `/warmups…` | Concurrent de notre moteur. |
| Coffre média de l'agence | `/media…`, dossiers, tags, `push`, `reconcile` | Le chantier publication (7.2) pourra y venir ; on n'utilise que l'envoi direct à un téléphone. |
| Galerie des « special phones » | `/devices/{id}/gallery…`, `/gallery/…` | Le 1953 n'est pas un special phone. |
| Special phones et Oopsie | `/devices/{id}/special/…`, `/devices/{id}/oopsie/…` (~150 routes : apps, tweaks, identités, conteneurs, GPS, trousseau…) | Sans objet sur notre parc, et hors des consignes (aucun réglage système). |
| Suivi Instagram, le reste | `POST/PATCH/DELETE /instagram/accounts…`, `/instagram/overview`, `/instagram/posts/{id}/history`, `/instagram/settings` | La lecture des comptes et des posts est branchée (4.8) ; changer le suivi touche la configuration de l'agence, l'historique d'un post et la vue d'ensemble attendent un besoin. |
| Administration du téléphone | `sim-recharge`, `face-verification`, `replacement` | Hors du rôle de l'application. |
| Agence | `/groups`, `/analytics/…`, `/members…`, `/roles`, `/invitations…`, `/agency`, `/events`, `/support/tickets…` | Hors du rôle de l'application. |
| Documentation | `/docs…` | Lue par le MCP, pas par le code. |

---

## 8. Écarts et points à surveiller

- **Le live est mis de côté** (2026-12-10, `archive/temps_reel/`), avec l'option `temps_reel` de la
  plateforme et le paramètre `INSTA_ALIREMOTE_LIVE`, après la sonde ci-dessous.
- **Sonde du live sur le 1953, le 2026-12-10** (dans Photos, sans Instagram) :
  - le canal s'ouvre en 0,67 s, sans `live_unavailable`. Le pointeur prend 30 positions par seconde,
    et le curseur gris reste visible sur les captures (corrigé le 2026-12-11) ;
  - **un glissé lent est fidèle.** Un arc de 400 px en 0,8 s (21 positions, profil à jerk
    minimal) fait défiler la grille d'environ 380 px. L'écart correspond à la petite distance
    qu'iOS laisse au doigt avant de faire défiler. L'arc inverse la ramène à 36 px de la position
    de départ ;
  - **un lancer ne passe pas.** 200 px en 0,15 s, levé en pleine vitesse : la grille ne bouge que
    de 37 px, sans aucun élan. Le pointeur **voyage** vers chaque position à sa propre vitesse,
    il ne saute pas : le relâché envoyé juste après la dernière position arrive avant lui, et le
    dernier saut de 143 px est perdu. Les balayages qui doivent se lever en mouvement (Reels
    suivant, défilement rapide du fil) ne se reproduisent donc pas sur ce canal à 30 Hz. Il
    reste à mesurer la vitesse propre du pointeur, et l'effet d'une cadence plus haute.
- **Envoi et retrait de média** : joués sur le 1953 le 2026-11-30 (voir 4.7), par la ligne de
  commande et l'essai de publication ; pas encore par les journées de l'organisateur.
- **Paramètres obsolètes de `swipe`.** ALI annonce le refus prochain de `duration_ms`, `span`,
  `steps`, `step_ms`, `stepping`, `step_sleep`, `brake` : le code ne les envoie pas, rien à faire.
- **`scroll` marche en 16 pas** (un peu plus d'une demi-seconde) selon la documentation actuelle
  d'ALI, et non en 8 pas comme `swipe` ; `duree_balayage_fixe_ms=330` ne vaut que pour `swipe`.
- **`app_close` ferme ce qui est au premier plan** : ne jamais l'envoyer depuis l'écran d'accueil
  (consigne de Baptiste). ALI le refuse en `command_rejected` si l'application est restée devant :
  ce n'est pas une invitation à le renvoyer.
- **`device_not_provisioned_for_action`** veut dire « l'aide sur le téléphone n'a pas répondu »,
  pas un problème de droits : une seule nouvelle tentative, une minute plus tard.
