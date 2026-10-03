# Architecture technique

Document du COMMENT. Il suppose lues les réponses du client dans `reponde_client.md`.
Langage : Python 3.12+. Nommage français sans accents dans les identifiants, accents dans la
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
  scenario        fichier de regles, protocole J0..J11, plan de journee,
      |           quotas, interdictions, personnalite du compte
  comportement    aleatoire, distributions, modele hierarchique,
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

Sept paquets sont écrits : `comportement`, `scenario`, `compte`, `contenu`, `persistance`,
`simulation` et `configuration`. `transport` et `interface` le sont pour la phase 1 de
`premier_contact.md`, le client, le cycle de vie du téléphone et la connexion ; `perception`
l'est partiellement, son graphe de navigation seulement. Ils sont décrits tels qu'ils sont
dans le code. Les autres sont à venir, et leur découpage reste une cible.
`compte` et `persistance` ne sont pas des couches de la pile : ils portent ce qui survit d'une journée
à l'autre, et l'organisateur à venir les lira et les écrira autour de chaque journée.

```
insta_sender/
  configuration/                                                    [ecrit]
    parametres.py            pydantic-settings : GEELARK_TOKEN et le reste lus dans
                             l'environnement et un .env ignore par git, aucun secret en dur
    journalisation.py        structlog, une ligne JSON par evenement sur l'erreur standard

  transport/                                           [phase 1 ecrite le 2026-10-01]
    client_geelark.py        API : jeton ou signature, traceId, enveloppe, limiteur par
                             chemin (200/min, 24 000/h), reprises sur le transitoire
                             seulement, lots, formes typees ; chemins verifies dans la doc
                             Markdown officielle, openapi.yaml ecarte
    appareil.py              Protocol Appareil et CapacitesAppareil, le verdict de la sonde
    appareil_geelark.py      start -> statut DEMARRE -> root -> adb (asynchrone, ~3 s) ->
                             glogin ; arret idempotent ; bail pris avant, rendu apres ;
                             repli par l'API pour shell et capture sans ADB
    session_adb.py           adb connect, glogin rejoue a chaque connexion, shell, fichiers
    balayage.py              eteindre les telephones des baux orphelins, eteindre tout
    connexion.py             ConnexionInstagram : ConnexionGeelark (tache instagramLogin
                             suivie par task/query), ConnexionMaison a brancher
    sonde.py, banc.py        depouillement de la sonde, banc de latence          [a venir]
    agent_embarque/          code pousse sur le telephone (voir gestes.md)       [a venir]

  geste/                                                            [a venir]
    trajectoire.py           structure de donnees d'un geste, invariants, serialisation
    pilote_tactile.py        interface : jouer(trajectoire)
    pilote_evdev.py          ecriture /dev/input, protocole multitouch type B
    pilote_uiautomator2.py   repli degrade
    pilote_rejeu.py          implementation de test, n'envoie rien, journalise
    descripteur_peripherique.py  parse getevent -pl, expose les bornes ABS
    mise_a_echelle.py        pixels <-> unites digitizer, rotation

  perception/                                              [le graphe seul est ecrit]
    ecrans.py                Ecran, quatorze noeuds ; Transition ; Catalogue, avec le
                             plus court chemin ; PileEcrans, avec la procedure
                             d'echappement. Un noeud est un ecran qui change ce qu'on
                             peut toucher, la barre du bas en tete ; l'etat d'un objet
                             reste un champ du contexte du scenario. Le retour depile,
                             et la pile se jette des que la perception la contredit
    catalogue/
      navigation.yaml        les noeuds, les aretes, les onglets du bas et les actions
                             qui exigent un ecran. Versionne par version d'application
      base.yaml              selecteurs communs                            [a venir]
      instagram_<version>.yaml  surcharges par version d'application       [a venir]
    capteur_xml.py           dump de hierarchie, cout mesure, cache court  [a venir]
    capteur_image.py         flux video ou capture, comparaison de gabarits
    capteur_systeme.py       dumpsys, activite au premier plan
    resolveur_selecteurs.py  strategies ordonnees et scorees, telemetrie de derive
    classificateur_ecran.py  ou suis-je, avec etat INCONNU explicite
    lecteur_statistiques.py  Insights : vues, likes, partages, statut du compte
    modeles_ecran/           un objet metier par ecran

  comportement/                                                     [ecrit]
    aleatoire.py             generateur unique injectable, graines de compte et de session,
                             sous-flux nommes par sous-systeme
    distributions.py         lois nommees : lognormale, negative binomiale, melange, dirichlet...
    contraintes.py           rejet d'un tirage trop proche de l'historique (etendue_min :
                             la serie qu'on refuse, ecart_min, profil_different), disjonction
                             entre comptes freres (disjoint), Protocol ContrainteScalaire
    modele_hierarchique.py   global -> compte -> session -> action               [a venir]

  scenario/                                                         [ecrit]
    schema.py                modeles pydantic, unions discriminees, extra=forbid,
                             resoudre_loi et resoudre_modele
    chargeur.py              lecture YAML avec numeros de ligne, surcharges de profil et de
                             variante, validation semantique dont les interdictions
    expressions.py           mini langage de gardes, liste blanche AST, pas d'eval,
                             registre limite aux variables alimentees
    modeles.py               probabilites conditionnelles : constante, paliers, logistique,
                             liste de cas, modulateurs, categorielle conditionnelle
    programme.py             le calendrier J0..J11, heritage entre jours, actions uniques,
                             capacites debloquees, interdits du jour, maintien
    personnalite.py          ProfilCompte tire une fois par graine (facteurs latents, bruits
                             propres, jour de rupture), humeur AR(1) avancee par date,
                             intensite de rupture, AjustementsJour lus par le plan et le moteur
    plan_journee.py          budget de minutes du jour sous non-repetition, 2 a 4 sessions,
                             placement dans les creneaux de pointe penche par l'heure de pointe
                             du compte, plafond eleve le jour de rupture
    placement_publications.py
                             place les publications du jour et la consultation de leurs stats :
                             2 a 4 min de scroll avant, 1 a 3 apres, ordre `precede` du YAML,
                             jamais la repartition de la veille ; minutes deplacees a budget
                             constant, puis sessions allongees si rien ne tient ; durees tirees
                             d'avance

  compte/                                                           [ecrit]
    etat.py                  EtatCompte : identifiant, graine, profil, humeur, quatorze derniers
                             budgets, HistoriqueQuotas (deplace depuis simulation/moteur.py),
                             dernier jour et derniere date, repartition des publications de
                             la veille ; vers_dict et depuis_dict ; nouvel_etat

  action/                                                           [a venir]
    action.py                interface : precondition, executer, post_condition
    navigation/              aller au feed, aux reels, a la recherche, a un profil
    consommation/            regarder un reel, boucler une video, remonter en arriere
    engagement/              suivre, aimer, aimer un commentaire, reagir a une story
    profil/                  pseudo, username, passage en compte pro, bio
    publication/             post photo avec musique et legende, story et son epinglage a la
                             une, reel, carrousel ; media pousse dans la galerie puis efface
    messagerie/              repondre a un commentaire, repondre a un DM

  contenu/                                                          [ecrit, en JSON]
    bibliotheque.py          Source, Bibliotheque : sources faites main par modele et par type,
                             legendes fournies ; lire_bibliotheque depuis un dossier
    moulinette.py            Protocol Moulinette, MoulinetteSimulee, MediaPret ; tirer_parametres
                             derive de la graine du compte et de la source. La librairie ffmpeg
                             de Baptiste n'est pas encore branchee
    registre.py              registre de derivation : source, compte, type, date, parametres,
                             issue, releves de stats ; liberer une source non publiee ;
                             RegistreMemoire et RegistreFichier, un JSON pour le parc
    source.py                SourceBibliotheque : jamais deux fois la meme source ni la meme
                             legende sur un compte, jamais le meme jour sur deux comptes du
                             modele ; rotation a partir d'un depart tire
    publicateur.py           Protocol Publicateur, PublicateurSimule. PublicateurAppareil vivra
                             dans action/publication/, en V3 bis
    generateur_texte.py      reponses, et legendes si le client ne les fournit pas   [hors V1]

  orchestration/                                                    [a venir]
    planificateur.py         quel compte, quelle session, a quelle heure, sur quel telephone
    cycle_de_vie.py          demarrage, extinction, regle des 48 h entre creations
    budget.py                plafond de depense par compte et global, arret si depasse
    incidents.py             classification, quarantaine, recyclage d'un compte perdu
    executeur_session.py     deroule une session du debut a la fin

  persistance/                                                      [ecrit]
    depot.py                 Protocol DepotComptes (charger, enregistrer, identifiants),
                             DepotFichiers : un fichier JSON par compte, ecriture atomique
                             par fichier temporaire puis remplacement ; charger_ou_creer
    baux.py                  un bail par telephone allume (telephone, processus, hote,
                             debut) ; orphelins = processus mort sur cet hote
    schema.sql               SQLite derriere la meme interface, decision Q13         [a venir]
    migrations/                                                                      [a venir]

  interface/                                            [premieres commandes ecrites]
    cli.py                   typer, enveloppe JSON {ok, donnees, erreurs}, codes stables,
                             --a-blanc, balayage des baux en tete de chaque commande :
                             telephone lister|statut|cycle|shell|eteindre|eteindre-tout,
                             compte connecter
    rapport.py               etat de la flotte en une commande                   [a venir]

  simulation/                                                       [ecrit]
    moteur.py                MoteurSession : execution de l'arbre de comportement, perception
                             simulee, quotas et delais du compte, journal des raisons ; lit les
                             AjustementsJour (lois deplacees, logits decales, branches et
                             activites penchees, table de vitesse inclinee)
    parcours.py              derouler_journee : le seul pas quotidien, met l'EtatCompte a jour
                             en place, place les publications et, avec une ChaineContenu, leur
                             trouve une source et les publie ; simuler_compte l'enchaine sur un
                             etat neuf
    flotte.py                simuler_modele : plusieurs comptes d'un modele, date par date, sur
                             un meme registre
    cout.py                  estimer_cout : minutes facturees par origine, budget prevu, ajoutees
                             pour publier, depassement, allumage ; cumuler
    lecture.py               contenus_du_journal : rattache like, enregistrement et repost
                             au contenu vu, avec sa surface
    variabilite.py           mesurer_flotte : part de variance due au compte, correlation d'un
                             jour a l'autre et entre comptes une fois le rythme de semaine de
                             chaque compte retire, identification d'un compte
    rapport_simulation.py    histogrammes, quotas atteints, verification des regles  [a venir]

regles/
  warmup_client.yaml         le protocole J0..J11 encode, dix-neuf sections dont personnalite,
                             rupture, publication et facturation
  schema_regles.json         genere depuis le schema par outils/maj_schema.py, pour
                             l'autocompletion ; jamais edite a la main

outils/
  demonstration_journee.py   seul demonstrateur : profil, humeur et jour de rupture du compte,
                             journees, sessions, actions faites, raisons des actions non faites
                             (toutes avec --tout), publications placees et leurs sources ;
                             --depot DOSSIER relit et enregistre l'etat et le registre des
                             sources entre deux lancements, un jour deja vecu n'est pas rejoue ;
                             --bibliotheque, --sans-medias ; --comptes N pour un modele entier
  mesure_variabilite.py      ICC, autocorrelation a 1 et 7 jours, synchronie residuelle et
                             brute, identification d'une flotte simulee, part des comptes au
                             week-end, comptes simules en parallele
  maj_schema.py              regenere regles/schema_regles.json depuis le schema pydantic ;
                             --verifier sort en echec si le fichier commite a derive
  sonde_appareil.sh          diagnostic d'un telephone : root, evdev, uiautomator, capteurs

tests/
  conftest.py                fichier de regles charge une fois pour toute la session de tests
  test_architecture.py       regles de conception executables : aleatoire injecte, docstrings
  test_*.py                  aleatoire, conformite_protocole, contenu, contraintes, cout,
                             demonstrateur, distributions, ecrans, personnalite,
                             persistance, publication, scenario, variabilite, visionnage
```

