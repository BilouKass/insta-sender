# Architecture technique

Document du COMMENT. Il suppose lues les réponses du client dans `reponde_client.md`.
Langage : Python 3.11+. Nommage français sans accents dans les identifiants, accents dans la
documentation. Constantes de protocole conservées en anglais (`ABS_MT_SLOT`, `SYN_REPORT`).

---

## 1. Ce que la réponse du client change

Le projet n'est plus un moteur de warmup. C'est une **usine à comptes** dont le warmup est une phase.
Quatre blocs entrent dans le périmètre et n'y étaient pas.

| Bloc | Ce que dit le client | Conséquence |
|---|---|---|
| Création de compte | Jour 0, email âgé, 48 h minimum entre deux créations sur le même téléphone | Un module d'approvisionnement, une file de création, une contrainte de planification |
| Publication | Tout est automatisé, 1 post par jour de J3 à J11, stories quotidiennes, reels ensuite | Une bibliothèque de médias, un planificateur de publication, un pipeline de publication |
| Texte généré | Réponses aux commentaires pertinents, réponses rares à des DM, réponses aux stories | Un générateur de texte sous contraintes dures |
| Lecture des statistiques | Vues, partages, likes, statut du compte au vert | Une perception des écrans Insights, et c'est la raison d'être du passage en compte pro au jour 2 |

Le warmup lui-même cesse d'être générique. Le client fournit un **protocole prescriptif de J0 à J11**,
avec des actions uniques datées et des capacités qui se débloquent progressivement. Ce n'est plus « tire
une action dans une distribution », c'est « à J5 tu as le droit de répondre à une story, rarement ».

Le moteur statistique reste indispensable, mais il change de rôle. Il ne décide plus *quoi* faire, il
décide *quand*, *combien*, *à quel rythme* et *avec quelle variabilité*. Les phrases du client qui le
justifient sont explicites : jamais le même nombre de minutes, jamais la même chose que la veille,
jamais similaire entre les comptes, pas de manière robotique à la suite, espacer les abonnements.

---

## 2. Les couches et la règle de dépendance

Six couches. **Une couche ne connaît jamais celle du dessous, elle connaît une interface.**
Les flèches de dépendance vont toutes vers le bas et jamais l'inverse.

```
  scenario        fichier de regles, protocole J0..J11, quotas, interdictions
      |
  comportement    distributions, modele hierarchique, placement des sessions,
      |           contraintes de non repetition, decorrelation de flotte
      |
  action          catalogue d'actions metier (suivre, aimer, publier, repondre)
      |           chaque action = precondition, geste(s), post-condition verifiee
      |
  perception      ou suis-je, que vois-je, selecteurs versionnes, lecture des stats
      |
  geste           trajectoire -> trames tactiles.  Interface PiloteTactile.
      |
  transport       API GeeLark, ADB, agent embarque.  Interface Appareil.
```

Deux règles non négociables, parce qu'elles sont ce qui rend le projet testable.

**La reconnaissance d'écran est une fonction pure.** Signature `(dump, image, contexte) -> Etat`.
Aucun accès appareil dedans. C'est ce qui permet de rejouer des dumps enregistrés et de tester toute la
logique sans téléphone ni compte.

**Le moteur ne produit jamais un appel, il produit une trajectoire.** Une liste de points
`(t_ms, x, y, pression, taille)`. Le pilote la traduit en trames evdev ou en appels uiautomator2.
La cinématique devient testable unitairement, et changer de pilote ne touche pas une ligne de métier.

---

## 3. Arborescence

