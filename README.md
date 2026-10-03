# insta-sender

Warmup automatique de comptes Instagram sur cloud phones GeeLark, piloté par des distributions
statistiques plutôt que par des constantes.

Le projet ne cherche pas à faire des actions vite. Il cherche à ce qu'un compte se comporte comme une
personne : à des heures plausibles, pendant des durées qui ne se répètent jamais, avec des gestes dont le
profil de vitesse est celui d'un vrai doigt, et sans que deux comptes du parc se ressemblent.

---

## Le canal de contrôle

Point le plus souvent mal compris. **On ne court-circuite pas GeeLark, on utilise l'accès ADB qu'il
fournit officiellement.** Leur API reste indispensable pour démarrer le téléphone, activer le root,
ouvrir le port ADB et obtenir les identifiants de connexion. Une fois ce canal ouvert, trois outils
l'empruntent, et ils ne font pas la même chose.

```mermaid
flowchart TB
    M["Orchestrateur<br/>règles, comportement, perception"]
    L["API GeeLark<br/>openapi.geelark.com"]
    C(["Canal ADB unique<br/>adb connect ip:port puis glogin"])
    U["uiautomator2<br/>hiérarchie XML"]
    S["scrcpy-server<br/>flux vidéo"]
    A["agent de rejeu<br/>écriture evdev"]
    I["Instagram"]

    M -->|"démarrer, root, ADB, éteindre"| L
    L -->|"ip / port / mot de passe"| C
    M --> C
    C --> U
    C --> S
    C --> A
    U -->|"observe la sémantique"| I
    S -->|"observe les pixels"| I
    A -->|"agit"| I
```

Trois précisions qui évitent des contresens.

**scrcpy n'est pas installé comme une application.** Il pousse un fichier serveur dans
`/data/local/tmp/` et le lance via `app_process`. Aucun paquet n'apparaît dans la liste des applications
installées, ce qui est une bonne chose pour la discrétion.

**scrcpy n'est pas l'outil de contrôle.** Il sert uniquement de capteur vidéo. Son injection d'entrées
existe mais c'est précisément le chemin basse fidélité qu'on cherche à éviter. Les gestes passent par
l'agent de rejeu.

**Le téléphone reste facturé à la minute pendant tout ce temps.** Le canal ADB ne change rien à cela.

---

## Architecture en couches

Six couches, et une règle de dépendance qui ne souffre aucune exception : **une couche ne connaît jamais
celle du dessous, elle connaît une interface.**

```mermaid
flowchart TB
    SC["scénario<br/>fichier de règles, programme J0 à J11<br/>quotas, interdictions absolues"]
    CO["comportement<br/>lois, contraintes de variabilité<br/>placement des sessions"]
    AC["action<br/>catalogue métier : suivre, aimer, naviguer<br/>précondition, geste, post-condition"]
    PE["perception<br/>où suis-je, que vois-je<br/>sélecteurs versionnés par version d'app"]
    GE["geste<br/>trajectoire vers événements tactiles"]
    TR["transport<br/>API GeeLark, ADB, agent embarqué"]

    SC --> CO
    CO --> AC
    AC --> PE
    AC --> GE
    PE --> TR
    GE --> TR
```

| Couche | Ce qu'elle décide | Ce qu'elle ignore |
|---|---|---|
| scénario | quel jour autorise quoi, quels quotas, quoi est interdit | comment une action s'exécute |
| comportement | combien, quand, à quel rythme, avec quelle variabilité | ce qu'est Instagram |
| action | l'enchaînement métier et sa vérification | comment on tape sur l'écran |
| perception | l'écran courant et la position des éléments | pourquoi on veut agir |
| geste | la forme du mouvement | ce que le mouvement déclenche |
| transport | la connexion et le cycle de vie | tout le reste |

Conséquence directe : **les deux couches du haut tournent sans téléphone.** C'est ce qui rend possible
un simulateur qui échantillonne dix mille comptes pour zéro euro.

