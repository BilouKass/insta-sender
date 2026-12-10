# insta-sender

Warmup automatique de comptes Instagram sur des iPhones physiques loués chez ALI Remote, piloté par
des distributions statistiques plutôt que par des constantes.

Le projet ne cherche pas à faire des actions vite. Il cherche à ce qu'un compte se comporte comme une
personne : à des heures plausibles, pendant des durées qui ne se répètent jamais, avec des gestes dont le
profil de vitesse est celui d'un vrai doigt, et sans que deux comptes du parc se ressemblent.

**Reprendre le projet sur un autre appareil : lire d'abord [`PASSATION.md`](PASSATION.md)** (installation,
état, tout ce qui a été fait, consignes, pièges connus, reste à faire).

---

## Le canal de contrôle

Point le plus souvent mal compris. **Notre code ne tourne pas sur l'iPhone.** L'appareil est un
iPhone physique, dédié, toujours allumé, loué chez ALI Remote (décision Q1 du 2026-11-10), et son API
en expose trois choses : des images JPEG, un pointeur, et des actions système. Tout le reste est à
nous. Seule exception côté téléphone : ALI y installe sa propre application d'aide, qui porte le
texte long, le presse-papiers et `open_url`.

```mermaid
flowchart TB
    M["Orchestrateur<br/>règles, comportement, perception, gestes"]
    R["API REST ALI Remote<br/>api.aliremote.com/api/v1"]
    F(["WebSocket flux<br/>trames JPEG, 2 à 5 images/s"])
    C(["WebSocket live<br/>trames mouse, jeton de 60 s, optionnel"])
    I["Instagram sur l'iPhone"]

    M -->|"appareils, capture, actions, session de contrôle, médias, crédits"| R
    M --> F
    M --> C
    R -->|"tap, swipe, text, press, app_launch…"| I
    F -->|"observe les pixels"| I
    C -->|"agit, bouton tenu"| I
```

Trois précisions qui évitent des contresens.

**Le pointeur est le seul effecteur.** Un seul curseur, sans pression, sans surface de contact, sans
second doigt. Par REST, chaque balayage est une marche fixée par le boîtier, 8 pas en un tiers de
seconde : notre étage geste n'y choisit que la course et le point de départ. Le canal live d'ALI,
qui diffusait nos propres positions, a été sondé puis **mis de côté le 2026-12-10** : il ne
reproduit pas un lancer (`archive/temps_reel/README.md`). Tous les gestes partent par REST. Le relevé du 2026-11-09
(`documentation/sonde_aliremote.md`) a trouvé AssistiveTouch allumé et le curseur visible à l'écran.

**L'image est la seule perception.** Pas de hiérarchie d'interface, pas d'information système, pas de
texte livré : ce que le logiciel sait, il le lit dans les pixels, par comparaison de gabarits et
lecture de texte sur des zones. Le flux pousse des trames à cadence réglée ; une capture à la demande
existe pour l'instant précis.

**L'iPhone est loué au mois, l'usage se paie en crédits.** 49 $ par iPhone et par mois à l'unité.
Chaque opération coûte des crédits : une action 2, une capture 10, une minute de flux 20. Environ
6 000 crédits par iPhone sont inclus chaque jour, remis à zéro à minuit UTC ; au-delà, 0,45 $ le
millier. Détail dans `documentation/plateforme_aliremote.md`.

iRemotech, retenu du 2026-10-13 au 2026-11-10, reste une option : le nom est accepté par
`INSTA_PLATEFORME`, mais son adaptateur n'est pas écrit.

---

## Architecture en couches

Six couches, et une règle de dépendance qui ne souffre aucune exception : **une couche ne connaît jamais
celle du dessous, elle connaît une interface.**

```mermaid
flowchart TB
    SC["scénario<br/>fichier de règles, programme J0 à J11<br/>quotas, interdictions absolues"]
    CO["comportement<br/>lois, contraintes de variabilité<br/>placement des sessions"]
    AC["action<br/>catalogue métier : suivre, aimer, naviguer<br/>précondition, geste, post-condition"]
    PE["perception<br/>où suis-je, que vois-je, sur image seule<br/>gabarits versionnés par version d'app et taille de capture"]
    GE["geste<br/>trajectoire vers positions du pointeur"]
    TR["transport<br/>client ALI Remote REST + WebSocket"]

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
| transport | la connexion, les canaux et les crédits | tout le reste |

`orchestration` est la cible, pas encore écrite ; `action` n'a encore que son port, l'exécutant réel est à venir. La règle réellement
vérifiée est la matrice des imports entre paquets de `tests/test_architecture.py`, détaillée en
section 2 de `documentation/conception/architecture.md`. Un import qui la viole fait échouer les
tests.

Conséquence directe : **les deux couches du haut tournent sans téléphone.** C'est ce qui rend possible
un simulateur qui échantillonne dix mille comptes pour zéro euro.

---

## La boucle de session

Le moteur n'émet jamais un geste en aveugle. Chaque action suit quatre temps.

```mermaid
flowchart LR
    O["observer<br/>capteur minimal"] --> D["décider<br/>règles + aléatoire"]
    D --> G["agir<br/>pointeur diffusé sur le canal de contrôle"]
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

