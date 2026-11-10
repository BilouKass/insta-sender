# Feuille de route

Révisée le 2026-09-11 après la réponse du client. La version précédente supposait qu'un humain
reprenait les comptes après le warmup. Le client demande l'inverse, une automatisation complète, ce qui
ajoute la publication, la création de comptes et le texte généré au périmètre.

Révisée le 2026-09-21 : la publication fait partie du warmup. Le gel du 2026-09-12 l'en avait
sortie, sur un malentendu.

Révisée le 2026-10-15 : plateforme iRemotech, imposée le 2026-10-13. Des iPhones physiques dédiés,
toujours allumés, un pointeur diffusé par WebSocket, une perception par image seule. V0 devient la
sonde d'un mois décrite en section 9 de `plateforme_iremotech.md` ; V2 et V4 changent de pilote et
de capteur ; V1, le modèle statistique, ne bouge pas. Les hypothèses non vérifiées sur iRemotech sont
marquées **[à sonder]**.

Révisée le 2026-10-20 : V4 abandonnée. Un pointeur n'a ni pression, ni surface de contact, ni second
doigt, et iOS le distingue d'un doigt : le corpus de gestes et la campagne d'enregistrement ne paient
plus leur coût. Les trajectoires viennent d'un générateur analytique écrit en V2. Le jalon C disparaît.

Révisée le 2026-11-10 : plateforme ALI Remote, décision Q1 de `decisions.md`. Le paquet `transport`
et l'adaptateur ALI sont écrits ; la sonde de V0 se poursuit sur le parc ALI, premier relevé dans
`sonde_aliremote.md`. Les détails propres à iRemotech dans V0 ci-dessous valent comme historique ;
le programme de mesures reste le même. iRemotech reste une option non écrite.

Mainteneur unique. Les durées sont en semaines à temps partiel, à diviser par deux à plein temps.

La vue par chantiers techniques, avec l'état réel du code, les dépendances, les tests
d'acceptation et les risques, est dans `roadmap_technique.md`. Ce document garde la vue par versions
et par jalons.

---

## Les quatre jalons visibles

Les versions ci-dessous sont des étapes de construction. Ce que le client verra, ce sont ces quatre
moments.

**Périmètre révisé le 2026-09-21 : le warmup, publication comprise.** Le gel du 2026-09-12 avait
sorti la publication du périmètre, sur un malentendu : le client publie dès le jour 3 de son
protocole. Un post et deux stories par jour de J3 à J11, les stories à la une à J8, le premier reel à
J11. Calendrier et règles en section 1 bis de `conception/specifications.md`.

| Jalon | Ce qui marche | Versions nécessaires |
|---|---|---|
| **A** | Un compte réel déroule J0 à J2, pseudo et passage en pro compris | V0, V1, V2 |
| **B** | Un compte réel déroule J0 à J11, publications comprises | + V3, V3 bis |
| ~~**C**~~ | ~~Même chose, avec une cinématique gestuelle crédible~~ | abandonné le 2026-10-20, avec V4 |
| **D** | Vingt comptes en parallèle, rapport du matin | + V5 |

Le jalon B porte déjà des gestes générés analytiquement, écrits en V2 : profil de vitesse en cloche
asymétrique, réglé par compte, bruité et non répété. Il n'y a plus de palier de qualité gestuelle
entre B et D.

Le jalon A est atteignable sans corpus de gestes et sans publication. C'est le premier objectif.

Le gel du 2026-09-12 retirait au protocole les neuf posts, les stories quotidiennes et le premier
reel, et rendait le jour 8 impossible. Tout revient avec la révision du 2026-09-21.

---

## Chemin critique et parallélisme

Deux choses avancent à des rythmes différents et il faut les lancer dans cet ordre, pas dans l'ordre
des versions. Une troisième, la campagne d'enregistrement des gestes, a été annulée le 2026-10-20 avec
V4.

