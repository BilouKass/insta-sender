# Passation du projet insta-sender

Écrite le 2026-11-28 pour reprendre le projet sur un autre appareil, avec ou sans Claude Code, sans
rien perdre du contexte. Elle dit d'abord comment réinstaller, puis l'état du projet, tout ce qui a
été fait, les règles à respecter, les pièges connus, et enfin tout ce qui reste à faire.

État de référence : branche **`telephones-api`**, commit **`5b9137e`** (2026-11-20), poussée sur
`origin`. La suite de tests complète passe à ce commit (lint ruff, format, mypy, pytest).

**Mise à jour du 2026-11-30.** `telephones-api` a été fusionnée dans **`main`** le 2026-11-28
(PR #1) : `main` est désormais la branche de travail. Le projet a été repris sur un Mac (macOS
arm64) ; ce qui a changé depuis est résumé dans `documentation/roadmap_technique.md`, section 0,
et signalé ci-dessous par « 2026-11-30 ».

**Mise à jour du 2026-12-05.** Un refactor de conception est en cours : la première partie est
commitée (`660e4fb`), l'étape de composition est faite ensuite. Ce qui a été fait, ce qui a
changé de place et ce qui reste sont en section 7.7.

**Mise à jour du 2026-12-09.** Ce qu'il reste à faire jusqu'à la V1 tient désormais dans une seule
liste, la ligne directrice : `documentation/roadmap_v1.md` (phases, tâches détaillées, critères de fin,
décisions qui débloquent). La section 7 ci-dessous garde le détail de ce qui a été fait.

Les documents de fond restent la source de vérité ; cette passation les résume et y renvoie :
`README.md`, `documentation/roadmap_technique.md`, `documentation/decisions.md`,
`documentation/conception/*`, `documentation/exploitation/mode_distant.md`.

---

## 0. Reprendre sur un autre appareil

### 0.1 Ce qui est dans git, et ce qui n'y est pas

| Élément | Dans git ? | Que faire |
|---|---|---|
| Code, tests, règles (`regles/`), documentation, déploiement | oui | `git clone` (branche `main` depuis le 2026-11-28) |
| `.env` (clé ALI Remote) | **non** | à recréer à la main, voir 0.3 |
| `donnees/` (état local d'exécution) | **non** | à copier depuis l'ancien PC, voir 0.4 |
| `captures/` (92 Mo, captures d'écran des téléphones) | **non** | à copier depuis l'ancien PC, voir 0.4 |
| Notes de mémoire de Claude Code | **non** | leur contenu utile est repris ici (sections 4, 5 et 6) |
| `.claude/` (réglages locaux de Claude Code) | **non**, volontairement | ne jamais l'ajouter au dépôt |

### 0.2 Installer

```bash
git clone git@github.com:BilouKass/insta-sender.git
cd insta-sender
uv sync --all-extras
```

Python 3.12 ou plus (`requires-python = ">=3.12"`), gestionnaire `uv`. Sous Windows, le projet a
été développé avec Git Bash et PowerShell 5.1 ; depuis le 2026-11-30 il tourne aussi sous macOS
arm64.

**`--all-extras` est nécessaire** (2026-11-30) : un `uv sync` seul n'installe pas les extras
`appareil` (Pillow, websockets), `api` ni `rapport`, et une dizaine de modules de tests ne se
chargent plus. Lancer les commandes depuis le dossier du dépôt : ailleurs, `uv run` ne trouve
pas le projet et répond « Failed to spawn: pytest ».

Vérifier que tout passe :

```bash
uv run ruff check insta_sender tests
uv run ruff format --check insta_sender tests
uv run mypy insta_sender
uv run pytest -q -p no:cacheprovider; echo "pytest code $?"
```

Lire le code de sortie de pytest lui-même. Un `pytest | tail` rend le code de `tail` et masque les
échecs : c'est arrivé le 2026-11-18 (commit `2b0c62b` poussé avec trois tests rouges, corrigé par
`e229cf3`).

Sans `captures/`, les tests qui lisent des captures réelles sont sautés (`skipif`) : la suite passe
quand même, mais elle vérifie beaucoup moins de choses. Copier `captures/` avant de toucher à la
perception.

### 0.3 Le fichier `.env`

Ne jamais afficher, coller ni commiter la clé. Variables utiles :

- `ALIREMOTE_APIKEY=` : la clé de l'API ALI Remote (à reprendre dans le compte ALI de l'agence).
- `INSTA_ALIREMOTE_APPAREIL=ph_7868eba358664b45ba99` : le seul téléphone que le test réel
  (`pytest -m appareil`) a le droit de toucher. La suite ordinaire exclut ce marqueur
  (`addopts = -m "not appareil"`) : ne jamais l'écraser par `-o addopts=""` quand la clé est là.
- `INSTA_PLATEFORME=aliremote` : sans elle, la plateforme par défaut est le **rejeu** (aucun
  téléphone touché). Les scripts de journée la posent eux-mêmes.
- `INSTA_PARTAGER_LES_NOTES` : faux par défaut, et doit le rester tant que Baptiste n'a pas décidé
  (une note partagée est une publication).
- Les anciennes clés `GEELARK_*` sont historiques (GeeLark abandonné le 2026-10-13) et inutiles.

La liste complète des paramètres : `uv run insta parametres` (lecture et écriture du `.env`).

### 0.4 L'état local à copier (`donnees/` et `captures/`)

- `donnees/affectations.json` : **le registre principal** des comptes sur les téléphones. Contenu au
  2026-11-28 : un seul compte, `avacamroll7`, sur `ph_7868eba358664b45ba99`, pseudo `avacamroll7`,
  fuseau `America/Chicago`, jour 0 le `2026-10-24`, niche `campagne_americaine`. À défaut de copie,
  le recréer :
  `uv run insta affectation ajouter avacamroll7 --telephone ph_7868eba358664b45ba99 --pseudo avacamroll7 --fuseau America/Chicago --debut 2026-10-24 --niche campagne_americaine`
- `donnees/comptes/` : l'état persistant de chaque compte (graine, personnalité tirée, quotas,
  historique de recherche). **Le perdre change la personnalité du compte** : à copier.
- `donnees/journees/<compte>/<date>.json` : le journal de chaque journée réelle (reprise sans
  rejouer une session après un arrêt).
- `donnees/echecs/<téléphone>/<date>/<compte>/` : les captures des échecs, des effets incertains
  (avec `_avant.jpg`) et des pubs refusées. Ce sont les témoins des diagnostics.
- `donnees/rapports/` : journaux des vraies journées (`organiser_AAAAMMJJ.log`, encodés en
  **UTF-16** par la redirection PowerShell) et rapports du simulateur à 10 000 comptes.
- `donnees/baux/`, `essai_e/`, `bac_a_sable/`, `sonde_aliremote/` : états de travail, utiles mais
  pas indispensables.
- `captures/` : le corpus de captures réelles du téléphone 1953 (`releve_1953*/`, `essai_reel/`).
  Hors dépôt parce qu'il montre des comptes tiers. Les tests de perception s'appuient dessus.
  `captures/releve_1953_compteurs/` contient les captures des journées du 16 au 18 novembre qui
  servent de tests de non-régression.

### 0.5 Claude Code sur le nouvel appareil

- Le dépôt utilise le plugin ECC. Son hook **GateGuard** (« Fact-Forcing Gate ») refuse la première
  commande Bash de chaque session et la première édition de chaque fichier tant que la réponse n'a
  pas énoncé : la demande en une phrase et ce que vérifie la commande ; pour un fichier, qui
  l'importe, ce qui change, les données lues ou écrites, la consigne citée. **Ne jamais le
  désactiver** (consigne de Baptiste). Dans un lot d'éditions parallèles, seule la première édition
  d'un fichier est refusée : la rejouer.
