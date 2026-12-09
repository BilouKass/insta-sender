# Architecture technique

Document du COMMENT. Il suppose lues les réponses du client dans `reponde_client.md` et les faits
vérifiés sur la plateforme dans `plateforme_iremotech.md`.
Langage : Python 3.12+. Nommage français sans accents dans les identifiants, accents dans la
documentation. Constantes de protocole conservées en anglais (`mouse`, `buttons`, `hold_ms`).

**Reconçu le 2026-10-15 pour iRemotech**, plateforme imposée le 2026-10-13 : des iPhones physiques
dédiés, toujours allumés, pilotés par un pointeur unique diffusé sur un WebSocket, perçus par capture
JPEG seulement. Pas de shell, pas d'accès système, rien d'installable. Le modèle statistique
(`comportement`, `scenario`, `compte`, `simulation`) ne change pas ; ce qui change est tout ce qui
touche l'appareil : transport, geste, perception, cycle d'une session, coûts. Chaque hypothèse non
vérifiée sur iRemotech est marquée **[à sonder]** et renvoie à la sonde d'un mois décrite en section 9
de `plateforme_iremotech.md`. Aucun appel d'API n'est cité qui ne figure en section 4 de cette fiche.

**Mis à jour le 2026-11-10 : plateforme ALI Remote**, décision Q1 de `decisions.md`, faits dans
`plateforme_aliremote.md`. La section 3 décrit `transport`, `geste`, `perception` et `interface` tels
qu'ils sont dans le code, et la section 4 la table `telephone` pour ALI. La section 6, le coût,
est réécrite pour ALI en crédits depuis le 2026-11-11. Les sections 5, 7 et 9 restent écrites pour
iRemotech : le principe tient (pointeur unique, image seule, iPhone loué au mois), les chiffres de
cadence et de délégation sont à reprendre pour ALI.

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

**La règle exécutable est la matrice `DEPENDANCES` de `tests/test_architecture.py`.** Elle dit,
pour chaque paquet, ceux qu'il peut importer. Un test vérifie chaque import, y compris ceux qu'on
cache dans une fonction. Un autre exige que la matrice couvre exactement les paquets existants, et
un troisième qu'elle soit sans cycle. Les écarts tolérés sont datés et nomment le chantier qui les
supprime. État au 2026-11-10, du haut vers le bas :

| Paquet | Peut importer |
|---|---|
| `interface` | tout : c'est la racine de composition, seule à choisir une plateforme |
| `acces` | `configuration` : utilisateurs, clés SSH, jetons, passkeys et audit du mode distant (2026-11-15) ; pas de réseau, le client de connexion passe par `urllib` |
| `simulation` | `action`, `contenu`, `compte`, `scenario`, `comportement`, `perception`, contrats de `transport`, `configuration` |
| `contenu`, `persistance` | `compte`, `scenario`, `comportement`, `configuration` |
| `compte` | `scenario`, `comportement`, `configuration` |
| `scenario` | `comportement`, `configuration` |
| `comportement` | `configuration` |
| `action` | `geste`, `perception`, contrats de `transport`, `configuration` |
| `geste`, `perception` | contrats de `transport`, `configuration` |
| `transport` | rien hors de lui-même ; il ne lit pas la configuration, on la lui passe |
| `configuration` | rien : paramètres, journal, écriture atomique des fichiers |

Un seul écart toléré : `scenario` et `simulation` nomment encore iRemotech dans le coût
(disparaît avec le coût en crédits ALI). Celui de `perception` vers `comportement` a disparu le
2026-11-10 avec le port `Executant` : le contrat `Perception` ne reçoit plus d'`Aleatoire`.

**Le port `Executant`** (`action/executant.py`) relie le moteur de décision au monde. Le moteur
décide quoi faire et combien de temps cela devrait prendre. L'exécutant le joue et rend une issue
(faite, échouée, effet incertain) avec le temps réellement passé, ou lève `SessionInterrompue`.
`ExecutantSimule` rend la durée prévue au bit près, si bien que le simulateur reste identique, ce
que l'empreinte de `tests/test_empreinte_simulation.py` vérifie. L'exécutant réel est le chantier
suivant.

