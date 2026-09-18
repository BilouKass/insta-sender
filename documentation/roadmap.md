# Feuille de route

Révisée le 2026-09-11 après la réponse du client. La version précédente supposait qu'un humain
reprenait les comptes après le warmup. Le client demande l'inverse, une automatisation complète, ce qui
ajoute la publication, la création de comptes et le texte généré au périmètre.

Mainteneur unique. Les durées sont en semaines à temps partiel, à diviser par deux à plein temps.

---

## Les quatre jalons visibles

Les versions ci-dessous sont des étapes de construction. Ce que le client verra, ce sont ces quatre
moments.

**Périmètre gelé au 2026-09-12 : warmup seul.** La publication sort du périmètre et se réduit à un
point de branchement : des interfaces spécifiées, et une implémentation inerte, encore à écrire, qui
journalisera ce qu'elle aurait publié. Détail dans `conception/specifications.md`.

| Jalon | Ce qui marche | Versions nécessaires |
|---|---|---|
| **A** | Un compte réel déroule J0 à J2, pseudo et passage en pro compris | V0, V1, V2 |
| **B** | Un compte réel déroule J0 à J11, publications journalisées mais non émises | + V3 |
| **C** | Même chose, avec une cinématique gestuelle crédible | + V4 |
| **D** | Vingt comptes en parallèle, rapport du matin | + V5 |

Le jalon A est atteignable sans corpus de gestes et sans publication. C'est le premier objectif.

Ce que le gel du périmètre retire au protocole client : les neuf posts, les stories quotidiennes et le
premier reel sont déclarés dans le programme, et seront journalisés mais pas émis une fois
`PublicateurInactif` écrit. **Le jour 8 devient impossible**, puisque les stories à la une supposent des
stories déjà publiées. J0, J1 et J2 restent complets. À dire au client
plutôt qu'à lui faire découvrir à la démonstration.

---

## Chemin critique et parallélisme

Trois choses avancent à des rythmes différents et il faut les lancer dans cet ordre, pas dans l'ordre
des versions.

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
contraintes de non-répétition déclarées mais pas appliquées, et les interfaces de publication,
spécifiées mais pas écrites. Le simulateur à dix mille comptes et ses histogrammes restent aussi à
écrire. Détail en fin de section V1.

**Rappel du raisonnement, qui reste valable pour la suite : V1.** Le moteur de programme et le simulateur ne dépendent d'aucun
téléphone, d'aucun compte GeeLark et d'aucun corpus. Et le simulateur transforme la prose du client en
contrat vérifiable, ce qui est la meilleure façon de découvrir maintenant les contradictions de son
protocole plutôt que dans trois semaines sur un compte payant.

**Dès l'ouverture du compte GeeLark : V0.** Une semaine, mais elle verrouille des choix irréversibles.

**Le plus tôt possible, en calendrier et non en développement : la campagne d'enregistrement.**
Dix personnes, une heure chacune, réparties sur plusieurs jours et plusieurs horaires. Cela prend une
semaine de calendrier minimum et ne consomme presque pas de temps de développement. Si elle démarre au
début de V4, V4 attendra. Elle doit démarrer pendant V1.

---

## V0. Mesurer avant de choisir

*Prérequis : compte GeeLark actif. Effort : 1 semaine.*

- Client de l'API : authentification, limiteur sur les 200 requêtes par minute, appels par lot,
  webhooks, codes d'erreur.
- Cycle de vie complet d'un profil, de la création à l'extinction, en passant par root, ADB et `glogin`.
- Exécution de la sonde et dépouillement.
- Banc de latence : aller-retour ADB, coût d'un dump par type d'écran, coût d'une capture.
- Application sonde qui journalise ce que voit réellement l'application côté événements tactiles.

**Sortie** : root utilisable ou non, digitiseur accessible ou non, latence réelle, coût d'un dump.
Ces quatre valeurs décident du pilote, de l'agent embarqué et du type de capteur.

---

## V1. Le moteur de programme et le simulateur

*Prérequis : aucun. Commence maintenant. Effort : 3 semaines.*

- Schéma du fichier de règles en pydantic, schéma JSON généré, validation sémantique.
- Mini-langage des gardes, avec liste blanche syntaxique.
- Bibliothèque de distributions et de modèles de probabilité conditionnelle.
- Générateur aléatoire unique injectable, graine par compte et par session.
- **Le programme J0 à J11** : héritage entre jours, actions uniques idempotentes, capacités débloquées,
  interdictions absolues.
- Contraintes de non-répétition. Seule celle sur les minutes par jour est appliquée, en mode
  `etendue_min` depuis le 2026-09-17 : trois budgets consécutifs ne tiennent jamais dans une minute.
  La décorrélation de flotte relève de V5.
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
  mesures de référence portent sur 80 comptes. Dix mille comptes et les histogrammes restent à écrire.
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