Le code écrit s'écarte du découpage initial sur quelques points. Le placement des sessions vit dans
`scenario/plan_journee.py`. Les capacités et les interdits du jour sont résolus par `programme.py`. Les
interdictions absolues sont vérifiées au chargement par `chargeur.py`. Les quotas sont déclarés dans le
schéma et comptés dans `simulation/moteur.py`, qui exécute aussi l'arbre de comportement. Leur mémoire
d'un jour sur l'autre, `HistoriqueQuotas`, vit dans `compte/etat.py`.

La simulation n'est pas une couche de la pile. Elle déroule le scénario sans téléphone : perception
simulée, aucun geste envoyé. L'enchaînement jour, plan de journée, sessions n'existe qu'une fois, dans
`derouler_journee(regles, etat, numero, date_jour)`, qui met l'état du compte à jour en place : humeur,
rupture, plan, budget, quotas, dernier jour, dernière date. `simuler_compte(regles, identifiant, jours,
debut)` n'est que la boucle qui l'enchaîne à partir d'un état neuf. Le démonstrateur, les tests de
conformité, de visionnage et de variabilité passent tous par là. Les dates sont en heure locale du
compte ; l'aléatoire du jour dérive de la graine du compte et de la date, index 0 pour le plan du jour,
index plus un pour chaque session. Un compte repris depuis le dépôt déroule donc exactement la même
suite qu'un compte simulé d'une traite, et c'est testé.

