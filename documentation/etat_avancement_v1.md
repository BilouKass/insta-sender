# insta-sender : état d'avancement et reste à faire jusqu'à la V1

> **Archive.** Depuis le 2026-12-09, la liste à suivre est `documentation/roadmap_v1.md`, qui
> reprend ces tâches avec leurs identifiants. Ce document reste la photographie du 2026-11-30 au
> 2026-12-02.

Écrit le 2026-11-30 au soir, sur `main` au commit `df89b7c` ; mis à jour le 2026-12-01 (A1,
B1, B5, D5, D8) et le 2026-12-02 (D6 tranchée, T1). Sources : le code, `PASSATION.md`,
`documentation/roadmap.md`, `documentation/roadmap_technique.md`, `documentation/decisions.md`,
et les essais du jour sur le téléphone 1953.

**La V1, c'est quoi.** Le périmètre du client (`roadmap.md`) : le warmup complet de comptes
Instagram sur des iPhones ALI Remote, publications comprises, sans humain, puis une flotte. Le
texte généré, les Insights et le régime au-delà de mille abonnés sont **hors V1** (V6). Trois
jalons visibles par le client :

| Jalon | Ce qui doit marcher | Où on en est |
|---|---|---|
| **A** | Un compte réel **neuf** déroule J0 à J2 : pseudo, nom d'utilisateur, passage en pro | ~70 % : la navigation et la consommation tournent en réel ; les actions de profil n'existent pas |
| **B** | Un compte réel déroule J0 à J11, engagement et publications compris, chacun vérifié | ~45 % : stories et post joués à blanc ; carrousel, reel, épinglage, chaîne de contenu et engagement public manquent ; rien de publié pour de vrai |
| **D** | Vingt comptes en parallèle, rapport du matin | ~15 % : l'organisateur d'**un** téléphone existe ; ni flotte, ni plusieurs comptes par téléphone, ni serveur |

Les pourcentages sont une estimation à la louche, pour situer, pas une mesure.

---

## 1. Ce qui est fait

### 1.1 Le cerveau, sans téléphone (fini depuis octobre)

- **Le fichier de règles du client** (`regles/warmup_client.yaml`) : schéma, validation, mini-langage
  des gardes, programme J0 à J11 puis maintien, capacités, interdictions, quotas.
- **Le moteur de comportement** : personnalité statistique par compte, humeur d'un jour à l'autre,
  jour de rupture, sessions placées aux heures de pointe, durées qui ne se répètent pas, arbres de
  comportement, modèle de visionnage.
- **Le simulateur** : 10 000 comptes sur 12 jours en moins de 8 minutes, histogrammes, table de
  conformité au protocole client, mesure de variabilité de la flotte.
- **La publication simulée** : calendrier (un post et deux stories par jour de J3 à J11, stories à la
  une au J8, premier reel au J11), placement dans les sessions, bibliothèque de sources, registre de
  dérivation, choix de la source sans jamais republier la même.
- **Le dépôt** : JSON ou SQLite, migrations, un compte repris depuis le dépôt rejoue la même suite.

### 1.2 Le téléphone (ALI Remote)

- **Le transport ALI** : 20 routes de l'API v1 recodées (`documentation/api_aliremote_implementee.md`) :
  parc, session de contrôle, captures, actions, flux, canal live, crédits, envoi, retrait et liste
  des médias, et depuis ce soir la lecture du suivi Instagram.
- **Le plafond de crédits** par session et le relevé des crédits réels du jour.

### 1.3 L'exécutant réel : ce qu'il sait jouer sur un vrai iPhone

39 des 45 ordres que le moteur peut émettre sont joués, chaque geste vérifié sur l'image :

- **Onglet Reels** : regarder, aimer, enregistrer, défiler, remonter, repasser ; refus des pubs.
- **Fil d'accueil** : regarder, aimer, défiler, carrousels, ouvrir un profil depuis un en-tête.
- **Profil d'un auteur** : stories à la une, posts récents, abonnements, retour.
- **Recherche thématique** : un terme de la niche, les résultats, un résultat en plein écran.
- **Messages et note musicale** : jouée jusqu'à « Share » puis abandonnée (partage coupé).
- **Publication, à blanc** : story modèle, story lifestyle, **post** (légende, musique suggérée), avec
  AssistiveTouch écarté puis rangé. Essais à blanc réussis sur le 1953 le 2026-11-30.