Observer a un prix, en crédits et en pauses, donc chaque action déclare le **besoin minimal** qui
lui suffit.

| Façon de regarder | Coût | Quand |
|---|---|---|
| flux, dernière trame reçue | aucun aller-retour, 20 crédits par minute de flux ouvert | défilement, détection d'interruption |
| capture à la demande | un aller-retour HTTP, 10 crédits, latence à mesurer | l'image d'après une action |
| lecture de texte sur une zone | du calcul, 50 à 300 ms à mesurer | l'état d'un bouton, un compteur, une bio |

Une capture et une lecture de texte avant chaque balayage produiraient une pause régulière avant
chaque geste : le motif même qu'on cherche à éviter. Le coût de la perception est comportemental avant
d'être financier, et sur ALI il se paie en crédits et en régularité.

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

**2. Échouer au chargement, jamais sur un iPhone en ligne.** Les validateurs vont au-delà du type :
bornes cohérentes, somme des poids exactement égale à 1, masse de probabilité suffisante dans les bornes
d'une loi tronquée. Une faute de frappe est une erreur, pas un champ ignoré en silence.

**3. Le moteur produit une trajectoire, pas un appel.** Une liste de points `(t, x, y)`. Le pilote la
diffuse au pointeur sur le canal de contrôle, ou la réduit à une action `path` en repli. La cinématique
devient testable sans téléphone, et changer de pilote ne touche pas une ligne de métier.

**4. La trajectoire est calculée en entier, puis diffusée avec une horloge locale.** Notre code ne
tourne pas sur l'iPhone : le pointeur est piloté depuis l'orchestrateur. Sur le canal live d'ALI, à
30 messages par seconde par prudence tant que la cadence acceptée n'est pas mesurée ; par REST, la
trajectoire est réduite à la marche fixe du boîtier, et `geste/reduction.py` journalise ce qu'elle
perd. Ce que la gigue fait au profil de vitesse est une mesure de la sonde.

**5. La reconnaissance d'écran est une fonction pure.** Signature `(observation, catalogue) -> état`,
aucun accès appareil. C'est ce qui permet de rejouer des captures enregistrées et de tester toute la
logique hors ligne. Toute exception détruit la stratégie de test.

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
                    cout.py, part de loyer du jour, occupation par
                    origine, credits ALI poste par poste contre
                    la part incluse du compte
                    variabilite.py, ce qui distingue un compte et
                    relie ses journees
                    rapport_simulation.py, des milliers de comptes
                    en parallele : moyennes par jour, histogrammes,
                    contraintes relachees, cout
  persistance/      depot.py, interface DepotComptes et     [ecrit]
                    DepotFichiers, un JSON par compte ;
                    sqlite.py et migrations.py, SQLite en WAL
                    derriere la meme interface, migrations
                    numerotees et table version_schema
  configuration/    parametres INSTA_* lus dans l'environnement [ecrit]
                    et le .env de la racine ; journal JSON structlog ;
                    ecriture atomique des fichiers d'etat
  contenu/          bibliotheque, registre JSON, moulinette [ecrit]
                    et publicateur simules, choix de la source
  transport/        contrats : modeles, capacites,          [ecrit]
                    consommation, erreurs, appareil, fabrique ;
                    profils de reference ; rejeu, la plateforme
                    simulee des tests et du bac a sable
    aliremote/      client REST, traduction des primitives, [ecrit]
                    appareil, flux et canal live WebSocket
  geste/            trajectoire.py, reduction.py vers les   [ecrit]
                    capacites d'un appareil, pilotes.py
                    (temps reel ou REST) et capteur
  perception/       ecrans.py, graphe de navigation et pile [en partie]
                    d'ecrans ; perception.py, le contrat et la
                    perception simulee ; catalogue/ ; capteur
                    image, gabarits et lecture de texte a venir
  action/           executant.py, le port que le moteur      [en partie]
                    appelle pour agir ; simule.py, l'executant
                    du simulateur ; l'executant reel a venir
  orchestration/    planificateur, budget, incidents        [a venir]
  interface/        cli.py, la ligne de commande `insta` a  [ecrit]
                    sortie JSON ; operations/, le travail commun
                    a la CLI et a l'API ; api.py et routes/, l'API
                    qu'un site web pilote ; travaux.py, la file des
                    simulations lancees par l'API ; appareils.py,
                    les telephones vus par l'API : flux, controle ;
                    demo/, la page de demonstration

