# Choix de stack

Décidé le 2026-09-12, révisé le 2026-10-15 pour iRemotech. Chaque ligne indique ce qui a été écarté
et pourquoi, pour qu'on ne revienne pas dessus dans trois mois en ayant oublié le raisonnement.

Contexte qui contraint tout : un seul mainteneur, développement sous Windows, exécution finale sur
un serveur ou un Raspberry Pi, un système dont le cœur est statistique, et depuis le 2026-10-13 un
appareil cible qui n'expose qu'une API REST, deux WebSockets et des images JPEG : des iPhones
physiques iRemotech, sans shell ni accès système (`plateforme_iremotech.md`). Les hypothèses non
vérifiées sur iRemotech sont marquées **[à sonder]** et renvoient à la sonde d'un mois de sa section 9.

---

## 1. Les décisions

| Domaine | Retenu | Écarté | Raison |
|---|---|---|---|
| Langage | Python 3.12 minimum | Rust, Go | numpy, le traitement d'image et la lecture de texte sont en Python. Le cœur du projet est statistique, pas performant. |
| Projet et dépendances | `uv` | poetry, pip-tools, conda | Résout l'environnement, le verrouillage et la version de Python en un outil. Rapide, et gère très bien Windows. |
| Validation | `pydantic` v2 + `pydantic-settings` | dataclasses, attrs, cerberus | Unions discriminées et `extra="forbid"` sont exactement ce que demande le fichier de règles. Génère le schéma JSON gratuitement. |
| Lecture YAML | `ruamel.yaml` | PyYAML | Attache les numéros de ligne aux nœuds. C'est ce qui permet de dire « erreur ligne 47 » au lieu de « erreur dans activites.scroll_reels.corps ». |
| Statistiques | `numpy` | random stdlib | Lois paramétrées, tirages vectorisés pour le simulateur, générateur seedable propre. |
| Aléatoire | `numpy.random.Generator`, injecté | `random` global | Un générateur global rend les tests non reproductibles et empêche la graine par session. Règle dure : aucun appel à `random` ni à `np.random` sans passer par l'objet injecté. |
| Base de données | `sqlite3` stdlib, SQL écrit à la main | SQLAlchemy, ORM | Une douzaine de tables simples. Un ORM ajouterait une couche entre toi et tes données pour un gain nul à cette échelle. |
| Migrations | Fichiers SQL numérotés + table `version_schema` | alembic | Trois lignes de code, zéro dépendance, parfaitement suffisant pour un mono-mainteneur. |
| HTTP | `httpx` en mode synchrone | requests, aiohttp | Moderne, typé, timeouts par défaut sains. Porte le client REST iRemotech : clé Bearer, erreurs RFC 7807 à code stable. Le mode synchrone suffit, voir le point sur la concurrence. |
| WebSocket | `websockets`, par son client synchrone `websockets.sync`, dans l'extra facultatif `appareil` | `websocket-client`, `aiohttp`, un client maison | Ajouté le 2026-10-15. Deux canaux à tenir : le flux JPEG et le contrôle du pointeur à 120 messages par seconde. `websockets` est la bibliothèque de référence, maintenue, et son client synchrone (depuis la version 11, en 2023) évite d'importer asyncio dans un projet qui l'a écarté. `websocket-client` est plus ancien et moins actif ; `aiohttp` impose asyncio ; un client maison, c'est réécrire les cadres, les pings et la reconnexion. |
| Reprises | `tenacity` | boucles maison | Les erreurs RFC 7807 à code stable d'iRemotech, les coupures de WebSocket et l'attente du forfait du jour demandent des politiques de reprise différenciées. |
| Pilotage de l'appareil | `httpx` + `websockets`, rien d'autre | `uiautomator2` + `adbutils` (phase GeeLark), Appium, un kit fourni par l'éditeur | Retiré le 2026-10-15 : il n'y a plus d'Android, plus de pont de débogage, plus d'agent sur l'appareil. iRemotech ne publie aucun kit client ; son API tient dans un `openapi.yaml` et deux WebSockets, et c'est tant mieux : moins de couches entre nous et l'appareil. |
| Image | `numpy` + `Pillow` pour décoder le JPEG et comparer des gabarits | OpenCV d'emblée | Ajouté le 2026-10-15. La comparaison de gabarits sur une capture se fait en numpy. OpenCV, lourd à installer, ne vient que si la mesure montre qu'un gabarit à l'échelle ou une recherche rapide le demande. |
| Lecture de texte | à décider après la sonde, voir section 3 | — | C'est la seule sémantique disponible sur image seule, et son choix dépend de la taille de la capture et de la part de lectures justes, que seule la sonde donne. |
| Journalisation | `structlog`, JSON sur l'erreur standard | logging brut, loguru | Un événement structuré par action, directement analysable. La sortie standard reste réservée aux réponses de commande. |
| Interface | `typer` | argparse, click brut | Dérive les commandes des annotations de type, aide générée, et sort proprement du JSON. |
| Tests | `pytest` + `hypothesis` | unittest | Hypothesis est fait pour tester des propriétés sur du stochastique, ce qui est exactement le problème du moteur de règles. |
| Qualité | `ruff` pour le format et le lint, `mypy` strict sur le noyau | black + flake8 + isort | Un seul outil, très rapide. `mypy` strict seulement sur `comportement` et `scenario`, puis `geste` quand il existera, pas sur les couches d'adaptation. |
| Fuseaux | `zoneinfo` stdlib | pytz | Dans la bibliothèque standard depuis 3.9. |