Le schéma ci-dessous est la cible fonctionnelle. `orchestration` n'existe pas encore, et `action`
n'a que son port : chacun entre dans la matrice en même temps que son code. **Une couche ne connaît jamais celle du
dessous, elle connaît une interface.** Les flèches de dépendance vont toutes vers le bas et jamais
l'inverse.

```
  scenario        fichier de regles, protocole J0..J11, plan de journee,
      |           quotas, interdictions, personnalite du compte
  comportement    aleatoire, distributions, modele hierarchique,
      |           contraintes de non repetition, decorrelation de flotte
      |
  action          catalogue d'actions metier (suivre, aimer, publier, repondre)
      |           chaque action = precondition, geste(s), post-condition verifiee
      |
  perception      ou suis-je, que vois-je, sur image seule ; gabarits versionnes,
      |           lecture de texte, lecture des stats
      |
  geste           trajectoire -> positions du pointeur.  Interface PilotePointeur.
      |
  transport       client ALI Remote REST + WebSocket.  Interface Appareil.
```

Deux règles non négociables, parce qu'elles sont ce qui rend le projet testable.

**La reconnaissance d'écran est une fonction pure.** Signature `(image, contexte) -> Etat`.
Aucun accès appareil dedans. C'est ce qui permet de rejouer des captures enregistrées et de tester
toute la logique sans téléphone ni compte. Sur iRemotech, l'image est la seule entrée : il n'y a ni
hiérarchie d'interface, ni information système, ni texte livré par l'appareil. Ce que la perception
sait, elle le lit dans les pixels.

**Le moteur ne produit jamais un appel, il produit une trajectoire.** Une liste de points
`(t_ms, x, y)`. Le pilote la diffuse au pointeur, trame par trame, sur le WebSocket de contrôle, ou
la réduit à une action `path` en repli. La cinématique devient testable unitairement, et changer de
pilote ne touche pas une ligne de métier. La pression et la surface de contact, que le corpus de
gestes enregistre, n'ont plus de débouché sur l'appareil : un pointeur n'a ni l'une ni l'autre.

---

## 3. Arborescence

Tous les paquets sont écrits : `comportement`, `scenario`, `compte`, `contenu`, `persistance`,
`session`, `simulation`, `configuration`, `interface`, `acces`, `transport`, `geste`, `perception`,
`action` et `orchestration`. Les paquets écrits sont décrits tels qu'ils sont dans le code
(mis à jour le 2026-12-06) ; les modules marqués « a venir » restent une cible.
`compte` et `persistance` ne sont pas des couches de la pile : ils portent ce qui survit d'une journée
à l'autre, et l'organisateur (`orchestration/organisateur.py`) les lit et les écrit autour de chaque
journée.