**Le cœur de V1 est fait au 2026-09-12.** Couches comportement, scénario et simulation écrites et testées. On
compte 163 tests au 2026-09-15, dont 50 de conformité au protocole client et au modèle de visionnage,
et 218 au 2026-09-17.
Révisé le 2026-09-15 : like à 20 à 30 % des reels, enregistrement, repost, note musicale, quotas sur
plusieurs jours. Le démonstrateur déroule des journées entières sans téléphone. Révisé le
2026-09-17 : la mesure du 2026-09-15 montrait des comptes interchangeables, une part de variance due
au compte nulle partout et un budget qui alternait d'un jour à l'autre. Depuis, chaque compte a un
profil statistique tiré une fois de sa graine, une humeur qui garde une part de la veille, un jour de
rupture après le warmup, et un état qui survit à la journée, enregistré dans un dépôt JSON par
compte. Les cibles de variabilité sont dans `tests/test_variabilite.py`, les chiffres du jour se
lisent avec `uv run python outils/mesure_variabilite.py`. Reste à écrire de V1 : la ligne de
commande, et le dépôt SQLite derrière l'interface `DepotComptes` déjà en place. S'y ajoutent trois
contraintes de non-répétition déclarées mais pas appliquées. Le simulateur à dix mille comptes et ses
histogrammes restent aussi à écrire. Détail en fin de section V1.

La publication simulée est écrite depuis le 2026-09-21 : calendrier, placement des publications dans
les sessions, bibliothèque de sources, registre de dérivation en JSON, choix de la source, moulinette
et publicateur simulés, parc d'un modèle déroulé date par date. `tests/test_publication.py` et
`tests/test_contenu.py` la vérifient.

**Rappel du raisonnement, qui reste valable pour la suite : V1.** Le moteur de programme et le simulateur ne dépendent d'aucun
téléphone, d'aucun compte iRemotech et d'aucun corpus. Et le simulateur transforme la prose du client en
contrat vérifiable, ce qui est la meilleure façon de découvrir maintenant les contradictions de son
protocole plutôt que dans trois semaines sur un compte payant.

**Dès la location du premier iPhone iRemotech : V0.** Un mois de location à 50 $, une à deux
semaines de développement, mais elle verrouille des choix irréversibles : le pilote, le capteur, et le
nombre de comptes par iPhone.

~~**Le plus tôt possible, en calendrier et non en développement : la campagne d'enregistrement.**~~
Annulée le 2026-10-20, voir V4.

---

## V0. Mesurer avant de choisir : la sonde d'un mois

*Prérequis : un iPhone iRemotech loué, 50 $ pour un mois, et une clé d'API aux périmètres `read`,
`control`, `stream` et `upload`. Effort : 1 à 2 semaines de développement, un mois de calendrier.*

Réécrite le 2026-10-15. Rien de ce qui suit n'est un script jetable : c'est le paquet `transport`
qui s'écrit, et la sonde est son premier usage.

- Clé d'API : lecture dans l'environnement, jamais dans le dépôt ; périmètres vérifiés ; erreurs
  RFC 7807 à code stable remontées telles quelles.
- Lecture des appareils : `GET /devices` et `GET /devices/{id}`, dimensions de la capture, modèle
  d'iPhone et version d'iOS s'ils sont exposés, sinon lus sur l'écran des réglages (`open_app`
  `ios_settings`).
- Première capture : `GET /devices/{id}/snapshot`, puis le flux `WSS /devices/{id}/stream`, dernière
  trame tenue à jour par un fil de lecture.
- Premier tap : une action `tap` par REST, puis une trame `mouse` sur `WSS /devices/{id}/control`,
  bouton pressé puis relâché. Temps de stabilisation et lenteur de la première pression relevés.
- Mesure de la latence action-image : l'intervalle entre l'envoi d'un tap et la première trame qui
  montre son effet, sur cent essais, par REST et par le canal de contrôle.
- Mesure de la cadence du flux : trames par seconde pendant un défilement, pendant une vidéo, à
  l'arrêt ; et ce que le forfait du jour décompte réellement pour une trame de contrôle **[à sonder]**.
- Test de la visibilité du curseur dans Instagram : le curseur iOS apparaît-il dans les trames, où, et
  sous quelle forme ; et un enregistrement d'écran côté tableau de bord pour comparer.
- Le voyage du pointeur : un profil de vitesse connu diffusé sur le canal de contrôle, la réponse du
  fil de reels observée sur le flux, comparée à une action `path` à vitesse constante. Dérive après
  une heure, effet de `recalibrate`.
- Le premier login : à la main dans le tableau de bord, ou par un parcours de connexion de notre
  exécuteur ; iRemotech n'en propose aucun. Noter le temps et les écrans rencontrés.
