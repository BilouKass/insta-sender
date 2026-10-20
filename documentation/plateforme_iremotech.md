# Plateforme iRemotech — faits vérifiés et comparaison avec GeeLark

Recherche du 2026-10-07. Sources : site iremotech.com (pages rendues en JavaScript, lues dans un
navigateur), documentation développeur docs.iremotech.com (guide API, `openapi.yaml`, journal des
changements, guide des automatisations, page des jetons), FAQ, conditions d'utilisation, billets de
blog de l'éditeur, communiqués de lancement, et deux comparatifs tiers (TechBullion, page concurrente
Multilogin). Aucun essai réel, aucun avis client indépendant trouvé. Tout ce qui vient de l'éditeur est
une affirmation commerciale tant qu'une sonde ne l'a pas mesuré.

## 1. Ce que c'est

Des **vrais iPhones physiques**, en rack dans des centres de données en Espagne, **dédiés** à un client
(jamais partagés), loués au mois, et pilotés à distance depuis un navigateur ou une API. Pas
d'Android, pas d'émulateur, pas de machine virtuelle. iOS uniquement.

| Fait | Valeur | Source |
|---|---|---|
| Société | Linkejat SLU, Andorre (NRT L-713041-F), fondée en avril 2024 par Miguel Nogales, équipe de 6 | page À propos, CGU |
| Lancement public | communiqués d'avril 2026, fiches annuaires avril–mai 2026 | NewsByWire, PeerPush, ProductCool |
| Hébergement | centres de données en Espagne et en Europe ; États-Unis « prévus en 2026 » | FAQ, À propos |
| Latence annoncée | < 50 ms depuis l'Europe | site, FAQ |
| Parc annoncé | « 3 800+ iPhones » | compteur sur la page d'accueil, non vérifiable |
| Tableau de bord | v1.20.0 « Enterprise Edition » | page d'inscription |
| Modèles d'iPhone, versions d'iOS | **jamais précisés nulle part** | — |

## 2. Comment le téléphone est piloté — le point qui change tout

L'éditeur ne décrit jamais le mécanisme. Mais l'API le trahit : tout passe par un **pointeur**.

- Le canal de contrôle temps réel est un WebSocket où l'on envoie des trames `{"type":"mouse","x":..,"y":..,"buttons":0|1}`, `scroll` en crans de molette (`dy`, ±20 par message), `key`, `text`.
- Le guide écrit : « le pointeur du téléphone se déplace vers chaque point envoyé et a besoin d'un
  instant pour se stabiliser avant qu'une pression ne soit prise en compte », « la première pression
  après connexion est la plus lente (le serveur ne sait pas encore où est le pointeur) ».
- Une action `recalibrate` « recentre le pointeur si les taps atterrissent à côté ».
- `double_tap` : « le noyau positionne le curseur une fois, puis effectue les deux pressions ».

Lecture la plus probable, non confirmée par l'éditeur : **émulation d'une souris** (HID) exploitée via
le support de pointeur d'iOS (AssistiveTouch), avec capture d'écran côté rack. C'est la technique des
« box phone farms » et d'iMouse, que leur blog cite comme concurrent local. Aucun jailbreak, aucune
application installée sur l'iPhone.

Conséquences techniques pour nous :

| Besoin du projet | Sur GeeLark (vérifié par sondes) | Sur iRemotech (d'après l'API) |
|---|---|---|
| Multi-touch | un seul doigt via `event0`, sans pression | **un seul pointeur**, jamais de second doigt |
| Pression, surface de contact | absentes | absentes |
| Profil de vitesse dans un balayage | notre choix, événement par événement | par REST, `path` de 2 à 200 points à **vitesse constante** (durée répartie au prorata des longueurs). Par le WebSocket de contrôle, on diffuse soi-même les positions du pointeur, 120 messages/s, bouton tenu : un profil de vitesse redevient exprimable, au bruit du réseau près et sous réserve de la façon dont le pointeur « voyage » entre deux points reçus. À mesurer par sonde |
| Durée d'appui | la nôtre | `hold_ms` 20–500 ms (au-delà iOS lit un appui long) |
| Latence de positionnement | ~51 ms par `sendevent` | le pointeur « voyage » puis se stabilise ; non chiffré |
| Dérive | aucune | possible, d'où `recalibrate` |
| Trace visible à l'écran | aucune | un curseur iOS est affiché quand un pointeur est connecté ; **question ouverte** : Instagram peut-il voir qu'un périphérique de pointage externe est branché ? |