regles/             warmup_client.yaml, le protocole J0-J11 encode
                    schema_regles.json, genere pour l'autocompletion
tests/              un fichier par sujet, dont test_architecture.py (regles de
                    dependance et docstrings), test_contrat_plateforme.py (le
                    meme contrat pour le rejeu et ALI simule), test_parite_api.py
                    (chaque commande a sa route) et test_conformite_protocole.py
outils/             demonstration_journee.py, mesure_variabilite.py, maj_schema.py,
                    rapport_graphique.py, essai_reel.py
documentation/      decisions, feuille de route, plateformes, conception,
                    reference fournisseur, archive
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
| Pilotage | httpx + websockets, client synchrone | aucun kit éditeur ; uiautomator2 et adbutils retirés avec Android |
| Image | numpy + Pillow, lecture de texte à choisir en V0 | OpenCV seulement si la mesure le demande |
| Interface | typer | sortie JSON, pensée pour être pilotée par un agent |
| Qualité | ruff, mypy strict sur le noyau | un seul outil au lieu de trois |

Le parallélisme est **entre** iPhones, jamais dedans. Un superviseur lit une table de travaux et
lance des processus ; dans chacun, un fil de lecture tient la dernière trame du flux à jour pendant
que le fil de session diffuse le pointeur. Attention, chez ALI les crédits inclus sont comptés par
iPhone et par agence, et les flux simultanés par clé : ces compteurs doivent vivre en base, pas en
mémoire d'un processus.

---

## Démarrer

```bash
uv sync --all-extras    # sans les extras, Pillow, websockets et FastAPI manquent aux tests
uv run pytest
uv run python outils/demonstration_journee.py --jours 0,3,4
```

La ligne de commande `insta` sort du JSON sur la sortie standard et ses journaux sur l'erreur
standard ; ses paramètres se lisent dans l'environnement ou un `.env` à la racine, préfixe `INSTA_`
(`INSTA_DOSSIER_DONNEES`, `INSTA_REGLES`, `INSTA_DEPOT` valant `json` ou `sqlite`).

```bash
uv run insta regles valider                                   # structure, semantique, expressions
uv run insta regles schema --sortie regles/schema_regles.json
uv run insta simuler --comptes 10000 --jours 0-11 --rapport donnees/rapports/dix_mille.json
uv run insta compte lister
uv run insta compte etat <identifiant>
uv run insta regles modifier lot.json --si-version <version>  # lot d'operations, valide d'un bloc
uv run insta parametres lire
```

Un site web pilote les mêmes opérations par l'API HTTP, en local sur `http://127.0.0.1:8765` ;
routes, versions par `ETag` et `If-Match`, sécurité et exemples dans
`documentation/conception/api.md`.

```bash
uv sync --extra api
uv run insta api servir
uv run insta api servir --bac-a-sable   # page de démo sur http://127.0.0.1:8765/, données jetables
```

`simuler` déroule la flotte en parallèle, un compte par tâche, et écrit le rapport en JSON et en
texte : moyennes par jour du protocole, histogrammes, contraintes relâchées, coût estimé en crédits
ALI, poste par poste. `outils/rapport_graphique.py` trace ce rapport en PNG, prix de revient de un à
dix comptes par iPhone compris :

```bash
uv sync --extra rapport
uv run python outils/rapport_graphique.py donnees/rapports/dix_mille.json --sortie donnees/rapports/
```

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
Chaque jour se termine par son coût : l'occupation de l'iPhone en minutes, les crédits ALI du jour
(actions, minutes de flux, fichiers envoyés) et le prix de revient, part de loyer comprise, due même
un jour de repos ; le total sépare le budget prévu, les minutes ajoutées aux sessions pour que les
publications tiennent et le dépassement, puis les crédits poste par poste et le loyer. Par défaut, les médias viennent d'une bibliothèque fictive en mémoire,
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