---

## La boucle de session

Le moteur n'émet jamais un geste en aveugle. Chaque action suit quatre temps.

```mermaid
flowchart LR
    O["observer<br/>capteur minimal"] --> D["décider<br/>règles + aléatoire"]
    D --> G["agir<br/>trajectoire rejouée en local"]
    G --> V["vérifier<br/>post-condition"]
    V -->|"réussie"| O
    V -->|"interrompue"| R["récupération"]
    R --> O
    V -->|"bloquée"| Q["quarantaine du compte"]
    V -->|"échec silencieux<br/>3 fois d'affilée"| Q
```

L'échec silencieux est le cas qui compte. Instagram ne dit pas toujours non : on appuie sur Follow, rien
ne se passe visiblement, le bouton revient à son état initial. Sans vérification, le journal écrit trois
abonnements réalisés alors qu'aucun n'est passé, les quotas se décrémentent pour rien, et on ne voit pas
que le compte se fait brider.

Observer coûte cher, donc chaque action déclare le **capteur minimal** qui lui suffit.

| Capteur | Coût | Quand |
|---|---|---|
| système, `dumpsys` | ~100 ms | contrôle de santé en début de session |
| image, flux vidéo | quelques ms | défilement, détection d'interruption |
| hiérarchie XML | 0,5 à 2 s | lire l'état d'un bouton, vérifier une action |

Un dump avant chaque balayage coûterait dix-huit pour cent de facturation en plus, et surtout
produirait une pause régulière d'une seconde et demie avant chaque geste. Le coût de la perception est
financier **et** comportemental.

---

## Cycle de vie d'un compte

```mermaid
stateDiagram-v2
    [*] --> enregistre
    enregistre --> repos_j0 : compte connecté, aucune action
    repos_j0 --> warmup : 48 h depuis la dernière création sur ce téléphone
    warmup --> warmup : jour suivant, capacités débloquées
    warmup --> actif : jour 11 atteint
    actif --> actif : régime permanent
    warmup --> perdu : écran de vérification ou blocage
    actif --> perdu : écran de vérification ou blocage
    perdu --> [*] : recyclé, jamais réparé
```

Les comptes sont jetables par décision produit. Une quarantaine ne déclenche pas d'alerte bloquante,
elle sort le compte de la file. Un coupe-circuit global gèle en revanche toute la flotte au-delà d'un
seuil d'incidents, pour éviter de brûler une fournée entière sur un problème systémique.

---

## Ce qu'un compte regarde

Distinction qui a demandé deux corrections et qui structure tout le modèle de consommation.

Un **reel** est vertical, il reboucle en fin de lecture, et il se rencontre dans son onglet dédié comme
dans le fil. Une **publication** est carrée : photo, carrousel ou vidéo. Les deux peuvent être aimés.

| Surface | Contenu |
|---|---|
| Onglet Reels | uniquement des reels |
| Résultats de recherche | uniquement des reels en pratique |
| Fil d'accueil | photos, carrousels, vidéos carrées et reels |

La recherche n'est pas mono-format par construction, **elle le devient**. Instagram classe par
engagement observé et non par format, donc un compte qui ne consomme que du reel voit ses surfaces
converger vers le reel. Le mélange de formats est un **résultat** du warmup, pas un paramètre, et la
composition du fil dérive de 46 % de reels au jour 3 à 64 % au jour 11.

Deuxième distinction, aussi structurante : la **longueur** d'un contenu est une propriété du contenu,
le **temps passé** dessus est un comportement qui en est une fraction. Confondre les deux produisait un
reel de 8 secondes regardé 78 secondes. Quatre façons de regarder cohabitent désormais : abandon
précoce, fin nette, dépassement de boucle quand le contenu repart au début et surprend, et revisionnage
délibéré.

