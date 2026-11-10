# Plateforme ALI Remote V2 — faits vérifiés et comparaison avec iRemotech

Recherche du 2026-11-02. Sources : aliremote.com (page V2, accueil, centre d'aide, blog, CGU) lues
dans un navigateur, puis **la référence API v1 et le skill d'agent**, fournis par Baptiste depuis
son compte le même jour (copies dans `reference/aliremoteapiv1.json` et
`reference/aliremote_skill.md`). Aucun essai réel. La fiche iRemotech de référence est
`plateforme_iremotech.md`.

## 1. Ce que c'est

Des iPhones physiques loués au mois, hébergés « dans notre installation » (pays jamais nommé),
pilotés depuis un navigateur, par une API REST, un point d'accès MCP et des automatisations. iOS
uniquement, location seule depuis V2.

| Fait | Valeur | Source |
|---|---|---|
| Société | ALI DEVELOPMENT LLC, droit des États-Unis, « fournisseur d'infrastructure neutre », KYC possible | CGU |
| Cible | agences OFM qui font tourner Instagram, Threads, Reddit avec des assistants virtuels | guide « What is ALI Remote? » |
| Ancienneté | V1 antérieure (5 iPhones minimum, Fanvue), V2 refonte 2026, blog depuis juillet 2026 | page V2 |
| Modèle | iPhone SE 3e génération (2022), non garanti par les CGU ; `ios_version` exposé par l'API | guide, schéma `Device` |
| Localisation | « our facility » ; le champ `region` de l'API est « toujours null, retiré le 2026-08-20 » ; seule la connectivité est « dans le pays que vous choisissez » | FAQ, schéma `Device` |
| Parc hétérogène | `box.version` publié parce que « l'API se comporte différemment » selon la version du boîtier : un boîtier ancien répond 202 sans confirmer | schéma `Device` |
| Support | Telegram | partout |

## 2. Comment le téléphone est piloté — le point qui tranche

**Un pointeur, en REST seulement.** `POST /devices/{id}/actions` envoie une action à la fois.
Le WebSocket `stream` est en lecture seule (images). **Il n'existe aucun canal temps réel où
diffuser soi-même les positions du pointeur**, contrairement au `control` d'iRemotech à 120
messages par seconde.

**Chaque balayage est une marche fixe.** La référence est explicite : `swipe`, `drag` et
`swipe_direction` sont « huit pas, un tiers de seconde en tout » ; `scroll` et `hold_drag` « seize
pas plus lents, un peu plus d'une demi-seconde ». Les paramètres de rythme `duration_ms`, `steps`,
`step_ms`, `stepping`, `step_sleep`, `brake` sont « acceptés et **ignorés** », dépréciés, refusés
à la prochaine version : « chaque geste prend la marche décrite, celle qui atterrit de façon
mesurable ». Le seul réglage temporel qui reste est `hold_ms` (`long_press` 0–10 000 ms, défaut
600 ; `hold_drag` 100–5 000, défaut 1 200).

**La variation est la leur, pas la nôtre.** Par défaut, une `swipe_direction` sans `distance` est
« dessinée comme une main » : ligne décalée de 5 à 15 % sur le côté, chaque extrémité déplacée de
5 à 15 % de la course, marche 5 à 15 % plus rapide ou plus lente, tirages uniformes côté serveur.
Tout ce dont on donne les coordonnées (`swipe`, `drag`, `scroll`, `swipe_direction` avec
`distance`) est tracé exactement ; `precise: false` active leur variation, `precise: true` la
coupe. Le tableau de bord « varie chaque balayage et n'offre aucun interrupteur ».

**Mécanisme.** Souris et clavier HID par le boîtier : `appswitcher` et `lock` « utilisent un bouton
de souris libre qu'iOS lie à l'action système », Full Keyboard Access « n'est pas activé sur le
parc », `calibrate` recentre le pointeur (l'équivalent de `recalibrate` chez iRemotech), « certains
combinés placent parfois un tap à côté ». S'y ajoute **une application d'aide installée sur
l'iPhone**, nommée « ALI Remote » dans l'invite iOS « Allow "ALI Remote" to open "Instagram"? »,
qui porte `text` au-delà de l'ASCII court (collage par le presse-papiers), `clipboard_*`,
`open_url`, `wifi`, `cellular`, `airplane`, `torch`, `brightness`, `device_ip`. Elle « peut échouer
sur un téléphone où tout le reste marche » (`409 device_not_provisioned_for_action`, un délai de
30 s mal nommé).

**Ce que l'API avoue.** Tout geste répond `effect_observed: false` : « le téléphone a un seul
pointeur, partagé avec tout ce qui pilote ce combiné, et la distance réellement parcourue est
décidée par du matériel que nous pouvons interroger mais pas regarder ». Un tap « atterrit ou est
refusé ». Lire l'écran après chaque geste qui compte.

**Cadences.** 8 actions/s par appareil (rafale 16), 2 captures/s (rafale 4), 20 appels/s par clé ;
une action à la fois par téléphone, file pleine = `504` avec `Retry-After`. Bail de contrôle de
30 s par appel, session déclarable avec étiquette (`control-session`), prise de contrôle par une
personne possible à tout moment.

## 3. Ce que le logiciel voit

- `GET /devices/{id}/snapshot` : JPEG, **10 crédits**, 2 par seconde au plus. Les coordonnées de
  toutes les actions sont dans l'espace de cette image (exemples : 405 × 720, 458 × 812).
- `WSS /devices/{id}/stream` : trames JPEG, **5 images/s au maximum, 2 par défaut**, 20 crédits
  par minute ouverte, 10 flux simultanés par clé, fermeture à un plafond de durée avec
  `reconnect: true`, `ack` optionnel pour cadencer. Refusé si le téléphone ne « caste » pas
  (`recast`, jusqu'à deux minutes).
- `WSS /events` : transitions `device.online/offline/casting/not_casting`, `media.*`.
- Rien d'autre : pas d'arbre d'accessibilité, pas de shell. Image seule, comme iRemotech, dont le
  flux est poussé au changement d'écran sans plafond publié.

## 4. API, MCP, automatisations

| Élément | Faits |
|---|---|
| Authentification | `Bearer ali_live_<id>_<secret>`, 15 périmètres (`devices.read/snapshot/write/control/stream`, `media.*`, `analytics.read`, `members.*`, `agency.read`, `groups.write`, `automations.*`), clé limitée à une liste de téléphones ; `Idempotency-Key` 24 h ; erreurs RFC 7807 avec `code` stable ; `X-Request-Id` partout ; OpenAPI 3.1 à `/api/v1/openapi.json` (connecté) |
| Actions | `tap`, `long_press`, `swipe`, `drag`, `hold_drag`, `swipe_direction`, `scroll`, `text` (4 096), `press` (home, appswitcher, lock, screenshot, enter, keyboard, controlcenter, notifications, volume, mute, backspace, tab, flèches ; `times` ≤ 20), `open_url` (**n'importe quelle URL**, 2 048), `app_launch`, `clipboard_set/get`, `airplane`, `wifi`, `cellular`, `torch`, `brightness`, `device_ip`, `recast`, `calibrate`, `app_close` |
| Rotation d'IP | `POST /devices/{id}/ip-rotation` : cycle mode avion sur SIM, lien du routeur sur Proxy Wi-Fi (tous les iPhones du routeur), refusé sur ALI Wi-Fi ; résultat avec `ip_before`, `ip_after`, **`fraud_score` 0–100** et `fraud_risk` |
| Médias | coffre d'agence (1 000 fichiers, 7 jours, 100 Mo par fichier), envoi direct vers le stockage, `push` vers 200 téléphones, album, consentement iOS une fois par téléphone (réception et suppression) |
| Automatisations | graphes de blocs (`GET /automation-blocks`), brouillon puis `publish`, déclencheurs manuel / cron / événement, valeurs gardées par téléphone (`{{phone.kept.handle}}`), **catalogue d'automatisations ALI** installables qui suivent leurs versions, résultats enregistrés en jeux de données (`account_status`, CSV) |
| MCP | OAuth 2.1, outils `list_devices`, `capture_screen`, `tap_device`… ; 40 outils modifiants demandent approbation ; même moteur et mêmes crédits que l'API |
| Analytique | sessions par personne et par téléphone, comptes de `taps`, `swipes`, `texts`, `keys`, passages du support ALI signalés |

**Crédits, enfin chiffrés.** Lecture 1, **action 2, capture 10**, envoi de fichier 50, **minute de
flux 20**. Inclus : 6 000 par téléphone de l'agence plus 2 500, partagés par toutes les clés, remis
à zéro à minuit UTC. Au-delà, solde acheté (27 $ les 60 000, **0,45 $ le millier**), puis un
plafond de 35 000 par téléphone et par clé qui refuse même avec un solde. `GET /usage` est gratuit
et donne les prix réels du compte.

Sur notre profil simulé (295 actions et 22 minutes d'occupation par compte-jour) :

| Mode de perception | Crédits par compte-jour | Part des 6 000 d'un iPhone |
|---|---|---|
| flux ouvert pendant les sessions (2 im/s) | 295 × 2 + 22 × 20 ≈ **1 030** | 17 % |
| une capture par action, sans flux | 295 × 2 + 295 × 10 ≈ **3 540** | 59 % |

Un compte par iPhone ne sort jamais du forfait ; cinq comptes en mode flux tiennent encore. Si le
dépassement devait être payé, le mode flux coûterait 0,46 $ par compte-jour, soit 14 $ par mois :
le forfait est généreux mais le prix marginal est quatre fois et demi celui d'iRemotech.

## 5. Tarification

| Poste | ALI Remote V2 | iRemotech |
|---|---|---|
| iPhone, 1 à 9 | **49 $/mois** | 50 $/mois |
| 10 à 24 / 25 à 29 | 45 $ | 47,50 $ / 45 $ |
| 30 à 49 / 50 à 99 | 40 $ | 45 $ / 42,50 $ |
| 100 à 499 | 35 $ | 40 $ |
| Annuel | « Annual 20 % OFF » sur le simulateur de l'accueil, absent de la page V2 | −20 % |
| Période | page V2 « mensuel », simulateur « every 28 days » : contradiction, à vérifier sur la facture | mois civil |
| Réseau hébergé | ALI Wi-Fi inclus, prévu pour un proxy à soi (ShadowRocket), sans rotation | Wi-Fi inclus, IP espagnole partagée |
| SIM | 11 $/28 jours + 10 $ une fois, rotation par mode avion, score de fraude | 15 $ (50 Go) ou 20 $ (150 Go) |
| Sortie par pays | routeur Proxy Wi-Fi 90 $/28 jours + 95 $ une fois, 20 iPhones, « USA Wi-Fi » conseillé pour Instagram, rotation commune | 40 $/mois pour cinq iPhones |
| Dépassement | 0,45 $ les 1 000 crédits (action 2, capture 10, minute de flux 20) | 0,10 $ les 1 000 actions (prix donné par Baptiste) |
| Forfait inclus par jour | 6 000 crédits par iPhone + 2 500 par agence | 500 actions, 72 000 trames, 100 Mo par iPhone |
| Paiement | solde prépayé (Stripe ou crypto), coupure à un jour de retard, fin à trois | mensuel |
| Essai | aucun, démonstration sur appel | aucun |

Prix de revient par compte-mois, un compte par iPhone, réseau hébergé, dépassement nul des deux
côtés : 49/50 $ à l'unité, 45/47,50 $ à dix, 40/45 $ à trente, 40/42,50 $ à cinquante, 35/40 $ à
cent (ALI / iRemotech). Majorer ALI de 7 % si la période est bien de 28 jours.

## 6. Ce qu'ALI dit sur la conduite des comptes

Le billet « How to Manage Multiple Instagram Accounts Without Getting Them Flagged » (2026-07-17)
pose **« un compte, un appareil, de façon permanente »**, une montée en charge de trois semaines
(J1–3 profil et navigation, J4–10 un post tous les deux jours, J11–21 rythme quotidien et stories),
des plafonds observés sur compte établi (follows + unfollows < 60/jour, likes 150–200,
commentaires < 60, DM 30–40) et, sur blocage, 48–72 h d'usage léger puis moitié du rythme. Chiffres
d'éditeur, non sourcés, du même ordre que notre programme J0–J11 ; la règle un compte par iPhone
est la nôtre, là où les automatisations d'iRemotech supposent plusieurs comptes par appareil. Le
skill ajoute les règles d'exploitation : capture avant et après tout acte irréversible, arrêt au
premier écran inattendu, deux tentatives au plus, un seul flux par téléphone.

Sur les bannissements, la FAQ V2 : « aucun fournisseur ne peut honnêtement le promettre ».

## 7. Comparaison pour ce projet

| | iRemotech | ALI Remote V2 |
|---|---|---|
| Geste | un pointeur ; REST `path` 2–200 points à vitesse constante **et** WebSocket `control` à 120 msg/s où l'on diffuse les positions, bouton tenu | un pointeur ; REST seul ; **marche fixe de 8 pas en 0,33 s** (16 pas en 0,55 s pour `scroll`), rythme non réglable, variation uniforme 5–15 % côté serveur |
| Perception | JPEG à la demande, flux poussé au changement | JPEG à 10 crédits, flux 2 à 5 im/s à 20 crédits/min |
| Forfait du jour | 500 actions, 72 000 trames ; notre profil le dépasse 4 jours sur 1 000 | ≈ 8 500 crédits pour un iPhone ; notre profil en consomme 1 030 à 3 540 |
| Prix marginal | 0,10 $ / 1 000 actions | 0,45 $ / 1 000 crédits, une action = 2, une capture = 10 |
| Modèle, iOS | inconnus | SE 3 (2022), `ios_version` lisible |
| Hébergement | Espagne nommée | non nommé, `region` retiré de l'API |
| Réseau | SIM espagnole, sortie par pays à 8 $/iPhone, pas de proxy | SIM 11 $, routeur 4,50 $/iPhone, proxy à soi, score de fraude sur l'IP |
| Code sur le téléphone | aucun selon l'éditeur | application d'aide « ALI Remote » installée |
| `open_url` | schémas fixes | n'importe quelle URL, mais ouverte **par l'application d'aide** |
| Exploitation | pas de webhook, sondage | idempotence, baux, prise de contrôle, flux d'événements, analytique par geste |
| Automatisations | warm-up à taux fixes, état du compte, inventaire | graphes, catalogue, résultats en jeux de données |
| Documentation | publique, OpenAPI, journal des changements | derrière le compte, OpenAPI, `/llms-full.txt`, skill |
| Société | Andorre, 6 personnes, API de septembre 2026 | LLC américaine, V1 antérieure, clientèle OFM |
| Prix à 1 / 100 | 50 $ / 40 $ | 49 $ / 35 $ |

**Ce qui tranche.** Le modèle statistique produit, par compte, une signature de geste : forme de
la trajectoire, profil de vitesse, durée (`geste`, décision Q25). Chez iRemotech, le WebSocket de
contrôle laisse une chance de la jouer, à mesurer par la sonde. **Chez ALI, c'est impossible par
conception** : chaque balayage de chaque client et de chaque assistant virtuel est la même marche de
huit pas en un tiers de seconde, soit 24 positions par seconde là où un doigt est échantillonné à
60 ou 120 Hz, avec une gigue uniforme ajoutée par ALI. Sur ALI ne resterait que la moitié du modèle :
rythme des actions, durées de visionnage, positions des taps, durée des appuis, structure des
journées. Le générateur de trajectoires n'aurait rien à piloter.

**Deux signaux de détection propres à ALI.** L'application d'aide « ALI Remote » vit sur l'iPhone ;
quand elle ouvre Instagram par `open_url`, Instagram reçoit l'identifiant de l'application source
(`sourceApplication` dans `openURL`), un signal direct ; la référence elle-même conseille « home
puis un tap lu sur une capture » à la place. Et la gigue uniforme 5–15 % partagée par tout le parc
est une signature de flotte, pas une signature de personne.

**Ce qui plaide pour ALI.** Un compte par iPhone comme doctrine ; sortie US et SIM dans le pays du
compte disponibles aujourd'hui ; proxy à soi ; score de fraude sur chaque rotation d'IP ; forfait de
crédits large ; clés limitées par téléphone et par action ; idempotence, baux, événements ; modèle
connu ; prix inférieur dès dix iPhones ; documentation d'une qualité rare sur les modes d'échec.

**Ce qui plaide pour iRemotech.** Le seul canal qui laisse notre geste exister ; forfait d'actions
suffisant pour un compte par iPhone ; dépassement quatre fois et demi moins cher ; hébergement
nommé ; pas d'application tierce sur l'iPhone.

**Ce qu'aucun des deux ne règle.** Perception par image seule ; un pointeur sans pression ni second
doigt ; taps synthétisés sans rayon de contact ; la visibilité du pointeur par Instagram
(`UITouch.TouchType.indirectPointer`, `isAssistiveTouchRunning`), à sonder sur les deux.

## 8. Recommandation

**Renversée le 2026-11-10** : ALI Remote est retenu comme transport principal, décision Q1 de
`decisions.md`. La recommandation du 2026-11-02 est gardée telle quelle ci-dessous, pour la trace.

Garder iRemotech comme transport principal, pour la seule raison qui compte pour ce projet : le
geste. Lancer la sonde C0 sur les deux à la fois, un iPhone chacun, un mois, une centaine de
dollars, avec la même application sonde TestFlight qui journalise ce que le pointeur délivre
(type de contact, cadence des touches, points fusionnés, durée d'appui). Si la sonde montre que le
WebSocket iRemotech ne restitue pas non plus de profil de vitesse, les deux plateformes sont à
égalité sur le geste, et ALI gagne sur tout le reste. Dans les deux cas, `transport` se construit
derrière le protocole `Appareil` prévu par l'architecture, avec un pilote REST par plateforme et
le pilote WebSocket pour iRemotech seul. Le calcul des coûts se paramètre par la section
`facturation` du fichier de règles ; pour ALI il faut y ajouter un prix par capture et par minute
de flux, ce qui est une petite extension de `CoutJournee`.

## 9. Questions ouvertes

Premier relevé sur le parc réel le 2026-11-09, par le MCP : `sonde_aliremote.md`. Il tranche
AssistiveTouch (allumé), le modèle (SE 2e génération, référence MHGP3B/A), le pays probable
(Roumanie, Orange 4G) et l'inertie (la marche de 8 pas est lue comme un lancer au-delà d'environ
150 pt/s). Les questions ci-dessous restent ouvertes sauf mention contraire dans ce rapport.

- Période de facturation : 28 jours ou mois civil ; remise annuelle en V2.
- Pays de l'installation ; latence depuis la France.
- Comment iOS rend les 8 pas d'un balayage HID à Instagram : 8 événements `touchesMoved` ou
  interpolation ; à mesurer par la sonde, c'est la question centrale.
- AssistiveTouch : éteint par défaut d'après le centre d'aide, nécessaire au pointeur iOS ;
  contradiction à lever sur l'appareil.
- Version d'iOS du parc, politique de mise à jour (manuelle, via le support).
- Catalogue d'automatisations : contenu et prix ; `account_status` existe-t-il comme chez iRemotech.
- Le prochain changement de version refusera les paramètres de rythme : ALI ferme la porte au
  lieu de l'ouvrir ; demander si un canal temps réel est prévu.