La personnalité du compte est le seul étage entre les lois de la population et le tirage du jour.
`scenario/personnalite.py` tire une fois par graine un `ProfilCompte` : deux facteurs latents,
un bruit propre par trait, un jour de rupture. Chaque jour, l'humeur avance d'un pas d'un processus
autorégressif dont l'innovation dérive de la date, puis `ajustements_du_jour` traduit profil, humeur
et rupture en `AjustementsJour` : lois déplacées, décalages en logit, poids des créneaux, inclinaison
horaire, inclinaison de vitesse. Le plan de journée et le moteur les lisent ; ils ne touchent ni aux
quotas, ni aux capacités, ni aux interdictions.

Des contraintes déclarées dans la section `contraintes` du fichier de règles, seule celle sur
`minutes_par_jour` est appliquée, par `plan_journee.py`, en mode `etendue_min` : les deux derniers
budgets et celui du jour ne tiennent jamais tous dans une minute. L'ancien mode `ecart_min`, deux
minutes d'écart avec chacun des trois derniers jours, forçait une alternance jour haut, jour bas
(corrélation de -0,30 d'un jour au suivant, mesurée le 2026-09-15) et plafonnait à 0,3 la part de
variance due au compte ; il est abandonné pour les minutes depuis le 2026-09-17. Les contraintes sur
`nb_sessions_jour`, `follows_par_jour` et `repartition_follows_par_creneau` sont déclarées et
validées, pas appliquées. C'est un travail restant de V1. La décorrélation de flotte suppose un
registre partagé entre comptes : elle est prévue pour V5.

---

## 4. Modèle de données

SQLite avec WAL. L'interface `depot.py` existe dès le départ pour pouvoir basculer sur PostgreSQL
sans toucher au métier, mais SQLite tient sans problème une centaine de téléphones sur un hôte.

État au 2026-09-17 : l'interface existe, `DepotComptes`, et sa seule implémentation est
`DepotFichiers`, un fichier JSON par compte, écrit par fichier temporaire puis remplacement atomique.
Elle porte l'`EtatCompte` entier : profil, humeur, quatorze derniers budgets, quotas, dernier jour et
dernière date. SQLite viendra derrière la même interface quand l'organisateur existera (décision Q13).
Le profil est enregistré plutôt que recalculé depuis la graine : le jour où les lois de population
changent dans le fichier de règles, recalculer changerait la personnalité de toute la flotte le même
jour. Un profil enregistré ne bouge plus, et `version_regles` dit avec quelles lois il a été tiré.

Tables principales et ce qu'elles portent de non évident.

**`modele`** : la personne mise en avant. Niche, langue, pays cible, thématiques. Un modèle porte
plusieurs comptes.

**`compte`** : identifiant Instagram, modèle, date de création, jour de protocole courant, état
(`en_creation`, `en_warmup`, `actif`, `suspendu`, `perdu`), profil de règles appliqué, graine du compte.
La **graine de compte** est dérivée de l'identifiant par `graine_compte` et ne change jamais. Elle fixe
le profil du compte : les facteurs latents, le bruit propre de chaque trait et le jour de rupture en
dérivent, chacun par un sous-flux nommé, si bien qu'ajouter un trait au fichier de règles ne change pas
les autres. L'humeur du jour et l'intensité de la rupture en dérivent aussi, par la date. Plus tard, le
donneur gestuel synthétique en dérivera de même. Sans elle, un compte redémarré devient quelqu'un
d'autre. Il n'y a plus de chronotype passé en paramètre : `simuler_compte` ne reçoit que les règles,
l'identifiant, les jours et la date du jour 0. Le compte porte en plus son **état** entre deux
journées : humeur, historique des budgets, quotas consommés, dernier jour vécu et sa date.

**`telephone`** : identifiant GeeLark, région, version d'Android, proxy associé, date de dernière
création de compte. Cette dernière colonne implémente la règle des 48 heures.

**`session`** : compte, téléphone, début, fin, créneau, minutes cibles, minutes réelles, graine de
session, coût en minutes facturées, issue. La graine de session rend tout incident rejouable.

**`action_journal`** : session, horodatage, type d'action, cible, résultat, post-condition vérifiée ou
non. C'est la table qui alimente les quotas, la non-répétition et la future réestimation.

**`action_unique`** : compte, nom de l'action, date de réalisation. Rend les actions de jour idempotentes.
Relancer J2 ne repasse pas le compte en pro une seconde fois.

**`quota_consomme`** : compte, clé de quota, horodatage. Une ligne par consommation, parce que les
fenêtres glissent. « 1d » et « 1w » comptent des jours du protocole, « 24h » compte du temps, même à
cheval sur deux jours. Mis à jour en transaction avec l'action. Dans le code, c'est `HistoriqueQuotas`
qui porte cette mémoire, et il retient trois choses : pour chaque quota, l'instant de chaque
consommation, en minutes depuis le jour 0 ; pour chaque quota et chaque tranche de fenêtre, le plafond
tiré, parce qu'un plafond tiré une semaine ne doit pas être retiré le lendemain ; pour chaque action à
délai, l'instant avant lequel elle reste bloquée, parce que le délai entre deux abonnements survit à la
session. L'aléatoire des plafonds n'est pas enregistré : chaque plafond est le premier tirage d'un
sous-flux nommé par quota et par tranche, dérivé de la graine du compte, donc seuls les plafonds déjà
tirés sont écrits. En JSON, la clé d'un plafond s'écrit « quota:tranche ». Cette table reprendra ces
trois listes quand SQLite remplacera les fichiers.

**`geste`** : identifiant, donneur, activité, heure d'enregistrement, durée, distance, catégorie de
vitesse, trace complète en blob, paramètres ajustés. Voir `gestes.md`.

**`donneur`** : personne enregistrée, paramètres de population ajustés. Un donneur réel ou synthétique.

**`source`**, **`variante`**, **`publication`** : le registre de dérivation, révisé le 2026-09-21.
Une source est un média fait main du client, avec sa légende ; une variante, son exemplaire transformé
par la moulinette pour un compte ; une publication, ce qui a été publié, quand, par qui, et ce que la
post-condition a relevé. Un compte ne reçoit jamais deux variantes de la même source, et deux comptes
du même modèle ne publient jamais la même source le même jour. Schéma en section 3 de
`specifications.md`.

**`incident`** : compte, session, type, gravité, capture d'écran, dump. Alimente la quarantaine.

**`statistique`** : compte, date, vues, likes, partages, abonnés, statut. Alimente le rapport du matin.

---

## 5. Cycle d'une session

C'est le chemin critique du système. Chaque étape peut échouer et chaque échec a une politique.

1. **Le planificateur élit** un couple compte et créneau. Il vérifie le budget et la disponibilité du
   téléphone. À partir de V5, il vérifie aussi la décorrélation de flotte.
2. **Démarrage du téléphone.** L'horloge de facturation démarre ici. Tout ce qui suit se paie.
3. **Activation du root et de l'ADB**, attente, récupération des coordonnées, `adb connect`, `glogin`.
4. **Contrôle de santé** : application au premier plan, compte connecté, langue attendue, pas d'écran de
   vérification en attente. Un échec ici déclenche une escalade, jamais une tentative de résolution.
5. **Lecture de l'état du compte dans le dépôt** : profil, humeur de la veille, derniers budgets, quotas
   consommés et délais en cours, dernier jour vécu. Un compte jamais vu reçoit un état neuf,
   `charger_ou_creer`. Puis **chargement du programme du jour** : capacités débloquées, actions uniques
   restantes.
6. **Lecture de la session dans le plan de journée.** Le plan est tiré une fois par jour, à la première
   session : l'humeur avance d'un pas, la rupture du jour est tirée si le compte est en maintien et que
   c'est son jour, les ajustements du jour en découlent ; puis budget de minutes sous contrainte de
   non-répétition, découpé en sessions placées dans les créneaux penchés par l'heure de pointe du
   compte. La session y prend son créneau et sa durée. Un jour déjà vécu n'est pas rejoué.
7. **Exécution de l'arbre de comportement.** Les activités s'enchaînent selon la chaîne de Markov du
   plan de journée tant qu'il reste du temps, avec les ajustements du jour. Chaque action vérifie sa
   post-condition.
8. **Publications.** Pas une étape à part : le plan du jour les place dans les sessions, et l'arbre
   de comportement les exécute entre deux activités de consommation, jamais deux d'affilée, le post
   avant les stories. Le média est poussé dans la galerie juste avant, la publication vérifiée par
   post-condition, puis le média effacé du téléphone. Une story à la une est une story du jour,
   épinglée sur le profil juste après son partage. Règles en section 1 bis de `specifications.md`.
9. **Relevé des statistiques** si le compte est en pro et si la fenêtre le prévoit.
10. **Extinction du téléphone.** L'horloge s'arrête.
11. **Écriture du journal**, mise à jour des quotas et des délais, avancement du jour de protocole, puis
    **sauvegarde de l'état du compte** dans le dépôt : c'est ce qui rend la commande rejouable et le
    compte identique à lui-même au redémarrage.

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
L'infrastructure, évidemment. Le premier login, déjà acté. **Pas la publication**, tranché le
2026-09-21. Leur API publie des reels, à partir de vidéos ou d'images, mais ni story ni story à la une,
et elle ne choisit pas la musique dans les suggestions. Sa tâche de reel tournerait hors de nos
sessions, donc hors de nos règles de placement et hors du budget du jour. Notre exécuteur publie tout.

**Ce que GeeLark ne peut pas faire.**
Leur moteur RPA est strictement sans code, et son aléatoire se réduit à de l'uniforme et à du Bernoulli à
probabilité constante, sans mémoire et sans conditionnement. Or le protocole client repose entièrement
sur de la mémoire : jamais le même nombre de minutes que les jours précédents, jamais la même répartition
que la veille, jamais similaire entre les comptes, espacer les abonnements dans la journée. Aucune de ces
phrases n'est exprimable dans leur éditeur. Le calendrier J0 à J11 avec actions uniques idempotentes non
plus.

**La frontière retenue.**
GeeLark porte l'infrastructure et le login. Notre moteur porte le calendrier, la navigation, la
consommation, l'engagement, la publication et toute la variabilité. Le prix à payer : le parcours de
publication, long et fragile d'une version d'Instagram à l'autre, est à nous. C'est le seul moyen de
publier au milieu d'une session, jamais à la suite, avec une musique choisie comme un humain.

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
insta simuler --regles chemin.yaml --comptes <nombre> --jours <liste>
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