Ce que le compte **fait** d'un contenu suit l'intérêt qu'il y a porté. Il ouvre le profil de ce qui
l'intrigue, revient, puis aime, enregistre ou republie. Le profil ouvert comme le like rendent les
actions suivantes plus probables. Il n'envoie jamais un contenu en message. Un contenu survolé n'est jamais aimé, enregistré ni republié. Au
plein régime, 20 à 30 % des reels regardés sont aimés. Détail en section 4 bis de
`documentation/conception/format_regles.md`.

## Ce qui distingue un compte

Mesuré le 2026-09-15, tous les comptes tiraient dans les mêmes lois : une seule personne répétée avec
du bruit. La part de variance due au compte était nulle sur toutes les métriques, le budget de minutes
alternait d'un jour à l'autre, et on ne rattachait pas une journée à son compte mieux qu'au hasard.
Depuis le 2026-09-17, quatre niveaux se superposent, chacun ne modulant que le précédent.

1. **Les lois de la population** : le fichier de règles, inchangé dans son rôle.
2. **Le profil du compte**, tiré une fois de sa graine et jamais retiré : deux facteurs latents,
   `energie` et `engagement`, dont dérivent huit traits (heure de pointe, assiduité,
   fractionnement, patience, curiosité, enthousiasme, goût du fil, vitesse), six d'entre eux corrélés
   par les facteurs, l'heure de pointe et le goût du fil n'en dépendant pas, un bruit propre à chaque
   trait, et un jour de rupture. Le chronotype n'est plus un type discret : c'est le trait continu
   `heure_de_pointe`.
3. **L'humeur**, un état par facteur qui garde une part de la veille. C'est ce qui relie les journées
   entre elles sans les rendre identiques.
4. **Le tirage du jour**, inchangé.

Un trait agit sur l'échelle naturelle de sa cible : en minutes sur une normale tronquée qui garde ses
bornes, en logit sur une probabilité, en facteur multiplicatif sur le poids d'une branche ou d'un
créneau. Il ne lève jamais un quota, une interdiction ni une capacité. Les bornes du client tiennent
donc par construction.

Le **jour de rupture** est le jour de repos de la personne, celui où elle a plus de temps pour
Instagram. Il n'existe qu'après le warmup, il est tiré à la création du compte et ne bouge jamais ;
certaines semaines il ne se manifeste pas. Ce jour-là seulement, le budget peut dépasser 25 minutes,
jusqu'au plafond déclaré de 30.

Tout cela suppose qu'un compte ait un **état qui survit à la journée** : profil, humeur, derniers
budgets, mémoire des quotas, dernier jour vécu. Cet état vit dans `insta_sender/compte/etat.py`, se
convertit en JSON et se relit tel quel derrière l'interface `DepotComptes` de
`insta_sender/persistance/depot.py`. Un compte repris depuis le dépôt déroule exactement la même suite
qu'un compte simulé d'une traite, parce que l'aléatoire de chaque jour dérive de la graine du compte et
de la date. Détail dans `documentation/conception/architecture.md`.

## Sept principes techniques

**1. Le fichier de règles contient tout ce qui varie.** Le code Python ne garde que deux séries de
constantes de comportement. La première est la durée par défaut d'une action qui n'en déclare pas. La seconde regroupe
les proportions de la perception simulée, provisoires. Le test de validité du format est simple : si une phrase du client ne peut pas s'exprimer dans le
fichier, le format est incomplet.

**2. Échouer au chargement, jamais sur un téléphone facturé.** Les validateurs vont au-delà du type :
bornes cohérentes, somme des poids exactement égale à 1, masse de probabilité suffisante dans les bornes
d'une loi tronquée. Une faute de frappe est une erreur, pas un champ ignoré en silence.

**3. Le moteur produit une trajectoire, pas un appel.** Une liste de points `(t, x, y, pression, taille)`.
Le pilote la traduit en trames evdev ou en appels dégradés. La cinématique devient testable sans
téléphone, et changer de pilote ne touche pas une ligne de métier.