- Les notes de mémoire de Claude vivaient dans `~/.claude/projects/<projet>/memory/` sur l'ancien
  PC. Elles ne suivent pas le dépôt. Les sections 4 à 6 ci-dessous en reprennent tout le contenu
  utile ; sur le nouvel appareil, demander à Claude de relire `PASSATION.md` en début de session
  suffit.
- Le MCP d'ALI Remote (outils `capture_screen`, `tap_device`, `close_app`…) est un connecteur du
  compte Claude, pas du dépôt : il faut l'avoir branché sur le nouvel appareil pour faire des relevés.

---

## 1. Le projet en une page

**But.** Faire le warmup automatique de comptes Instagram sur des iPhones physiques, loués chez
**ALI Remote**, comme le ferait une personne : à des heures plausibles, avec des durées qui ne se
répètent jamais, des gestes de vrai doigt, et sans que deux comptes se ressemblent. Les règles du
warmup viennent du client (Baptiste et son associé non technique font l'interface avec lui) et vivent
dans `regles/warmup_client.yaml`.

**Le canal.** Notre code ne tourne pas sur l'iPhone. L'API ALI donne des captures JPEG, un pointeur
(tap, balayage) et des actions système. Toute la perception se fait sur l'image (zones, couleurs,
corrélations relevées sur le téléphone). Chaque opération coûte des crédits ALI : action 2, capture 10,
minute de flux 20 ; environ 6 000 crédits inclus par iPhone et par jour, remis à zéro à minuit UTC,
0,45 $ le millier au-delà ; 49 $ par iPhone et par mois.

**Le téléphone de test.** Le « 1953 » : `ph_7868eba358664b45ba99`, iPhone SE 2e génération, captures
750 × 1334, en Roumanie (4G Orange). AssistiveTouch y est allumé et déplacé dans le coin en haut à
droite (zone interdite à tout geste : x 610–750, y 0–145). Les deux autres téléphones de l'agence
(VELURE), **2217 et 1991, ne doivent jamais être touchés**.

**Le compte de test.** `avacamroll7`, affecté au fuseau du Texas (America/Chicago), jour 0 du
protocole le 2026-10-24, donc au jour 25 le 2026-11-18, c'est-à-dire en phase de **maintien**. Niche
`campagne_americaine` (validée provisoirement, termes plus précis attendus de Baptiste).

**L'architecture.** Couches à dépendances strictes, contrôlées par `tests/test_architecture.py` :
`scenario` (règles, programme) → `comportement` (lois, personnalité) → `action` (port `Executant`,
exécutant simulé et **exécutant réel**, paquet `action/reel/`) → `perception` (écrans lus sur l'image) et
`geste` (main humaine) → `transport` (ALI Remote REST + WebSocket). Autour : `session` (moteur de
session et parcours d'une journée), `simulation` (simulateur de flotte), `orchestration` (organisateur d'un téléphone), `persistance`
(JSON, SQLite), `interface` (CLI `insta` et API FastAPI), `acces` (mode distant : utilisateurs,
passkeys, clés SSH, audit), `configuration`, `compte`, `contenu`.

**Les commandes.** `uv run insta --help` : `simuler`, `organiser`, `regles`, `compte`, `parametres`,
`api`, `appareil`, `affectation`, `utilisateur`, `connexion`, `audit`. Outils :
`outils/essai_reel.py` (une courte session réelle), `outils/mesure_variabilite.py`,
`outils/rapport_graphique.py`, `outils/demonstration_journee.py`.

---

## 2. Les branches

- `main` : **la branche de travail** depuis le 2026-11-28, date à laquelle `telephones-api` y a
  été fusionnée (PR #1, merge `b0ac7b9`). Tout le travail réel (téléphones, exécutant,
  perception, organisateur, mode distant) y vit désormais.
- `telephones-api` : fusionnée dans `main` le 2026-11-28 ; ne plus y travailler.
- `archive/geelark` : l'ancienne voie GeeLark, abandonnée le 2026-10-13.
- `api-web`, `demo-web` : branches de l'API web du 2026-11-09, déjà fusionnées dans `main`.

Conventions de commit (consignes de Baptiste) : messages en français **sans accents**, terminés par
`Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>` ; **jamais `--amend`** (corriger par un
nouveau commit) ; **pousser et ouvrir une PR seulement quand Baptiste le demande** ; ne jamais
ajouter `.claude/` ni `captures/`.

---

## 3. Ce qui a été fait, en détail

### 3.1 Cadrage, moteur statistique, simulation (2026-09-12 au 2026-10-22)

- Moteur statistique et démonstrateur (septembre) ; note, repost, personnalité par compte
  (`scenario/personnalite.py`, état persistant `compte/etat.py`, dépôt JSON), jour de rupture
  après le warmup, contraintes de non-répétition. Arbitrages de calibration dans la section 5.3.
- Graphe d'interaction Instagram (2026-09-27), essai GeeLark (octobre) puis **abandon de GeeLark**
  le 2026-10-13 (`1ec387b`, retour à l'arbre d'avant, iRemotech retenu alors).
- C1, fin de la V1 (`f4eb1e6`, 2026-10-20) : ligne de commande, SQLite, contraintes, simulateur de
  flotte. Simulateur deux fois plus rapide (10 000 comptes en 7 min 50 s), rapports graphiques et
  prix de revient (2026-10-21), diagrammes de classes (`6ef85ca`, 2026-10-22).

### 3.2 ALI Remote, API web, fondations (2026-11-09 au 2026-11-11)

- **Sonde ALI par le MCP** (`f22f75e`, rapport `documentation/sonde_aliremote.md`) ; contrats de
  plateforme interchangeables ; adaptateur ALI testé sur un serveur simulé.
- **API HTTP FastAPI** (`12d95ab` et suivants) : opérations communes à la CLI et à l'API, édition du
  fichier de règles par lots d'opérations avec versions et historique, simulations en tâches de fond,
  schéma OpenAPI, page de démonstration `/demo` (`insta_sender/interface/demo/index.html`) et bac à
  sable (`insta api servir --bac-a-sable`).
- **Décision Q1, 2026-11-10 : ALI Remote est le transport principal** ; iRemotech reste une option
  non écrite (`INSTA_PLATEFORME=iremotech` répond `plateforme.indisponible`, voulu).
- Fiabilité du transport ALI (coupures réseau, canal live, flux coupé, accusés), écriture atomique,
  **matrice de dépendances des couches** testée, **port `Executant`** et empreinte figée du
  simulateur (`tests/test_empreinte_simulation.py` : un tirage qui bouge fait échouer les tests).
- **Coût en crédits ALI** dans les règles (section `facturation`) et les rapports (2026-11-11).
- Refactor de l'interface : modèle unique de demande de simulation, opérations en paquet, routeurs
  par ressource, CLI sans variable globale.

### 3.3 L'exécutant réel, tranche par tranche (2026-11-11 au 2026-11-16)

Chaque tranche : un relevé sur le 1953 (captures dans `captures/`), la perception, l'exécutant, des
tests, puis un essai réel.

- **Reels** (2026-11-11) : regarder, aimer, défiler, onglet Reels, reel précédent, repassage ;
  perception relative (la colonne de droite se retrouve par corrélation de son profil blanc) ; cœur
  aimé reconnu en rouge, rose-magenta, orange-rouge et rouge sombre.
- **Gestes humains** (2026-11-11) : style moteur par compte tiré de la graine (doigt, biais et
  précision du tap, couloir et angle des balayages), tirages par geste, pauses ; valeurs sourcées
  dans `regles/gestes_humains.yaml` (plusieurs sont des hypothèses à recaler sur le réel).
- **Profil de l'auteur** (T2, T3) : ouvrir le profil par le pseudo, stories à la une, posts récents,
  abonnements, retour. Aucune action de profil publique (suivre…) : elles échouent sans geste.
- **Feuilles et écrans inattendus** (2026-11-12) : une demi-feuille se ferme d'un tap au-dessus
  d'elle, une feuille pleine par un long balayage parti de son contenu, un autre onglet par l'onglet
  Reels. Garde-fous : arrêt après 3 échecs identiques d'affilée, ou 5 échecs sans geste réussi entre
  deux ; arrêt si le temps saute (ordinateur endormi).
- **Sessions réelles et organisateur** (phases A, B, E, 2026-11-12 et 13) : la main d'un compte
  persistée, plusieurs comptes sur un iPhone sans synchronie, journée en trois temps (préparer,
  jouer, clore), registre des affectations, plan du jour persisté et repris après un arrêt,
  **`insta organiser`** (un processus par téléphone, plafond de crédits, butée = plafond + 100 pour
  toujours pouvoir fermer Instagram), mode `--accelere` (sessions réelles, attentes sautées).
- **Fil d'accueil** (phase F, 2026-11-13) : rangées d'actions trouvées par corrélation du signet,
  likes, carrousels, profil depuis un en-tête.
- **Ouvrir et fermer Instagram** (2026-11-14) : ouverture par un tap sur son icône de l'écran
  d'accueil (jamais `app_launch` ni `open_url`), fermeture par le sélecteur d'apps (`app_close`) à la
  fin de chaque session.
- **Recherche thématique** (R1 à R5, 2026-11-15) : vocabulaire des niches (`regles/niches.yaml`),
  termes tirés par le moteur, champ de recherche, résultats, résultat ouvert en plein écran
  (visionneuse ou reel), retours par le chevron.
- **Enregistrer** (S1, S2, 2026-11-15) : le signet sur les trois surfaces, jamais sur un signet déjà
  plein ; la feuille « Add to collection » se referme ; captures des échecs gardées par
  l'organisateur.
- **Messages et note musicale** (chantier M, `69fa047`, 2026-11-16) : onglet Messages, rangée des
  notes, éditeur, sélecteur de musique, écoute d'extraits, choix ; joué en réel jusqu'au bouton
  « Share » puis abandonné (« Discard ») : **rien n'a été partagé**. Instagram accepte une note
  musicale sans texte. Sans `INSTA_PARTAGER_LES_NOTES`, la note ne s'ouvre même pas (l'ouvrir pour
  l'abandonner coûterait environ 250 crédits à chaque passage).

### 3.4 Mode distant de l'API (W1 à W4, 2026-11-15 et 16)

Plusieurs personnes avec des rôles (lecture, opérateur, admin) ; connexion par **passkey** dans le
site ou par **clé SSH** en ligne de commande (`insta connexion`, même jeton JWT de 30 minutes) ;
HTTPS par Caddy devant l'API, qui reste sur 127.0.0.1 ; journal d'audit ; organisateur lancé et
arrêté par l'API (service systemd sur le serveur). Écrit, testé en local, et toute la chaîne jouée
le 2026-11-16 sur une Ubuntu 24.04 jetable en WSL (`installer_serveur.sh` corrigé : journal de
Caddy, relances, clé de déploiement pour cloner le dépôt privé). Tout est prêt dans `deploiement/`
et `documentation/exploitation/mode_distant.md` ; **il manque le serveur** (section 7.4).

### 3.5 Les vraies journées et ce qu'elles ont corrigé (2026-11-15 au 2026-11-20)

| Jour | Mode | Résultat | Corrections |
|---|---|---|---|
| 2026-11-15 | normal | aucune session jouée : l'organisateur s'est arrêté juste après le lancement (PC en veille) | — |
| 2026-11-16 | normal | 2 sessions, ~2 000 crédits ; le soir arrêté par 5 « pas en plein écran » sur un reel ouvert depuis la recherche | `1810080` |
| 2026-11-18 | `--accelere` | 4 sessions, ~2 350 crédits ; 2 pubs refusées, aucune aimée ; après-midi et soir arrêtés | `4131f78`, `2b0c62b`, `e229cf3`, `5b9137e` |

Les corrections, dans l'ordre :

- **Compteurs absents** (`1810080`) : quand une icône de la colonne n'a pas de compteur (zéro
  commentaire, zéro repartage, likes masqués), tout ce qui est au-dessus descend de **51 px**, la
  colonne restant ancrée en bas sur le menu « ≡ ». Profil de référence étendu jusqu'au menu (y 1185)
  et au-dessus de la colonne (contour du cœur vide) ; 16 variantes sans un ou plusieurs des quatre
  compteurs du bas, toutes jugées sur les mêmes lignes ; compteur du cœur jugé à part (présent par
  défaut). Validé sur 845 captures : aucune lecture juste n'a changé.