---

## 2. Concurrence : pas d'asyncio

C'est la décision la moins évidente, donc elle mérite son paragraphe, et iRemotech l'a mise à
l'épreuve.

Une session de warmup est **strictement séquentielle**. On regarde un écran, on décide, on fait un geste,
on vérifie. Chaque étape dépend de la précédente. Il n'y a rien à entrelacer à l'intérieur d'une session,
et le parallélisme utile est entre téléphones, pas dedans.

Donc : **code synchrone, un processus par iPhone.** Asyncio n'apporterait aucun gain et coûterait
cher, parce qu'il contamine toute la pile d'appels et complique énormément le débogage d'un système
qui a déjà beaucoup de non-déterminisme.

iRemotech ajoute un cas qui ressemble à de la concurrence et n'en est pas : le flux JPEG continue
d'arriver pendant qu'on diffuse un geste sur le canal de contrôle, et il faut le lire pour ne pas
laisser le serveur accumuler des trames périmées. Réponse : **un fil d'exécution de lecture par flux**,
qui ne fait qu'une chose, remplacer la dernière trame et son heure de réception sous un verrou. Le fil
de session lit cette trame quand il en a besoin et diffuse le pointeur avec sa propre horloge. Deux
fils, un verrou, aucune boucle d'événements. La cadence du canal de contrôle, 120 messages par seconde
au plus, se tient avec une horloge monotone et des envois bloquants ; si la mesure montre que
l'interpréteur n'y arrive pas depuis Windows, le fil de diffusion sera isolé de la même façon, et
c'est tout **[à sonder]**.

L'ordonnancement se fait avec une table de travaux dans SQLite et un superviseur qui lance des processus.
Pas de Celery, pas de Redis, pas de RabbitMQ : à cinquante iPhones, cette machinerie coûterait plus
qu'elle ne rapporte. SQLite en mode WAL encaisse sans difficulté ce volume d'écritures. Deux compteurs
doivent y vivre et non en mémoire d'un processus : le forfait du jour de chaque iPhone, parce que
plusieurs comptes peuvent se le partager, et `max_active_devices`, qui est global à la clé.

Si le parc dépassait un jour quelques centaines d'iPhones, le point de bascule serait la base, et
l'interface dépôt est là pour ça. Au 2026-09-17, cette interface existe, `DepotComptes`, avec une seule
implémentation par fichiers JSON, un par compte ; SQLite viendra derrière elle avec l'organisateur.

---

## 3. Ce qui reste ton choix

Cinq points où je n'ai pas de recommandation forte, ou bien où c'est une question de goût.