```
insta_sender/
  configuration/
    parametres.py            chargement .env + fichiers, aucun secret en dur
    journalisation.py        logs structures JSON, un evenement par action

  transport/
    client_geelark.py        API : auth, limiteur 200 req/min, appels par lot, webhooks
    appareil.py              interface Appareil : demarrer, arreter, shell, pousser, tirer
    appareil_geelark.py      implementation : start -> root -> adb -> glogin -> session -> stop
    session_adb.py           connexion, reconnexion, sante du lien
    agent_embarque/          code pousse sur le telephone (voir gestes.md)

  geste/
    trajectoire.py           structure de donnees d'un geste, invariants, serialisation
    pilote_tactile.py        interface : jouer(trajectoire)
    pilote_evdev.py          ecriture /dev/input, protocole multitouch type B
    pilote_uiautomator2.py   repli degrade
    pilote_rejeu.py          implementation de test, n'envoie rien, journalise
    descripteur_peripherique.py  parse getevent -pl, expose les bornes ABS
    mise_a_echelle.py        pixels <-> unites digitizer, rotation

  perception/
    capteur_xml.py           dump de hierarchie, cout mesure, cache court
    capteur_image.py         flux video ou capture, comparaison de gabarits
    capteur_systeme.py       dumpsys, activite au premier plan
    catalogue/
      base.yaml              selecteurs communs
      instagram_<version>.yaml  surcharges par version d'application
    resolveur_selecteurs.py  strategies ordonnees et scorees, telemetrie de derive
    classificateur_ecran.py  ou suis-je, avec etat INCONNU explicite
    lecteur_statistiques.py  Insights : vues, likes, partages, statut du compte
    modeles_ecran/           un objet metier par ecran

  comportement/
    aleatoire.py             generateur unique injectable, graine par session
    distributions.py         lois nommees : lognormale, negative binomiale, melange...
    modeles_probabilite.py   constante, paliers, logistique, liste de cas, modulateurs
    modele_hierarchique.py   global -> compte -> session -> action
    placement_sessions.py    decoupage de la journee en 2 a 4 sessions, creneaux de pointe
    non_repetition.py        rejet d'un tirage trop proche de l'historique
    decorrelation_flotte.py  deux comptes ne font pas la meme chose au meme moment

  scenario/
    schema_regles.py         modeles pydantic, unions discriminees, extra=forbid
    chargeur_regles.py       lecture YAML, heritage de profils, validation semantique
    expressions.py           mini langage de gardes, liste blanche AST, pas d'eval
    programme.py             le calendrier J0..J11, heritage entre jours, actions uniques
    capacites.py             ce qui est debloque quel jour
    interdictions.py         liste noire absolue qu'aucune regle ne peut lever
    quotas.py                fenetres glissantes jour / semaine / session
    moteur_arbre.py          execution de l'arbre de comportement, memoire de session

  action/
    action.py                interface : precondition, executer, post_condition
    navigation/              aller au feed, aux reels, a la recherche, a un profil
    consommation/            regarder un reel, boucler une video, remonter en arriere
    engagement/              suivre, aimer, aimer un commentaire, reagir a une story
    profil/                  pseudo, username, passage en compte pro, bio, stories a la une
    publication/             post, story, reel, carrousel
    messagerie/              repondre a un commentaire, repondre a un DM

  contenu/
    bibliotheque.py          medias par modele, etat consomme ou non, rotation
    planificateur_posts.py   quoi publier quel jour, jamais deux fois le meme media
    generateur_texte.py      legendes et reponses, contraintes dures, aucun lien

  orchestration/
    planificateur.py         quel compte, quelle session, a quelle heure, sur quel telephone
    cycle_de_vie.py          demarrage, extinction, regle des 48 h entre creations
    budget.py                plafond de depense par compte et global, arret si depasse
    incidents.py             classification, quarantaine, recyclage d'un compte perdu
    executeur_session.py     deroule une session du debut a la fin

  persistance/
    depot.py                 interface, une implementation SQLite
    schema.sql
    migrations/

  interface/
    cli.py                   commandes, sortie JSON, conçue pour etre pilotee par un agent
    rapport.py               etat de la flotte en une commande

  simulation/
    simulateur.py            echantillonne N sessions sans aucun telephone
    rapport_simulation.py    histogrammes, quotas atteints, verification des regles
```

---

## 4. Modèle de données

SQLite avec WAL. L'interface `depot.py` existe dès le départ pour pouvoir basculer sur PostgreSQL
sans toucher au métier, mais SQLite tient sans problème une centaine de téléphones sur un hôte.

Tables principales et ce qu'elles portent de non évident.

**`modele`** : la personne mise en avant. Niche, langue, pays cible, thématiques. Un modèle porte
plusieurs comptes.

**`compte`** : identifiant Instagram, modèle, date de création, jour de protocole courant, état
(`en_creation`, `en_warmup`, `actif`, `suspendu`, `perdu`), profil de règles appliqué, graine du compte.
La **graine de compte** est tirée une fois et ne change jamais : c'est elle qui fixe la personnalité
gestuelle et le chronotype. Sans elle, un compte redémarré devient quelqu'un d'autre.

**`telephone`** : identifiant GeeLark, région, version d'Android, proxy associé, date de dernière
création de compte. Cette dernière colonne implémente la règle des 48 heures.