- **Jamais les pubs** (`ba8db6e`) : consigne de Baptiste du 2026-11-17. Ni like, ni enregistrement,
  ni ouverture du profil sur une pub. Reels et plein écran : libellé « Ad » sous le menu.
  Fil : bande d'appel à l'action « Sign up › » au-dessus de la rangée. Raison `publicite`, comptée
  comme un choix (pas comme un échec).
- **Carte entre deux reels** (`4131f78`) : après un défilement, si la colonne disparaît en restant
  sur les Reels (carte « Lately you've been into », encart), c'est un reel suivant, pas un échec.
  Les captures des pubs refusées sont gardées (5 par session au plus) pour juger les règles.
- **Plein écran** (`2b0c62b`) : un résultat ouvert se reconnaît aussi à son **chevron blanc** de
  retour (masque `perception/catalogue/chevron_ouvert_750x1334.json`), ce qui débloque une pub ouverte
  sans colonne lisible ; les onglets Reels et accueil reviennent par le chevron ; une feuille
  « Likes » ouverte en plein écran se referme d'un tap au-dessus ; un effet incertain garde aussi la
  capture d'avant le geste (`..._avant.jpg`).
- **Sûreté du chevron** (`e229cf3`) : le chevron n'est tapé que s'il est vu, ou si l'exécutant a
  lui-même ouvert un résultat. Sinon, une barre d'onglets mal lue sur l'onglet Reels aurait fait
  taper en haut à gauche, sur le **« + » de création**.
- **Cœur des photos en carrousel** (`5b9137e`) : la visionneuse rigide plaçait le cœur 51 px trop bas
  quand le repartage a un compteur ; le tap tombait sur le compteur des likes (cause de la feuille
  « Likes » du 18). En plein écran, le cœur se lit d'abord avec le catalogue à variantes
  (`ORDRE_DU_COEUR`), la visionneuse en secours (elle reste juste sur fond blanc).
- **Libellé « Ad » du fil** (`5b9137e`) : second signe indépendant de la bande, le mot court « Ad »
  sous le pseudo de l'en-tête (25 px de large, contre 78 et plus pour toute autre ligne). Il repère
  une pub dont la bande est hors de l'écran.

---

## 4. Consignes de Baptiste à respecter

- **Aucune action publique au-delà du like** (et des stories regardées) sans son accord. Ne jamais
  toucher un bouton « Follow ». Le follow et le repartage sont interdits à ce jour.
- **Jamais les pubs** : ni like, ni enregistrement, ni ouverture du profil.
- **Le partage de la note musicale reste coupé** (`INSTA_PARTAGER_LES_NOTES` faux) : c'est une
  publication, la décision lui revient.
- **Fermer Instagram** à la fin de chaque interaction avec un téléphone ALI (sonde, relevé, essai)
  et de chaque session. Ne jamais lancer `app_close` depuis l'écran d'accueil (il fermerait une autre
  application). Après une interaction à la main par le MCP : `close_app`, puis une capture.
- **Ne pas toucher les téléphones 2217 et 1991.** Ne jamais ouvrir Instagram ni agir sur un compte
  sans son accord.
- **Aucun mot de passe** saisi par Claude. **Aucun réglage système** du téléphone, sauf
  AssistiveTouch (déjà déplacé sur le 1953).
- **Créer une automatisation ALI** (visible de toute l'agence) demande son accord.
- **Ne jamais afficher la clé ALI.**
- **Pousser et ouvrir une PR seulement sur demande.** Commits en français sans accents, avec la ligne
  Co-Authored-By ; jamais `--amend`.
- **Ne jamais désactiver GateGuard.**
- **Le PC de Baptiste ne reste pas allumé la nuit** (il se met en veille) : pour une vraie journée,
  proposer `insta organiser --accelere` (toutes les sessions jouées d'affilée) ou une session de
  jour, plutôt qu'une nuit entière. Le test réel de validation attend le VPS.
- Il veut être **challengé** sur ses choix, pas suivi aveuglément ; il est M1 en informatique, seul
  mainteneur, et préfère valider la conception avant le code. Nommage en français.
- Figures : un export global, des couleurs plutôt que des formes, 1 à 10 comptes par iPhone,
  flotte jusqu'à 10 000 ; toujours donner la commande qui régénère.

---

## 5. Connaissances techniques non évidentes

### 5.1 Perception sur le 1953 (750 × 1334)

- **Colonne de droite des Reels** : corrélation du nombre de pixels blancs par ligne (x 664–716) avec
  `perception/catalogue/colonne_reels_750x1334.json`. Une bannière « Not interested / Interested »
  remonte tout de 96 px ; un compteur absent fait descendre le dessus de 51 px. La vignette de la
  musique remplace parfois le menu : chaque variante se juge aussi sans le menu. Masquer des lignes
  pour comparer des variantes est un piège (une variante gagne à tort devant un ciel clair) ; compter
  le rouge comme de l'encre aussi (une pompe à essence rouge passe pour un cœur aimé).
- **Visionneuse** (photo ouverte depuis la recherche) : catalogue rigide
  (`colonne_visionneuse_750x1334.json`, cœur en y 711) ; pour le cœur, le catalogue à variantes passe
  d'abord. Reel plein écran depuis Explorer : catalogue des Reels décalé de +98.
- **Cœur aimé** : teinte de 300 à 40 degrés, saturation et valeur fortes. L'erreur doit aller du côté
  sûr : un cœur aimé pris pour vide ferait retirer le like, donc jamais de tap sur un cœur rouge ; la
  couleur se lit là où l'on tape.
- **Pseudo de l'auteur** : bord gauche x 118–146 juste après l'avatar ; un reel en collaboration n'a
  pas de pseudo lisible (on n'ouvre rien) ; signature du pseudo tolérée à 3 px pour reconnaître le
  même auteur malgré une mise en page qui bouge.
- **Barre d'onglets** : il faut ses cinq icônes (une grille grise de profil imitait une barre) ; le
  curseur gris laissé par le dernier tap ne la cache plus.
- **Fil** : rangées par corrélation du signet (vide ou plein) ; attendre l'inertie (1,5 s) après un
  balayage avant de taper.
- **Pubs** : Reels, « Ad » 75 à 105 px sous le trait haut du menu ; fil, bande « Sign up › » ou
  « Ad » sous le pseudo. Une pub capturée en plein défilement, libellé coupé, passe inaperçue.
- **Feuilles** : une demi-feuille (commentaires, partage, « Likes ») se ferme par un tap au-dessus
  d'elle, jamais par un balayage depuis sa poignée (il finirait sur un contact ou un emoji, qui
  enverrait quelque chose). Un balayage parti de y < 80 ouvre le Centre de notifications ; depuis le
  bas, le Centre de contrôle.
- **Stories** : ne jamais toucher le cœur, l'envoi ni les autocollants ; une story qui se ferme seule
  fait tomber la croix sur le menu « … » du profil (Report/Block) : fermer par un balayage vers le bas.

### 5.2 ALI Remote

- Un balayage REST est une marche fixe de 8 pas en 0,33 s : notre geste ne choisit que la course et
  le départ. Les Reels changent de reel entre 150 et 200 px de course.
- Le MCP garde le téléphone environ 30 s après un geste : un essai lancé juste après est refusé.
- Coût mesuré : environ 112 crédits par minute de session ; 2 à 3 comptes par téléphone tiennent
  dans le forfait de 6 000 ; 5 comptes coûteraient environ 12 000 crédits par jour.

### 5.3 Calibration (ne pas refaire à l'aveugle)

- Personnalité : ICC entre 0,4 et 0,8 sur ce que le client ne borne pas ; budget 0,3 à 0,6 et nombre
  de sessions 0,2 à 0,5 sur ce qu'il borne ; corrélation d'un jour à la veille entre 0,1 et 0,3 portée
  par l'humeur. Le like est gardé vers 0,4 par choix : ne pas resserrer la patience pour le like.
- Les bornes du client s'appliquent à chaque compte ; le temps passé est un minimum.
- Jour de rupture seulement après le warmup, stable, le week-end pour la majorité ; les journées
  normales restent dans 15 à 25 min.
- Avant de toucher à la personnalité : `uv run python outils/mesure_variabilite.py` et
  `tests/test_variabilite.py`. Toute modification qui change un tirage fait échouer l'empreinte du
  simulateur : la refiger exprès, jamais par accident.
- L'empreinte hache minutes et durées **au millionième** depuis le 2026-11-30 (`ca4e605`) : `exp`,
  `log` et `pow` de la libm, sous les tirages de numpy, diffèrent d'un bit entre Windows et macOS
  arm64, et le `repr` complet faisait échouer le test sur Mac sans qu'aucun tirage n'ait bougé. La
  nouvelle valeur a été calculée sur Mac : **la confirmer une fois sous Windows**.

### 5.4 Windows

- `uv run … *> fichier` sous PowerShell 5.1 écrit en UTF-16, et la première ligne de stderr apparaît
  comme une erreur `NativeCommandError` : c'est sans conséquence.
- Le script de journée (modèle : `journee_20261118.ps1`, qui vivait dans le dossier temporaire de la
  session sur l'ancien PC) appelle `SetThreadExecutionState` pour que Windows ne dorme pas pendant
  l'organisateur, pose `INSTA_PLATEFORME=aliremote`, puis lance
  `uv run insta organiser --telephone ph_7868eba358664b45ba99 --plafond-credits 3000 [--accelere]`
  vers `donnees\rapports\organiser_AAAAMMJJ.log`. À réécrire sur le nouvel appareil.

### 5.5 macOS (2026-11-30)

- `uv sync --all-extras`, et toujours depuis le dossier du dépôt (voir 0.2).
- `interface/organisateurs.py` teste `sys.platform == "win32"` et non `os.name == "nt"` : mypy ne
  restreint que le premier, et `subprocess.CREATE_NEW_PROCESS_GROUP` n'existe que sous Windows.
- Un Mac se met aussi en veille : pour une journée réelle, lancer l'organisateur sous
  `caffeinate -i` (l'équivalent de `SetThreadExecutionState`).

---

## 6. Où en sont les décisions

Tranché : ALI Remote (Q1) ; fuseau du Texas pour avacamroll7 ; niche `campagne_americaine` provisoire ;
jamais les pubs ; partage des notes coupé ; changement de compte reporté ; un mode distant avec
passkeys et clés SSH.

Ouvert côté client (`documentation/decisions.md`, sections 4 et 5) : dix points sur la publication
pendant le warmup (photo de profil, reel et carrousel neufs chaque jour en maintien, coût du scroll
autour des publications) ; fuseau et proxy (tout aux États-Unis recommandé) ; contradiction audience
française du jour 1 contre audience américaine ; cible de 20 à 30 % de reels aimés sans référence
mesurée ; un ou plusieurs comptes par téléphone ; qui crée les comptes ; fournisseur de proxies ;
statistiques et choix du contenu.

---

## 7. Ce qu'il reste à faire, en détail

La liste à jour et ordonnée est `documentation/roadmap_v1.md` ; cette section garde l'historique et
le détail technique de chaque chantier.

### 7.1 Valider en réel les corrections du 16 au 20 novembre (bloqué : attend le VPS)

Décidé par Baptiste le 2026-11-20 : ce test se fera quand le serveur sera en place. Rien de ce qui
a été corrigé depuis `1810080` n'a encore tourné sur le téléphone.

À lancer : une vraie journée d'avacamroll7 sur le 1953 (en `--accelere` tant que l'organisateur
tourne sur le PC de Baptiste, ou en service sur le serveur). Puis lire le journal et
`donnees/echecs/`, et vérifier :

1. aucun « pas en plein écran » ni « pas de barre d'onglets » en boucle après une recherche ;
2. les likes en plein écran tombent sur le cœur (aucune feuille « Likes » ouverte) ; s'il en reste un
   incertain, lire sa capture `_avant.jpg` ;
3. aucune pub aimée ; les captures `*_publicite.jpg` sont toutes de vraies pubs (sinon, une règle se
   trompe) ;
4. dans le fil, regarder si des pubs passent sans être reconnues (la règle du fil n'a été calée que
   sur une seule pub, hofstrau) ;
5. le coût réel par session reste proche de l'estimation (~112 crédits par minute).

### 7.2 La publication (le chantier suivant, en partie bloqué)

avacamroll7 est en maintien : le protocole voudrait un carrousel et un reel par jour (J3 à J11 :
un post et deux stories par jour, stories épinglées à la une au J8, premier reel au J11). **Le
logiciel n'a encore rien publié** (le profil montrait 14 posts, 256 abonnés et deux stories à la
une, « mee » et « moments », le 2026-11-30 : faits à la main). La simulation sait déjà placer les publications
(`scenario/placement_publications.py`, `insta_sender/contenu/`) ; l'exécutant réel joue les stories et le post
(à blanc jusqu'ici), et refuse encore le carrousel et le reel (`non supportee`).

Faisable tout de suite, sans rien publier : relever les écrans de création (bouton « + », post,
story, épingler à la une, reel, carrousel) jusqu'au bouton final, sans le toucher, comme pour la note.

Il faut ensuite : la perception de ces écrans, les actions de l'exécutant, un `PublicateurAppareil`,
le branchement de la moulinette ffmpeg de Baptiste et du registre de dérivation.

Ce qui dépend de Baptiste : les médias du client ; l'accord de publier pour de vrai ; la façon de
mettre les médias sur le téléphone (ALI sait pousser des médias dans la galerie) ;
`INSTA_PARTAGER_LES_NOTES` ; les dix questions client sur la publication.

**Avancement du 2026-11-30 (chantier B, rien publié).**

- Fait :
  - **Transport** : envoi, retrait et liste des médias (`insta appareil media
    lister|envoyer|retirer`), voir `api_aliremote_implementee.md` 4.7.
  - **Relevé de la story et du profil** sur le 1953 : `captures/releve_publication/`, hors dépôt.
  - **Perception** : `perception/ecran_creation.py` reconnaît les cookies, « New post », la caméra,
    « Add to story », l'éditeur de story, le profil, et un post ouvert depuis le profil.
  - **Exécutant** : `action/publication.py` (aujourd'hui `action/reel/surfaces/publication.py`) joue `publier_story_modele`,
    `publier_story_lifestyle`, `consulter_stats` et, le soir, `publier_post`. L'option `publier` est fausse par défaut, et
    le mode `publication_a_blanc` sert aux essais.
  - **Essai à blanc réussi** : `outils/essai_publication.py`, 5e essai, `captures/essai_publication/`.
- Gestes faits sur le 1953 avec l'accord de Baptiste :
  - la fenêtre des cookies d'Instagram, apparue à l'ouverture, a reçu « Decline optional
    cookies » ;
  - la fenêtre d'iOS « Delete Always » a été acceptée, et les retraits de médias passent seuls.
- **Le post, débloqué le soir même** (Baptiste a permis de déplacer AssistiveTouch) :
  - **relevé** jusqu'à « Share » (`captures/releve_publication/` 30 à 49), sans publier ;
  - **perception** : `perception/ecran_post.py` reconnaît « New post » (en-tête à y 45 ou 85,
    « Next » visible ou caché), l'éditeur, la légende, sa saisie, la feuille de musique et
    l'abandon ; la case choisie, voilée de blanc, se reconnaît par corrélation ;
  - **AssistiveTouch** : `perception/assistive.py` le retrouve par différence de deux captures
    (translucide, il ne se reconnaît pas à sa forme). L'exécutant le glisse au milieu du bord
    droit sur « New post » (y 505), sa zone interdite le suit, puis il le range dans son coin sur
    un écran immobile, quoi qu'il arrive ; s'il ne revient pas, la session s'arrête
    (`AssistiveBloque`) ;
  - **exécutant** : `publier_post` (légende par `legendes_publication`, musique suggérée si
    `musique_post`), « Share » seulement si `publier` ; jamais « Save draft » ;
  - **essai à blanc réussi** sur le 1953 (`outils/essai_publication.py --genre post --legende Test
    --musique`, `captures/essai_publication/post_deuxieme`) : bouton écarté puis rangé, légende
    saisie, musique ajoutée, « Discard », retour au fil. Le premier essai avait buté sur le fondu
    qui suit « Discard » (deux captures illisibles) : corrigé, l'exécutant attend.
- **Les stats** : lues dans le suivi Instagram d'ALI (`insta stats comptes`, `insta stats
  publications`), gratuit, sans écran ; voir `api_aliremote_implementee.md` 4.8.
  `consulter_stats` reste le geste humain (aller voir son profil).
- **À savoir** :
  - le « + » rouvre la création dans le dernier mode employé (POST, STORY…), et l'exécutant
    passe au mode voulu ;
  - renvoyer un fichier identique à un fichier retiré échoue chez ALI : chaque média doit être
    unique ;
  - un tap à l'aveugle sur le profil, pendant le relevé, a abonné avacamroll7 à un compte
    (following 17 → 18) ; Baptiste a dit de le laisser. Depuis, chaque geste se décide sur une
    capture lue.
- **Le 2026-12-01** (plan validé par Baptiste : carrousel, chaîne de contenu, budget, rapport) :
  - **carrousel** : relevé de « Select » (captures 60 à 78), `publier_carrousel` ; médias
    reconnus en couleur parmi les sept cases récentes (deux images de même dessin se
    confondaient en gris), voile et pastilles vérifiés ; deux essais à blanc réussis sur
    le 1953. Une fois, la croix de l'éditeur a ouvert le centre de notifications d'iOS
    (capture 78) : session arrêtée, bouton rangé, Instagram fermé ; cause non établie ;
  - **chaîne de contenu** (`orchestration/contenu.py`) : `INSTA_BIBLIOTHEQUE`,
    `INSTA_PUBLIER`, `INSTA_PUBLICATION_A_BLANC`, modèle à l'affectation ; dépôt le matin
    noté au journal, médias et légendes à l'exécutant, retrait le soir, reprise ;
    `MoulinetteMinimale` en attendant la librairie ffmpeg. Une vraie journée à blanc
    reste à jouer (sur le serveur) ;
  - **plafond de l'agence** (`INSTA_PLAFOND_AGENCE`, forfait inclus par défaut) ;
  - **rapport de flotte** : `insta flotte rapport`, `GET /flotte/rapport`.
- **Reste** :
  - le reel : une vidéo (la moulinette, ou une vidéo neutre fabriquée par ffmpeg) ;
  - une vraie journée de la chaîne, à blanc, sur le serveur ;
  - B8 : première vraie publication, sur l'accord explicite de Baptiste ;
  - B9 : la moulinette ffmpeg ;
  - trois copies orphelines d'une image de test (neutre_b) dans la galerie du 1953, qu'ALI croit
    retirées : à effacer par Photos, sur décision de Baptiste.

### 7.3 Plusieurs comptes par téléphone (reporté, bloqué)

Relire `documentation/conception/changement_de_compte.md`. Brique ALI `warmup_switch_account` ;
l'automatisation n'existe pas par défaut et doit être créée (accord de Baptiste, visible de toute
l'agence). Point d'accroche : `PosteAppareil.preparer_compte`
(`insta_sender/orchestration/poste.py`), qui existe mais ne fait rien aujourd'hui ;
`insta organiser` refuse un téléphone à plusieurs comptes (erreur `non_ecrit`), verrou à lever après
une sonde. Le second compte n'était pas connecté sur le 1953 au 2026-11-13. Coût : environ 2,5
comptes par téléphone dans le forfait.

### 7.4 Le serveur (bloqué : Baptiste doit louer un VPS et un domaine)

Un VPS Ubuntu 24.04 (environ 5 € par mois) et un nom de domaine. Puis suivre
`documentation/exploitation/mode_distant.md`, section 5 : lancer `deploiement/installer_serveur.sh`,
ajouter la clé de déploiement sur GitHub au premier passage, remplir `deploiement/env.distant.exemple`,
inscrire les passkeys sur le vrai domaine, puis lancer l'organisateur en service
(`--jours 0`, sans fin). C'est ce serveur qui permettra des journées complètes sans le PC de Baptiste.

### 7.5 Dettes et petits chantiers connus

- Un pseudo suivi d'un badge vérifié n'est pas toujours lu (sallie.gracee) : aucun geste, sans
  danger, mais le profil ne s'ouvre pas.
- Une pub capturée en plein défilement n'est pas reconnue sur cette capture-là.
- Lire une capture des Reels prenait environ 240 ms (mesure sous Windows, sur les vraies captures).
  Le 2026-11-30, les lectures de zones par `getpixel` sont passées à une tranche numpy
  (`lire_zone_rvb`, identique pixel pour pixel, testé) : sur une image synthétique, 23 → 21 ms par
  lecture, le reste étant le décodage JPEG et `_zone_pseudo` (un `min` sur toute l'image). **À
  remesurer sur le corpus `captures/`**, absent du Mac : le coût réel vient peut-être d'un chemin
  que l'image synthétique ne prend pas (colonne trouvée, variantes du cœur).
- La niche `campagne_americaine` attend des termes plus précis de Baptiste.
- Fait le 2026-11-30 : les défauts de simulation ne sont plus recopiés dans la page de
  démonstration ni dans les `--debut` des outils ; une seule source, `DemandeSimulation`.
- Fait le 2026-11-28 : `telephones-api` fusionnée dans `main`.
- Fait le 2026-11-30 : `documentation/roadmap_technique.md`, section 0, à jour.

### 7.6 Hors périmètre tant que Baptiste ne le demande pas

Le follow, le repartage, les commentaires ; la création de comptes ; iRemotech.

### 7.7 Refactor de conception (2026-12-05, en cours)

Suite de l'audit de conception du 2026-11-30, relancé le 2026-12-05. But : un code modulaire, à
couplage faible. Points 1 à 6 ci-dessous commités et poussés (`660e4fb`) ; point 7
(composition) fait ensuite, sur demande de Baptiste, après une analyse au graphe (graphify).

**État vérifié à l'arrêt.** Ruff, format, mypy et pytest passent. L'essai du moteur en rejeu,
graine fixe, joue exactement la même chose avant et après le refactor : 90 actions, mêmes
issues, mêmes 24 gestes au pixel, 558 crédits. Commande de cette comparaison :
`uv run python outils/essai_reel.py --rejeu --moteur --graine 7 --plafond-credits 5000 --minutes 6`.
Rien n'a tourné sur un vrai téléphone.

**Fait, dans l'ordre.**

1. **Contrats de transport.** `Plateforme.fermer()` et `Appareil.consommation_agence()` font partie
   des contrats (`transport/appareil.py`) ; le rejeu les implémente. Les deux
   `getattr(…, "fermer")` et le `getattr(…, "consommation_agence")` ont disparu.
2. **Cycle et géométrie.** `ConfigurationApi` et ses aides sont sortis d'`interface/api.py` vers
   `interface/configuration_api.py` : le cycle `api` ↔ `routes` (15 modules) n'existe plus.
   `Zone` vit dans `perception/geometrie.py` ; les lecteurs d'écran ne dépendent plus
   d'`ecran_reels.py` pour un rectangle.
3. **`DemandeAction` typée.** Le moteur donne `vitesse` et `rang` en champs ; `detail` ne sert
   plus qu'au journal. `vitesse_du_detail` et `rang_du_detail` (les regex) sont supprimées.
   Test ajouté : `test_le_moteur_donne_vitesse_et_rang_en_champs_types`.
4. **`ExecutantReel` découpé** en paquet `action/reel/` (l'import
   `from insta_sender.action.reel import ExecutantReel` ne change pas) :
   - `pilote.py` : la seule porte vers l'appareil ; les 27 `if self._main is None` sont devenus
     des aides (`taper`, `balayer_haut`…) qui prennent le geste exact du mode sans main, donc
     identique au pixel ; les 11 gestes qui partaient sans passer par `_geste` passent par
     `jouer_sans_verifier`, qui refuse lui aussi les zones interdites ;
   - `regard.py` (lectures d'écran), `navigation.py` (surface, pile, onglets, retours,
     rétablissements), `suivi.py` (garde-fous, captures d'échecs), `catalogues.py`,
     `constantes.py` ;
   - `surfaces/` : une classe par surface (reels, plein écran, profil, fil, signet, recherche,
     messages, application, publication). Chacune déclare sa table d'actions, rangée par
     `(nom, surface courante)` : les branches `if surface is FIL/PLEIN_ECRAN` d'`aimer`,
     `défiler` et `ouvrir un profil` ont disparu. `PublicationMixin` et son
     `# type: ignore` aussi ;
   - les médias et légendes du jour passent par `executant.publication.recevoir(...)`, plus par
     des dictionnaires affectés de l'extérieur.
5. **Paquet `session`.** `simulation/moteur.py` et `simulation/parcours.py` sont devenus
   `session/moteur.py` et `session/parcours.py` : les vraies journées s'en servent.
   `orchestration` ne dépend plus de `simulation`. Matrice des couches et mypy à jour.
6. **Validateurs.** `valider_semantique` (215 lignes, complexité 90) est découpée en six contrôles
   (`_verifier_interdictions`, `_verifier_references`…) qui partagent un `_Verification`.
7. **Composition.** `interface/operations/organisation.py` était le premier pont du graphe :
   il définissait aussi des adaptateurs. Il ne fait plus que valider, composer et rendre le
   bilan (270 lignes au lieu de 463, 16 modules internes importés au lieu de 27) :
   - `orchestration/poste.py` : `PosteAppareil`, `TelephonePasPret`, `ETIQUETTE` ;
   - `orchestration/horloges.py` : `HorlogeReelle`, `HorlogeAcceleree`, et `HorlogeSimulee`
     sortie de l'organisateur ; `PosteSimule` reste à côté du port `Poste` ;
   - la chaîne de contenu est typée : `ReglagesOrganisateur.contenu: ContenuDuJour | None`
     remplace les deux champs optionnels `source` et `publicateur`, qui n'avaient de sens
     qu'ensemble ; `orchestration.contenu.contenu_du_jour(parametres, regles)` remplace
     `_chaine_de_contenu` et son `dict`. L'interface traduit seulement l'erreur de lecture de
     la bibliothèque en `ErreurOperation`.
   Les noms d'événements du journal (`organisation.pas_ferme`, `organisation.pas_ramene`) sont
   gardés ; le journal qui les émet s'appelle désormais `orchestration.poste`. Pas de fabrique
   commune avec `outils/essai_reel.py` et `outils/essai_publication.py` : chacun enveloppe
   l'appareil à sa façon (`AppareilEnregistre`, `CapturesGardees`), une fabrique n'y gagnerait
   rien. Commité `b07e43a`.
8. **Documentation** (2026-12-06) : l'arborescence d'`architecture.md` décrit les paquets tels
   qu'ils sont (`action/reel/`, `session`, `orchestration` n'étaient plus « à venir ») ; les
   chemins disparus sont corrigés dans `README.md`, `specifications.md`, `roadmap_technique.md`
   et cette passation (les mentions historiques disent « aujourd'hui … »).
9. **Exceptions** (2026-12-06) : de 25 `except Exception` à 17, tous à une frontière (boucle
   d'un fil, réponse HTTP, nettoyage au mieux, session de l'organisateur). Le transport ALI
   traduit désormais à sa frontière : `client.reponse_lisible` change un `/usage` ou un
   `/instagram/accounts` mal formé en `ErreurPlateforme` (`reponse_illisible`), et une coupure
   au dépôt vers le stockage, qui sortait en `httpx.ConnectError` brute, devient
   `PlateformeInjoignable`. Les appelants (`PosteAppareil`, rapport de flotte, dépôt et retrait
   des médias) n'attrapent plus qu'`ErreurPlateforme`, plus `OSError` pour le dépôt ;
   l'édition des règles n'attrape plus que `YAMLError`. L'échec d'une session dans
   l'organisateur garde sa trace complète au journal (`exc_info`).
   `tests/test_architecture.py::test_except_exception_seulement_aux_frontieres` liste les 17
   dérogations avec leur raison : un nouvel `except Exception` hors liste fait échouer la suite.
   Commité `188f140`.
10. **Moteur de session** (2026-12-06) :
    - `MoteurSession` exige son `Executant` et sa `Perception` (mots-clés, sans défaut) :
      il n'importe plus `ExecutantSimule`. `PerceptionSimulee` vit dans
      `session/perception_simulee.py` ; `parcours.jouer_session` et l'essai réel choisissent
      (exécutant simulé si aucun n'est donné, perception toujours simulée tant que C2 n'est
      pas écrite) ;
    - `derouler` rend un `ResultatSession` figé (journal, publications et consultations
      émises, éléments non émis, actions uniques faites, termes cherchés) au lieu de six
      listes publiques lues après coup ;
    - `_executer` est coupée en `_refus` (les cinq contrôles, dans l'ordre des tirages) et
      `_jouer_forme` ; `_emettre` en `_tirer_durees`, `_jouer_repetition` et
      `_apres_emission`. Plus aucune fonction du moteur au-dessus d'une complexité de 10 ;
    - le `contexte` reste un `dict` : c'est l'espace de variables du langage des règles,
      dont les clés viennent du YAML et sont vérifiées au chargement ; une dataclass y
      ajouterait une copie à chaque garde évaluée, pour rien ;
    - empreinte du simulateur et rejeu (graine 7, 90 actions, 558 crédits) inchangés.
11. **mypy élargi** (2026-12-06) : `action/`, toute la `perception/` (seul `perception.py`
    l'était), `acces/` et `outils/` n'étaient pas vérifiés. Ils le sont, 159 fichiers ; les
    7 erreurs trouvées dans `outils/` sont corrigées (contrat `Appareil` incomplet dans
    `essai_reel.py`, types de `matplotlib`, un `type: ignore` devenu inutile). Commité
    `860c45b`.
12. **Une seule implémentation des téléphones** (2026-12-06, après une analyse au graphe) :
    `interface/appareils.py` avait des fonctions pour la ligne de commande
    (`lister_appareils`, `etat_appareil`, `capturer_appareil`, `agir_appareil`, médias) qui
    recopiaient les méthodes de `RegistreAppareils`, celles de l'API. Elles sont supprimées :
    la ligne de commande ouvre un registre le temps d'une commande
    (`registre_ponctuel`, sans fil de nettoyage) ; `executer_dans_une_session` prend la main,
    joue et la rend. Seule différence visible : `insta appareil etat` rend aussi `session` et
    `flux`, comme l'API. Ces commandes n'avaient aucun test : `tests/test_cli_appareils.py`,
    sur le rejeu.

**Choix faits en route, à relire.**

- Une sortie (croix, « Discard », chevron, remise en ordre) qui tomberait dans une zone interdite
  arrête désormais la session (`SessionInterrompue`) au lieu de partir. Du côté sûr ; aucun test
  ni l'essai en rejeu ne le déclenchent.
- Les tests touchent encore quelques membres internes par leur nouveau chemin
  (`executant._n.surface`, `executant._suivi.dossier_echecs`,
  `executant.publication._musique_post`) ; c'était déjà le cas avant, sous d'autres noms.

**Reste à faire, dans cet ordre.**

1. **Constructeur d'`ExecutantReel`** (21 paramètres) : passer des `Catalogues` et une petite
   dataclass de permissions (`publier`, `publication_a_blanc`, `partager_les_notes`,
   `note_a_blanc`, `musique_post`). 23 constructions dans les tests, 3 dans le code et les outils.
2. **Branches de surface restantes** : `surfaces/reels.py` (4) et `surfaces/signet.py` (2)
   testent encore la surface courante, pour les refus en plein écran et le retour depuis le fil.
   Les inscrire dans la table `(nom, surface)` comme les autres.
3. **`stats` en capacité** : `interface/appareils.py` importe encore `PlateformeAli` pour le suivi
   Instagram ; même traitement que `consommation_agence`.
4. **Test de budget** dans `tests/test_architecture.py` (lignes par classe, paramètres de
   constructeur, imports par module), pour que la taille ne revienne pas sans bruit.
5. **Fonctions encore denses** : `perception/ecran_post.py` `lire_ecran_post` (complexité 36),
   `transport/capacites.py` `_refus` (30), `perception/ecran_messages.py`
   `lire_ecran_messages` (24), et les contrôles de `scenario/chargeur.py`. Perception : seulement avec le
   dossier `captures/` complet.
6. **Typage de l'interface** : environ 165 `dict[str, Any]`, surtout dans
   `interface/appareils.py` (18) et les bilans rendus ; des modèles de réponse typés,
   sérialisés au bord, pour toute la couche d'un coup.
7. **Défauts relevés par l'analyse au graphe du 2026-12-06** (graphe à jour sur `860c45b`) :
   - `MoteurSession` (627 lignes, 27 méthodes, 27 attributs) mêle l'interprétation de l'arbre
     de comportement et l'ordonnancement de ce qui s'intercale entre deux activités
     (publications, consultations, actions uniques : 8 méthodes, 9 attributs). Extraire ce
     second rôle ; filet : l'empreinte ;
   - statuts de session en chaînes (`PREVUE`, `EN_COURS`, `FAITE`, `MANQUEE` dans
     `persistance/journees.py`) : un `StrEnum`, aux mêmes valeurs ;
   - objets paramètres : `placer_publications` et `affecter_compte` (9 paramètres),
     constructeurs de `FluxAli` (10) et `AppareilAli` (9) ;
   - clone : `perception/ecran_creation.vignette_du_fichier` et
     `perception/ecran_post.grille_du_fichier` (avec `captures/` seulement) ;
   - journalisation : `action/` appelle `structlog` directement au lieu de
     `configuration.journal` ; le journal du moteur s'appelle encore `simulation.moteur`.
8. **Valider en réel** sur le 1953 quand Baptiste le décide (section 7.1) : le refactor n'a été
   vérifié qu'en rejeu et par les tests.

À noter : `.gitignore` porte une ligne `graphify-out/` ajoutée le 2026-12-05 hors de ce refactor.
`captures/` est maintenant présent sur le Mac, mais partiel : cinq tests de
`tests/test_ecran_reels.py` échouent faute des captures des essais du 11 et du 12 novembre
(mêmes échecs sur `660e4fb`). Recopier le dossier complet depuis le PC Windows.

### 7.8 Robustesse de la flotte, lot 1 de la roadmap V1 (2026-12-10)

- **D5b est sans objet chez ALI.** `max_active_devices` est une notion d'iRemotech
  (`plateforme_iremotech.md`). ALI ne limite pas le nombre de téléphones actifs à la fois (doc
  `api/conventions`, lue le 2026-12-10). Ses limites sont un débit de 20 appels/s par clé (rafale
  de 120), repris par `LimiteDebit` et `Retry-After`, le plafond de crédits (D5) et 10 flux
  d'images par clé. Les sessions n'ouvrent jamais de flux : seul le site en ouvre un, pour qui
  regarde un téléphone.
- **D4, le ménage au démarrage** (`orchestration/menage.py`). Un arrêt brutal (SIGKILL, panne)
  laisse Instagram ouvert et, si la journée n'est pas close, ses médias dans la galerie. Au
  lancement de chaque journée, l'organisateur lit les journaux de ses comptes. Les sessions
  restées `en_cours` d'un jour passé passent `manquee`, et les médias d'un jour passé sont retirés.
  Si une session a été coupée, aujourd'hui ou avant, `Poste.remettre_en_ordre` ferme Instagram.
  Un lancement normal ne touche pas au téléphone. Ce qui a été réparé figure dans
  `BilanTelephone.menage` et dans le bilan rendu. Le superviseur, c'est systemd
  (`insta-organisateur@.service`, relance après une chute, arrêt par SIGINT) : on n'en a pas écrit
  de second.
- **B8, partie code** : `outils/essai_publication.py --publier --compte <compte>` publie pour de
  vrai, après le nom du compte tapé au clavier dans un terminal. Il refuse tout tube et tout agent.
  Après le partage, il garde des captures pendant `--attente-apres-partage` (30 s) avant de fermer
  Instagram. **Jamais lancé** : il attend l'accord de Baptiste (DB2).
- **Le canal live d'ALI est mis de côté** (sondé le même jour sur le 1953, dans Photos). Un glissé
  lent est fidèle, mais un lancer perd sa fin et n'a pas d'élan. Les trajectoires, la réduction,
  les pilotes et `CanalLiveAli` sont dans `archive/temps_reel/` (voir son README), et leur
  branchement est retiré. Tous les gestes partent en REST.
- **D7, incidents et quarantaine**, fait le même jour après validation de Baptiste
  (`documentation/conception/incidents_quarantaine.md`, définition de l'incident en section 2).
  À retenir :
  - **Un écran sans issue passe d'abord par le geste de retour.** C'est un balayage depuis le bord
    gauche, jamais un tap, tenté seulement s'il n'y a pas de barre d'onglets. Il a changé le
    comportement de 7 tests, qui encodaient « aucun geste sur un écran inconnu ». Jamais joué sur
    le 1953 : à vérifier en A5.
  - **Une session interrompue reste `faite`.** C'est `SessionDuJour.fin` qui dit comment elle s'est
    terminée.
  - **Un compte gelé ne joue plus rien** tant qu'une personne ne l'a pas levé avec
    `insta compte quarantaine lever <compte> --raison …` ou `DELETE /comptes/{compte}/quarantaine`.

### 7.9 Contrôle quotidien de la pastille « Statut du compte » (commencé le 2026-12-11, bloqué)

Décision de Baptiste : pas d'automatisation ALI, notre propre lecture. Une fois par jour, à la fin
d'une session tirée au hasard, aller lire la pastille : verte, santé `ok` ; orange ou rouge, santé
`flagge` et quarantaine ; illisible, rien ne change et le rapport le signale. La route des statuts
(`GET /flotte/statuts`, commit `7a6f636`) l'affichera sans changement.

Relevé du 2026-12-11 sur le 1953 (`captures/releve_statut_compte/20261211/`, hors dépôt) :

- **bloqué avant la page** : le menu ≡ du profil s'ouvre, mais reste sur son squelette de chargement
  plus d'une minute et demie, et le profil finit par afficher « Couldn't load posts ». Le téléphone
  semble sans accès à Internet. À reprendre une fois le réseau revenu ;
- chemin connu : onglet profil (675, 1285), puis ≡ (694, 91), dans la zone interdite du coin ;
- **AssistiveTouch n'est plus dans son coin** : il est vers (686, 1060), déjà le 2026-12-10, et la
  zone interdite gardait l'ancienne place. **Corrigé le 2026-12-11** : `assistive.reperer` le
  reconnaît à sa forme, et `Pilote.capturer` déplace la zone dès que deux captures de suite le
  montrent au même endroit. Tant qu'un fond chargé le cache, la zone du catalogue reste. Vérifié sur
  729 captures : trouvé seulement à ses trois vraies places (y 64, 504 et 1060) ;
- **`app_close` n'a pas fermé Instagram**, seule app ouverte : sa carte est alors centrée
  (x de 100 à 650). **Corrigé le 2026-12-11** : si l'accueil ne revient pas, `fermer_instagram` ouvre
  le sélecteur, cherche l'icône d'Instagram (`perception/ecran_selecteur_ios.py`) et lance sa carte.
  Un écran sans barre d'onglets (menu, story) ne passe plus pour une fermeture réussie.

Ces deux corrections n'ont tourné que sur des captures et en rejeu : **à vérifier en réel** au
prochain passage sur le 1953. Non relevé : le sélecteur avec plusieurs cartes empilées.

---

## 8. Commandes utiles

```bash
# Tests et qualité
uv run pytest -q -p no:cacheprovider; echo "pytest code $?"
uv run ruff check insta_sender tests && uv run ruff format --check insta_sender tests && uv run mypy insta_sender

# Simuler (aucun téléphone)
uv run insta simuler --help

# Les téléphones (crédits ALI)
INSTA_PLATEFORME=aliremote uv run insta appareil --help
INSTA_PLATEFORME=aliremote uv run insta appareil action ph_7868eba358664b45ba99 '{"type":"fermer_application"}'

# Une journée réelle (accélérée), puis la journée à blanc pour voir le plan
INSTA_PLATEFORME=aliremote uv run insta organiser --telephone ph_7868eba358664b45ba99 --plafond-credits 3000 --accelere
uv run insta organiser --telephone ph_7868eba358664b45ba99 --a-blanc

# Un essai court sur le téléphone, ou à blanc
uv run python outils/essai_reel.py --appareil ph_7868eba358664b45ba99 --moteur --minutes 4
uv run python outils/essai_reel.py --rejeu --moteur

# L'API et la page de démonstration
uv run insta api servir --bac-a-sable
```