**Le moteur de lecture de texte.** Deux candidats sérieux, à départager sur les captures de la sonde.
Tesseract, par `pytesseract`, est le moteur de référence, mais c'est un binaire à installer à côté de
Python, sous Windows comme sur le Raspberry Pi, et il lit mal un texte posé sur de la vidéo sans
prétraitement. Un moteur à modèles embarqués, du type `rapidocr-onnxruntime`, s'installe par `uv` seul
et tient mieux les fonds chargés, au prix d'une dépendance à un moteur d'inférence. Mon avis : mesurer
les deux sur les mêmes captures, une bio et une légende de reel, et choisir sur la part de lectures
justes et le temps par zone **[à sonder]**. Ce point remplace, depuis le 2026-10-15, le choix de
l'agent de rejeu sur le téléphone, qui n'a plus d'objet : rien ne s'installe sur un iPhone iRemotech.

**L'hôte de l'orchestrateur.** L'éditeur annonce moins de 50 ms de latence depuis l'Europe vers ses
centres de données en Espagne. Le pointeur étant diffusé depuis l'hôte, la distance compte désormais
pour le geste lui-même, pas seulement pour le confort. Un serveur en Europe de l'Ouest est le choix
sûr ; un Raspberry Pi chez toi, le choix économe. Mesurer la gigue depuis les deux pendant la sonde
avant de trancher **[à sonder]**.

**Le format de configuration.** J'ai supposé YAML. TOML est moins piégeux pour un humain, pas de
problèmes d'indentation, mais il exprime mal les structures profondément imbriquées, et les arbres de
comportement en sont. Si tu veux du TOML, il faudra aplatir les activités, ce qui coûte en lisibilité.

**Les accents dans les identifiants.** J'ai retenu sans accents dans le code et avec accents dans la
documentation. Python les accepte, mais c'est pénible à taper et à rechercher.

**Le niveau de typage.** J'ai proposé `mypy` strict sur le noyau seulement. Tout typer strictement,
y compris les adaptateurs iRemotech, coûte du temps sur du code qui manipule des dictionnaires venus
du réseau.

---

## 4. Mise en place

```bash
uv init insta-sender
uv add pydantic pydantic-settings ruamel.yaml numpy httpx tenacity structlog typer
uv add --optional appareil websockets pillow
uv add --dev pytest hypothesis ruff mypy
```

`pyproject.toml` déclare encore, au 2026-10-15, l'extra `appareil` de la phase GeeLark. Il change avec
le paquet `transport`, en V0, quand la première dépendance iRemotech est réellement importée ; le
modifier avant serait déclarer une dépendance que rien n'utilise.

Commandes de travail :

```bash
uv run ruff format .
uv run ruff check --fix .
uv run mypy insta_sender/comportement insta_sender/scenario
uv run pytest
```

---

## 5. Lexique

À fixer maintenant pour ne pas dériver. Un solo qui change de vocabulaire en cours de route se relit mal
six mois plus tard.