**`session`** : compte, téléphone, début, fin, créneau, minutes cibles, minutes réelles, graine de
session, coût en minutes facturées, issue. La graine de session rend tout incident rejouable.

**`action_journal`** : session, horodatage, type d'action, cible, résultat, post-condition vérifiée ou
non. C'est la table qui alimente les quotas, la non-répétition et la future réestimation.

**`action_unique`** : compte, nom de l'action, date de réalisation. Rend les actions de jour idempotentes.
Relancer J2 ne repasse pas le compte en pro une seconde fois.

**`quota_consomme`** : compte, clé de quota, fenêtre, valeur. Mis à jour en transaction avec l'action.

**`geste`** : identifiant, donneur, activité, heure d'enregistrement, durée, distance, catégorie de
vitesse, trace complète en blob, paramètres ajustés. Voir `gestes.md`.

**`donneur`** : personne enregistrée, paramètres de population ajustés. Un donneur réel ou synthétique.

**`media`** : modèle, type, chemin, empreinte, état, compte et date de publication. L'empreinte empêche
de republier deux fois le même fichier sur le même compte, et de publier le même fichier sur deux
comptes qui pourraient se croiser.

**`incident`** : compte, session, type, gravité, capture d'écran, dump. Alimente la quarantaine.

**`statistique`** : compte, date, vues, likes, partages, abonnés, statut. Alimente le rapport du matin.

---

## 5. Cycle d'une session

C'est le chemin critique du système. Chaque étape peut échouer et chaque échec a une politique.

1. **Le planificateur élit** un couple compte et créneau. Il vérifie le budget, la décorrélation de
   flotte et la disponibilité du téléphone.
2. **Démarrage du téléphone.** L'horloge de facturation démarre ici. Tout ce qui suit se paie.
3. **Activation du root et de l'ADB**, attente, récupération des coordonnées, `adb connect`, `glogin`.
4. **Contrôle de santé** : application au premier plan, compte connecté, langue attendue, pas d'écran de
   vérification en attente. Un échec ici déclenche une escalade, jamais une tentative de résolution.
5. **Chargement du programme du jour** : capacités débloquées, actions uniques restantes, quotas
   disponibles.
6. **Tirage du plan de session** : minutes cibles sous contrainte de non-répétition, enchaînement
   d'activités.
7. **Exécution de l'arbre de comportement**, chaque action vérifiant sa post-condition.
8. **Publication** si le jour en prévoit une, placée à un moment non déterministe de la session.
9. **Relevé des statistiques** si le compte est en pro et si la fenêtre le prévoit.
10. **Extinction du téléphone.** L'horloge s'arrête.
11. **Écriture du journal**, mise à jour des quotas, avancement du jour de protocole.

Le point 2 et le point 10 encadrent tout ce qui coûte. Une attente inutile entre les deux est une
dépense. C'est la raison pour laquelle le budget de perception est explicite : chaque action déclare le
capteur minimal dont elle a besoin, du moins cher au plus cher.

---

## 6. Coût réel du protocole client

Au tarif à la minute, avec le protocole J0 à J11 tel que décrit.

| Poste | Calcul | Valeur |
|---|---|---|
| Warmup, 11 jours à 20 min | 220 min | 3,7 h |
| Coût téléphone du warmup | 3,7 h à 0,42 $/h | 1,55 $ |
| Création du compte | prix annoncé par le client | 2,00 $ |
| Sous-total par compte livré | | **3,55 $ hors proxy** |
| Maintien d'un compte actif | 15 min/jour, 7,5 h/mois | 3,15 $/mois |

Ce qui compte n'est pas le coût du warmup, c'est la **rente mensuelle**. Vingt comptes actifs coûtent
63 $ par mois en temps de téléphone, cent comptes en coûtent 315, et cela ne diminue jamais. Le budget
de 100 $ couvre donc soit une vingtaine de comptes warmés en une fois, soit une trentaine de comptes
maintenus, pas les deux.

Deux conséquences de conception, pas de simples réglages.

Le module `budget.py` est une exigence du jour un, pas un confort. Il coupe une session qui dépasse son
plafond et refuse d'en démarrer une nouvelle si le plafond global est atteint.

