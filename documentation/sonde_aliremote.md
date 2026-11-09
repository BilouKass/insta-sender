# Sonde ALI Remote V2, premier passage par le MCP

Mesures du 2026-11-09, de 07 h 36 à 07 h 42 UTC, faites par le connecteur MCP d'ALI Remote
(agence VELURE, trois iPhones), sans clé d'API REST. C'est le volet ALI de la sonde C0
(`roadmap_technique.md`, section 3 ; `roadmap.md`, V0). Les gestes ont été envoyés sur un seul
téléphone, **1953** (`ph_7868eba358664b45ba99`), et seulement sur l'écran d'accueil et dans
Réglages, en lecture. Les trois téléphones portent des comptes en cours de chauffe à la main ;
Instagram n'a été ouvert qu'ensuite, avec l'accord de Baptiste, sur le seul 1953, de 07 h 46 à
07 h 48 UTC, pour des balayages uniquement (aucun tap sur un contenu, aucun j'aime, aucun abonnement),
section 3 bis.

## 1. Parc

| Fait | Valeur | Source |
|---|---|---|
| Téléphones | 3 sur 3 autorisés, tous `online`, `casting`, libres | `list_devices`, `get_agency`, `check_device_control` |
| Boîtier | `1.0.0-b750.gafae91d` sur les trois | `box.version` |
| iOS | 26.6 (1991), 26.1 (2217, 1953) ; iOS 27.2 proposé en mise à jour sur 1953 | `ios_version`, Réglages |
| Modèle | « iPhone SE », référence **MHGP3B/A** : SE **2e génération (2020)**, modèle britannique, et non le SE 3 annoncé par le guide (identification par la référence, à confirmer) | Réglages › Général › Informations |
| Écran et capture | **750 × 1334**, la définition native : aucune réduction | `screen`, `capture_screen` |
| `region` | `null` | `get_device` |
| Hébergement | widget Météo par défaut sur **Bucarest**, opérateur **Orange 4G** : installation très probablement en **Roumanie** | écran d'accueil |
| Fuseau du téléphone | 23 h 37 pour 07 h 37 UTC : **heure du Pacifique**, réglée à la main | barre d'état |
| Réseau | Wi-Fi coupé, entrée **Ethernet** présente, données cellulaires Orange | Réglages |
| Recopie d'écran | icône AirPlay dans la barre d'état : le « cast » est une recopie AirPlay | barre d'état |
| Valeurs gardées | aucune | `get_device_values` |

## 2. Pointeur et curseur

- **AssistiveTouch est activé** (Réglages › Accessibilité › Toucher : « On »), avec le bouton
  flottant visible en permanence à droite de l'écran, vers (685, 355). Le centre d'aide le dit éteint
  par défaut : sur ce parc, c'est faux. `UIAccessibility.isAssistiveTouchRunning` vaut donc `true`
  pour toute application, Instagram compris.
- **Le curseur iOS apparaît dans les captures** : un disque gris d'environ 38 px de diamètre. Il
  s'affiche après chaque geste et **se masque au repos** (encore visible juste après un tap,
  disparu 21 s plus tard). Il apparaîtra donc dans toute trame prise juste après une action, ce
  qu'il faudra masquer ou tolérer dans la perception (C2).
- **Précision du tap** : sur huit taps, le curseur s'est posé exactement au point visé, et chaque
  tap a ouvert l'élément voulu. `recentre_pointer` n'a pas été nécessaire.
- Le logo « ali » vu sur l'écran d'accueil fait partie du **fond d'écran**, pas d'un calque : il
  disparaît dans Réglages.

## 3. Balayage et inertie, la question centrale

Balayages verticaux exacts (`swipe_device` entre deux points, donc sans la variation « main »),
tous de la marche fixe de 8 pas en 0,33 s, dans la liste de Réglages. Le défilement est mesuré sur
la position d'une ligne avant et après, en pixels de capture (2 px par point iOS).