## 3. Ce que le logiciel voit

- `GET /devices/{id}/snapshot` : une capture **JPEG**.
- WebSocket `stream` : trames JPEG binaires poussées **quand l'écran change**, débit limité, trames
  périmées abandonnées, dernière trame renvoyée après quelques secondes d'immobilité.
- **Rien d'autre.** Pas d'arbre d'accessibilité, pas de dump XML, pas de `dumpsys`, pas de shell, pas
  d'ADB, pas de root, pas d'installation d'application hors App Store.

**Exécuter du code à nous sur l'iPhone, vérifié le 2026-10-20.** Trois niveaux, trois réponses.

- *Par l'API* : rien. `openapi.yaml` n'a aucun appel d'installation, de désinstallation, de réglage,
  de shell ni de fichier ; `open_url` n'accepte que `https`, `http`, `instagram`, `tel`, `mailto`,
  `sms`, `facetime` (tout autre schéma rend `400 invalid_action`), donc pas d'`itms-services` ni de
  TestFlight par l'API ; `open_app` n'ouvre que des cibles fixes (Instagram, Réglages, Photos, Notes,
  Téléphone, Messages, Telegram) ; l'envoi de fichier « streams a file into the device's camera roll
  / storage », des médias, pas des applications.
- *Par l'interface, à la main ou au pointeur* : la FAQ dit « full access to a genuine iPhone with all
  native capabilities, including carrier connectivity, App Store access » et « You can install any
  app ». Installer une application de l'App Store, y compris TestFlight, est donc permis, sous
  réserve de l'Apple ID avec lequel le téléphone est connecté, que l'éditeur ne décrit pas. Une
  distribution ad hoc par lien `itms-services` ouvert dans Safari resterait techniquement possible au
  pointeur, avec l'UDID de l'appareil enregistré dans un compte développeur ; non testé.
- *Sous le système* : rien, et les CGU interdisent de « violate Apple's terms of service », ce qui
  couvre le jailbreak ; sans accès physique ni USB, il serait de toute façon hors de portée.

Conséquence pour nous : une application à nous peut tourner **au premier plan** sur l'iPhone, mais
iOS, sans jailbreak, ne lui laisse ni injecter des gestes dans Instagram, ni lire ses touches, ni
capturer son écran hors d'une diffusion ReplayKit déclenchée à la main. Un agent de rejeu embarqué est
donc exclu, API ou pas. Le seul code utile sur l'appareil est une **application sonde** installée par
TestFlight, ouverte au premier plan pendant la mesure, qui journalise ce que le pointeur lui délivre :
type de contact (`UITouch.TouchType.indirectPointer`, iOS 13.4 et suivants, visible par une
application qui déclare `UIApplicationSupportsIndirectInputEvents`), cadence, points fusionnés,
durée d'appui. C'est aussi la réponse la plus directe à la question « Instagram peut-il voir le
pointeur » : si cette clé est déclarée, oui, par le type même du contact.

Notre boucle de perception (`conception/boucle_perception.md`) repose sur le dump XML pour les
hashtags, la légende, l'auteur et le nom de la piste, et conclut qu'« investir dans un modèle de vision
serait un mauvais placement ». Sur iRemotech, **la vision est la seule perception possible**. La
méthode des deux captures pour estimer la durée d'un reel resterait valable ; tout le reste de la
colonne « dump XML » du tableau de la section 7 tomberait.

## 4. L'API