- Un envoi de média par `POST /devices/{id}/media/ticket` : où il atterrit, comment on l'efface.
- Une lecture de l'état du compte par l'automatisation `account_status`, pour voir ce qu'elle rend.

**Sortie** : latence réelle, cadence du flux, dimensions de la capture, curseur visible ou non, pointeur
qui saute ou qui voyage, texte lisible ou non sur une légende et sur une bio, modèle et version d'iOS.
Ces valeurs décident du pilote (WebSocket ou REST), du capteur (flux ou captures), du moteur de lecture
de texte, et, par le coût, du nombre de comptes par iPhone.

---

## V1. Le moteur de programme et le simulateur

*Prérequis : aucun. Commence maintenant. Effort : 3 semaines.*

- Schéma du fichier de règles en pydantic, schéma JSON généré, validation sémantique.
- Mini-langage des gardes, avec liste blanche syntaxique.
- Bibliothèque de distributions et de modèles de probabilité conditionnelle.
- Générateur aléatoire unique injectable, graine par compte et par session.
- **Le programme J0 à J11** : héritage entre jours, actions uniques idempotentes, capacités débloquées,
  interdictions absolues.
- Contraintes de non-répétition, en mode `etendue_min` : les minutes par jour depuis le 2026-09-17,
  le nombre de sessions et les abonnements par jour depuis le 2026-10-20. La décorrélation de flotte
  relève de V5.
- Placement des sessions dans les créneaux de forte fréquentation, répartition inégale des minutes,
  poids des créneaux penché par l'heure de pointe du compte.
- Arbres de comportement avec mémoire de session.
- **Personnalité statistique par compte** (`insta_sender/scenario/personnalite.py`) : deux facteurs
  latents tirés une fois de la graine, huit traits, six d'entre eux corrélés par les facteurs, qui agissent sur l'échelle naturelle de
  leur cible sans jamais toucher un quota, une capacité ni une interdiction ; le chronotype discret
  disparaît au profit du trait continu `heure_de_pointe`. Humeur par facteur, un état qui garde une
  part de la veille et dont l'innovation dérive de la date, donc rejouable. Jour de rupture tiré à la
  création du compte, actif après le warmup seulement, seul jour où le budget peut dépasser 25 minutes.
- **État de compte persistant** (`insta_sender/compte/etat.py`) : profil, humeur, derniers budgets,
  mémoire des quotas, dernier jour vécu ; `derouler_journee` le met à jour en place. Dépôt derrière
  l'interface `DepotComptes`, première implémentation `DepotFichiers` en JSON par compte
  (`insta_sender/persistance/depot.py`). Un compte repris depuis le dépôt déroule la même suite qu'un
  compte simulé d'une traite.
- Simulateur : la table de conformité au protocole client, vérifiée par les tests sur 40 comptes. Les
  mesures de référence portent sur 80 comptes. Dix mille comptes et les histogrammes, écrits le
  2026-10-20.
- Mesure de variabilité de la flotte (`insta_sender/simulation/variabilite.py`) : part de variance due
  au compte, corrélation d'un jour au suivant et à la semaine précédente, synchronie entre comptes une
  fois le rythme de semaine retiré, identification d'une journée à son compte. Cibles arbitrées le
  2026-09-17 dans `tests/test_variabilite.py`.
- Modèle de visionnage d'un contenu, distinction entre reels et publications, dérive du mélange.

**Sortie** : on sait que les règles produisent ce que le client a décrit, avant d'avoir dépensé une
minute. Et les contradictions de son protocole sortent ici.

**Fait.** Quatre réglages ont été corrigés par la mesure et non au jugement : la fenêtre de
non-répétition, le plancher de durée de session, la probabilité d'abonnement et le cumul du temps de
visionnage. Détail en section 7 de `conception/format_regles.md`.

**V1 fermée le 2026-10-20**, chantier C1 de `roadmap_technique.md` :

- la ligne de commande `insta`, `insta_sender/interface/cli.py` : `regles valider`, `regles schema`,
  `simuler`, `compte lister`, `compte etat` ;
- le dépôt SQLite, `insta_sender/persistance/sqlite.py`, derrière `DepotComptes`, migrations
  numérotées ; un compte repris depuis SQLite déroule la même suite qu'un compte simulé d'une traite ;
- les contraintes de non-répétition sur le nombre de sessions et le plafond d'abonnements, appliquées
  en `etendue_min` ; la répartition des abonnements par créneau est mesurée, pas refusée, voir
  `decisions.md` ;