| Course du doigt | Vitesse moyenne | Défilement du contenu | Rapport |
|---|---|---|---|
| 100 px | 150 pt/s | 80 px | 0,8 |
| 200 px | 300 pt/s | 545 px | 2,7 |
| 300 px | 450 pt/s | 983 px et 833 px (deux essais) | 3,3 et 2,8 |

1. **iOS interprète la marche d'ALI comme un lancer** : au-delà d'environ 150 pt/s, le contenu
   continue sur sa lancée après la levée. La question de `gestes.md` (« un lancer est-il interprété
   comme un lancer ? ») a sa réponse côté ALI : oui.
2. **À 100 px, aucune inertie**, et le contenu bouge de 20 px de moins que le doigt : c'est le seuil
   de démarrage du défilement d'iOS (environ 10 pt).
3. Comme la durée est fixe, **la vitesse est entièrement déterminée par la distance**. On ne peut
   pas faire un balayage long et lent, ni un balayage court et rapide. La seule variable de geste
   qui reste chez ALI est la course, et l'inertie suit la course.
4. La dispersion à course égale (833 contre 983 px) vient en partie du repliement du grand titre de
   Réglages dans le premier essai ; à remesurer sur dix essais dans une liste sans en-tête.
5. Le point d'arrivée est respecté au pixel près : le curseur s'arrête exactement sur `to_x`,
   `to_y`.

## 3 bis. Dans Instagram (1953, iOS 26.1)

Ouvert par un tap sur l'icône de l'écran d'accueil, pas par `open_url`, pour ne pas faire de
l'application d'aide d'ALI l'application source.

**Signal immédiat : la barre d'état devient bleue avec l'icône de recopie d'écran** dès qu'on est
dans Instagram (elle reste noire sur l'écran d'accueil). La recopie AirPlay du « cast » est donc
visible du système, et une application peut la lire par `UIScreen.isCaptured`, qui vaut
vraisemblablement `true` pendant toute la session (à confirmer par une application sonde). C'est un
deuxième signal binaire, à côté d'AssistiveTouch, et il est propre à la façon dont ALI regarde
l'écran.

**Fil d'accueil**, défilement libre, balayages exacts au centre, repère « Meet Muse » d'une carte
Meta :

| Course du doigt | Défilement du contenu | Réglages, pour comparaison |
|---|---|---|
| 100 px | 102 px | 80 px |
| 200 px | 540 px | 545 px |
| 300 px | 837 px | 833 et 983 px |

Le fil d'Instagram ne perd pas les premiers pixels comme Réglages, mais au-delà la courbe est la
même : lancer dès 200 px, environ 2,8 fois la course à 300 px. Un essai de 300 px vers le bas a buté
sur le haut du fil (642 px), il n'est pas compté.

**Fil Reels**, défilement par pages, balayages exacts de x = 320, loin de la colonne de boutons :

| Course du doigt | Résultat |
|---|---|
| 100 px | revient sur le même reel |
| 150 px | revient sur le même reel |
| 200 px | reel suivant |
| 300 px | reel suivant, un seul |

Le seuil de changement de reel est **entre 150 et 200 px** de course, soit 225 à 300 pt/s avec la
marche fixe. Le `swipe_direction` par défaut d'ALI (course de 60 %, 800 px) est donc très au-dessus :
il passe toujours au suivant. Pour le modèle, une hésitation (balayage avorté qui revient sur le
reel) s'obtient avec une course de 150 px au plus, un passage avec 200 px au moins ; entre les deux,
à mesurer sur dix essais.

**Perception.**
- Le curseur se voit sur les vidéos comme sur le fond blanc ; le bouton AssistiveTouch couvre la
  colonne de droite au-dessus du cœur, vers (685, 355), et a recouvert le bouton « Try Muse » du fil.
  Un tap visé sous lui toucherait AssistiveTouch, pas Instagram.