- **Stats** : `consulter_stats` (le geste humain d'aller voir son profil), et les chiffres lus dans le
  suivi Instagram d'ALI (`insta stats comptes`, `insta stats publications`).
- **Garde-fous** : zones interdites (AssistiveTouch, « Follow », « Boost », LIVE, « Save draft »),
  trois échecs identiques ou cinq sans réussite arrêtent la session, capture gardée de chaque échec.

Ne sont pas joués : `suivre_compte`, `republier_contenu`, `reagir_story`, `aimer_commentaire`,
`publier_carrousel`, `publier_reel`.

### 1.4 L'orchestration et l'interface

- **`insta organiser`** : un processus par téléphone, journées d'un compte jouées aux heures prévues,
  reprise sans rien rejouer, plafond de crédits, arrêt sur échecs répétés.
- **La ligne de commande `insta`** et l'**API HTTP** (FastAPI) avec une page de démonstration,
  en parité testée.
- **Le mode distant** : utilisateurs et rôles, passkeys, clés SSH, jetons, journal d'audit, HTTPS par
  Caddy, organisateur lancé par l'API. Écrit et testé en local, **pas encore déployé**.

### 1.5 Ce qui a tourné en réel

- Deux vraies journées d'`avacamroll7` (16 et 18 novembre), qui ont corrigé sept défauts de
  perception. **Ces corrections n'ont pas encore retourné sur le téléphone.**
- Les essais à blanc de la story et du post (30 novembre).
- **Rien n'a jamais été publié par le logiciel.**

### 1.6 Qualité

1149 tests passent (89 sautés faute des captures du PC Windows), ruff et mypy verts, sous macOS.

---

## 2. Ce qu'il reste à faire, jalon par jalon

Légende de la colonne « Qui » :
- **C** : du code, faisable par Claude sans rien attendre.
- **C+T** : du code, plus un relevé ou un essai sur le 1953.
- **B** : une décision ou une action de Baptiste.
- **Cl** : le client, ou une réponse de sa part.

Les efforts sont des ordres de grandeur, en jours de travail.

### 2.1 Pour le jalon A : un compte neuf déroule J0 à J2

| # | Tâche | Qui | Bloqué par | Effort |
|---|---|---|---|---|
| A1 | ~~Faire émettre les actions uniques par le moteur~~ **Fait le 2026-11-30** : pseudo et nom d'utilisateur à J1, compte pro à J2, bio à J6, chacune dans une session tirée au hasard, jamais en bord de session ; ratée, retentée le lendemain et journalisée ; `enregistrer_compte` fait hors de l'outil. Section `actions_uniques` des règles, `scenario/actions_uniques.py`. L'exécutant réel les refuse encore (`non supportee`) jusqu'à A2 | C | — | fait |
| A2 | **Relever puis jouer ces actions de profil** dans l'exécutant : écran « Edit profile », saisie par `text`, passage en compte pro (plusieurs écrans), post-condition lue sur le profil | C+T | un compte de test sur lequel on a le droit de modifier le profil (pas `avacamroll7` sans accord) | 4 à 6 |
| A3 | **Les valeurs à saisir** : pseudo, nom, bio, catégorie du compte pro, par compte | Cl | la bibliothèque du client | — |
| A4 | **Le premier login, ou la création des comptes** (Q7) : qui crée les comptes, comment ils arrivent connectés sur le téléphone. Manuel pour le jalon A, à automatiser plus tard si le client le veut (chantier entier : emails, inscription) | B, Cl | décision « qui crée les comptes » | 0 si manuel ; 10+ si automatisé |
| A5 | **Valider en réel les corrections du 16 au 20 novembre** : une vraie journée sur le 1953, puis lire le journal et `donnees/echecs/` (liste en `PASSATION.md` 7.1) | C+T | le serveur (décision de Baptiste du 20 novembre) | 1 + la journée |
| A6 | **Le réseau** : IP, opérateur et heure d'accord (le 1953 sort en 4G roumaine) ; fournisseur et type de proxy | B, Cl | décision proxies et fuseau | — |
| A7 | **Un compte neuf joué J0 à J2 de bout en bout**, c'est le test d'acceptation du jalon | C+T | A1 à A6 | 3 jours de calendrier |

### 2.2 Pour le jalon B : J0 à J11, publications et engagement compris

**La publication**

| # | Tâche | Qui | Bloqué par | Effort |
|---|---|---|---|---|
| B1 | ~~Le carrousel~~ **Fait le 2026-12-01** : relevé de « Select » (pastilles numérotées, fenêtres « Share more » et « Find your vibe »), médias reconnus parmi les sept cases récentes en couleur, choisis dans l'ordre ; deux essais à blanc réussis sur le 1953 sur cinq (chaque échec corrigé). Incident isolé : le centre de notifications d'iOS ouvert une fois, session arrêtée proprement | C+T | — | fait |
| B2 | **Le reel** : relever le parcours REEL (vidéo, couverture, musique), le coder ; il faut une vidéo, neutre pour les essais | C+T | une vidéo de test (ffmpeg à installer, ou fournie) | 3 |
| B3 | **L'épinglage à la une (J8)** : après la story, l'ajouter à une story à la une sous le titre fourni ; le moteur l'annonce déjà (« epinglee a la une »), l'exécutant l'ignore | C+T | les titres des stories à la une (client) | 2 |
| B4 | **Les post-conditions de publication** : le post apparaît dans la grille, la story dans l'anneau, la une sous la bio ; aujourd'hui seul le retour au fil est vérifié | C+T | B8 (une vraie publication pour relever l'écran d'après) | 2 |
| B5 | ~~La chaîne de contenu dans l'organisateur~~ **Écrite le 2026-12-01** : `INSTA_BIBLIOTHEQUE`, `INSTA_PUBLIER`, `INSTA_PUBLICATION_A_BLANC`, modèle à l'affectation (`--modele`) ; sources réservées et notées au journal le matin, déposées (moulinette minimale : octets uniques), données à l'exécutant avec leur légende, retirées le soir, conclues au registre ; reprise après arrêt sans rien redéposer ; la story cherche son média parmi cinq cases. Testée en simulation, pièces validées sur le 1953 ; **une vraie journée à blanc reste à jouer** (attend le VPS) | C | VPS pour la journée réelle | fait, à valider |
| B6 | **La moulinette ffmpeg** : la librairie de Baptiste branchée derrière `Moulinette`, paramètres tirés par notre aléatoire | B puis C | la librairie de Baptiste | 1 à 2 après livraison |
| B7 | **La bibliothèque du client** : les médias et légendes par modèle et par type, au format `<dossier>/<modele>/<type>/<source>/` | Cl | — | — |
| B8 | **Première vraie publication** (une story, puis un post), sur accord explicite de Baptiste, puis vérification à l'écran et dans `insta stats` | B, C+T | accord | 1 |
| B9 | **L'effacement de la galerie** après publication : aujourd'hui par l'API ALI (retrait). Reste à effacer les **trois copies orphelines** de l'image de test sur le 1953, par l'app Photos | B | décision | 0,5 |
| B10 | **Les stats dans les relevés** : brancher `insta stats` sur le registre des relevés que le simulateur laisse vides (vues, likes, commentaires par publication). Nécessaire si les stats pilotent le choix du contenu (question client ouverte) | C | réponse du client | 1 à 2 |

**L'engagement public** (hors du like, coupé jusqu'ici par consigne)