```
insta_sender/
  configuration/                                                    [ecrit]
    parametres.py            pydantic-settings, prefixe INSTA_, .env de la racine, chemins
                             ancres sur le projet ; dossier des donnees, regles, depot
                             (json ou sqlite), niveau de journal, plateforme, cle et
                             reglages ALI Remote, API HTTP ; secrets dans .env seulement
    journalisation.py        structlog, une ligne JSON par evenement sur l'erreur standard
    fichiers.py              ecriture atomique (temporaire unique, fsync, remplacement) et
                             ErreurPersistance pour un fichier d'etat illisible

  transport/                                                        [ecrit]
    modeles.py               primitives (Tap, Balayage, Chemin, Texte, Touche...), capture,
                             accuse ; coordonnees dans l'espace de la capture
    capacites.py             CapacitesAppareil : ce qu'un appareil sait jouer, verifie avant
                             tout appel reseau
    consommation.py          ce que coute une operation, par poste ; modele de cout
    erreurs.py               erreurs a code stable : appareil.*, primitive.*, plateforme.*
    appareil.py              protocoles Plateforme, Appareil, SourceTrames, CanalPointeur
    fabrique.py              ouvrir_plateforme(nom) : rejeu, aliremote ; iremotech annonce,
                             non ecrit, leve PlateformeIndisponible
    profils.py               capacites et couts de reference de chaque plateforme
    rejeu.py                 plateforme simulee : n'envoie rien, sert les tests et le bac a
                             sable, imite le profil d'ALI ou d'iRemotech
    aliremote/               l'adaptateur retenu (decision Q1)
      client.py              REST v1 : cle Bearer, erreurs RFC 7807 traduites, reprise unique
                             sur limite de debit, Idempotency-Key sur les actions
      traduction.py          nos primitives vers leurs actions, et leurs accuses vers Accuse
      appareil.py            PlateformeAli et AppareilAli : session de controle etiquetee,
                             capture, actions, envoi de media, credits suivis par poste
      flux.py                WSS stream : trames JPEG, 1 a 5 images/s, derniere trame
      live.py                session live et WSS de controle : trames mouse, jeton de 60 s
                             renouvele ; active par INSTA_ALIREMOTE_LIVE, repli REST sinon

  geste/                                                            [ecrit]
    trajectoire.py           trajectoire analytique (decision Q25) : profil de vitesse,
                             courbure, tremblement, depassement
    reduction.py             reduction vers les capacites d'un appareil : chemin REST ou
                             marche fixe ; journalise ce qui est perdu (pertes)
    pilotes.py               PiloteTempsReel sur CanalPointeur, PiloteRest, PiloteRejeu ;
                             choisir_pilote selon les capacites de l'appareil.
                             Branche sur aucun executeur pour l'instant : seuls les tests
                             l'utilisent.

  perception/                                     [graphe et contrat seulement]
    ecrans.py                Ecran, quatorze noeuds ; Transition ; Catalogue, avec le
                             plus court chemin ; PileEcrans, avec la procedure
                             d'echappement. Un noeud est un ecran qui change ce qu'on
                             peut toucher, la barre du bas en tete ; l'etat d'un objet
                             reste un champ du contexte du scenario. Le retour depile,
                             et la pile se jette des que la perception la contredit
    catalogue/
      navigation.yaml        les noeuds, les aretes, les onglets du bas et les actions
                             qui exigent un ecran. Versionne par version d'application
      base.yaml              gabarits et zones communs                     [a venir]
      instagram_<version>.yaml  surcharges par version d'application et    [a venir]
                             par taille de capture
    capteur_image.py         derniere trame du flux ou capture a la demande, comparaison
                             de gabarits, detection de changement d'ecran
    lecteur_texte.py         lecture de texte sur une zone de la capture (reconnaissance
                             optique de caracteres) : libelle d'un bouton, compteur,
                             legende. Le seul acces a la semantique       [à sonder]
    resolveur_selecteurs.py  strategies ordonnees et scorees sur l'image : gabarit, zone,
                             couleur, texte ; telemetrie de derive
    classificateur_ecran.py  ou suis-je, avec etat INCONNU explicite
    lecteur_statistiques.py  Insights lus a l'image : vues, likes, partages ; statut du
                             compte par l'automatisation account_status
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

  action/                                                           [ecrit]
    executant.py             le port : DemandeAction (nom, duree, vitesse, rang), ResultatAction
                             (faite, echouee, effet incertain, duree reelle), SessionInterrompue,
                             Executant
    simule.py                ExecutantSimule : la duree prevue, au bit pres
    reel/                    ExecutantReel, sur un vrai telephone (paquet depuis le 2026-12-05)
      executant.py           la facade : compose les objets, table des actions par
                             (nom, surface courante)
      pilote.py              la seule porte vers l'appareil : capturer, jouer un geste, le
                             verifier, attendre ; refuse les zones interdites
      regard.py              lire une capture avec les catalogues : sur quel ecran sommes-nous
      navigation.py          surface courante, pile, onglets, retours, retablissements
      suivi.py               garde-fous de la session et captures des echecs
      catalogues.py          le jeu de catalogues d'un modele de telephone
      constantes.py          seuils, raisons d'echec, garde-fous
      surfaces/              une classe par surface et sa table d'actions : reels, fil,
                             plein ecran, profil, signet, recherche, messages, application
                             (ouvrir et fermer Instagram), publication (story, post,
                             carrousel)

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
    publicateur.py           Protocol Publicateur, PublicateurSimule, PublicateurExecutant (la
                             publication est faite par action/reel/surfaces/publication.py)
    generateur_texte.py      reponses, et legendes si le client ne les fournit pas   [hors V1]

  orchestration/                                                    [ecrit]
    organisateur.py          organiser_jour : la journee des comptes d'un telephone, chaque
                             session a son heure, plafonds du telephone et de l'agence ; ports
                             Poste et Horloge, PosteSimule
    poste.py                 PosteAppareil : le vrai telephone, prend la main, ouvre et ferme
                             Instagram autour de chaque session
    horloges.py              HorlogeReelle, HorlogeAcceleree (essai), HorlogeSimulee
    journee.py               la journee d'un compte notee au disque a chaque pas : ouvrir,
                             jouer, manquer, clore ; reprise apres un arret
    contenu.py               ContenuDuJour ; les medias deposes le matin, donnes a
                             l'executant, retires le soir
    main.py                  la main d'un compte pour une session reelle

  persistance/                                                      [ecrit]
    depot.py                 Protocol DepotComptes (charger, enregistrer, identifiants),
                             DepotFichiers : un fichier JSON par compte, ecriture atomique
                             par fichier temporaire puis remplacement ; charger_ou_creer
    sqlite.py                DepotSqlite, meme interface, WAL, une transaction par
                             enregistrement ; tables compte, tirage_historique,
                             quota_consomme, quota_plafond, quota_reprise
    migrations.py            scripts SQL numerotes, table version_schema, appliques a
                             l'ouverture ; jamais modifies, toujours ajoutes

  interface/                                              [ecrit le 2026-10-20]
    cli.py                   typer, enveloppe JSON {ok, donnees, erreurs}, codes stables :
                             regles, parametres, simuler, compte, appareil, api servir ;
                             depot choisi par les parametres
    operations/              le travail commun a la CLI et a l'API, un module par sujet :
                             contexte, erreurs (codes et statuts HTTP), regles,
                             parametres (.env), simulation, comptes
    api.py                   l'application FastAPI, voir api.md : configuration, services,
                             middleware, erreurs HTTP
    routes/                  un routeur par ressource (etat, regles, comptes, parametres,
                             simulations, appareils) ; commun.py : services et `repondre`
    actions.py               les actions sur un telephone en JSON, une union pour l'API et
                             la CLI, converties en primitives de transport
    travaux.py               la file des simulations lancees par l'API
    appareils.py             les telephones vus par l'API : liste, etat, capture, action ;
                             registre du serveur, flux partage en MJPEG, session de controle
    demo/                    la page de demonstration et son bac a sable
    rapport.py               etat de la flotte en une commande                   [a venir]

  session/                                                          [ecrit]
    moteur.py                MoteurSession : execution de l'arbre de comportement, journal des
                             raisons ; lit les AjustementsJour (lois deplacees, logits decales,
                             branches et activites penchees, table de vitesse inclinee) ; recoit
                             son Executant et sa Perception de l'appelant
    fil.py                   FilSession : heure, activite en cours et journal de la session ;
                             vocabulaire du journal (Issue, Evenement)
    intercalaires.py         publications, consultation des stats et actions uniques, emises
                             entre deux activites a leur echeance
    quotas.py                CompteurQuotas : quotas et delais du compte (decoupage du
                             2026-12-09)
    perception_simulee.py    PerceptionSimulee : les caracteristiques du contenu, tirees
    parcours.py              derouler_journee : le seul pas quotidien, met l'EtatCompte a jour
                             en place, place les publications et, avec une ChaineContenu, leur
                             trouve une source et les publie ; simuler_compte l'enchaine sur un
                             etat neuf. Communs aux journees simulees et reelles (sortis de
                             simulation le 2026-12-05)

  simulation/                                                       [ecrit]
    flotte.py                simuler_modele : plusieurs comptes d'un modele, date par date, sur
                             un meme registre
    cout.py                  estimer_cout : part de loyer du jour, occupation en minutes par
                             origine (budget prevu, ajoutees pour publier, depassement),
                             actions et trames contre le forfait du jour ; cumuler. Revise
                             le 2026-10-15 pour la location au mois d'iRemotech (section 6)
    lecture.py               contenus_du_journal : rattache like, enregistrement et repost
                             au contenu vu, avec sa surface
    variabilite.py           mesurer_flotte : part de variance due au compte, correlation d'un
                             jour a l'autre et entre comptes une fois le rythme de semaine de
                             chaque compte retire, identification d'un compte
    rapport_simulation.py    des milliers de comptes en processus paralleles : moyennes par
                             jour du protocole, histogrammes numeriques, contraintes
                             relachees, cout cumule ; rapport JSON et texte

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
schéma et comptés dans `session/quotas.py`, que le moteur consulte avant chaque action. Leur mémoire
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

État au 2026-10-20 : l'interface `DepotComptes` a deux implémentations. `DepotFichiers`, un fichier
JSON par compte, écrit par fichier temporaire puis remplacement atomique, reste le défaut ;
`DepotSqlite`, en WAL avec migrations numérotées, se choisit par `INSTA_DEPOT=sqlite` (décision Q13).
Les deux portent l'`EtatCompte` entier : profil, humeur, quatorze derniers budgets, quotas, dernier
jour et dernière date.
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
les autres. L'humeur du jour et l'intensité de la rupture en dérivent aussi, par la date, comme les paramètres
de geste du compte (Q25). Sans elle, un compte redémarré devient quelqu'un
d'autre. Il n'y a plus de chronotype passé en paramètre : `simuler_compte` ne reçoit que les règles,
l'identifiant, les jours et la date du jour 0. Le compte porte en plus son **état** entre deux
journées : humeur, historique des budgets, quotas consommés, dernier jour vécu et sa date.

**`telephone`** : identifiant ALI (`public_id`), modèle d'iPhone et version d'iOS, lisibles par
l'API (un SE 2e génération au relevé du 2026-11-09), version du boîtier, dimensions de la capture
(l'espace de coordonnées de toutes les actions), sortie réseau (ALI Wi-Fi, SIM, ou routeur Proxy
Wi-Fi par pays), capacités relevées par la sonde, dernière lecture des crédits (`GET /usage`), date
de dernière création de compte. Cette dernière colonne implémente la règle des 48 heures.

**`session`** : compte, téléphone, début, fin, créneau, minutes cibles, minutes réelles, graine de
session, actions et trames consommées sur le forfait du jour, fidélité du pilote, issue. La graine
de session rend tout incident rejouable. Les minutes ne sont plus une facture : elles mesurent
l'occupation de l'iPhone.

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

Les tables **`geste`** et **`donneur`**, prévues pour le corpus de gestes enregistrés, sont
abandonnées avec lui le 2026-10-20 (Q25) : les trajectoires sont calculées, rien n'est enregistré.

**`source`**, **`variante`**, **`publication`** : le registre de dérivation, révisé le 2026-09-21.
Une source est un média fait main du client, avec sa légende ; une variante, son exemplaire transformé
par la moulinette pour un compte ; une publication, ce qui a été publié, quand, par qui, et ce que la
post-condition a relevé. Un compte ne reçoit jamais deux variantes de la même source, et deux comptes
du même modèle ne publient jamais la même source le même jour. Schéma en section 3 de
`specifications.md`.

**`incident`** : compte, session, type, gravité, capture d'écran. Alimente la quarantaine. La capture
est la seule preuve possible : il n'existe aucune autre sortie de l'appareil.

**`statistique`** : compte, date, vues, likes, partages, abonnés, statut. Alimente le rapport du matin.

---

## 5. Cycle d'une session

C'est le chemin critique du système. Chaque étape peut échouer et chaque échec a une politique.

1. **Le planificateur élit** un couple compte et créneau. Il vérifie le forfait du jour de l'iPhone
   (`GET /usage` : actions, trames, captures, envois restants) et sa disponibilité. À partir de V5,
   il vérifie aussi la décorrélation de flotte.
2. **Ouverture des canaux.** Rien à allumer : l'iPhone est toujours en ligne. On ouvre le WebSocket
   de flux, qui tient la dernière trame à jour, puis le WebSocket de contrôle. À partir d'ici, chaque
   trame reçue et chaque action envoyée se décomptent du forfait du jour.
3. **Mise en place du pointeur.** Le guide dit que la première pression après connexion est la plus
   lente, le serveur ne sachant pas encore où est le pointeur. On envoie donc un déplacement sans
   pression vers une zone neutre, et l'on attend que l'image se stabilise, avant toute action qui
   compte. Si une post-condition échoue spatialement en cours de session, `recalibrate` recentre le
   pointeur. Le temps que prend cette mise en place est **[à sonder]**.
4. **Contrôle de santé** : Instagram au premier plan, compte connecté, langue attendue, pas d'écran de
   vérification en attente, tout cela lu sur la capture. L'état du compte lui-même vient de
   l'automatisation `account_status`, gratuite, lancée par l'organisateur hors de la session. Un échec
   ici déclenche une escalade, jamais une tentative de résolution.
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
   avant les stories. Le média est envoyé juste avant par `POST /devices/{id}/media/ticket`, la
   publication vérifiée par post-condition, puis le média effacé de l'iPhone par le parcours de
   l'application Photos, puisqu'il n'y a pas de shell. Où atterrit un fichier envoyé par ticket n'est
   pas documenté **[à sonder]**. Une story à la une est une story du jour, épinglée sur le profil
   juste après son partage. Règles en section 1 bis de `specifications.md`.
9. **Relevé des statistiques** si le compte est en pro et si la fenêtre le prévoit.
10. **Fermeture des canaux.** Le flux cesse de consommer des trames.
11. **Écriture du journal**, mise à jour des quotas et des délais, avancement du jour de protocole, puis
    **sauvegarde de l'état du compte** dans le dépôt : c'est ce qui rend la commande rejouable et le
    compte identique à lui-même au redémarrage.

Le point 2 et le point 10 encadrent ce qui se décompte du forfait du jour : 500 actions, 72 000
trames et 100 Mo par iPhone, puis facturation à l'usage à un tarif non publié. Un flux laissé ouvert
par un processus mort consomme des trames pour rien. C'est la raison pour laquelle le budget de
perception reste explicite : chaque action déclare le capteur minimal dont elle a besoin, du moins
cher au plus cher. Ce que le compteur `actions` décompte exactement, et s'il compte les trames du
canal de contrôle, n'est pas documenté **[à sonder]**.

---

## 6. Coût réel du protocole client

Réécrit le 2026-11-11 pour ALI Remote (décision Q1). ALI loue l'iPhone **au mois**, à un prix qui
dépend de la flotte : 49 $ de 1 à 9 iPhones, 45 $ de 10 à 29, 40 $ de 30 à 99, 35 $ dès 100. Le
réseau ALI Wi-Fi est inclus. Tout ce qu'on demande au téléphone se paie en **crédits** : une action
2, une capture 10, une minute de flux 20, un fichier envoyé 50, une requête 1. Chaque iPhone inclut
6 000 crédits par jour et l'agence 2 500 de plus, partagés ; au-delà, 0,45 $ les mille.

Avec un compte par iPhone, le protocole J0 à J11 donne :

| Poste | Calcul | Valeur |
|---|---|---|
| Warmup, 12 jours de J0 à J11 | 12/30 de 49 $ | 19,60 $ |
| Création du compte | prix annoncé par le client | 2,00 $ |
| Sous-total par compte livré | | **21,60 $, réseau ALI Wi-Fi compris** |
| Maintien d'un compte actif | un iPhone | 49 $/mois, 35 $ dès 100 iPhones |
| SIM, si l'identité opérateur est voulue | environ 11 $ par période | +11 $/mois |
| Routeur Proxy Wi-Fi par pays | 90 $ pour vingt iPhones | +4,50 $/mois par iPhone |

**Ce que consomme une journée.** Simulation du 2026-11-11, 40 comptes de J0 à J13, perception par
flux : **1 193 crédits par compte-jour actif**, dont 574 pour les actions, 489 pour les minutes de
flux, 123 pour les fichiers envoyés et 6 pour les requêtes. Un compte par iPhone n'atteint jamais
les 8 500 crédits inclus. Le dépassement apparaît à **cinq comptes par iPhone, environ un jour sur
deux**, et devient systématique au-delà ; c'est la décision « un compte par téléphone, ou plusieurs »
de la section 9, désormais chiffrée par `outils/rapport_graphique.py`. En perception par capture
(une capture après chaque action, sans flux), la journée coûte environ trois fois plus.

**Où vit le barème.** Dans la section `facturation` du fichier de règles, réglable par le client et
par l'API. Un test vérifie qu'il reste égal à `MODELE_COUT_ALIREMOTE` de `transport/profils.py`,
celui que l'adaptateur utilise pour son plafond de crédits. Décision du 2026-11-11, dans
`decisions.md`.

**Ce que calcule `simulation/cout.py`.** Une journée simulée rend sa part de loyer, due même un jour
de repos ; son occupation en minutes, gardée par origine ; et ses crédits poste par poste : les
actions envoyées (faites, échouées ou incertaines), les minutes de flux entamées session par session
(ou une capture par action), les fichiers envoyés pour publier et deux requêtes par session. Les
crédits se comparent à la part incluse du compte, `(6 000 + 2 500 / flotte) / comptes par iPhone`.
Trois estimations restent à recaler par la sonde : un événement envoyé vaut une action, une
publication sans média connu envoie un fichier, et le flux reste ouvert toute la session.

Le module `budget.py` reste une exigence du jour un : il refusera d'ouvrir une session dont les
crédits du jour ne couvriraient pas l'attendu, et coupera une session qui les épuise. L'adaptateur
ALI tient déjà un plafond de crédits par session (`aliremote_plafond_credits`).

---

## 7. Ce qu'on délègue à iRemotech et ce qu'on garde

Le client demandait si la plateforme ne suffisait pas. La réponse, découpée, vaut pour iRemotech
comme elle valait pour GeeLark.

**Ce qu'iRemotech fait mieux que nous et qu'il faut lui laisser.**
L'infrastructure : un iPhone réel, une empreinte matérielle réelle, une SIM réelle si on la prend,
rien à simuler ni à maintenir à chaque mise à jour d'iOS ou d'Instagram. Et une chose nouvelle,
l'automatisation **`account_status`** : elle lit la page « État du compte » d'Instagram et rend six
drapeaux (contenu supprimé, non recommandé, fonctionnalités restreintes, monétisation limitée…),
gratuitement, deux fois par compte et par demi-heure. C'est le signal de santé que le rapport du matin
demande, et on le prend tel quel au lieu de le lire à l'image.

**Ce qu'iRemotech ne fait pas.**
Le **premier login** : il n'y a aucune automatisation de connexion, ni de publication. GeeLark en
avait une (décision Q7 de `decisions.md`, à réviser). Le login se fera à la main dans le tableau de
bord, ou par notre exécuteur avec un parcours de connexion et la saisie par l'action `text`, à
trancher pendant V0. La **publication** reste à nous, comme tranché le 2026-09-21 : iRemotech n'en
propose aucune.

**Ce qu'iRemotech fait et qu'on refuse.**
Leur automatisation `warm_up` fait défiler les reels, en regarde certains plus longtemps, like et
commente à un taux fixé, avec des tirages uniformes dans des bornes, sans personnalité, sans jour de
rupture, sans mémoire d'un jour à l'autre, facturée en jetons à prix non publié. Le protocole client
repose entièrement sur de la mémoire : jamais le même nombre de minutes que les jours précédents,
jamais la même répartition que la veille, jamais similaire entre les comptes, espacer les abonnements
dans la journée. Aucune de ces phrases n'est exprimable dans leurs préréglages. Le calendrier J0 à J11
avec actions uniques idempotentes non plus. C'est la même boîte noire que la RPA GeeLark, et
exactement ce que ce projet remplace.

**La frontière retenue.**
iRemotech porte l'iPhone, le réseau, le pointeur, l'image et l'état du compte. Notre moteur porte le
calendrier, la navigation, la consommation, l'engagement, la publication, le login s'il le faut, et
toute la variabilité. Le prix à payer a augmenté : la perception doit tout lire dans les pixels, et le
geste passe par un pointeur dont on ne maîtrise ni la stabilisation ni le voyage entre deux points.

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

Depuis le 2026-11-09, un site web pilote les mêmes opérations par une API HTTP, `insta api servir`.
Chaque route appelle l'opération de la commande correspondante (`interface/operations/`) et rend la
même enveloppe ; un test échoue si une commande n'a pas sa route ou l'inverse. Le fichier de règles
s'y modifie par lots d'opérations ciblées, versionnés par `ETag` et `If-Match`, en ne réécrivant que
les lignes qui changent. Tout est dans `api.md`.

---

## 9. Trois décisions ouvertes qui bloquent le code

**Le fuseau horaire qui pilote le rythme.** Le client vise une audience américaine et anglophone et
demande des sessions aux heures de forte fréquentation. Sur iRemotech, l'iPhone est en Espagne : son
GPS est espagnol et ne se change pas, son adresse par défaut est espagnole (Wi-Fi hébergé), et la
seule sortie américaine est la sortie Wi-Fi dédiée à 40 $ par mois pour cinq iPhones ; l'hébergement
aux États-Unis est « prévu en 2026 » sans date. Un compte dont l'interface est en anglais, dont le
contenu vise les États-Unis, dont l'adresse sort d'Espagne et dont l'activité suit les heures de pointe
américaines est incohérent sur trois axes à la fois. Ma recommandation reste une identité unique,
États-Unis partout : sortie Wi-Fi dédiée, fuseau du compte réglé sur l'heure américaine, et jamais
« Add location », qui trahirait le GPS espagnol. La sortie dédiée ne sert pas à toucher plus de monde,
elle sert à ne pas se contredire.

**Un compte par téléphone, ou plusieurs.** Le client évoque une deuxième création sur le même téléphone
avec 48 heures d'écart, donc le partage est envisagé. Partager divise le coût mais lie les comptes par
l'appareil. À 50 $ par iPhone et par mois, la question n'est plus un détail : un compte par iPhone
coûte huit fois GeeLark, et le modèle d'iRemotech suppose plusieurs comptes par appareil, son
automatisation `list_accounts` les inventorie. Dans une stratégie de masse où les comptes sont
jetables, c'est peut-être acceptable, mais il faut le décider : cela change le planificateur, le
modèle de données et le forfait du jour, partagé entre les comptes d'un même iPhone.

**Qui crée les comptes.** Le client parle d'un coût de 2 $ par compte et d'emails âgés, ce qui ressemble
à un achat ou à un service externe, mais il demande aussi une création constante pour avoir du stock. Si
notre outil doit créer les comptes, il lui faut une source d'emails, une réception de code et un parcours
d'inscription complet, ce qui est un chantier à part entière. Si les comptes arrivent créés, le jour 0 se
réduit à enregistrer un compte existant et à le laisser reposer.