- le simulateur à dix mille comptes, `insta_sender/simulation/rapport_simulation.py`, avec ses
  histogrammes et le compte des contraintes relâchées.

---

## V2. Premier contact et perception

*Prérequis : V0 et V1. Effort : 3 à 4 semaines.*

- Interface `PilotePointeur`, implémentation REST (`path`, `tap` avec `hold_ms`) volontairement
  dégradée, pilote de rejeu, puis pilote WebSocket si la sonde a montré que le pointeur suit le
  profil de vitesse diffusé.
- Générateur analytique de trajectoires, définitif depuis l'abandon de V4 : profil de vitesse en
  cloche asymétrique paramétré par la catégorie de vitesse que le moteur tire déjà, courbure,
  tremblement et dépassement terminal tirés par compte depuis sa graine, bruit de rejeu, fenêtre
  anti-répétition.
- Catalogue de gabarits versionné par version d'application et par taille de capture, en anglais
  puisque c'est la langue retenue. Lecture de texte sur les zones qui l'exigent, avec le moteur
  choisi en V0.
- Classificateur d'écran sur image seule avec état inconnu explicite, règles d'interruption en données.
- Corpus de captures enregistrées, rejeu hors ligne.
- Navigation et consommation : feed, reels, recherche, profil, boucle de vidéo, retour en arrière.
- Actions de profil : pseudo, nom d'utilisateur, passage en compte professionnel, saisis par l'action
  `text`.
- Comptabilisation des actions, trames et captures contre le forfait du jour de l'iPhone, fermeture
  garantie des canaux, lecture de l'état du compte par `account_status` avant la session.

**Sortie** : le jalon A. Un compte déroule J0 à J2 pour de vrai.

---

## V3. Engagement

*Prérequis : V2. Effort : 2 à 3 semaines.*

- Suivre un compte, avec espacement dans la journée.
- Aimer un contenu, sur 20 à 30 % des reels regardés une fois le warmup installé, et l'enregistrer
  parfois. Les deux suivent l'intérêt : profil ouvert, temps passé, jamais sur un contenu survolé.
- Regarder les stories à la une, parcourir les posts récents, consulter les abonnements.
- Republier un contenu à partir de J4, par le bouton Repost. Le repost existe dans l'onglet Reels, dans
  les reels ouverts depuis la recherche, et aussi dans le fil. Deux par jour au plus, et pas chaque jour.
- Publier une note musicale rarement à partir de J4, réagir à une story à partir de J5, aimer un
  commentaire très rarement.
- Post-condition vérifiée sur chaque action engageante, parce qu'une limitation se manifeste souvent par
  un échec silencieux.

**Sortie** : un compte déroule J0 à J11, engagement compris. La publication vient en V3 bis.

---

## V3 bis. La publication du warmup

*Prérequis : V2, la bibliothèque de sources du client et la moulinette. Effort : 3 à 4 semaines.*

Ajoutée le 2026-09-21, quand la publication est revenue dans le warmup.

- Envoi du média par `POST /devices/{id}/media/ticket`, 100 Mo par jour compris dans le forfait, puis
  effacement après publication par le parcours de l'application Photos ; où atterrit un fichier envoyé
  n'est pas documenté **[à sonder]**.
- Post photo : photothèque, musique choisie dans les suggestions, légende, partage. Post-condition : le
  post apparaît dans la grille du profil.
- Story modèle et story lifestyle, depuis la photothèque. Post-condition : la story apparaît dans
  l'anneau du compte.
- Épinglage à la une au jour 8 : juste après le partage de la story, l'ajouter à une story à la
  une sous le titre fourni. Post-condition : elle apparaît sous la bio.
- Premier reel au jour 11 et carrousel du maintien, par notre exécuteur. Tranché le 2026-09-21 face à
  GeeLark, sans objet sur iRemotech, qui n'a aucune automatisation de publication.
- `PublicateurAppareil` derrière l'interface `Publicateur` déjà écrite. Le placement, le registre et
  le choix de la source sont écrits en V1 et ne bougent pas.
- Branchement de la librairie ffmpeg de Baptiste derrière `Moulinette`.
- Lecture des stats dans la session suivante : la perception lit vues, likes, commentaires, partages
  et enregistrements sur le profil, et remplit les relevés que le simulateur laisse vides. Le
  placement, le report au lendemain et le registre des relevés sont écrits depuis le 2026-09-22.