**4. La trajectoire est envoyée en bloc et rejouée localement.** Le téléphone est à 150-250 ms avec de la
gigue. Piloter point par point ferait de la latence réseau le rythme du geste, ce qui détruirait le
profil de vitesse qu'on a passé tout ce travail à préserver.

**5. La reconnaissance d'écran est une fonction pure.** Signature `(observation, catalogue) -> état`,
aucun accès appareil. C'est ce qui permet de rejouer des dumps enregistrés et de tester toute la logique
hors ligne. Toute exception détruit la stratégie de test.

**6. Aucune action sans post-condition vérifiée.** Si l'effet n'est pas observable, l'action ne doit pas
exister. Un journal qui enregistre l'intention plutôt que le résultat produit des statistiques fausses,
et toute boucle d'apprentissage bâtie dessus apprend le contraire de ce qu'il faudrait.

**7. Un seul aléatoire, injecté, avec des sous-flux nommés.** Un générateur global rend un incident
impossible à rejouer. Un générateur unique par session ne suffit pas non plus : ajouter un tirage dans le
placement des sessions décalerait tous les gestes. Chaque sous-système possède son flux, dérivé de la
graine parente et d'une étiquette. C'est aussi ce qui permet de reprendre un compte depuis le dépôt :
l'humeur et la rupture d'un jour dérivent de la graine et de la date, jamais d'un générateur dont
l'état aurait été perdu, et ajouter un trait au fichier de règles ne change pas les autres.

---

## Arborescence

```
insta_sender/
  comportement/     aleatoire, lois, contraintes            [ecrit]
  scenario/         schema, chargeur, expressions, modeles, [ecrit]
                    programme J0-J11, plan de journee
                    personnalite.py, profil du compte, humeur,
                    jour de rupture, ajustements du jour
                    placement_publications.py, les publications
                    du jour dans les sessions
  compte/           etat.py, l'etat d'un compte entre deux  [ecrit]
                    journees : profil, humeur, derniers
                    budgets, memoire des quotas, dernier jour
  simulation/       moteur d'execution hors ligne           [ecrit]
                    parcours.py, un compte jour apres jour,
                    l'etat mis a jour en place
                    lecture.py, relecture du journal par contenu
                    flotte.py, les comptes d'un modele date par date
                    cout.py, les minutes GeeLark facturees d'une
                    journee, par origine
                    variabilite.py, ce qui distingue un compte et
                    relie ses journees
  persistance/      depot.py, interface DepotComptes et     [ecrit]
                    DepotFichiers, un JSON par compte ;
                    baux.py, un bail par telephone allume
                    SQLite derriere la meme interface       [a venir]
  contenu/          bibliotheque, registre JSON, moulinette [ecrit]
                    et publicateur simules, choix de la source
  configuration/    parametres lus dans l'environnement et  [ecrit]
                    le .env de la racine, journal JSON
  transport/        client GeeLark, appareil, lien ADB,     [phase 1 ecrite]
                    baux et balayage, connexion Instagram ;
                    sonde et agent embarque                 [a venir]
  interface/        ligne de commande a sortie JSON :       [premieres commandes]
                    telephone, compte connecter
  perception/       ecrans.py, graphe d'ecrans et pile      [ecrit]
                    capteurs, selecteurs, classificateur    [a venir]
  action/           catalogue metier                        [a venir]
  geste/            trajectoires, pilotes                   [a venir]
  orchestration/    planificateur, budget, incidents        [a venir]

regles/             warmup_client.yaml, le protocole J0-J11 encode
                    schema_regles.json, genere pour l'autocompletion
tests/              dont conftest.py, test_architecture.py, test_conformite_protocole.py,
                    test_personnalite.py, test_persistance.py, test_variabilite.py,
                    test_publication.py, test_contenu.py, test_cout.py,
                    test_demonstrateur.py, test_ecrans.py, test_client_geelark.py,
                    test_appareil_geelark.py, test_cli.py et test_documentation.py
outils/             sonde_appareil.sh, demonstration_journee.py, mesure_variabilite.py,
                    maj_schema.py, maj_doc.py
documentation/      cadrage, decisions, conception, feuille de route
```

