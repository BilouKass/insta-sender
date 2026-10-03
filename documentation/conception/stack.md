# Choix de stack

Décidé le 2026-09-12. Chaque ligne indique ce qui a été écarté et pourquoi, pour qu'on ne
revienne pas dessus dans trois mois en ayant oublié le raisonnement.

Contexte qui contraint tout : un seul mainteneur, développement sous Windows, exécution finale sur
un serveur ou un Raspberry Pi, et un système dont le cœur est statistique.

---

## 1. Les décisions

| Domaine | Retenu | Écarté | Raison |
|---|---|---|---|
| Langage | Python 3.12 minimum | Rust, Go | uiautomator2 et numpy sont en Python. Le cœur du projet est statistique, pas performant. |
| Projet et dépendances | `uv` | poetry, pip-tools, conda | Résout l'environnement, le verrouillage et la version de Python en un outil. Rapide, et gère très bien Windows. |
| Validation | `pydantic` v2 + `pydantic-settings` | dataclasses, attrs, cerberus | Unions discriminées et `extra="forbid"` sont exactement ce que demande le fichier de règles. Génère le schéma JSON gratuitement. |
| Lecture YAML | `ruamel.yaml` | PyYAML | Attache les numéros de ligne aux nœuds. C'est ce qui permet de dire « erreur ligne 47 » au lieu de « erreur dans activites.scroll_reels.corps ». |
| Statistiques | `numpy` | random stdlib | Lois paramétrées, tirages vectorisés pour le simulateur, générateur seedable propre. |
| Aléatoire | `numpy.random.Generator`, injecté | `random` global | Un générateur global rend les tests non reproductibles et empêche la graine par session. Règle dure : aucun appel à `random` ni à `np.random` sans passer par l'objet injecté. |
| Base de données | `sqlite3` stdlib, SQL écrit à la main | SQLAlchemy, ORM | Une douzaine de tables simples. Un ORM ajouterait une couche entre toi et tes données pour un gain nul à cette échelle. |
| Migrations | Fichiers SQL numérotés + table `version_schema` | alembic | Trois lignes de code, zéro dépendance, parfaitement suffisant pour un mono-mainteneur. |
| HTTP | `httpx` en mode synchrone | requests, aiohttp | Moderne, typé, timeouts par défaut sains. Le mode synchrone suffit, voir le point sur la concurrence. |
| Reprises | `tenacity` | boucles maison | Les codes d'erreur GeeLark et les coupures ADB demandent des politiques de reprise différenciées. |
| Pilotage Android | `adbutils` en dépendance principale, `uiautomator2` dans l'extra `appareil` | Appium | Appium ajoute un serveur Node et une couche WebDriver pour rien. GeeLark cite explicitement uiautomator2. Depuis le 2026-10-02 `adbutils` n'est plus facultatif : le transport s'en sert, et il embarque le binaire `adb`, ce qui supprime une étape d'installation. |
| Journalisation | `structlog`, JSON sur l'erreur standard | logging brut, loguru | Un événement structuré par action, directement analysable. La sortie standard reste réservée aux réponses de commande. |
| Interface | `typer` | argparse, click brut | Dérive les commandes des annotations de type, aide générée, et sort proprement du JSON. |
| Tests | `pytest` + `hypothesis` | unittest | Hypothesis est fait pour tester des propriétés sur du stochastique, ce qui est exactement le problème du moteur de règles. |
| Qualité | `ruff` pour le format et le lint, `mypy` strict sur tous les paquets, assoupli pour les adaptateurs | black + flake8 + isort | Un seul outil, très rapide. Révisé le 2026-10-01 : `mypy` vérifie tous les paquets en strict, et `transport`, `perception` et `interface` en mode assoupli, parce qu'ils manipulent des dictionnaires venus du réseau et des bibliothèques sans types, comme `adbutils`. |
| Fuseaux | `zoneinfo` stdlib | pytz | Dans la bibliothèque standard depuis 3.9. |

---

## 2. Concurrence : pas d'asyncio

C'est la décision la moins évidente, donc elle mérite son paragraphe.

Une session de warmup est **strictement séquentielle**. On regarde un écran, on décide, on fait un geste,
on vérifie. Chaque étape dépend de la précédente. Il n'y a rien à entrelacer à l'intérieur d'une session,
et le parallélisme utile est entre téléphones, pas dedans.

