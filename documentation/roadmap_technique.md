# Feuille de route technique

Écrite le 2026-10-20, à la demande de Baptiste. `roadmap.md` garde la vue par versions et par jalons
visibles pour le client ; ce document est la vue de l'ingénieur : ce qui existe réellement dans le
code au 2026-10-20, les chantiers, leurs dépendances, ce que chacun livre, comment on sait qu'il est
fini, combien il coûte, et ce qui peut le faire échouer. Les durées sont en semaines à temps partiel,
à diviser par deux à plein temps. Tout ce qui dépend d'une mesure sur un iPhone est marqué
**[à sonder]**. Depuis le 2026-11-10, la plateforme est ALI Remote (Q1 de `decisions.md`) : la sonde
renvoie à `sonde_aliremote.md` et à la section 9 de `plateforme_aliremote.md`. Les mentions
d'iRemotech plus bas datent de la période du 2026-10-13 au 2026-11-10.

---

## 0. État réel au 2026-11-30

Ce qui a changé depuis le 2026-11-16, en bref ; le détail vit dans les commits et dans
`PASSATION.md` (section 3.5 pour les vraies journées).

- **Vraies journées** : le 2026-11-16 (2 sessions, environ 2 000 crédits) et le 2026-11-18 en
  `--accelere` (4 sessions, environ 2 350 crédits, 2 pubs refusées, aucune aimée). Elles ont
  corrigé, dans l'ordre : les compteurs absents de la colonne des Reels (`1810080`, tout descend
  de 51 px), le refus des pubs (`ba8db6e` : ni like, ni enregistrement, ni profil), la carte entre
  deux reels (`4131f78`), le plein écran reconnu à son chevron (`2b0c62b`), la sûreté du chevron
  (`e229cf3` : jamais tapé s'il n'est ni vu ni ouvert par nous, sinon le « + » de création), le
  cœur des photos en carrousel et le libellé « Ad » du fil (`5b9137e`). **Aucune de ces
  corrections n'a encore tourné sur le téléphone** : la validation attend le serveur.