| # | Tâche | Qui | Bloqué par | Effort |
|---|---|---|---|---|
| B11 | **Accord de Baptiste** pour le follow, le repost, la réaction à une story, le like d'un commentaire | B | — | — |
| B12 | **`suivre_compte`** : la cible (comptes de la niche), le tap sur « Follow », la post-condition « Following » lue et relue une seconde plus tard (échec silencieux = limitation), la quarantaine après trois échecs | C+T | B11 | 3 |
| B13 | **`republier_contenu`** (bouton Repost, deux par jour au plus), **`reagir_story`**, **`aimer_commentaire`** | C+T | B11 | 4 |
| B14 | **Test d'acceptation du jalon B** : un compte réel joue J0 à J11, les 28 publications vérifiées une à une, aucune source publiée deux fois | C+T | tout ce qui précède | 12 jours de calendrier |

### 2.3 Pour le jalon D : la flotte

| # | Tâche | Qui | Bloqué par | Effort |
|---|---|---|---|---|
| D1 | **Le serveur** : louer un VPS (~5 €/mois) et un domaine, puis `deploiement/installer_serveur.sh` (guide `exploitation/mode_distant.md`) | B, puis C | location | 1 |
| D2 | **Un ou plusieurs comptes par téléphone** (décision client). Si plusieurs : l'automatisation ALI `warmup_switch_account` (à créer, visible de l'agence, accord de Baptiste), `preparer_compte` à écrire, forfait partagé, jamais deux comptes du même téléphone en même temps | B, Cl, puis C+T | décision | 4 à 6 |
| D3 | **Le parc** : combien d'iPhones (20 comptes = 7 à 10 téléphones à 2–3 comptes, ou 20), location chez ALI (49 $/mois chacun) | B, Cl | budget | — |
| D4 | **Le superviseur de flotte** : un processus par téléphone, table de travaux, redémarrage, arrêt propre | C | D1 | 3 |
| D5 | **Fait le 2026-12-01** pour le plafond : le forfait par téléphone existait ; s'ajoute le plafond de toute l'agence (`INSTA_PLAFOND_AGENCE`, par défaut le forfait inclus, lu dans `GET /usage`), vérifié avant chaque session. Reste `max_active_devices` de la clé | C | — | fait (sauf max_active_devices) |
| D6 | ~~La décorrélation de flotte~~ **Tranchée le 2026-12-02** : rien n'est imposé, on mesure d'abord, par niche (`decisions.md`, 3 bis). La disjonction des cibles d'abonnement est retirée des règles ; les jumelles le même jour étaient déjà exclues par le registre de dérivation. Reste à **mesurer** : journaliser chaque abonnement avec le pseudo lu (avec B12 et la lecture de texte T7), puis montrer dans le rapport de flotte la part commune entre deux comptes d'une niche et les débuts de session à moins de 25 min | C | B12 | 1 |
| D7 | **Incidents et quarantaine** : classification, compte perdu recyclé, état du compte lu avant chaque session | C+T | — | 2 à 3 |
| D8 | **Fait le 2026-12-01** : `insta flotte rapport [--jour] [--sans-reseau]` et `GET /flotte/rapport` : sessions faites et manquées (et pourquoi), minutes, publications, médias ratés ou restés sur le téléphone, captures d'échec, crédits du téléphone et de l'agence, abonnés et leur variation sur 24 h, alertes et résumé lisible. Page du site faite le 2026-12-02 (T1) | C | — | fait |
| D9 | **La règle des 48 heures** entre deux créations sur un même téléphone, et la file d'approvisionnement en comptes chauds | C | A4 | 2 |
| D10 | **Test d'acceptation du jalon D** : vingt comptes une journée sans dépassement de forfait ; un processus tué laisse un téléphone propre | C+T | tout ce qui précède | 1 semaine de calendrier |