L'essai réel joue une courte session de Reels sur un vrai téléphone ALI : pour chaque reel, il le
regarde de 4 à 10 s, en aime au plus `--aimer`, tirés au hasard, et passe au suivant. Chaque geste
passe par `ExecutantReel` (paquet `insta_sender/action/reel/`), qui le vérifie sur l'image et ne touche
jamais un cœur déjà rouge. Laisser Instagram ouvert sur l'onglet Reels : si la première capture
montre un autre écran, l'essai s'arrête sans aucun geste. Il s'arrête aussi quand quelqu'un prend la
main, sur un écran inattendu et au plafond de crédits. Les captures, en JPEG, et un `journal.json`
(étapes, issues, durées, crédits consommés) vont dans `captures/essai_reel/<horodatage>/`, hors
dépôt. `--rejeu` joue la même session à blanc, sur un téléphone de rejeu qui dessine ses écrans, sans
réseau et sans attendre.

```bash
uv run python outils/essai_reel.py --rejeu
uv run python outils/essai_reel.py --appareil ph_7868eba358664b45ba99 --reels 5 --aimer 1
```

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

`outils/essai_reel.py`

| Option | Défaut | Rôle |
|---|---|---|
| `--appareil` | aucun | public_id du telephone ALI ; obligatoire hors --rejeu |
| `--reels` | `5` | nombre de reels a regarder |
| `--aimer` | `1` | nombre maximal de likes |
| `--plafond-credits` | `400.0` | credits ALI que la session peut depenser au plus |
| `--dossier` | aucun | ou ecrire captures et journal ; par defaut captures/essai_reel/<horodatage> |
| `--rejeu` | drapeau | essai a blanc sur un telephone de rejeu, sans reseau et sans attendre |
| `--graine` | aucun | graine des durees et des likes tires |

<!-- /AUTO-GENERATED -->

Vérifications de qualité :

```bash
uv run ruff format .
uv run ruff check . --fix
uv run mypy                      # comportement, scenario, compte, persistance, simulation, en strict
uv run python outils/maj_schema.py --verifier   # regles/schema_regles.json suit-il le schema ?
```

---

## État du projet

| Version | Contenu | État |
|---|---|---|
| V1 | moteur de programme et simulateur, sans téléphone, personnalité et état persistant par compte | **fait**, fermé le 2026-10-20 (chantier C1) : ligne de commande, dépôt SQLite, contraintes de non-répétition sur le nombre de sessions et le plafond d'abonnements, répartition des abonnements mesurée, simulateur à dix mille comptes avec histogrammes. Publication simulée écrite le 2026-09-21 |
| V0 | client de la plateforme et sonde : clé, appareils, capture, tap, latence, cadence du flux, curseur | **en cours** : contrats de `transport/` et adaptateur ALI Remote écrits, testés contre une API simulée ; premier relevé sur le parc réel le 2026-11-09 par le MCP (`sonde_aliremote.md`) ; restent la mesure par l'API REST (latence, cadence, crédits) et le canal live |
| V2 | perception sur image seule et premier contact réel | à venir |
| V3 | engagement complet | à venir |
| V3 bis | publication réelle du warmup : posts, stories et épinglage à la une, reels, carrousels | à venir, simulée depuis le 2026-09-21 |
| V4 | gestes réels sur le pointeur, corpus de dix donneurs | **abandonné le 2026-10-20** : gestes générés analytiquement en V2, voir Q25 de `decisions.md` |
| V5 | flotte, budget, incidents | à venir |
| V6 | texte généré, Insights, régime au-delà de mille abonnés | **hors périmètre V1** |

La plateforme est **ALI Remote depuis le 2026-11-10**, décision de Baptiste (Q1 de `decisions.md`) :
des iPhones physiques dédiés, loués 49 $ par mois, toujours allumés, pilotés par un pointeur et perçus
par image seule. Faits vérifiés dans `documentation/plateforme_aliremote.md` et
`documentation/sonde_aliremote.md`. iRemotech, retenu du 2026-10-13 au 2026-11-10, reste une option
non écrite ; sa fiche est `documentation/plateforme_iremotech.md`. GeeLark est abandonné depuis le
2026-10-13 ; sa phase, les 3 et 4 octobre 2026, est archivée sur la branche `archive/geelark`.

Une API HTTP et une page de démonstration pilotent le tout depuis un navigateur, en local : règles,
paramètres, simulations, et depuis le 2026-11-10 les téléphones (liste, capture, flux, actions). Elle
ne pilote pas encore de session Instagram : le moteur de décision n'est relié à aucun exécuteur réel.