---

## Stack

| Domaine | Retenu | Pourquoi pas l'alternative |
|---|---|---|
| Langage | Python 3.12+ | le cœur est statistique, pas performant |
| Projet | `uv` | environnement, verrou et version de Python en un outil |
| Validation | pydantic v2 | unions discriminées et `extra="forbid"` |
| YAML | ruamel.yaml | attache les numéros de ligne, donc « erreur ligne 47 » |
| Statistiques | numpy | tirages vectorisés pour le simulateur |
| Base | sqlite3, SQL écrit à la main | une quinzaine de tables simples, un ORM n'apporterait rien |
| Concurrence | **synchrone, un processus par téléphone** | une session est séquentielle, asyncio contaminerait toute la pile pour zéro gain |
| Pilotage | uiautomator2 + adbutils | Appium ajouterait un serveur Node pour rien |
| Interface | typer | sortie JSON, pensée pour être pilotée par un agent |
| Qualité | ruff, mypy strict sur le noyau | un seul outil au lieu de trois |

Le parallélisme est **entre** téléphones, jamais dedans. Un superviseur lit une table de travaux et
lance des processus. Attention, le quota de 200 requêtes par minute est global au compte GeeLark : le
limiteur de débit doit vivre en base, pas en mémoire d'un processus.

---

## Démarrer

```bash
uv sync
uv run pytest                    # 427 tests
uv run python outils/demonstration_journee.py --jours 0,3,4
```

Avec un accès GeeLark et, dans l'environnement ou dans un `.env` ignoré par git, soit `GEELARK_TOKEN`,
le jeton Bearer, soit la paire `GEELARK_APP_ID` et `GEELARK_API_KEY`, le mode clé. Les deux modes et les
commandes de lecture ont été vérifiés sur le vrai compte le 2026-10-02.
Rien d'autre à installer : `adbutils` vient avec `uv sync` et embarque son propre `adb`, donc ni
platform-tools ni PATH à régler. Un `adb` déjà dans le PATH est préféré, et `ADB` force un chemin.

```bash
uv run insta telephone lister
uv run insta telephone cycle --id <telephone> --a-blanc   # decrit sans rien allumer
uv run insta telephone cycle --id <telephone>             # allume, root, ADB, glogin, shell, eteint
uv run insta telephone eteindre-tout                      # la commande de secours
INSTAGRAM_MOT_DE_PASSE=... uv run insta compte connecter --telephone <telephone> --compte <email>
```

Toute commande sort du JSON sur la sortie standard et ses journaux sur l'erreur standard, commence
par éteindre les téléphones laissés allumés par un processus mort, et accepte `--a-blanc` quand elle
coûte de l'argent.

Le démonstrateur déroule des journées entières du protocole, session par session et action par action,
sans téléphone et sans coût. Il affiche d'abord le profil du compte, tiré une fois de sa graine : ses
deux facteurs, ses huit traits, son jour de rupture. Puis, pour chaque jour, l'humeur, le budget, son
découpage en sessions placées aux heures de pointe, penchées par l'heure de pointe du compte, et
chaque action faite. Le jour de rupture est signalé en tête de journée avec son intensité. En fin de
session, il résume avec leur nombre les actions bloquées par une capacité non débloquée ou un quota
saturé. L'option `--tout` ajoute les gardes fausses, les délais non écoulés et les tirages
défavorables. Il signale aussi une contrainte relâchée, sur le budget du jour ou sur le placement des
sessions.