- **`telephones-api` fusionnée dans `main`** le 2026-11-28 (PR #1).
- **Reprise sur un Mac** le 2026-11-30 : `uv sync --all-extras` (sans les extras, Pillow et
  websockets manquent) ; l'empreinte du simulateur est désormais hachée au millionième, la libm
  différant d'un bit entre Windows et macOS arm64 (`ca4e605`, sans changement de modèle) ; la
  documentation des 16 routes ALI appelées est dans `api_aliremote_implementee.md`.
- **Petites dettes du 2026-11-30** : les défauts de simulation ne sont plus recopiés dans la page
  de démonstration ni dans les `--debut` des outils (une seule source, `DemandeSimulation`) ; la
  lecture des zones de `perception/ecran_reels.py` passe par une tranche numpy au lieu de
  `getpixel` (identique pixel pour pixel, testé), le reste du temps de lecture étant le décodage
  JPEG et la recherche du pseudo.
- **Publication, chantier B (2026-11-30, rien publié)** : envoi, retrait et liste des médias ALI ;
  relevé de la story et du profil ; `perception/ecran_creation.py` ; `action/publication.py` (depuis le 2026-12-05,
  `action/reel/surfaces/publication.py`)
  (stories et stats, `publier` faux par défaut) ; essai à blanc réussi sur le 1953
  (`outils/essai_publication.py`). Le soir, le post : AssistiveTouch écarté le temps du parcours
  puis rangé (`perception/assistive.py`), `perception/ecran_post.py`, légende et musique, essai
  à blanc réussi ; les stats lues dans le suivi Instagram d'ALI (`insta stats`). Restent le
  carrousel (relever « Select »), le reel (une vidéo), la chaîne de contenu dans l'organisateur
  et la première vraie publication. Détail dans `PASSATION.md`, 7.2.
- **Toujours pas joué en réel** : la publication réelle, l'engagement public au-delà du like, le
  changement de compte.

---

## 0 bis. État réel au 2026-11-16, historique

Ce qui a changé depuis le 2026-11-10, en bref ; le détail vit dans les commits et dans
`conception/changement_de_compte.md`.

- **Exécutant réel** (`action/reel.py`, paquet `action/reel/` depuis le 2026-12-05) : joue sur un iPhone ALI l'onglet Reels (regarder, aimer,
  défiler, remonter, repasser), le profil d'un auteur (stories à la une, posts récents, abonnements,
  retour), depuis le chantier F du 2026-11-13 le fil d'accueil (aimer, défiler, carrousels, profil
  depuis un en-tête), et depuis le 2026-11-14 la recherche thématique (un terme de la niche du
  compte, les résultats, un résultat ouvert en plein écran), et depuis le 2026-11-15 l'enregistrement
  (signet, privé) sur les trois surfaces. Chaque geste est vérifié à l'image ; la
  main humaine tire chaque tap et chaque balayage. Chaque session ouvre Instagram par son icône et le
  ferme à la fin (sélecteur d'apps, `app_close`).
- **Messages et note musicale** (chantier M, 2026-11-16) : l'onglet Messages (l'avion de la
  barre du bas), la rangée des notes, l'éditeur de note, le sélecteur de musique (« For you »),
  l'écoute de deux ou trois extraits, le choix de l'extrait. Joué en réel sur le 1953 jusqu'à
  « Share », puis abandonné par « Discard » : rien n'a été partagé. Instagram accepte une note
  musicale sans texte. Partager est une publication : coupé tant que
  `INSTA_PARTAGER_LES_NOTES` n'est pas vrai, et la note ne s'ouvre alors même pas (l'ouvrir
  pour l'abandonner coûterait environ 250 crédits à chaque passage). Toutes les activités de
  navigation du fichier de règles sont désormais jouées en réel.
- **Niches** (2026-11-14) : `regles/niches.yaml`, un vocabulaire par niche (hashtags, mots-clés,
  comptes de référence) ; la niche d'un compte est portée par son affectation.
- **Perception** : Reels, profil, feuilles et écrans inattendus, fil d'accueil, par zones, couleurs
  et corrélations relevées sur le 1953 (iPhone SE, 750 x 1334).
- **Orchestration** : `insta organiser`, un processus par téléphone, avec un journal de journée par
  compte (reprise sans rien rejouer), des affectations compte ↔ téléphone ↔ fuseau, un plafond de
  crédits et des échecs répétés qui arrêtent le téléphone.
- **Garde-fous** : trois échecs identiques d'affilée, ou cinq sans geste réussi entre deux, arrêtent
  la session ; l'organisateur garde la capture de chaque échec (`donnees/echecs/`) pour le diagnostic.
- **Mode distant de l'API** (2026-11-15, soir) : plusieurs personnes, rôles lecture, opérateur
  et admin ; connexion par passkey dans le site ou par clé SSH en ligne de commande
  (`insta connexion`), même jeton de 30 minutes ; HTTPS par Caddy ; journal d'audit ; organisateur
  lancé et arrêté par l'API (service systemd sur le serveur, `--jours 0` sans fin). Écrit et testé
  en local ; reste le serveur (VPS, domaine), prêt dans `deploiement/` et
  `exploitation/mode_distant.md`.
- **Ce que le réel ne joue pas encore** : la publication
  (protocole J3-J11 et maintien), l'engagement public au-delà du like (follow, repost), et le
  changement de compte (un seul compte par téléphone en réel tant qu'il manque).
- **Coût mesuré** : environ 112 crédits ALI par minute de session (essai du 2026-11-13), soit 2 à
  3 comptes par téléphone dans un forfait d'environ 6 000 crédits par jour.

---

## 0 ter. État réel au 2026-11-10, historique

Mesuré sur le dépôt, lignes de code Python par paquet.

| Paquet | Lignes | État | Ce qui manque |
|---|---|---|---|
| `comportement` | 828 | écrit, testé | — |
| `scenario` | 4 200 | écrit, testé ; contraintes de non-répétition appliquées depuis C1 | — |
| `compte` | 211 | écrit, testé | — |
| `contenu` | 724 | écrit en JSON, testé | inchangé depuis le 2026-10-20 |
| `persistance` | 397 | JSON et SQLite derrière `DepotComptes`, testés | — |
| `simulation` | 2 279 | écrit, testé, simulateur à dix mille comptes ; coût en crédits ALI depuis le 2026-11-11 | le moteur passe par le port `Executant`, seul l'exécutant simulé existe |
| `transport` | 2 138 | contrats, rejeu et adaptateur ALI Remote écrits, testés contre une API simulée | adaptateur iRemotech, option non écrite ; mesures réelles de C0 |
| `geste` | 386 | trajectoire analytique, réduction vers les capacités, pilotes temps réel et REST, testés | branché sur aucun exécuteur |
| `perception` | 453 | graphe de navigation, pile d'écrans, contrat et perception simulée | capteur image, gabarits, lecture de texte, classificateur |
| `interface` | 2 737 | CLI `insta`, API HTTP, téléphones par l'API, page de démonstration | — |
| `configuration` | 180 | paramètres `INSTA_*`, journal structlog | — |
| `action` | — | le port `Executant` et l'exécutant simulé (2026-11-10) | l'exécutant réel |
| `orchestration` | 0 | inexistant | tout |

**Le moteur de décision passe par le port `Executant` depuis le 2026-11-10**, mais seul l'exécutant
simulé existe : il rend la durée prévue et tient toute action pour faite. Écrire l'exécutant réel est le
travail de C5. Le moteur sait déjà ce qu'est une action échouée, incertaine, ou une session interrompue.

---

## 0 quater. État au 2026-10-20, historique

Mesuré sur le dépôt, pas sur les documents.

| Paquet | Lignes | État | Ce qui manque |
|---|---|---|---|
| `comportement` | 788 | écrit, testé | rien de bloquant ; `modele_hierarchique.py` jamais écrit, jamais nécessaire |
| `scenario` | 3 311 | écrit, testé | trois contraintes de non-répétition déclarées et non appliquées |
| `compte` | 186 | écrit, testé | — |
| `contenu` | 724 | écrit en JSON, testé | moulinette ffmpeg de Baptiste non branchée |
| `persistance` | 85 | écrit en JSON, testé | SQLite derrière la même interface |
| `simulation` | 1 749 | écrit, testé ; `cout.py` réécrit pour iRemotech le 2026-10-15, **non commité** | simulateur à dix mille comptes et histogrammes |
| `perception` | 333 | le graphe de navigation et la pile d'écrans seulement | tout le reste : capteur image, gabarits, lecture de texte, classificateur |
| `action`, `geste`, `transport`, `orchestration`, `interface`, `configuration` | 0 | inexistants | tout |
| `tests` | 4 794, 303 tests | passent | aucun test ne touche un appareil |
| `regles/warmup_client.yaml` | 1 305 | source de vérité | — |
| `outils` | 1 105 | démonstrateur, mesure de variabilité, schéma | `sonde_appareil.sh` est la sonde Android, sans objet |

Trois faits qui orientent tout ce qui suit.

**Aucune ligne de code ne parle à un appareil.** Le modèle statistique est complet et déroule des
journées entières hors ligne ; le point d'injection existe déjà, `MoteurSession` reçoit une
`PerceptionSimulee`, et `derouler_journee` est l'unique pas quotidien. L'exécuteur réel n'est pas un
second moteur : c'est le même moteur, nourri d'une perception réelle et d'un pilote.

**Le forfait du jour est peut-être la contrainte dure, avant la latence.** Première lecture du coût
réécrit le 2026-10-15 : une journée de warmup qui publie envoie environ 360 actions en comptant un
geste par événement du journal, soit les trois quarts des 500 actions quotidiennes de l'iPhone, pour
**un seul compte**. Si un balayage du flux compte comme une action, ou si une journée de défilement en
contient plus, le forfait est dépassé dès le premier compte, à un tarif non publié. C'est la première
mesure de la sonde, et elle décide du nombre de comptes par iPhone **[à sonder]**.

**Le projet a une dette immédiate et visible** : `pyproject.toml` déclare un point d'entrée
`insta_sender.interface.cli:application` qui n'existe pas, un extra `appareil` de la phase GeeLark,
et une description obsolète ; `decisions.md` Q7 délègue encore le login à GeeLark ; la réécriture du
coût attend un commit.

---

## 1. Les chantiers et leurs dépendances

```mermaid
flowchart LR
    C0["C0 Sonde ALI Remote<br/>= paquet transport"]
    C1["C1 Fin de V1<br/>CLI, SQLite, contraintes, 10 000 comptes"]
    C2["C2 Perception niveau 1<br/>gabarits, catalogue, classificateur"]
    C3["C3 Perception niveau 2<br/>lecture de texte"]
    C4["C4 Geste<br/>trajectoire, pilotes REST et WebSocket"]
    C5["C5 Actions J0 à J2<br/>navigation, consommation, profil"]
    C6["C6 Engagement J3 à J11"]
    C7["C7 Publication réelle"]
    C9["C9 Orchestration et flotte"]
    C10["C10 Perception niveau 3<br/>serveur de localisation"]
    D["D Décisions bloquantes<br/>comptes par iPhone, login, réseau"]

    C0 --> C2
    C0 --> C3
    C0 --> C4
    C0 --> D
    C2 --> C5
    C3 --> C5
    C4 --> C5
    C1 --> C9
    C5 --> C6
    C5 --> C7
    C6 --> C9
    C7 --> C9
    D --> C9
    C2 --> C10
    C10 -.-> C5
```

`C1` ne dépend d'aucun iPhone et avance en parallèle de tout le reste. `C8`, le corpus de gestes, est
abandonné depuis le 2026-10-20 (section 3). `C10` est en
pointillé : il n'est requis par aucun jalon tant que le catalogue de gabarits couvre les écrans
rencontrés ; il devient nécessaire au premier écran inconnu en production, et utile dès `C2` pour
construire le catalogue plus vite.

---

## 2. Séquence proposée

| Semaines | Chantiers en cours | Ce qui est livré à la fin | Jalon |
|---|---|---|---|
| 1 à 2 | **C0**, C1 en parallèle | `transport` écrit, sonde dépouillée, décisions D prises | — |
| 3 à 6 | **C2**, **C3**, C1 | perception réelle sur captures enregistrées, catalogue de la version iOS en cours | — |
| 5 à 8 | **C4** | générateur analytique, pilote REST puis WebSocket qualifiés, rejeu hors ligne | — |
| 7 à 10 | **C5** | un compte réel déroule J0 à J2 | **A** |
| 10 à 14 | **C6**, **C7**, C10 | J0 à J11, engagement et publications vérifiés ; serveur de localisation | **B** |
| 14 à 17 | **C9** | vingt comptes en parallèle, rapport du matin | **D** |

Dix-sept semaines à temps partiel, environ neuf à plein temps, hors attente du client (bibliothèque de
médias, données de profil, réponses de la section 10 de `questions_associe.md`) et hors inconnues de
la sonde. Révisé le 2026-10-20 : dix-neuf semaines avant l'abandon de C8 et du jalon C.

---

## 3. Détail par chantier

### C0. La sonde, c'est le paquet `transport`

*Prérequis : un iPhone loué (50 $), une clé aux périmètres `read`, `control`, `stream`, `upload`.
Effort : 1 à 2 semaines. Détail du programme de mesures en V0 de `roadmap.md`.*

**Mis à jour le 2026-11-10.** La plateforme est ALI Remote (Q1). Le paquet est écrit : contrats
communs dans `transport/` (`modeles`, `capacites`, `consommation`, `erreurs`, `appareil`,
`fabrique`), adaptateur dans `transport/aliremote/` (`client`, `traduction`, `appareil`, `flux`,
`live`). Chaque appel est enveloppé une fois, typé, et ses erreurs RFC 7807 remontées avec leur
`code`. Restent les mesures sur le parc réel par l'API REST.

Livrables : le paquet ; un dossier `captures/`, ignoré par git, d'une centaine d'images réelles
d'Instagram iOS, nommées par écran, qui devient le corpus de rejeu de C2 ; un rapport de sonde chiffré
dans `documentation/sonde_aliremote.md`, commencé le 2026-11-09 par le MCP.

Test d'acceptation : `insta appareil lister` et `insta appareil sonder --id T` sortent du JSON ; les
mesures suivantes sont dans le rapport, avec leur dispersion sur cent essais :

- latence action-image par REST et par le canal de contrôle ;
- cadence du flux en défilement, en vidéo, à l'arrêt ; nombre d'actions décomptées par `GET /usage`
  pour cent trames `mouse`, pour dix `tap` REST, pour une journée du démonstrateur rejouée ;
- dimensions de la capture ; présence et forme du curseur iOS ;
- voyage du pointeur : réponse du fil à un profil de vitesse connu contre une action `path` ;
- temps de stabilisation, lenteur de la première pression, dérive après une heure ;
- où atterrit un fichier envoyé par ticket, et comment on l'efface ;
- durée et écrans du login à la main.

Risque : l'API a onze entrées de journal des changements en quatre semaines ; relire la page des
changements avant chaque semaine de C0.

### C1. Finir V1 sans attendre l'iPhone

*Prérequis : aucun. Effort : 2 semaines, entrelacées.*

**Fait le 2026-10-20, acceptation tenue le 2026-10-21.** Ligne de commande, dépôt SQLite, deux
contraintes appliquées en `etendue_min` et la troisième mesurée (voir `decisions.md`, lignes C1),
simulateur de flotte. `insta simuler --comptes 10000 --jours 0-11 --processus 14` tourne en
**7 min 50 s** sur la machine de développement, seize cœurs logiques, contre 21 minutes la veille :
31 ms par compte-jour sur un cœur, 91 au départ, sans changer un seul tirage, l'empreinte des
journées simulées étant identique bit à bit. Les gains, dans l'ordre : `Aleatoire.choisir` en
Python pur à l'identique de `Generator.choice` ; générateur numpy créé au premier tirage ;
`uniforme` par `bas + (haut - bas) * random()`, le calcul même de numpy ; la partie statique de
l'ordre des publications calculée une fois par combinaison de types au lieu d'une fois par candidat ;
l'évaluateur d'expressions qui ne lit plus que ses variables ; les fonctions de garde construites
une fois par moteur. Le profil est désormais plat : le parcours de l'arbre de comportement domine,
et la création des générateurs, environ deux cents par compte-jour, reste à dix pour cent. Java
n'a plus d'objet. Deux lectures du rapport à retenir : sur 110 000 journées simulées avec un seul compte
par iPhone, 400 actions dépassent déjà le forfait quotidien de 500, en comptant un geste par
événement du journal ; et la répartition des abonnements par créneau répète celle d'un jour récent
dans 12 % des journées, ce que la contrainte non appliquée aurait refusé.

- `interface/cli.py` avec `typer` : `regles valider`, `regles schema`, `simuler`, `compte lister`,
  `compte etat`, enveloppe JSON unique. Rend vrai le point d'entrée déclaré dans `pyproject.toml`.
- `persistance/sqlite.py` derrière `DepotComptes`, migrations SQL numérotées, table `version_schema` ;
  les trois retouches de schéma listées en section 3 de `conception/specifications.md`.
- Les trois contraintes de non-répétition restantes, appliquées par `plan_journee.py`.
- Simulateur à dix mille comptes et histogrammes dans `simulation/rapport_simulation.py`.
- Commit de la réécriture du coût du 2026-10-15 ; mise à jour de `pyproject.toml` (description,
  extra `appareil` = `websockets`, `pillow`) ; `decisions.md` Q7 réécrit ; `sonde_appareil.sh`
  déplacé vers `archive/geelark`.

Test d'acceptation : `uv run pytest` passe ; `insta simuler --comptes 10000 --jours 0-11` tourne en
moins de dix minutes sur la machine de développement et produit les histogrammes ; un compte repris
depuis SQLite déroule la même suite qu'un compte simulé d'une traite, comme le test JSON actuel.

### C2. Perception niveau 1 : gabarits et classificateur d'écran

*Prérequis : les captures de C0. Effort : 3 semaines.*

- `Observation` et `BesoinPerception` tels que spécifiés le 2026-10-15 ; `capteur_image.py` :
  dernière trame du flux, capture à la demande, différence de trames.
- Catalogue `perception/catalogue/instagram_<version>.yaml` : pour chacun des quatorze nœuds de
  `navigation.yaml`, les gabarits qui l'identifient et les zones des éléments d'intérêt ; versionné
  par version d'Instagram et par taille de capture.
- `classificateur_ecran.py` : `reconnaitre(observation, catalogue) -> EtatEcran`, fonction pure,
  état `INCONNU` explicite, score et preuves.
- `resolveur_selecteurs.py` : gabarit, zone, couleur, avec télémétrie de dérive (score moyen par
  gabarit par jour, pour voir venir une mise à jour d'Instagram).
- Un protocole `Perception` que `PerceptionSimulee` et la perception réelle satisfont toutes deux,
  pour que `MoteurSession` ne change pas.

Test d'acceptation : sur le corpus de captures, chaque image nommée est reconnue avec le bon nœud,
aucune image hors Instagram n'est reconnue comme un nœud, et le test de construction qui interdit
toute coordonnée absolue hors catalogue existe et passe. Reconnaissance en moins de 20 ms par image
sur processeur **[estimation]**.

Risque : le curseur iOS dans l'image **[à sonder]** ; la mise en page iOS qui diffère de l'Android
observé le 2026-09-27 (deux surfaces de reels, barre du bas), à revalider nœud par nœud.

### C3. Perception niveau 2 : lecture de texte

*Prérequis : les captures de C0. Effort : 1 à 2 semaines, parallèle à C2.*

- Banc de mesure sur les captures : RapidOCR (PP-OCRv5 mobile en onnxruntime) contre Tesseract, et
  Florence-2 base si un processeur graphique est disponible ; deux cas, une bio et une légende de
  reel sur vidéo ; part de lectures justes et temps par zone. Comparatif de départ dans
  `perception_image_modeles.md`, section 5.
- `lecteur_texte.py` derrière une interface à une méthode, `lire(image, zone) -> str`, pour changer
  de moteur sans toucher aux actions.
- Lexique de niche de `boucle_perception.md` 7.3 branché sur les textes lus ; `contenu_dans_niche`
  devient une valeur mesurée.

Test d'acceptation : « Follow » et « Following » distingués à 100 % sur les captures du corpus ; bio
lue à plus de 95 % de mots justes ; légende de reel lue assez pour que le score de niche classe
correctement vingt reels étiquetés à la main ; aucune lecture de plus de 300 ms **[à sonder]**.

### C4. Geste : trajectoire et pilotes

*Prérequis : la mesure du voyage du pointeur en C0. Effort : 3 semaines.*

- `geste/trajectoire.py` : `Trajectoire` en (N, 3), invariants, sérialisation, mise à l'échelle
  unités normalisées vers pixels de la capture.
- Écrit en novembre 2026 dans `geste/pilotes.py` : `PilotePointeur` (interface), `PiloteRejeu`
  (journalise), `PiloteRest` (la trajectoire réduite par `geste/reduction.py` aux capacités de
  l'appareil, marche fixe chez ALI), `PiloteTempsReel` (trames `mouse` sur le canal live, bouton
  tenu, horloge monotone). Reste à le brancher sur l'exécuteur de C5.
- Générateur analytique, **définitif depuis l'abandon de C8** : profil de vitesse en cloche
  asymétrique paramétré par la catégorie de vitesse que `gestes.categorie_vitesse` tire déjà dans le
  moteur ; courbure, tremblement et dépassement terminal tirés par compte depuis un sous-flux nommé
  de sa graine, cohérents avec le trait `vitesse` ; bruit de rejeu et fenêtre anti-répétition de la
  section 7 de `conception/gestes.md`, bornes dans le fichier de règles.
- Mise en place du pointeur en début de session, `recalibrate` sur post-condition spatialement
  fausse.

Test d'acceptation : le pilote de rejeu reproduit une trajectoire à l'identique (test unitaire) ; sur
l'iPhone, un balayage par chaque pilote fait défiler d'un reel exactement, cent fois sur cent ; la
comparaison REST contre WebSocket sur le flux montre une différence mesurable de réponse du fil si
le pointeur suit le profil, sinon la décision « REST seul » est consignée dans `decisions.md`.

Risque : le voyage du pointeur **[à sonder]** ; la gigue depuis l'hôte, à mesurer depuis Windows et
depuis un serveur européen ; le lancer à la levée non interprété comme un lancer **[à sonder]**.

### C5. Actions réelles J0 à J2, et l'exécuteur de session

*Prérequis : C2, C3, C4. Effort : 3 à 4 semaines. Sortie : jalon A.*

- Le port est écrit (`action/executant.py`, 2026-11-10) : C5 écrit l'exécutant réel qui le réalise.
- `action/action.py` : précondition, exécution, post-condition, quatre issues.
- `action/navigation/` : les arêtes de `navigation.yaml`, la procédure d'échappement de `PileEcrans`
  exécutée pour de vrai, relance de l'application au-delà de quatre retours.
- `action/consommation/` : visionner un reel, défiler, retour arrière, mesure de la longueur par
  deux captures.
- `action/profil/` : pseudo, nom d'utilisateur, passage en compte professionnel, saisis par `text`.
- `orchestration/executeur_session.py` : ouvre les canaux, met en place le pointeur, contrôle de
  santé, charge l'état, fait tourner `MoteurSession` avec la perception réelle et le pilote, ferme
  les canaux dans tous les cas, enregistre l'état. Un processus par iPhone, synchrone.
- Le login : à la main dans le tableau de bord pour le jalon A ; parcours de connexion automatisé
  reporté à C9 si la décision D le demande.

Test d'acceptation : un compte réel déroule J0, J1 et J2 ; pseudo, nom et passage en pro vérifiés
par post-condition sur la capture ; les canaux sont fermés même si le processus est tué ; le journal
porte le résultat vérifié de chaque action, pas l'intention ; la consommation du forfait de la journée
est relevée par `GET /usage` et inscrite en base.

### C6. Engagement J3 à J11

*Prérequis : C5. Effort : 2 à 3 semaines. Contenu en V3 de `roadmap.md`.*

Suivre, aimer, sauvegarder, republier, note musicale, réagir à une story, aimer un commentaire,
chacun avec sa post-condition lue à l'image. Le point technique nouveau : la post-condition d'un
abonnement exige une capture après l'action et une lecture de texte sur la zone du bouton, et doit
tolérer le retour silencieux du bouton une seconde plus tard, d'où une seconde vérification différée.

Test d'acceptation : trois échecs silencieux consécutifs provoqués (bouton qui ne change pas)
mettent le compte en quarantaine ; aucun abonnement n'est compté sans « Following » lu.

### C7. Publication réelle

*Prérequis : C5, la bibliothèque de sources du client, la moulinette ffmpeg. Effort : 3 à 4 semaines.
Sortie : jalon B. Contenu en V3 bis de `roadmap.md`.*

`PublicateurAppareil` : envoi par `POST /devices/{id}/media/ticket`, parcours post, story, épinglage
à la une, reel, carrousel, légende par `text`, musique dans les suggestions, post-condition sur la
grille, l'anneau ou la bio, effacement par le parcours de l'application Photos **[à sonder]**.
Branchement de la moulinette derrière `Moulinette`. Lecture des stats dans la session suivante par
lecture de texte sur le profil (remplacée le 2026-11-30 par le suivi Instagram d'ALI, `insta stats`).

Test d'acceptation : les 28 publications d'un warmup vérifiées une à une ; 100 Mo par jour jamais
dépassés ; aucune source publiée deux fois (test existant, rejoué sur le réel).

### C8. Corpus de gestes et modèle génératif — abandonné le 2026-10-20

Prévu : campagne de dix donneurs, analyseur par donneur, modèle de population, donneur synthétique
par compte, test discriminant. Sortie prévue : jalon C, qui disparaît avec lui.

Abandonné par Baptiste : le modèle apprenait sur des doigts pour rejouer sur un pointeur, sans
pression, sans surface, sans second doigt, et iOS type le contact `indirectPointer`. Une cinématique
fidèle ne masque pas ce signal ; trois à quatre semaines, dix donneurs et un consentement biométrique
ne se justifient plus. Le générateur, le bruit de rejeu et la fenêtre anti-répétition passent dans
C4 sous forme analytique. Les tables `geste` et `donneur` et les commandes `insta corpus` de
`conception/specifications.md` deviennent sans objet. Décision Q25 de `decisions.md`.

### C9. Orchestration et flotte

*Prérequis : C1, C6, C7, décisions D. Effort : 2 à 3 semaines. Sortie : jalon D.*

Table de travaux SQLite, superviseur qui lance un processus par iPhone, `budget.py` sur le forfait
du jour de chaque iPhone et `max_active_devices` de la clé, règle des 48 heures, incidents et
quarantaine, décorrélation de flotte avec registre partagé des cibles, `account_status` avant
chaque session, rapport du matin en une commande. Si D retient plusieurs comptes par iPhone : le
forfait partagé entre eux, un ordonnancement qui ne fait jamais chevaucher deux comptes du même
iPhone, et le changement de compte dans Instagram comme une action de navigation de plus.

Changement de compte : ALI sait le faire (brique `warmup_switch_account`), tout est consigné dans
`conception/changement_de_compte.md`, à relire avant de s'y mettre. L'organisateur tourne d'abord
sur le PC de Baptiste, puis sur une machine distante pilotée par l'API (mode distant écrit le
2026-11-15 ; le serveur reste à louer, voir `exploitation/mode_distant.md`).

Test d'acceptation : vingt comptes sur une journée sans aucun dépassement de forfait ; un processus
tué à la main laisse un iPhone propre (canaux fermés, forfait relevé) ; `insta flotte etat` sort tout
au vert ou la liste de ce qui ne l'est pas.

### C10. Perception niveau 3 : serveur de localisation

*Prérequis : C2 ; un processeur graphique de 24 Go ou une clé d'API. Effort : 1 semaine.*

Holo2-8B (ou 4B) servi par vLLM, API compatible OpenAI, un seul serveur pour la flotte ; appelé par
`classificateur_ecran.py` sur `INCONNU` et par la récupération ; OmniParser V2 hors ligne pour
inventorier les éléments d'un écran lors d'une nouvelle version d'Instagram. Repli : API Claude ou
Gemini, au prix de l'envoi des captures à un tiers. Comparatif et chiffres dans
`perception_image_modeles.md`.

Test d'acceptation : sur vingt captures, « Follow », « Save » et l'onglet Reels localisés à moins de
dix pixels du centre de l'élément ; moins de deux secondes par appel ; le serveur tient dix requêtes
simultanées sans dépasser cinq secondes.

### D. Décisions bloquantes, à prendre à la fin de C0

| Décision | Ce qui la tranche | Ce qu'elle change |
|---|---|---|
| Un compte par iPhone, ou plusieurs | la consommation d'actions mesurée par la sonde, et le coût (50 $ par iPhone et par mois) | C9, le schéma de données, le forfait partagé, le changement de compte comme action |
| Le login | la durée et les écrans relevés en C0 | manuel au tableau de bord, ou parcours automatisé en C9 |
| La sortie réseau | audience américaine contre IP espagnole | sortie Wi-Fi dédiée à 40 $ pour cinq iPhones, ou SIM, à acter dans `decisions.md` |
| Le moteur de lecture de texte | le banc de C3 | `lecteur_texte.py`, dépendances dans `pyproject.toml` |
| Le pilote | la mesure du voyage en C4 | WebSocket ou REST seul ; si REST seul, le profil de vitesse du générateur analytique ne sert plus, seules la forme et les durées restent |
| L'hôte | la gigue mesurée depuis Windows et depuis un serveur européen | où tourne l'orchestrateur en production |

---

## 4. Risques techniques, par ordre de gravité

1. **Le forfait d'actions.** 360 actions estimées par jour et par compte contre 500 incluses. Si la
   sonde confirme, un compte par iPhone est déjà serré, deux sont impossibles sans dépassement à
   tarif inconnu. Mesure en C0, décision en D, et une règle du fichier de règles pour plafonner les
   gestes par jour si nécessaire.
2. **Le voyage du pointeur.** Si le pointeur lisse nos positions, le profil de vitesse de C4 perd
   son effet. Mesure en C0, arbitrage à la fin de C4. Risque réduit depuis l'abandon de C8 : il n'y
   a plus de corpus à rentabiliser.
3. **La détection du pointeur par Instagram.** Curseur visible, état d'AssistiveTouch lisible par
   toute application. Aucune parade technique chez nous ; seule la sonde, puis les premiers comptes
   réels, le diront. À surveiller par `account_status` et par le taux d'échecs silencieux.
4. **La lecture de texte sur vidéo.** Si une légende de reel ne se lit pas, la niche ne se mesure que
   par la bio, qui se lit bien : le classifieur de C3 se rabat sur la navigation vers le profil,
   déjà prévue par le protocole.
5. **La dérive de l'API iRemotech.** Onze changements en quatre semaines. Enveloppe unique dans
   `transport`, version de l'API inscrite dans chaque journal de session, relecture hebdomadaire du
   journal des changements pendant C0 à C5.
6. **Un seul processeur graphique.** C10 n'est requis par aucun jalon ; s'il manque, l'API en nuage
   couvre les appels rares.

---

## 5. Ce qui ne bouge pas

Le fichier de règles, `comportement`, `scenario`, `compte`, `persistance`, la suite de tests, et la
règle que `derouler_journee` est le seul pas quotidien. Tout chantier qui demanderait de modifier le
sens d'une loi, d'un quota ou d'une capacité pour s'adapter à l'appareil est une erreur de couche :
l'appareil se traite dans `transport`, `geste` et `perception`, et le forfait du jour dans
`orchestration`. La seule exception assumée est un éventuel plafond de gestes par jour (risque 1),
qui entrerait dans le fichier de règles comme un quota, donc par la voie normale.