La publication fait partie du warmup depuis la révision du 2026-09-21 : un malentendu l'avait sortie
du périmètre le 2026-09-12. Le compte publie un post et deux stories par jour de J3 à J11, épingle à
la une les deux stories du jour 8 et publie son premier reel à J11. Notre exécuteur publie tout,
dans nos sessions et sous nos règles de placement. La partie hors ligne est écrite : `scenario/placement_publications.py` place les
publications dans les sessions, le moteur les émet entre deux activités, et `insta_sender/contenu/`
choisit la source de chaque publication dans une bibliothèque, sous le contrôle d'un registre JSON.
Reste la publication sur téléphone, en V3 bis. Calendrier, règles de placement et contrats en section
1 bis de `documentation/conception/specifications.md`.

Les contraintes de non-répétition sont appliquées en mode `etendue_min` : les minutes par jour
depuis le 2026-09-17, le nombre de sessions et les abonnements par jour depuis le 2026-10-20
(`ContrainteEtendueMin` dans `insta_sender/comportement/contraintes.py`). Sur une fenêtre de deux
jours, les deux dernières valeurs et celle du jour ne tiennent jamais toutes dans l'écart minimal.
L'ancien mode `ecart_min` forçait une alternance jour haut, jour bas, mesurée le 2026-09-15. La
répartition des abonnements par créneau est mesurée et signalée, pas refusée : voir C1 dans
`decisions.md`.

La persistance suit la décision Q13 : une interface `DepotComptes` (charger, enregistrer,
identifiants) et deux implémentations. `DepotFichiers`, un fichier JSON par compte écrit dans un
fichier temporaire puis remplacé d'un coup, reste le défaut ; `DepotSqlite`, en WAL avec migrations
numérotées, se choisit par `INSTA_DEPOT=sqlite`.

---

## Documentation

| Fichier | Contenu |
|---|---|
| `documentation/decisions.md` | ce qui est tranché, ce qui reste ouvert |
| `documentation/roadmap_v1.md` | **la ligne directrice jusqu'à la V1** : décisions qui débloquent, phases, tâches détaillées, critères de fin |
| `documentation/roadmap.md` | V0 à V7, jalons visibles, chemin critique |
| `documentation/roadmap_technique.md` | la vue de l'ingénieur : état réel du code, chantiers, dépendances, tests d'acceptation, risques |
| `documentation/conception/architecture.md` | couches, modèle de données, cycle d'une session, coûts |
| `documentation/conception/specifications.md` | contrats, schéma SQL, ligne de commande, critères d'acceptation |
| `documentation/conception/api.md` | l'API HTTP qu'un site web pilote : routes, codes, édition du fichier de règles par lots, paramètres, simulations ; schéma dans `openapi.json` |
| `regles/warmup_client.yaml` | **le protocole J0 à J11 encodé. Source de vérité du format.** |
| `documentation/conception/format_regles.md` | les mécanismes du format et les réglages corrigés par la mesure |
| `documentation/conception/gestes.md` | trajectoires générées analytiquement (Q25), réduction vers les capacités de l'appareil ; le corpus de donneurs est abandonné |
| `documentation/conception/boucle_perception.md` | ce que le logiciel voit, sur image seule, et comment il reconnaît une niche |
| `documentation/conception/source_contenu.md` | d'où viennent les médias, moulinette ffmpeg, registre de dérivation |
| `documentation/conception/stack.md` | choix techniques et lexique du projet |
| `documentation/conception/diagrammes.md` | diagrammes de classes et d'objets, projet actuel et cible finale, Mermaid dans `conception/diagrammes/` |
| `documentation/plateforme_aliremote.md` | **la plateforme retenue** : ALI Remote V2, faits vérifiés le 2026-11-02, API, crédits, tarifs, comparaison avec iRemotech |
| `documentation/sonde_aliremote.md` | premier relevé sur le parc réel, le 2026-11-09 : modèle, pays, curseur, AssistiveTouch, inertie du balayage |
| `documentation/reference/` | référence fournisseur : OpenAPI ALI v1 (`aliremoteapiv1.json`) et skill d'agent ALI (`aliremote_skill.md`) |
| `documentation/plateforme_iremotech.md` | l'option écartée le 2026-11-10 : iPhones physiques pilotés au pointeur, faits vérifiés le 2026-10-07 |
| `documentation/perception_image_modeles.md` | percevoir l'interface par l'image : alternatives, comparatif des modèles de localisation et de lecture de texte, recommandation en trois niveaux (2026-10-15) |
| `documentation/questions_associe.md` | questionnaire de cadrage produit |
| `documentation/reponde_client.md` | le protocole J0 à J11 tel que fourni par le client |
| `documentation/archive/` | historique, plus à jour : `plateforme_geelark.md` (abandonnée le 2026-10-13), `questions_cadrage.md` (cadrage de l'époque GeeLark), `portage_prototype.md` (portage terminé) |