Base `https://api.iremotech.com/v1`, clé `Authorization: Bearer irt_live_<id>_<secret>`, créée dans
le tableau de bord, montrée une seule fois, portée par des périmètres fixés à la création : `read`,
`control`, `stream`, `upload`, `manage`, `automations`. Erreurs en documents RFC 7807 avec un champ
`code` stable. Les WebSockets prennent la clé en paramètre `token`.

| Appel | Rôle |
|---|---|
| `GET /devices`, `GET /devices/{id}` | liste ; détail avec `snapshot {width,height}` (**l'espace de coordonnées de toutes les actions**) et `screen` en points iOS (informatif) |
| `PATCH /devices/{id}` | nom, notes, jusqu'à 20 étiquettes |
| `GET /devices/{id}/snapshot` | JPEG |
| `POST /devices/{id}/actions` | une action : `tap`, `double_tap`, `swipe`, `path`, `long_press`, `drag`, `scroll`, `text`, `key`, `press` (`home`…), `open_url` (schémas https, instagram, tel, sms…), `open_app` (`instagram`, `instagram_reel`, `instagram_dms`, `instagram_explore`, `instagram_account_status`, `ios_settings`, `telegram`…), `clipboard_set` / `clipboard_get`, `airplane` (rotation d'IP sur SIM), `device_ip`, `recalibrate` |
| `WSS /devices/{id}/stream`, `WSS /devices/{id}/control` | flux JPEG ; contrôle temps réel, 120 messages/s par connexion |
| `POST /devices/{id}/media/ticket` | envoi de fichier jusqu'à 300 Mo, ticket à usage unique |
| `POST /devices/{id}/automations`, `GET /automations/{job}` | lance `warm_up`, `account_status`, `list_accounts` ; sondage toutes les 15–30 s |
| `GET /usage` | budgets du jour |

**Budgets journaliers par appareil** (remis à zéro à minuit UTC) : `active_minutes`, `actions`,
`snapshots`, `uploads`, plus `max_active_devices`. Palier inclus par appareil et par jour : **500
actions, 72 000 trames, 100 Mo** ; au-delà, facturation à l'usage **active depuis le 2026-10-05**,
plafond mensuel « pas encore appliqué », **tarif du dépassement non publié**. Une session de reels de
trente minutes à deux trames par seconde consomme 3 600 trames et quelques dizaines d'actions : le
palier tient pour deux ou trois sessions par jour et par iPhone, pas pour une surveillance continue.

**Maturité** : le journal des changements commence le **2026-09-08** et compte onze entrées en quatre
semaines. Le canal de contrôle temps réel date du 2026-09-24, les automatisations du 2026-10-02, la
facturation à l'usage du 2026-10-05. Le guide recommande de relire la page des changements annoncés
« au moins chaque semaine ». C'est une API de quelques semaines, qui bouge vite.

## 5. Les automatisations maison — le concurrent interne, comme la RPA GeeLark

Instagram uniquement. Trois tâches :

- **`list_accounts`** : découvre les comptes Instagram connectés sur chaque iPhone (plusieurs comptes
  par appareil, c'est leur modèle). Gratuit.
- **`account_status`** : lit la page « État du compte » d'Instagram (compte professionnel) et rend six
  drapeaux : contenu supprimé, non recommandé aux moins de 18 ans, non recommandé aux non-abonnés,
  fonctionnalités restreintes, monétisation limitée. Gratuit, 2 vérifications par compte par 30 min.
  **Idée à reprendre chez nous**, l'écran existe aussi sur Android.
- **`warm_up`** : ouvre Instagram, fait défiler les reels, en regarde certains plus longtemps, en
  survole d'autres, like et commente à un taux fixé. Préréglages : prudent 5–8 min et 2 % de likes,
  équilibré 8–12 min et 5 %, agressif 12–15 min et 12 % ; personnalisé 1–15 min avec taux de like et
  de commentaire, réservoir de commentaires, durées de visionnage et de survol. Tirages **uniformes
  dans des bornes**, aucune notion de personnalité ni de jour de rupture. Horaires en heure de Madrid.
  Interrompu dès que quelqu'un touche le téléphone, abandonné après trois interruptions.

Facturation du warm-up en **jetons** : environ **12 000 jetons par minute**, seules les sessions
terminées sont débitées, achat en dollars à partir de 50 $ (paliers jusqu'à 5 000 $, remise de 0 à 30 %),
**prix du jeton jamais publié**, donc coût par minute incalculable sans compte. Une réserve journalière
(pire cas de chaque compte) doit être couverte avant que les sessions ne partent.

Même situation qu'avec `/rpa/task/instagramWarmup` de GeeLark : une boîte noire à taux de like, qui
fait exactement ce que ce projet veut remplacer.

## 6. Tarification

| Poste | Prix | Note |
|---|---|---|
| iPhone dédié | **50 $/mois**, 24 h/24 | −5 % dès 10, −10 % dès 25, −15 % dès 50, −20 % dès 100 ; annuel −20 % cumulable |
| Réseau du centre de données (Wi-Fi hébergé) | 0 $ | IP espagnole partagée |
| SIM 50 Go / 150 Go | 15 $ / 20 $ par iPhone et par mois | opérateur espagnol a priori ; jamais remisé |
| Sortie Wi-Fi dédiée (US, Allemagne, France…) | 40 $/mois par forfait | « un forfait pour cinq iPhones » recommandé |
| Frais d'installation, engagement | aucun, résiliable à tout moment | Multilogin affirme qu'il n'y a **pas d'essai gratuit** ; rien sur le site ne le contredit |
| Dépassement des budgets API, jetons de warm-up | non publiés | — |

Les CGU disent par ailleurs « frais fondés sur des accords tarifaires personnalisés », droit andorran,
et interdisent de « violer les conditions d'Apple ou toute politique de plateforme applicable » :
l'automatisation d'Instagram est contractuellement à la charge du client, comme chez GeeLark.

**Proxys propres : non documentés.** Aucun endpoint, aucune page. Le comparatif Multilogin note
« aucune gestion de proxy, configuration séparée nécessaire ». La seule rotation d'IP est le mode
avion sur SIM.

## 7. Comparaison avec GeeLark

| | GeeLark | iRemotech |
|---|---|---|
| Nature | Android virtuel (ARM) sur serveur, empreinte simulée et paramétrable | iPhone physique dédié, empreinte matérielle réelle, non modifiable |
| Système | Android 9 à 16 selon profil | iOS, version inconnue |
| Identité | marque, numéro de série, GPS, pays, proxy par profil, par API | celle de l'iPhone, point ; GPS réel en Espagne, SIM espagnole |
| Accès bas niveau | root, ADB TCP, shell, APK, `/dev/input`, dump XML | aucun ; JPEG et pointeur uniquement |
| Perception | arbre XML + capture | capture seulement |
| Geste | un doigt, sans pression, ~51 ms/événement, profil de vitesse libre | un pointeur, sans pression, vitesse constante par trait, stabilisation avant pression |
| API | POST+JSON, 200 req/min, 24 000/h, 200 ids par appel, webhooks | REST+WebSocket, budgets journaliers par appareil, pas de webhook, sondage |
| Automatisation maison | RPA Instagram (warm-up, login, publication reels, DM) + flux personnalisés | warm-up, état du compte, inventaire des comptes ; pas de login, pas de publication |
| Facturation | **0,007 $/min allumé**, soit ~6 $/mois par compte à 30 min/jour, plus plan | **50 $/mois par iPhone**, allumé en permanence, plus réseau, plus jetons |
| Allumage | 7 à 47 s, facturé | aucun, l'appareil est toujours en ligne |
| Localisation | profils par pays (notre profil est US) | Espagne ; US « prévu » |
| Équipe | groupes, permissions | rôles, enregistrement de session, journaux, rapports Telegram |
| Ancienneté | API et CLI publics, dépôt GitHub, tarifs stables | API de septembre 2026, équipe de 6, aucune revue indépendante |
| Essai | plan Free, 30 min, sans API | aucun d'après un concurrent |

Lecture économique pour notre cas, une identité par compte : à 30 minutes d'activité par jour, un
compte coûte environ 6 $/mois de téléphone chez GeeLark contre 50 $ chez iRemotech, huit fois plus.
Le modèle iRemotech suppose au contraire **plusieurs comptes Instagram sur un même iPhone**, ce qui
lie ces comptes par le matériel, exactement ce que le projet évite.

## 8. Ce qu'iRemotech fait mieux, honnêtement

- Empreinte matérielle **réelle** : rien à simuler, rien à maintenir à chaque mise à jour
  d'Instagram ou d'iOS. C'est l'argument central et il est solide sur le principe.
- Identité opérateur **réelle** avec SIM, cohérente avec l'appareil, là où GeeLark colle un proxy sur
  un Android virtuel sans SIM.
- Surface de détection **iOS**, différente de celle d'Android, sur laquelle les fermes d'émulateurs
  n'existent pas.
- Pas d'allumage, pas de minute facturée pour attendre un démarrage.
- La vérification « État du compte » : un signal de santé lisible, gratuit, que l'on devrait
  implémenter côté Android dans l'organisateur.

## 9. Décision

**Tranché par Baptiste le 2026-10-13 : iRemotech est imposé, GeeLark est abandonné.** La phase
GeeLark (commit « debut installatio ngeelark » du 2026-10-03 et le travail du 2026-10-04) est
archivée sur la branche `archive/geelark` ; `main` est revenu à l'arbre du 2026-09-27, le modèle
statistique n'ayant pas bougé entre-temps. L'analyse ci-dessous, écrite le 2026-10-07 avant cette
décision, reste la liste des chantiers que le choix impose : perception par image seule, geste sur
un pointeur diffusé par WebSocket, identité et réseau non paramétrables, budgets journaliers par
appareil.

**Analyse du 2026-10-07.** Ne remplaçait pas GeeLark pour ce projet tel qu'il était conçu. L'architecture (dump XML, evdev,
ADB, profils de vitesse, personnalité par compte) est une architecture Android, et iRemotech en
retire les trois piliers d'un coup : la perception structurée, le geste fin, et l'identité
paramétrable. S'y porter, c'est réécrire la perception en vision pure et reconstruire le geste sur un pointeur
diffusé par WebSocket, sans pression ni second doigt, pour un coût par compte huit fois plus élevé et
une localisation espagnole.

À garder sous la main comme **second transport**, si et seulement si : un client exige des comptes
iOS ; l'hébergement US existe ; on accepte une perception par image seule. Le jour où ce besoin
apparaît, la bonne première étape est une **sonde d'un mois sur un iPhone à 50 $** qui mesure ce que
l'éditeur ne dit pas : modèle et version d'iOS, latence réelle action-image, cadence du flux, dérive
du pointeur, visibilité du curseur dans Instagram, et si l'application voit le périphérique de
pointage.

## 10. Questions ouvertes

- Quel mécanisme exact d'injection d'entrée ? L'hypothèse HID + AssistiveTouch n'est pas confirmée.
- Instagram iOS peut-il détecter un pointeur externe ou le curseur ? Inconnu. Point précis : si le
  pilotage passe par AssistiveTouch, iOS expose `UIAccessibility.isAssistiveTouchRunning`, API
  publique depuis iOS 10, que n'importe quelle application peut lire. Qu'Instagram la lise est une
  autre question, mais le signal est à portée de main, contrairement à un dérivé statistique des
  gestes. Les touches synthétisées arrivent par ailleurs sans rayon de contact réaliste ni pression,
  ce qui vaut aussi pour `event0` sur GeeLark (sonde du 2026-10-04).
- Prix du dépassement des budgets et prix du jeton ?
- Qu'advient-il d'un iPhone remplacé « avec migration de la configuration » : les comptes
  connectés survivent-ils au changement de matériel, et que voit Instagram ?
- Un vrai essai existe-t-il ? Le site dit « Sign up free » et « Get started », la FAQ ne parle
  d'aucune période d'essai.