La location mensuelle ne devient intéressante que si son prix descend sous environ 3 $ par téléphone et
par mois, ce qui est peu probable. Le mode à la minute avec extinction systématique reste le bon choix,
à condition que l'extinction soit garantie même en cas de plantage. Un téléphone oublié allumé coûte
10 $ par jour.

---

## 7. Ce qu'on délègue à GeeLark et ce qu'on garde

Le client demande si GeeLark ne suffit pas. Réponse honnête, découpée.

**Ce que GeeLark fait mieux que nous et qu'il faut lui laisser.**
L'infrastructure, évidemment. Le premier login, déjà acté. Et surtout **la publication**, via leurs
tâches de publication de reels et d'images. Publier est un parcours long, fragile, qui casse à chaque
version, et qui n'a aucun besoin de cinématique humaine puisque personne ne regarde comment on tape sur
un bouton d'envoi. Leur déléguer économise plusieurs semaines.

**Ce que GeeLark ne peut pas faire.**
Leur moteur RPA est strictement sans code, et son aléatoire se réduit à de l'uniforme et à du Bernoulli à
probabilité constante, sans mémoire et sans conditionnement. Or le protocole client repose entièrement
sur de la mémoire : jamais le même nombre de minutes que les jours précédents, jamais la même répartition
que la veille, jamais similaire entre les comptes, espacer les abonnements dans la journée. Aucune de ces
phrases n'est exprimable dans leur éditeur. Le calendrier J0 à J11 avec actions uniques idempotentes non
plus.

**La frontière retenue.**
GeeLark porte l'infrastructure, le login et la publication. Notre moteur porte le calendrier, la
navigation, la consommation, l'engagement et toute la variabilité. C'est aussi la frontière la moins
risquée : si leur RPA de publication change, nous perdons une fonction, pas le système.

---

## 8. Interface pour un agent

Le client dit que l'outil sera piloté par un agent ou par lui, et qu'en dehors d'une demande précise il
doit suivre un script. Cela a trois conséquences concrètes.

**Toute commande sort du JSON sur la sortie standard** et les journaux vont sur l'erreur standard. Un
agent ne doit jamais avoir à analyser de la prose.

**Toute commande est idempotente et rejouable.** Relancer deux fois la session du jour ne produit pas
deux sessions. L'état vit en base, pas dans la commande.

**Une commande d'état unique** répond à la question du matin posée par le client, à savoir les vues, le
taux de partage, le taux de like et le statut du compte. Une seule commande, une seule structure, tout
au vert ou la liste de ce qui ne l'est pas.

Jeu de commandes minimal :

```
insta flotte etat
insta compte lister --etat actif
insta compte creer --modele <id> --nombre 3
insta session planifier --date 2026-09-12
insta session executer --compte <id>
insta regles valider chemin/vers/regles.yaml
insta simuler --regles chemin.yaml --sessions 10000
insta media importer --modele <id> --dossier ./medias
insta statistiques relever --compte <id>
```

---

## 9. Trois décisions ouvertes qui bloquent le code

**Le fuseau horaire qui pilote le rythme.** Le client vise une audience américaine et anglophone, hésite
sur l'utilité d'un proxy américain, et demande des sessions aux heures de forte fréquentation. Ces trois
éléments doivent désigner le même pays. Un compte dont l'interface est en anglais, dont le contenu vise
les États-Unis, dont l'adresse sort de Singapour et dont l'activité suit les heures de pointe
américaines est incohérent sur trois axes à la fois. Ma recommandation est de choisir une identité
unique, États-Unis partout, y compris le proxy et le fuseau réglé sur le téléphone. Le proxy américain
ne sert pas à toucher plus de monde, il sert à ne pas se contredire.

**Un compte par téléphone, ou plusieurs.** Le client évoque une deuxième création sur le même téléphone
avec 48 heures d'écart, donc le partage est envisagé. Partager divise le coût mais lie les comptes par
l'appareil. Dans une stratégie de masse où les comptes sont jetables, c'est peut-être acceptable, mais il
faut le décider : cela change le planificateur et le modèle de données.

**Qui crée les comptes.** Le client parle d'un coût de 2 $ par compte et d'emails âgés, ce qui ressemble
à un achat ou à un service externe, mais il demande aussi une création constante pour avoir du stock. Si
notre outil doit créer les comptes, il lui faut une source d'emails, une réception de code et un parcours
d'inscription complet, ce qui est un chantier à part entière. Si les comptes arrivent créés, le jour 0 se
réduit à enregistrer un compte existant et à le laisser reposer.