Donc : **code synchrone, un processus par téléphone.** Asyncio n'apporterait aucun gain et coûterait
cher, parce qu'il contamine toute la pile d'appels et complique énormément le débogage d'un système
qui a déjà beaucoup de non-déterminisme.

L'ordonnancement se fait avec une table de travaux dans SQLite et un superviseur qui lance des processus.
Pas de Celery, pas de Redis, pas de RabbitMQ : à cinquante téléphones, cette machinerie coûterait plus
qu'elle ne rapporte. SQLite en mode WAL encaisse sans difficulté ce volume d'écritures.

Si le parc dépassait un jour quelques centaines de téléphones, le point de bascule serait la base, et
l'interface dépôt est là pour ça. Au 2026-09-17, cette interface existe, `DepotComptes`, avec une seule
implémentation par fichiers JSON, un par compte ; SQLite viendra derrière elle avec l'organisateur.

---

## 3. Ce qui reste ton choix

Quatre points où je n'ai pas de recommandation forte, ou bien où c'est une question de goût.

**L'agent de rejeu sur le téléphone.** Rust compilé pour arm64 donne la cadence la plus stable, mais
impose une chaîne de compilation croisée dans le projet. Un script poussé sur le téléphone s'itère
beaucoup plus vite mais tient moins bien l'horloge. Mon avis : commencer par le script pour débloquer, et
ne passer au binaire que si la mesure montre que la gigue abîme le profil de vitesse. Un Raspberry Pi
étant en ARM, il compilerait nativement, ce qui est un argument secondaire en faveur du Rust plus tard.

**Le format de configuration.** J'ai supposé YAML. TOML est moins piégeux pour un humain, pas de
problèmes d'indentation, mais il exprime mal les structures profondément imbriquées, et les arbres de
comportement en sont. Si tu veux du TOML, il faudra aplatir les activités, ce qui coûte en lisibilité.

**Les accents dans les identifiants.** J'ai retenu sans accents dans le code et avec accents dans la
documentation. Python les accepte, mais c'est pénible à taper et à rechercher.

**Le niveau de typage.** J'ai proposé `mypy` strict sur le noyau seulement. Tout typer strictement,
y compris les adaptateurs GeeLark et uiautomator2, coûte du temps sur du code qui manipule des
dictionnaires venus du réseau. Tranché le 2026-10-01 en compromis : tout est vérifié, le noyau en
strict, les adaptateurs en mode assoupli. La liste vit dans `[tool.mypy]` de `pyproject.toml`.

---

## 4. Mise en place

```bash
uv init insta-sender
uv add pydantic pydantic-settings ruamel.yaml numpy httpx tenacity structlog typer
uv add --optional appareil uiautomator2 adbutils
uv add --dev pytest hypothesis ruff mypy
```

Commandes de travail :

```bash
uv run ruff format .
uv run ruff check --fix .
uv run mypy
uv run pytest
```

`uv run mypy` sans argument lit la liste des paquets dans `pyproject.toml`. Le détail des commandes
de travail est dans `documentation/contribuer.md`.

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
| `telephone` | un cloud phone GeeLark | `appareil`, l'interface abstraite |
| `programme` | le calendrier J0 à J11 | `plan_journee`, le découpage d'une journée |
| `jour_protocole` | le rang du jour pour un compte, 0 à 11 puis maintien | la date calendaire |
| `session` | une période d'activité continue, au moins 3 minutes, 2 à 4 par jour | la journée entière |
| `creneau` | une fenêtre horaire nommée : matin, midi, apres_midi, soir | l'heure exacte de démarrage |
| `activite` | un arbre de comportement : parcourir les reels | `action`, sa feuille |
| `action` | une opération atomique vérifiable : suivre, aimer | `geste`, son exécution physique |
| `capacite` | ce que le jour courant autorise | `quota`, combien de fois |
| `geste` | un mouvement tactile enregistré ou généré | `trajectoire`, sa forme calculée |
| `trajectoire` | la suite de points envoyée au pilote | `geste`, l'entrée de corpus |
| `donneur` | une personne enregistrée, réelle ou synthétique | `compte` |
| `pilote` | ce qui envoie les gestes | `capteur`, ce qui lit l'écran |
| `capteur` | ce qui observe l'écran | `selecteur`, ce qui désigne un élément |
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