### 2.4 Transverse et dettes

| # | Tâche | Qui | Bloqué par | Effort |
|---|---|---|---|---|
| T1 | ~~Le site~~ **Fait le 2026-12-02** : onglet **Flotte** (rapport du matin, organisateurs à lancer ou arrêter, affectations à ajouter, modifier, retirer) et onglet **Contenu** (stock de chaque compte, bibliothèque avec vignettes, légendes et publications, stats du suivi d'ALI) ; médias déposés à lister, déposer, retirer dans l'onglet Téléphones. Routes `GET /bibliotheque`, `GET /bibliotheque/vignette`, `GET /stats/comptes`, `GET /stats/publications`, `GET`, `POST` et `DELETE /appareils/{id}/medias`, commande `insta bibliotheque lister`. Vérifié dans le navigateur sur le bac à sable | C | — | fait |
| T2 | **Le PC Windows** : copier `captures/` et `donnees/` sur le Mac (89 tests sautés), confirmer la nouvelle empreinte du simulateur sous Windows | B | le PC | 0,5 |
| T3 | Un pseudo suivi d'un badge vérifié n'est pas toujours lu (sans danger, le profil ne s'ouvre pas) | C | captures du PC | 1 |
| T4 | Une pub capturée en plein défilement n'est pas reconnue sur cette capture-là | C | captures du PC | 1 |
| T5 | Remesurer le temps de lecture d'une capture des Reels sur le vrai corpus | C | captures du PC | 0,5 |
| T6 | La niche `campagne_americaine` attend des termes plus précis | B | — | — |
| T7 | Lecture de texte (C3) : seulement si un écran l'exige (« Following » du follow, B12) ; le reste se lit par couleurs et formes | C | B12 | 2 |
| T8 | Serveur de localisation (C10, modèle de vision) : seulement au premier écran inconnu en production | C | — | 3 |
| T9 | La documentation d'exploitation finale : installation, lancement d'une flotte, que faire sur incident | C | D | 1 |

---

## 3. Les décisions qui bloquent, par personne

**Baptiste**

1. Louer le VPS et le domaine (débloque A5, D1, et toute vraie journée sans le Mac).
2. Accord pour la première vraie publication (B8), et pour l'engagement public (B11).
3. Livrer la moulinette ffmpeg (B6).
4. Les trois copies orphelines dans la galerie du 1953 (B9).
5. Créer ou non l'automatisation ALI de changement de compte (D2).
6. Un compte de test où modifier le profil (A2).
7. Le PC Windows : `captures/`, `donnees/`, empreinte (T2).

**Le client** (`decisions.md` sections 4 et 5, `questions_associe.md` section 10)

1. **La bibliothèque de contenu** : médias, légendes, titres des stories à la une, pseudo, nom, bio,
   photo de profil (aujourd'hui interdite à J0 et programmée nulle part).
2. **En maintien, un reel et un carrousel neufs par modèle et par jour** : peut-il les fournir ?
3. **Qui crée les comptes**, et comment ils arrivent connectés.
4. **Un ou plusieurs comptes par téléphone**, et combien de téléphones.
5. **Le pays** : audience américaine, interface anglaise, heures et proxy au même pays ; et la
   contradiction audience française du J1 contre audience américaine (recommandation : tout aux
   États-Unis dès le premier jour).
6. **Le fournisseur de proxies.**
7. **Les stats pilotent-elles le choix du contenu ?** (décide de B10)
8. Les dix points ouverts sur la publication pendant le warmup.

---

## 4. Ordre proposé

1. **Tout de suite, sans rien attendre** (Claude) : A1, B1 (carrousel), B5 (chaîne de contenu avec un
   passe-plat à la place de la moulinette), D5, D6, D8, T1. Environ trois semaines de travail.
2. **Dès le VPS** : A5 (valider les corrections de novembre en vraie journée), puis faire tourner
   `avacamroll7` en continu sur le serveur.
3. **Dès un compte de test et ses valeurs** : A2, puis A7 (le jalon A sur un compte neuf).
4. **Dès l'accord de publier et la bibliothèque** : B8, B3, B4, B2, puis B14 (le jalon B).
5. **Dès l'accord d'engagement public** : B12, B13.
6. **Dès les décisions de parc** : D2, D3, D4, D7, D9, puis D10 (le jalon D).

Ordre de grandeur du code restant, hors attentes : **8 à 10 semaines à temps partiel**. Le calendrier
réel dépend surtout des points 1 à 4 de la section 3 ; à elles seules, les vraies journées des
jalons A, B et D demandent environ trois semaines de calendrier.