**Sortie** : le jalon B. Un compte déroule J0 à J11, publications comprises, chacune vérifiée.

---

## V4. Les gestes réels — abandonnée le 2026-10-20

Prévue : campagne d'enregistrement de dix donneurs, analyseur par donneur, modèle de population,
donneur synthétique par compte, test discriminant réel contre synthétique. Sortie prévue : le jalon C.

**Pourquoi l'abandon.** Le corpus décrit des doigts ; iRemotech ne rejoue qu'un pointeur. Le
pointeur garde la forme, le profil de vitesse et la durée d'appui, mais perd la pression, la surface
de contact et le second doigt, et iOS signale le contact comme `indirectPointer` à toute application
qui le demande, l'état d'AssistiveTouch étant de toute façon lisible par toutes. Une cinématique fidèle ne cache pas ce signal, et le corpus coûtait 3 à 4
semaines, dix donneurs et un consentement sur une donnée biométrique. Ce qui en restait d'utile, le
générateur de trajectoires, le bruit de rejeu et la fenêtre anti-répétition, passe en V2 sous forme
analytique. Décision Q25 de `decisions.md`.

---

## V5. La flotte

*Prérequis : V3. Effort : 2 à 3 semaines.*

- Planificateur multi-comptes, un processus par iPhone, et plusieurs comptes par iPhone si la
  question de la section 9 d'`architecture.md` est tranchée ainsi.
- Règle des 48 heures entre deux créations sur le même téléphone.
- File d'approvisionnement, pour maintenir un stock de comptes chauds en permanence.
- Contrôle du forfait du jour par iPhone, de `max_active_devices` par clé, et du plafond de dépense
  global, avec coupure.
- Contraintes de décorrélation de flotte, déjà déclarées dans le fichier de règles mais pas appliquées.
  Elles supposent un registre partagé entre comptes. Le registre partagé des cibles d'abonnement en fait
  partie : il garantit qu'aucun compte frère ne suit la même personne.
- Incidents : classification, recyclage d'un compte perdu, pas de tentative de résolution automatique.
- Relevé des statistiques et commande d'état unique, celle du rapport du matin.

---

## V6. Hors périmètre V1 : texte généré, Insights, régime au-delà de mille abonnés

*Prérequis : V5, et déblocage du périmètre par le client. Effort : 3 à 4 semaines.*

Ce bloc reste **hors périmètre V1**. La publication en est sortie le 2026-09-21 pour entrer dans
V3 bis : elle fait partie du warmup.

- Lecture des Insights.

- Réponses aux commentaires reçus, sur les plus pertinents seulement.
- Réponses rares aux messages, uniquement pour remercier, jamais de conversation longue.
- Réactions courtes aux stories, à partir de J5.
- Légendes des publications, si le client ne les fournit pas avec ses médias.
- Garde-fous durs : aucun lien, aucune mention de plateforme externe, longueur plafonnée, aucune relance.
- Régime au-delà de mille abonnés : reels d'essai, puis deux reels par jour si le compte performe. Il
  suppose les Insights.

---

## V7. Industrialisation

*Prérequis : décision sur la nature de l'outil. Effort : à chiffrer une fois la décision prise.*

- Configuration entièrement externalisée.
- Tirage d'un donneur synthétique par installation si l'outil est un jour distribué.
- Empaquetage, mise à jour, portage sur serveur distant.

---

## Ce que je ne recommande pas

Commencer par V2 pour voir quelque chose bouger vite. Le code écrit avec des constantes en dur ne se
convertit jamais proprement en code piloté par des distributions, et le protocole du client est trop
détaillé pour être câblé. La tentation sera forte parce que le client veut aller vite, et c'est
précisément pour cela que V1 doit venir avant.

Déléguer le warmup à l'automatisation `warm_up` d'iRemotech, même pour commencer. Ses préréglages
tirent uniformément dans des bornes, sans personnalité, sans jour de rupture, sans mémoire d'un jour à
l'autre, et se facturent en jetons à prix non publié : c'est la boîte noire à taux de like que ce
projet remplace, comme l'était la RPA GeeLark. Même raisonnement pour la publication, tranché le
2026-09-21 face à GeeLark : notre exécuteur publie tout, et iRemotech ne propose de toute façon aucune
publication.