À partir du jour 3, il montre les publications du jour : la session et la minute visées pour chacune,
sa durée, la répartition du jour et celle de la veille, qu'elle ne reproduit jamais. Dans les
sessions, chaque publication est marquée `>>` avec la source tirée dans la bibliothèque et sa
légende. Les stories du jour 8 sont signalées épinglées à la une, le reel s'ajoute au jour 11, le
carrousel arrive en maintien. Chaque publication a lieu après 2 à 4 minutes de scroll et en laisse 1 à
3 après elle ; la visite du profil qui lit les stats de la session précédente est marquée `>>` aussi.
Chaque jour se termine par son coût en minutes GeeLark facturées, et le total sépare le budget prévu,
les minutes ajoutées aux sessions pour que les publications tiennent, le dépassement et l'allumage. Par défaut, les médias viennent d'une bibliothèque fictive en mémoire,
neuf sources par type ; `--bibliotheque DOSSIER` lit une vraie bibliothèque rangée en
`<modele>/<type>/<source>/`, et `--sans-medias` ne simule que le temps passé à publier.

```bash
uv run python outils/demonstration_journee.py --jours 2,3,4,5 --tout
uv run python outils/demonstration_journee.py --compte compte_us_007 --profil prudent
uv run python outils/demonstration_journee.py --jours 12,13,14 --depot etats_demo
uv run python outils/demonstration_journee.py --jours 15,16 --depot etats_demo
uv run python outils/demonstration_journee.py --jours 3,8,11
uv run python outils/demonstration_journee.py --comptes 3 --jours 3,4,5,6,7,8,9,10,11
```

`--profil` désigne un profil de surcharge du fichier de règles, pas le profil du compte. Avec
`--depot DOSSIER`, l'état du compte est relu dans le dossier avant de commencer et enregistré après
chaque journée, un fichier JSON par compte : la seconde commande ci-dessus reprend là où la première
s'est arrêtée, avec le même profil, la même humeur et les mêmes quotas, et un jour déjà vécu n'est
pas rejoué. Le registre des sources publiées est tenu dans `DOSSIER/contenu/registre.json` : une
source n'est jamais republiée d'un lancement à l'autre. `--comptes N` déroule N comptes du même modèle
ensemble et imprime un tableau des sources publiées par jour et par compte, puis vérifie qu'aucune
source ne passe deux fois sur un compte ni le même jour sur deux comptes ; `--decalage J` échelonne
leurs lancements. Le démonstrateur passe par `derouler_journee`, la même fonction que les tests.

Ces démonstrations ne sont pas décoratives : elles ont déjà fait corriger quatre réglages du fichier de
règles, détaillés en section 7 de `documentation/conception/format_regles.md`.

La mesure de variabilité répond à une autre question : chaque compte se distingue-t-il des autres, et
ses journées se suivent-elles ? Elle simule une flotte en maintien et donne, pour chaque métrique
journalière, la part de variance due au compte, la corrélation d'un jour à la veille et à la semaine
précédente, la corrélation entre comptes une fois le rythme de semaine de chaque compte retiré et la
même corrélation brute, puis la part des journées qu'on rattache au bon compte et la part des comptes
dont le jour de rupture tombe le week-end. Chaque compte tient sa personnalité de son identifiant :
rien d'autre à passer.

```bash
uv run python outils/mesure_variabilite.py
uv run python outils/mesure_variabilite.py --comptes 100 --jours 12-60
```

Mesuré le 2026-09-15, avant la personnalité par compte : part de variance due au compte nulle sur
toutes les métriques, corrélation de -0,3 d'un jour au suivant sur le budget, identification au
hasard. Depuis le 2026-09-17, les cibles arbitrées sont écrites dans `tests/test_variabilite.py` et
vérifiées en échec franc : part de variance due au compte entre 0,4 et 0,8 sur ce que le client ne
borne pas (horaires, patience, part fil contre reels, curiosité, vitesse des gestes) ; sur ce qu'il
borne, le maximum que les bornes permettent (0,3 à 0,6 sur le budget de minutes, 0,2 à 0,5 sur le
nombre de sessions, puisque « plutôt en 3 fois » impose une majorité de journées à trois sessions ;
le taux de like suit la patience par la garde « pas passé trop vite », et l'arbitrage du 2026-09-17
garde la patience à sa cible : le like s'établit vers 0,4, soit des moyennes par compte d'environ 18
à 36 % de reels aimés) ;
corrélation d'une journée avec la veille entre 0,1 et 0,3 sur ce que l'humeur porte, sans aucune
alternance ; synchronie résiduelle sous 0,15 ; aucune métrique où le compte expliquerait 0,8 ou plus
de la variance, ce qui serait une personnalité figée. Les chiffres du jour se lisent avec la commande
ci-dessus.