- À 750 × 1334, les pseudos, les compteurs (21.7K, 2,938), la musique, la légende et le texte
  incrusté sur la vidéo (« wtf is clean girl ») sont nets à l'œil ; à confirmer par la lecture de
  texte de C3.
- Une bannière de musique (« Foo Fighters · Everlong ») peut se poser au-dessus de la barre
  d'onglets dans le fil d'accueil.
- Les sept captures Instagram de cet essai sont restées dans le dossier de session de Claude Code,
  pas dans le dépôt : elles montrent des comptes tiers, et `captures/` n'est pas dans `.gitignore`.

## 4. Ce que le MCP ne permet pas de mesurer

| Mesure de C0 | Statut | Pourquoi |
|---|---|---|
| Latence action-image | **non mesurée** | un appel MCP coûte 4 à 5 s d'aller-retour, frais du connecteur et de l'agent compris ; il faut l'API REST et le flux pour une mesure à la milliseconde |
| Cadence du flux | non mesurée | pas d'outil de flux dans le MCP |
| Crédits décomptés par action | non mesurée | le MCP n'expose pas `GET /usage` ; `get_usage_summary` compte les gestes et les minutes, pas les crédits |
| Rythme d'un balayage (8 pas, 0,33 s) | **pris tel que documenté** | la marche fixe n'est pas observable sur une capture, seulement ses effets |
| Corpus de captures Instagram | sept captures, hors dépôt | faute d'un dossier `captures/` ignoré par git ; le corpus de C2 demande une centaine d'écrans nommés |
| Envoi de média, login | non fait | modifie le téléphone ou le compte |

## 5. Usage réel du parc, pour le calcul du forfait

Les sept derniers jours (`get_usage_summary`, `get_device_usage`), conduite à la main par une
seule personne : 731 minutes actives et 10 380 gestes pour l'agence, soit **par téléphone et par
jour environ 37 minutes et 525 gestes**. À 2 crédits le geste, environ 1 050 crédits par jour
hors captures et flux, soit 18 % des 6 000 inclus. C'est l'ordre de grandeur que la fiche
estimait pour notre profil simulé (295 actions, 22 minutes).

## 6. Conséquences

- **Détection.** Les signaux les plus simples pour Instagram ne sont pas statistiques :
  AssistiveTouch est allumé, et l'écran est recopié en permanence (barre d'état bleue,
  `UIScreen.isCaptured`). Les deux sont lisibles par une API publique, sur tout le parc ALI.
  AssistiveTouch vaut probablement aussi pour iRemotech, à vérifier de la même façon ; la recopie
  dépend de la façon dont iRemotech capture l'écran.
- **Geste.** Chez ALI, l'étage geste se réduit à choisir une course et un point de départ ; le
  profil de vitesse, la durée et la forme sont fixés par le boîtier. L'inertie existe, ce qui
  garde une variété de défilement réaliste en jouant sur la course seule.
- **Perception.** Capture à pleine définition, curseur visible juste après chaque geste,
  AssistiveTouch toujours présent dans un coin : les gabarits de C2 doivent masquer ces deux
  objets.
- **Réseau.** Roumanie et Orange 4G, fuseau du Pacifique : l'incohérence entre l'IP, l'opérateur
  et l'heure du téléphone est un signal de plus, à corriger par la sortie réseau choisie (D).

## 7. Suite proposée

1. Fait le 2026-11-09 pour un essai par course (section 3 bis). Reste : dix essais par course
   entre 150 et 200 px dans Reels, et un dossier `captures/` ignoré par git pour le corpus de C2.
2. Obtenir une clé d'API REST (`devices.read/snapshot/control/stream`) pour mesurer la latence, la
   cadence du flux et le décompte des crédits par `GET /usage`.
3. Lancer le même relevé sur l'iPhone iRemotech dès qu'il est loué : AssistiveTouch, curseur,
   inertie d'une action `path` contre le canal `control`.
