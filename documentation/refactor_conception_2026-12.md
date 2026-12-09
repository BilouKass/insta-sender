# Refactor de conception, du 5 au 9 décembre 2026

Ce document récapitule le refactor de conception mené du 2026-12-05 au 2026-12-09 : pourquoi,
comment, ce qui a changé de place, ce qui a été décidé en route, et ce qui reste. Le détail
technique de chaque étape vit dans les messages de commit, dans `PASSATION.md` (section 7.7) et
dans `documentation/roadmap_v1.md` (tâches R1 à R7).

## 1. En bref

- **But** : un code modulaire, à couplage faible, qu'un relecteur indépendant ne puisse critiquer
  que sur des choix de conception assumés.
- **Point de départ** : l'audit de conception du 2026-11-30, relancé le 2026-12-05, puis une
  analyse au graphe de dépendances (graphify) le 2026-12-06 et le 2026-12-09.
- **Résultat** : 14 commits de refactor sur `main` (plus deux de roadmap, d'une autre session), environ 77 fichiers de production touchés. Aucune
  régression de comportement mesurable : l'empreinte du simulateur est identique au bit près
  à chaque étape, et l'essai du moteur en rejeu (graine 7) joue les mêmes 90 actions pour les
  mêmes 558 crédits.
- **Ce qui n'a pas été vérifié** : rien de ce refactor n'a tourné sur un vrai téléphone. La
  validation réelle sur le 1953 reste à faire (PASSATION 7.1, roadmap phase 2).

## 2. Méthode

### 2.1 Les filets de sécurité

Chaque étape a été vérifiée par les mêmes moyens, avant d'être commitée :

| Filet | Ce qu'il garantit |
|---|---|
| `tests/test_empreinte_simulation.py` | Les journées simulées sont identiques au bit près : pas un tirage aléatoire n'a bougé. C'est le filet de caractérisation des refactors du moteur. |
| `uv run python outils/essai_reel.py --rejeu --moteur --graine 7 --plafond-credits 5000 --minutes 6` | Le moteur et l'exécutant réel, sur le téléphone de rejeu : 90 actions, 86 faites, 4 échouées, 558 crédits, avant comme après. |
| `pytest -m "not appareil"` | 1 225 tests verts au départ, 1 235 à l'arrivée (tests ajoutés en route). |
| `mypy --strict` sur le noyau | 110 fichiers vérifiés au départ, 165 à l'arrivée (voir 4.9). |
| `ruff` (lint et format) | Propre à chaque commit. |

Cinq tests de `tests/test_ecran_reels.py` échouent sur le Mac depuis le début : le dossier
`captures/` y est partiel (il manque les essais des 11 et 12 novembre). Ils échouent de la même
façon sur `660e4fb`, avant tout changement ; ce n'est pas une régression.

### 2.2 L'analyse au graphe

`graphify` construit un graphe de connaissance du code (7 300 nœuds environ, 285 communautés).
Il a servi à trouver :

- les **nœuds ponts** (forte centralité d'intermédiarité) : `interface/operations/organisation.py`
  était le premier, signe qu'il mélangeait composition et adaptateurs ;
- les **nœuds dieux** (les plus connectés) : `ReglesWarmup`, 331 liens ;
- les **modules éclatés** sur beaucoup de communautés : `session/moteur.py` sur 11, signe de
  plusieurs responsabilités ;
- les **communautés qui mêlent des paquets** : l'interface collée aux modèles du transport.

Chaque signal du graphe a été vérifié dans le code avant d'être retenu. Le graphe ne voit ni le
comportement à l'exécution ni la qualité des tests.

## 3. Chronologie

| Commit | Date | Étape |
|---|---|---|
| `660e4fb` | 05/12 | Contrats de transport complétés, `ExecutantReel` en paquet, paquet `session`, `DemandeAction` typée, validateurs découpés |
| `b07e43a` | 06/12 | Composition : poste et horloges dans `orchestration`, chaîne de contenu typée |
| `188f140` | 06/12 | Documentation à jour, `except Exception` réservés aux frontières |
| `860c45b` | 06/12 | Moteur de session : dépendances injectées, résultat typé, contrôles découpés ; mypy élargi |
| `bf826d5` | 06/12 | Téléphones : une seule implémentation pour la ligne de commande et l'API |
| `900baa5` | 09/12 | Moteur : ordonnancement, fil et quotas sortis du moteur |
| `86c419f` | 09/12 | R1 : `ExecutantReel`, 8 paramètres au lieu de 20 |
| `330081d` | 09/12 | R2 : dernières branches par surface dans la table d'actions |
| `363c110` | 09/12 | R3 : le suivi Instagram, capacité du contrat `Plateforme` |
| `833e1f1` | 09/12 | R4 : test de budget de taille |
| `54d97ea` | 09/12 | R5 : statuts typés, objets paramètres, journalisation d'`action/` |
| `0abec83` | 09/12 | R6, en partie : recadrage de média factorisé, refus et contrôles allégés |
| (ce commit) | 09/12 | R7 : réponses de l'interface typées ; ce récapitulatif |

`7fef5cc` et `e91d759` (roadmap V1) viennent d'une autre session, menée en parallèle.

## 4. Ce qui a changé, par thème

### 4.1 Les contrats du transport

- `Plateforme.fermer()` et `Appareil.consommation_agence()` font partie des contrats
  (`transport/appareil.py`) ; les `getattr(…, "fermer")` qui les contournaient ont disparu.
- `Plateforme.suivi_instagram()` rend un `SuiviComptes` (`transport/suivi.py`, avec
  `CompteSuivi` et `PublicationSuivie`). ALI l'implémente, le rejeu rend `None`.
- L'adaptateur ALI traduit lui-même, à sa frontière, une réponse mal formée en
  `ErreurPlateforme` (`client.reponse_lisible`, code `reponse_illisible`).
- **Défaut corrigé** : une coupure réseau pendant le dépôt d'un média vers le stockage d'ALI
  sortait en `httpx.ConnectError` brute ; elle devient `PlateformeInjoignable`, comme tous les
  autres appels.
- `ReglagesCanaux` (`transport/aliremote/flux.py`) regroupe temps réel, images par seconde,
  connexion WebSocket, horloge et délais : `FluxAli` et `AppareilAli` passent de 10 et 9
  paramètres à 6.

### 4.2 L'exécutant réel (`action/reel/`)

`action/reel.py` (un fichier, une classe) est devenu un paquet :

| Module | Rôle |
|---|---|
| `executant.py` | La façade `ExecutantReel` : compose les objets, tient la table des actions `(nom, surface)` |
| `pilote.py` | La seule porte vers l'appareil : capturer, jouer un geste, le vérifier ; refuse les zones interdites |
| `regard.py` | Lire une capture avec les catalogues |
| `navigation.py` | Surface courante, pile, onglets, retours, rétablissements |
| `suivi.py` | Garde-fous de la session, captures des échecs |
| `catalogues.py` | Le jeu de catalogues d'un modèle de téléphone |
| `permissions.py` | `Permissions` : publier, publication à blanc, musique du post, partage et note à blanc |
| `surfaces/` | Une classe par surface (Reels, plein écran, profil, fil, signet, recherche, messages, application, publication), chacune avec sa table d'actions |

- Les 27 `if self._main is None` sont devenus des aides du pilote, au geste identique au pixel.
- Plus aucune surface ne teste la surface courante : le refus en plein écran, le retour depuis
  le fil et l'enregistrement par surface sont des entrées de la table (R2).
- Constructeur : `ExecutantReel(appareil, catalogues, *, permissions, main, dossier_echecs,
  attendre, horloge, stabilisation_s)`, 8 paramètres au lieu de 20 (R1). Les `Catalogues`
  sont copiés : deux exécutants ne se les partagent jamais.
- `DemandeAction` porte `vitesse` et `rang` en champs typés ; les lectures par expression
  régulière du champ `detail` sont supprimées.

### 4.3 La session (`session/`)

Le moteur et le parcours d'une journée sont sortis de `simulation` : les vraies journées s'en
servent aussi. `orchestration` ne dépend plus de `simulation`.

| Module | Rôle |
|---|---|
| `moteur.py` | `MoteurSession` : interprétation de l'arbre de comportement, rien d'autre |
| `fil.py` | `FilSession` : heure, activité en cours et journal partagés ; vocabulaire du journal (`Issue`, `Evenement`) |
| `intercalaires.py` | Publications, consultation des stats et actions uniques, émises entre deux activités |
| `quotas.py` | `CompteurQuotas` : quotas et délais du compte |
| `perception_simulee.py` | `PerceptionSimulee` |
| `parcours.py` | La journée d'un compte ; choisit l'exécutant et la perception |

- **Inversion des dépendances** : le moteur exige son `Executant` et sa `Perception` ; il
  n'importe plus aucune implémentation concrète.
- `derouler` rend un `ResultatSession` figé au lieu de six listes publiques lues après coup.
- `_executer` et `_emettre` sont découpées (contrôles dans l'ordre des tirages, durées,
  répétitions) : aucune fonction du moteur au-dessus d'une complexité de 10.
- `MoteurSession` passe de 627 lignes, 27 méthodes et 27 attributs à 464, 20 et 17.

### 4.4 La composition et l'orchestration

- `interface/operations/organisation.py` ne fait plus que valider, composer et rendre le
  bilan : 270 lignes au lieu de 463, 16 modules internes importés au lieu de 27.
- `orchestration/poste.py` : `PosteAppareil`, le vrai téléphone, qui reçoit un `Permissions`.
- `orchestration/horloges.py` : horloges réelle, accélérée et simulée.
- `ContenuDuJour` remplace deux champs optionnels qui n'avaient de sens qu'ensemble ;
  `contenu_du_jour(parametres, regles)` remplace un `dict` étalé dans `replace(…, **…)`.

### 4.5 L'interface

- **Une seule implémentation des téléphones** : la ligne de commande avait ses propres
  fonctions, copies des méthodes de `RegistreAppareils`. Elle ouvre désormais un registre le
  temps d'une commande (`registre_ponctuel`). Ses commandes `appareil` et `appareil media`
  n'avaient aucun test ; elles en ont sept, sur le rejeu.
- L'interface n'importe plus aucun adaptateur : elle choisit une plateforme par son nom, par la
  fabrique (`transport.fabrique`). Les stats restent lues chez ALI quelle que soit
  `INSTA_PLATEFORME` : ce sont les chiffres de l'agence, pas d'un téléphone.
- `affecter_compte(contexte, affectation, remplacer)` reçoit une `Affectation` au lieu de ses
  sept champs.

### 4.6 Les erreurs

- De 25 `except Exception` à 17, tous à une frontière : boucle d'un fil, réponse HTTP,
  nettoyage au mieux, session de l'organisateur. Chacun est listé avec sa raison dans
  `tests/test_architecture.py` ; un nouveau fait échouer la suite.
- Les appelants n'attrapent plus que `ErreurPlateforme` (plus `OSError` pour un fichier à
  déposer) ; l'édition des règles n'attrape plus que `YAMLError`.
- L'échec d'une session dans l'organisateur garde sa trace complète au journal (`exc_info`).

### 4.7 Les types

| Avant | Après |
|---|---|
| `detail` de `DemandeAction` relu par expression régulière | champs `vitesse`, `rang` |
| `source` et `publicateur` optionnels séparément | `ContenuDuJour` |
| cinq booléens de permission | `Permissions` |
| statuts `"prevue"`, `"en_cours"`, `"faite"`, `"manquee"` | `StatutSession` (`StrEnum`, mêmes valeurs dans les journaux) |
| `placer_publications(…)` à 9 paramètres | `PublicationsDuJour` |
| réglages des canaux un par un | `ReglagesCanaux` |
| six listes publiques du moteur | `ResultatSession` |

### 4.8 La perception et le scénario (R6, sans captures)

- Le recadrage d'un média, recopié trois fois, est dans `perception/media.py`.
- `transport/capacites.py` `_refus` : un contrôle par primitive, complexité 27 → 12.
- `scenario/chargeur.py` : `valider_semantique` (complexité 90) découpée en six contrôles, qui
  partagent `_Verification.inconnus` ; tous sous 13, sauf deux à 15.

### 4.9 Les garde-fous automatiques

| Test (`tests/test_architecture.py`) | Ce qu'il interdit |
|---|---|
| Matrice des couches | Un import qui remonte les couches (mise à jour avec `session`) |
| `test_hors_du_transport_on_n_importe_que_ses_contrats` | Un adaptateur importé hors du transport ; l'interface n'en est plus exemptée |
| `test_except_exception_seulement_aux_frontieres` | Un `except Exception` hors des 17 frontières listées |
| `test_le_budget_de_taille_est_tenu` | Une classe de plus de 300 lignes, un constructeur de plus de 8 paramètres, un module de plus de 15 imports internes, hors dérogations datées |

Le budget fonctionne en cliquet : chaque dépassement actuel est une dérogation plafonnée à sa
valeur du jour. Grossir au-delà fait échouer la suite ; une dérogation devenue inutile aussi.
Il a servi deux fois dès sa création : il a exigé le retrait des dérogations de `FluxAli` et
`AppareilAli`, et bloqué la façade de l'exécutant quand elle a pris un import de plus.

mypy vérifie désormais aussi `action/`, toute la `perception/`, `acces/` et `outils/`, qui
étaient hors de son périmètre. Les sept erreurs trouvées dans `outils/` sont corrigées.

## 5. Chiffres, avant et après

| Mesure | 05/12 | 09/12 |
|---|---|---|
| Constructeur d'`ExecutantReel` | 21 paramètres | 8 |
| `MoteurSession` | 627 lignes, 27 méthodes | 464 lignes, 20 méthodes |
| Complexité de `_emettre` / `_executer` | 26 / 22 | sous 10 |
| `interface/operations/organisation.py` | 463 lignes, 27 imports | 270 lignes, 16 imports |
| `except Exception` | 25 | 17, tous justifiés |
| Fichiers vérifiés par mypy | 110 | 165 |
| Tests (hors téléphone) | 1 225 | 1 235 |
| Cycles d'imports | 0 | 0 |

## 6. Écarts assumés par rapport au plan

- **Le `contexte` du moteur reste un `dict`** : c'est l'espace de variables du langage des
  règles, dont les clés viennent du YAML et sont vérifiées au chargement. Une dataclass y
  ajouterait une copie à chaque garde évaluée.
- **Pas de fabrique commune pour les outils d'essai** : chacun enveloppe l'appareil à sa façon
  (`AppareilEnregistre`, `CapturesGardees`).
- **Les stats lues chez ALI, pas sur la plateforme configurée** : ce sont les chiffres de
  l'agence. Le suivi est bien une capacité du contrat, mais l'interface ouvre `aliremote` par
  son nom.
- **La façade `action/reel/executant.py` garde 23 imports internes** : elle compose toutes les
  surfaces ; regrouper ses imports pour passer sous la mesure n'aurait été qu'une ruse.
- **R7 en `TypedDict` plutôt qu'en modèles pydantic** : voir 7.

## 7. R7 : les réponses de l'interface typées

**Ce qui a été fait.** Les formes JSON que l'interface rend (ligne de commande et API) sont
décrites par des `TypedDict`, une cinquantaine, définis dans le module qui les produit :

| Module | Formes typées |
|---|---|
| `interface/appareils.py` | `DescriptionTelephone`, `EtatPlateforme`, `EtatTelephone`, `CapacitesDecrites`, `ConsommationDecrite`, `AccuseDecrit`, `MediaDepose`, `DepotMedia`, `MediaRetire`, `MainPrise`, `MainRendue`, `SessionServeur`, `FluxPartage`, `PublicationsSuivies` |
| `interface/operations/erreurs.py` | `Enveloppe` (`{ok, donnees, erreurs}`), `ErreurRendue`, `ChampFautif`, `DonneesPlateforme` |
| `interface/operations/flotte.py` | `RapportFlotte`, `LigneFlotte`, `SessionsJour`, `MediaJour`, `CreditsTelephone`, `CreditsAgence`, `SuiviDuCompte` |
| `interface/operations/organisation.py` | `OrganisationRendue`, `BilanJour`, `JourneeRendue`, `SessionRendue` |
| `interface/operations/contenu.py` | `BibliothequeRendue`, `ModeleRendu`, `TypeRendu`, `SourceRendue`, `PublicationSource`, `StockCompte` |
| `interface/operations/regles.py` | `ReglesLues`, `SchemaRegles`, `SchemaEcrit` |
| `interface/travaux.py` | `TravailResume`, `TravailDecrit` |
| autres | `OrganisateurDecrit`, `InvitationRendue`, `DefiSsh`, `TicketImage`, `EtatOutil`, `OrganisateurTelephone`, `ArretServeur`, `SchemaOpenApi` |

- `dict[str, Any]` dans l'interface : de 82 à 27. Ceux qui restent sont légitimes : corps de
  requête, sorties `vers_dict()` d'autres paquets (comptes, affectations, utilisateurs),
  schéma OpenAPI de FastAPI, données YAML.
- **Aucune réponse ne change** : un `TypedDict` est un `dict` à l'exécution ; mêmes clés, mêmes
  valeurs, même ordre. Un seul `cast` reste dans l'interface, justifié en commentaire
  (`Travail.vers_dict`, un résumé plus deux clés facultatives).
- Le travail a été mené par trois agents en parallèle, sur trois groupes de fichiers disjoints,
  avec une convention commune ; leurs rendus ont été relus et raccordés : les annotations
  d'attente (`Mapping[str, Any]`, trois `cast`) entre leurs fichiers ont été remplacées par les
  types précis, deux homonymes renommés, et la recopie clé par clé d'une ligne du rapport de
  flotte remplacée par une fonction qui écrit directement dans la ligne.

**Écart avec la roadmap.** Elle prévoyait des modèles pydantic et une OpenAPI régénérée. Les
routes rendent toutes leurs réponses dans l'enveloppe `{ok, donnees, erreurs}`, construite à la
main par `repondre` : régénérer l'OpenAPI demanderait de réécrire chaque route autour d'un
modèle d'enveloppe générique, c'est-à-dire de changer le contrat de l'API, que la page web
consomme. Les `TypedDict` donnent le typage statique sans rien changer à l'exécution. Une
OpenAPI typée reste possible ensuite, route par route, sur cette base.

## 8. Ce qui reste

- **R6, avec `captures/` complet** : `lire_ecran_post` et `lire_ecran_messages`. Sans le corpus
  de captures réelles, leurs tests sont sautés et une régression passerait inaperçue.
- **Une OpenAPI typée** (suite de R7) : un modèle d'enveloppe générique par route, si l'on
  décide de changer le contrat de l'API.
- **`ReglesWarmup` transmis partout** (331 liens) : passer la section utile plutôt que tout le
  fichier de règles, fonction par fonction.
- **Les grosses classes en dérogation** : `Publication` (569 lignes, à couper par genre),
  `MoteurSession`, `RegistreAppareils`, `AppareilAli`, `Navigation`.
- **Valider en réel** sur le 1953 : tout ce refactor n'a été vérifié qu'en rejeu et par les
  tests.
- Un détail de forme : le message du commit `0abec83` contient un accent, contre la consigne
  des messages sans accents ; il n'a pas été réécrit, puisque `--amend` est exclu.