Toutes les options des outils, tirées de leurs analyseurs d'arguments :

<!-- AUTO-GENERATED: outils/*.py, argparse. Ne pas éditer à la main. -->

`outils/demonstration_journee.py`

| Option | Défaut | Rôle |
|---|---|---|
| `--compte` | `compte_us_001` | identifiant du compte, d'ou vient sa graine |
| `--profil` | aucun | profil de surcharge des regles |
| `--jours` | `0,3,4` | liste de jours, ex : 2,3,4 |
| `--debut` | `2026-09-12` | date du jour 0 |
| `--depot` | aucun | dossier ou relire et enregistrer l'etat du compte et le registre des sources |
| `--tout` | drapeau | afficher aussi les gardes fausses, les delais non ecoules et les tirages defavorables |
| `--modele` | `modele_a` | modele du compte |
| `--sans-couleur` | drapeau | texte brut, sans couleur ; implicite hors terminal ou si NO_COLOR est defini |
| `--bibliotheque` | aucun | dossier <modele>/<type>/<source>/ ; par defaut, une bibliotheque fictive |
| `--sans-medias` | drapeau | ne choisir aucune source, simuler seulement le temps passe a publier |
| `--comptes` | `1` | nombre de comptes du meme modele a derouler ensemble |
| `--decalage` | `0` | avec --comptes, jours entre le lancement de deux comptes |

`outils/mesure_variabilite.py`

| Option | Défaut | Rôle |
|---|---|---|
| `--comptes` | `60` | taille de la flotte simulee |
| `--jours` | `12-41` | intervalle de jours, au moins 8 consecutifs, ex : 12-41 |
| `--debut` | `2026-09-12` | date du jour 0 |
| `--profil` | aucun | profil de surcharge des regles |
| `--processus` | `8` | comptes simules en parallele ; par defaut, 8 au plus selon les coeurs |

`outils/maj_schema.py`

| Option | Défaut | Rôle |
|---|---|---|
| `--verifier` | drapeau | ne rien ecrire, sortir en echec si le fichier commite a derive du schema |

<!-- /AUTO-GENERATED -->

Vérifications de qualité :

```bash
uv run ruff format .
uv run ruff check . --fix
uv run mypy                      # strict partout ; assoupli pour transport, perception, interface
uv run python outils/maj_schema.py --verifier   # regles/schema_regles.json suit-il le schema ?
uv run python outils/maj_doc.py --verifier      # les sections generees de la doc suivent-elles le code ?
```

---

## État du projet

| Version | Contenu | État |
|---|---|---|
| V1 | moteur de programme et simulateur, sans téléphone, personnalité et état persistant par compte | **fait**, sauf ligne de commande, dépôt SQLite (le dépôt JSON par fichier est écrit), contraintes de non-répétition autres que les minutes, simulateur à dix mille comptes et histogrammes. Publication simulée écrite le 2026-09-21 |
| V0 | client API, cycle de vie du téléphone, connexion branchable, sonde, banc de latence | **phase 1 écrite le 2026-10-01**, accès GeeLark ouvert ; sonde et banc à venir, voir `documentation/conception/premier_contact.md` |
| V2 | perception et premier contact réel | à venir |
| V3 | engagement complet | à venir |
| V3 bis | publication réelle du warmup : posts, stories et épinglage à la une, reels, carrousels | à venir, simulée depuis le 2026-09-21 |
| V4 | gestes réels, corpus de dix donneurs | à venir |
| V5 | flotte, budget, incidents | à venir |
| V6 | texte généré, Insights, régime au-delà de mille abonnés | **hors périmètre V1** |

La publication fait partie du warmup depuis la révision du 2026-09-21 : un malentendu l'avait sortie
du périmètre le 2026-09-12. Le compte publie un post et deux stories par jour de J3 à J11, épingle à
la une les deux stories du jour 8 et publie son premier reel à J11. Notre exécuteur publie tout, sans
tâche GeeLark. La partie hors ligne est écrite : `scenario/placement_publications.py` place les
publications dans les sessions, le moteur les émet entre deux activités, et `insta_sender/contenu/`
choisit la source de chaque publication dans une bibliothèque, sous le contrôle d'un registre JSON.
Reste la publication sur téléphone, en V3 bis. Calendrier, règles de placement et contrats en section
1 bis de `documentation/conception/specifications.md`.

Les contraintes de non-répétition sont déclarées et validées. Seule celle sur les minutes par jour est
appliquée. Depuis le 2026-09-17, elle est en mode `etendue_min` : les deux derniers budgets et celui
du jour ne tiennent jamais tous dans une minute (`ContrainteEtendueMin` dans
`insta_sender/comportement/contraintes.py`). L'ancien mode `ecart_min`, deux minutes d'écart avec
chacun des trois derniers jours, forçait une alternance jour haut, jour bas et plafonnait la part de
variance due au compte : mesuré le 2026-09-15. Il reste déclaré pour le nombre de sessions et les
abonnements par jour. Ces deux contraintes et celle sur la répartition des abonnements par créneau
restent à appliquer en V1.

La persistance suit la décision Q13 : une interface `DepotComptes` (charger, enregistrer,
identifiants) et une première implémentation `DepotFichiers`, un fichier JSON par compte, écrit dans
un fichier temporaire puis remplacé d'un coup. SQLite viendra derrière la même interface avec
l'organisateur.

---

## Documentation

| Fichier | Contenu |
|---|---|
| `documentation/exploitation.md` | **mode d'emploi de `insta`** : mise en route, commandes, codes d'erreur et conduite à tenir, procédures |
| `documentation/contribuer.md` | environnement, commandes de travail, écrire un test, style, avant de commiter |
| `documentation/conception/premier_contact.md` | V0 et le premier contact : les quatre phases, et l'état de la phase 1 |
| `documentation/decisions.md` | ce qui est tranché, ce qui reste ouvert |
| `documentation/roadmap.md` | V0 à V7, jalons visibles, chemin critique |
| `documentation/conception/architecture.md` | couches, modèle de données, cycle d'une session, coûts |
| `documentation/conception/specifications.md` | contrats, schéma SQL, ligne de commande, critères d'acceptation |
| `regles/warmup_client.yaml` | **le protocole J0 à J11 encodé. Source de vérité du format.** |
| `documentation/conception/format_regles.md` | les mécanismes du format et les réglages corrigés par la mesure |
| `documentation/conception/gestes.md` | trajectoires, corpus, modèle de donneur, protocole d'enregistrement |
| `documentation/conception/boucle_perception.md` | ce que le logiciel voit, et comment il reconnaît une niche |
| `documentation/conception/source_contenu.md` | d'où viennent les médias, moulinette ffmpeg, registre de dérivation |
| `documentation/conception/stack.md` | choix techniques et lexique du projet |
| `documentation/conception/portage_prototype.md` | ce qui a été récupéré du prototype, et comment |
| `documentation/plateforme_geelark.md` | faits vérifiés sur l'API, le root, l'ADB et les tarifs |
| `documentation/questions_associe.md` | questionnaire de cadrage produit |
| `documentation/questions_cadrage.md` | questions de cadrage et faits déjà établis par la recherche |
| `documentation/reponde_client.md` | le protocole J0 à J11 tel que fourni par le client |