| Terme | Sens précis | Ne pas confondre avec |
|---|---|---|
| `compte` | un compte Instagram | `telephone`, qui l'héberge |
| `profil de compte` | ce qui est tiré une fois à la création depuis la graine et ne change plus : facteurs latents, bruit propre de chaque trait, jour de rupture (`ProfilCompte`) | `profil` de règles, une surcharge du fichier de règles ; `etat de compte`, qui bouge chaque jour |
| `etat de compte` | ce qui survit d'une journée à l'autre : profil, humeur, derniers budgets, quotas consommés, dernier jour vécu (`EtatCompte`) | la journée simulée, qui se jette |
| `humeur` | un état par facteur latent, qui garde une part de la veille et avance chaque jour | le `profil de compte`, qui est fixe ; le trait, qui en découle |
| `trait` | un nombre autour de zéro, dérivé des facteurs, de l'humeur et d'un bruit propre, qui déplace une cible sur son échelle naturelle | un quota, une capacité, une interdiction, qu'il ne touche jamais |
| `heure de pointe` | le trait continu du chronotype : négatif tire vers le matin, positif vers le soir | le `creneau`, qui est une fenêtre nommée de la population |
| `jour de rupture` | le jour de la semaine où la personne a plus de temps pour Instagram, tiré une fois, actif après le warmup seulement et pas toutes les semaines | le `repos` du protocole, un jour sans aucune activité |
| `depot` | ce qui charge et enregistre les états de compte, derrière `DepotComptes` ; aujourd'hui un fichier JSON par compte, SQLite à venir | la base elle-même |
| `telephone` | un iPhone physique iRemotech, dédié, toujours allumé | `appareil`, l'interface abstraite |
| `pointeur` | le curseur unique que l'API déplace sur l'iPhone : ni pression, ni surface, ni second contact | un doigt, que le corpus décrit et que le pilote imite |
| `capture` | une image JPEG de l'écran, à la demande (`GET /devices/{id}/snapshot`) ou tirée du flux | `observation`, la capture datée et dimensionnée que la perception reçoit |
| `flux` | le WebSocket qui pousse une trame JPEG quand l'écran change | la `capture` à la demande |
| `canal de controle` | le WebSocket où l'on diffuse les positions du pointeur, 120 messages par seconde au plus | les actions REST, une par appel |
| `forfait du jour` | ce qu'iRemotech inclut par iPhone et par jour : 500 actions, 72 000 trames, 100 Mo d'envois, remis à zéro à minuit UTC | le `budget`, les minutes du compte ; le `quota`, les actions du protocole |
| `gabarit` | une petite image de référence qu'on cherche dans la capture | le sélecteur d'une hiérarchie d'interface, qui n'existe plus |
| `lecture de texte` | reconnaissance de caractères sur une zone de la capture | une lecture dans une hiérarchie, qui n'existe plus |
| `programme` | le calendrier J0 à J11 | `plan_journee`, le découpage d'une journée |
| `jour_protocole` | le rang du jour pour un compte, 0 à 11 puis maintien | la date calendaire |
| `session` | une période d'activité continue, au moins 3 minutes, 2 à 4 par jour | la journée entière |
| `creneau` | une fenêtre horaire nommée : matin, midi, apres_midi, soir | l'heure exacte de démarrage |
| `activite` | un arbre de comportement : parcourir les reels | `action`, sa feuille |
| `action` | une opération atomique vérifiable : suivre, aimer | `geste`, son exécution physique |
| `capacite` | ce que le jour courant autorise | `quota`, combien de fois |
| `geste` | un mouvement tactile enregistré ou généré | `trajectoire`, sa forme calculée |
| `trajectoire` | la suite de positions envoyée au pilote | `geste`, l'entrée de corpus |
| `donneur` | une personne enregistrée, réelle ou synthétique | `compte` |
| `pilote` | ce qui diffuse les gestes au pointeur | `capteur`, ce qui lit l'écran |
| `capteur` | ce qui observe l'écran : flux, capture, lecture de texte | `gabarit`, ce qui désigne un élément |
| `contenu` | ce qu'on regarde, reel ou publication | l'un des deux seulement |
| `reel` | vertical, reboucle, onglet dédié et fil | `publication`, qui est carrée |
| `publication` | carrée : photo, carrousel ou vidéo | `reel` |
| `surface` | où on rencontre un contenu : onglet Reels, recherche, fil | `ecran`, qui est plus fin |
| `passe` | un visionnage complet ou partiel d'un contenu | la durée totale passée dessus |
| `longueur` | durée intrinsèque d'un contenu | `temps_visionnage`, qui en est une fraction |
| `sauvegarder` | ranger un contenu dans ses collections, icône signet | `enregistrer_compte` et l'enregistrement des gestes |
| `republier` | bouton Repost : le contenu rejoint le profil du compte | `sauvegarder`, qui reste privé |
| `note` | bulle de 24 heures dans la boîte de messages, ici musicale et sans texte | une story |
| `publication` | ce que le compte publie lui-même : post, story, reel, carrousel | `contenu`, ce que publient les autres et que le compte regarde |
| `post` | publication du compte : une photo en 4:5 ou carrée, une musique choisie dans Instagram, une courte légende | un post du fil, contenu d'autrui |
| `story` | publication de 24 heures, verticale, de type modèle ou lifestyle | `note`, `story à la une` |
| `story à la une` | une story que le compte publie, puis épingle en plus sur son profil, sous la bio, où elle reste après 24 heures | une publication de plus : c'est une étape du parcours de la story |
| `source` | un média fait main du client, dans la bibliothèque | `variante`, son exemplaire transformé |
| `variante` | l'exemplaire d'une source transformé par la moulinette pour un compte | la `source` |
| `moulinette` | la librairie ffmpeg qui transforme une source en variante | le registre de dérivation, qui dit où va la variante |