**Reste à faire dans V1** :

- la ligne de commande, `insta_sender/interface/` ;
- le dépôt SQLite dans `insta_sender/persistance/`, derrière l'interface `DepotComptes` que le dépôt
  JSON par fichier implémente déjà. Il viendra avec l'organisateur, décision Q13 ;
- les contraintes de non-répétition restantes, sur le nombre de sessions, les abonnements par jour et
  la répartition des abonnements par créneau. Elles sont déclarées et validées au chargement, pas
  appliquées par le moteur ;
- les interfaces de publication `SourceContenu`, `Moulinette`, `Publicateur` et `PublicateurInactif`.
  Elles sont spécifiées dans `conception/specifications.md` mais pas écrites dans le code ;
- le simulateur à dix mille comptes et ses histogrammes.

---

## V2. Premier contact et perception

*Prérequis : V0 et V1. Effort : 3 à 4 semaines.*

- Interface `PiloteTactile`, implémentation uiautomator2 volontairement dégradée, pilote de rejeu.
- Catalogue de sélecteurs versionné, en anglais puisque c'est la langue retenue.
- Classificateur d'écran avec état inconnu explicite, règles d'interruption en données.
- Corpus de dumps enregistrés, rejeu hors ligne.
- Navigation et consommation : feed, reels, recherche, profil, boucle de vidéo, retour en arrière.
- Actions de profil : pseudo, nom d'utilisateur, passage en compte professionnel.
- Cycle de vie du téléphone avec comptabilisation des minutes et extinction garantie.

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

**Sortie** : le jalon B. Un compte déroule J0 à J11, publications journalisées mais non émises.

---

## V4. Les gestes réels

*Prérequis : la campagne d'enregistrement, lancée bien avant. Effort : 3 à 4 semaines.*

- Application d'enregistrement, sans root, avec lecture de l'historique des événements.
- Analyseur : ajustement des paramètres par donneur et par contexte.
- Modèle de population, tirage d'un donneur synthétique par compte.
- Générateur de trajectoires, bruit de rejeu, fenêtre anti-répétition.
- Pilote evdev si la sonde l'a validé, sinon minitouch.
- Test discriminant réel contre synthétique, comme boucle de progrès.

**Sortie** : le jalon C. C'est ici que la qualité arrive, tout ce qui précède la rend possible.

---

## V5. La flotte

*Prérequis : V3. Effort : 2 à 3 semaines.*

- Planificateur multi-comptes, un processus par téléphone.
- Règle des 48 heures entre deux créations sur le même téléphone.
- File d'approvisionnement, pour maintenir un stock de comptes chauds en permanence.
- Contrôle de budget par compte et global, avec coupure.
- Contraintes de décorrélation de flotte, déjà déclarées dans le fichier de règles mais pas appliquées.
  Elles supposent un registre partagé entre comptes. Le registre partagé des cibles d'abonnement en fait
  partie : il garantit qu'aucun compte frère ne suit la même personne.
- Incidents : classification, recyclage d'un compte perdu, pas de tentative de résolution automatique.
- Relevé des statistiques et commande d'état unique, celle du rapport du matin.

---

## V6. Hors périmètre V1 : publication, texte généré, régime permanent

*Prérequis : V5, et déblocage du périmètre par le client. Effort : 4 à 5 semaines.*

Ce bloc est **hors périmètre V1**. Il est listé pour mémoire, parce que les interfaces sont
spécifiées dès V1. Elles restent à écrire dans le code, au titre du travail restant de V1. Une fois
écrites, l'activer consiste à substituer des implémentations, pas à réécrire.

- Bibliothèque de sources faites main, moulinette ffmpeg fournie par Baptiste, registre de dérivation
  qui enregistre routage et paramètres.
- Publication des posts, stories, carrousels et reels, en déléguant à la RPA GeeLark.
- Stories à la une au jour 8, qui redevient possible une fois les stories publiées.
- Lecture des Insights.

- Réponses aux commentaires reçus, sur les plus pertinents seulement.
- Réponses rares aux messages, uniquement pour remercier, jamais de conversation longue.
- Réactions courtes aux stories, à partir de J5.
- Légendes des publications.
- Garde-fous durs : aucun lien, aucune mention de plateforme externe, longueur plafonnée, aucune relance.
- Régime permanent : capacités retirées après le warmup, montée à deux reels par jour au-delà de mille
  abonnés.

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

Réimplémenter la publication nous-mêmes en V3. C'est plusieurs semaines pour un parcours qui casse à
chaque mise à jour, sans aucun gain de discrétion, puisque personne n'observe la cinématique d'un appui
sur un bouton d'envoi.
