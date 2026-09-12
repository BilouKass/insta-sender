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

## Sept principes techniques

**1. Le fichier de règles contient tout ce qui varie.** Aucune constante de comportement dans le code
Python. Le test de validité du format est simple : si une phrase du client ne peut pas s'exprimer dans le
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
graine parente et d'une étiquette.

---

## Arborescence

```
insta_sender/
  comportement/     lois, contraintes, aleatoire            [ecrit]
  scenario/         schema de regles, programme J0-J11      [a venir]
  action/           catalogue metier                        [a venir]
  perception/       capteurs, selecteurs, classificateur    [a venir]
  geste/            trajectoires, pilotes                   [a venir]
  transport/        client GeeLark, ADB, agent embarque     [a venir]
  orchestration/    planificateur, budget, incidents        [a venir]
  persistance/      depot SQLite                            [a venir]
  interface/        ligne de commande a sortie JSON         [a venir]
  simulation/       echantillonnage hors ligne              [a venir]

tests/              dont test_architecture.py, qui rend les principes executables
outils/             sonde_appareil.sh, demonstration_comportement.py
documentation/      cadrage, decisions, conception, feuille de route
conception/regles/  PROTOTYPE issu de la phase de conception, voir plus bas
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
| Base | sqlite3, SQL écrit à la main | douze tables simples, un ORM n'apporterait rien |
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
uv run pytest
uv run python outils/demonstration_comportement.py
```

La démonstration déroule les onze jours du protocole pour trois comptes, sans téléphone et sans coût.
Elle a d'ailleurs servi à corriger deux réglages du format de règles, documentés en section 7 de
`documentation/conception/format_regles.md`.

Vérifications de qualité :

```bash
uv run ruff format .
uv run ruff check . --fix
uv run mypy insta_sender/comportement
```

---

## État du projet

| Version | Contenu | État |
|---|---|---|
| V1 | moteur de programme et simulateur, sans téléphone | **en cours**, couche comportement écrite |
| V0 | client API, sonde, banc de latence | en attente du compte GeeLark |
| V2 | perception et premier contact réel | à venir |
| V3 | engagement complet | à venir |
| V4 | gestes réels, corpus de dix donneurs | à venir |
| V5 | flotte, budget, incidents | à venir |
| V6 | publication, texte généré | **hors périmètre V1**, interfaces déjà définies |

La publication est volontairement sortie du périmètre. Elle se réduit à une classe `PublicateurInactif`
qui journalise ce qu'elle aurait publié : le programme continue de déclarer ses publications jour par
jour, le simulateur continue de vérifier la propriété des neuf posts, et l'activer plus tard consiste à
substituer une implémentation.

### Le prototype dans `conception/regles/`

Il vient de la phase de conception et il **fonctionne** : schéma pydantic de 700 lignes, mini-langage
d'expressions en français, simulateur qui échantillonne dix mille sessions et sort des statistiques
agrégées, plus un exemple de règles de 680 lignes.

Il est conservé comme référence, mais il précède le protocole du client. Il ne contient ni le programme
J0 à J11, ni les actions uniques, ni les capacités débloquées, ni les contraintes de non-répétition, et
ses sessions durent deux minutes en médiane là où le client en demande cinq à huit. Il sera porté dans
`insta_sender/scenario/` par-dessus la couche comportement, puis supprimé. Il utilise PyYAML, qui n'est
pas une dépendance du projet : `uv pip install pyyaml` pour le lancer.

---

## Documentation

| Fichier | Contenu |
|---|---|
| `documentation/decisions.md` | ce qui est tranché, ce qui reste ouvert |
| `documentation/roadmap.md` | V0 à V7, jalons visibles, chemin critique |
| `documentation/conception/architecture.md` | couches, modèle de données, cycle d'une session, coûts |
| `documentation/conception/specifications.md` | contrats, schéma SQL, ligne de commande, critères d'acceptation |
| `documentation/conception/format_regles.md` | le fichier de règles, avec le protocole J0 à J11 encodé |
| `documentation/conception/gestes.md` | trajectoires, corpus, modèle de donneur, protocole d'enregistrement |
| `documentation/conception/boucle_perception.md` | ce que le logiciel voit, et comment il reconnaît une niche |
| `documentation/conception/source_contenu.md` | d'où viennent les médias, spoof, registre de dérivation |
| `documentation/conception/stack.md` | choix techniques et lexique du projet |
| `documentation/plateforme_geelark.md` | faits vérifiés sur l'API, le root, l'ADB et les tarifs |
| `documentation/questions_associe.md` | questionnaire de cadrage produit |
| `documentation/reponde_client.md` | le protocole J0 à J11 tel que fourni par le client |
