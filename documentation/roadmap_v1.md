# Roadmap jusqu'à la V1 : la ligne directrice

Écrite le 2026-12-09, sur `main` au commit `bf826d5`. **C'est la liste de référence de ce qu'il reste à
faire.** Chaque tâche a un identifiant stable (A2, B8, R1…) ; quand une tâche est finie, on la coche ici
avec sa date et son commit, et on n'ouvre pas de liste parallèle. Les documents plus anciens restent des
archives datées : `etat_avancement_v1.md` (photographie du 2026-11-30 au 2026-12-02), `roadmap.md`
(le périmètre du client, versions V0 à V7), `roadmap_technique.md` (les chantiers d'octobre et de
novembre), `PASSATION.md` section 7 (le détail de ce qui a été fait).

Légende de la colonne « Qui » : **C** du code, faisable par Claude ; **T** un relevé ou un essai sur le
téléphone 1953 ; **B** une décision ou une action de Baptiste ; **Cl** le client. Les efforts sont des
jours de travail, à la louche.

---

## 1. Ce que veut dire « V1 terminée »

La V1 est livrée quand les trois tests d'acceptation passent, sur de vrais comptes et de vrais
téléphones, sans humain pendant les journées :

| Jalon | Test d'acceptation | Où on en est le 2026-12-19 |
|---|---|---|
| **A** | Un compte **neuf** joue J0 à J2 : navigation, consommation, pseudo, nom d'utilisateur, passage en compte pro. Journal relu, aucune action interdite, aucun dépassement de crédits | Navigation et consommation jouées en réel en novembre ; les actions de profil sont émises par le moteur mais pas jouées (A2) |
| **B** | Un compte joue J0 à J11 : engagement et publications compris. Les 28 publications sont vérifiées une à une à l'écran et dans le suivi d'ALI ; aucune source publiée deux fois | Stories, post et carrousel joués à blanc ; chaîne de contenu écrite ; **rien n'a jamais été publié** ; ni reel, ni épinglage, ni engagement public |
| **D** | Vingt comptes une journée en parallèle, rapport du matin au vert, aucun dépassement de forfait ; un processus tué laisse un téléphone propre | Organisateur d'un téléphone, plafond d'agence, quarantaine, rapport de flotte et site faits ; ni serveur, ni plusieurs comptes par téléphone |

Hors V1, par décision du périmètre (`roadmap.md`, V6) : le texte généré, les Insights, le régime au-delà
de mille abonnés, la création automatique de comptes (sauf décision contraire en A4).

Ce qui ne change pas en route : les consignes de `PASSATION.md` section 4 (jamais de follow ni d'action
publique sans accord, jamais de pub touchée, Instagram fermé après chaque interaction, 2217 et 1991
interdits, capture lue avant chaque geste manuel, conception validée par Baptiste avant le code).

---

## 2. Vue d'ensemble et chemin critique

```mermaid
flowchart TD
  P0["Phase 0 · Décisions<br/>Baptiste et client"]
  P1["Phase 1 · Sans attendre<br/>refactor, incidents, superviseur"]
  P2["Phase 2 · Serveur et première<br/>vraie journée"]
  P3["Phase 3 · Jalon A<br/>actions de profil, J0 à J2"]
  P4["Phase 4 · Publication réelle"]
  P5["Phase 5 · Engagement public<br/>puis jalon B"]
  P6["Phase 6 · Flotte<br/>puis jalon D"]
  P0 -->|"VPS"| P2
  P1 --> P2
  P0 -->|"compte de test, valeurs"| P3
  P2 --> P3
  P0 -->|"accord de publier, bibliothèque"| P4
  P2 --> P4
  P0 -->|"accord d'engagement"| P5
  P3 --> P5
  P4 --> P5
  P0 -->|"parc, comptes par téléphone"| P6
  P5 --> P6
```

**Le chemin critique passe par le serveur.** Sans lui, aucune vraie journée : ni la validation des
corrections de novembre et du refactor, ni la journée à blanc de la chaîne de contenu, ni les jalons.
Tout ce qui ne dépend de personne est en phase 1, pour avancer pendant que les décisions se prennent.

**Ce qui reste au 2026-12-19** (la phase 1 comptait 11 jours, faits sauf R6 ; D11 s'y est ajoutée) :

| Phase | Code (jours) | Calendrier en plus |
|---|---|---|
| 1. Sans attendre | ~3,5 (R6 avec les captures, D11 avec le 1953) | — |
| 2. Serveur et première journée | ~2 | 1 journée réelle |
| 3. Jalon A | ~5,5 | 3 jours (J0 à J2) |
| 4. Publication réelle | ~9 | quelques journées d'essai |
| 5. Engagement et jalon B | ~10 | 12 jours (J0 à J11) |
| 6. Flotte et jalon D | ~9 | 1 semaine |
| **Total** | **~38,5** | **~3 semaines de journées réelles** |

Les phases 3, 4 et 5 se recouvrent : le compte du jalon B peut commencer ses J0 à J2 pendant qu'on finit
la publication, puisque rien ne se publie avant J3.

---

## 3. Phase 0 : les décisions qui débloquent

À prendre au plus tôt ; chacune dit ce qu'elle débloque.

### Baptiste

| # | Décision | Débloque |
|---|---|---|
| DB1 | **Louer un VPS** Ubuntu 24.04 (~5 €/mois) et un domaine | Phase 2, donc tout le reste |
| DB2 | **Accord pour la première vraie publication** (une story, puis un post) | B8, puis B3 et B4 |
| DB3 | **Un compte de test** dont on a le droit de modifier le profil (pas `avacamroll7` sans accord) | A2 |
| DB4 | **Accord pour l'engagement public** : follow, repost, réaction à une story, like d'un commentaire | B12, B13 |
| DB7 | **Copier `donnees/` et `captures/`** depuis le PC Windows. `donnees/` porte l'état d'`avacamroll7`, absent du Mac ; `captures/` est à réunir avec celui du Mac (5 tests échouent, d'autres sont sautés) | A5, T2, R6, T3 à T5 |
| DB8 | **Les trois copies orphelines** de l'image de test dans la galerie du 1953 : les effacer par Photos ou non | B9 |
| DB9 | **Créer ou non l'automatisation ALI** `warmup_switch_account` (visible de toute l'agence) | D2, si plusieurs comptes par téléphone |
| DB12 | **Vérifier que le 1953 a Internet** : en ligne chez ALI le 2026-12-19, après avoir été hors ligne le 18 ; Instagram n'y chargeait rien le 11 | D11, B2, T12 |

### Le client

| # | Ce qu'il doit fournir ou trancher | Débloque |
|---|---|---|
| DC1 | **La bibliothèque de contenu** : médias et légendes par modèle et par type, au format `<dossier>/<modele>/<type>/<source>/` ; titres des stories à la une | B7, donc B8 en vrai, B3, B14 |
| DC2 | **Les valeurs de profil** par compte : pseudo, nom d'utilisateur, bio, catégorie du compte pro, et la photo de profil (interdite à J0, programmée nulle part) | A3, donc A7 |
| DC3 | **Qui crée les comptes**, et comment ils arrivent connectés sur le téléphone | A4, D9 |
| DC4 | **Un ou plusieurs comptes par téléphone**, et combien de téléphones | D2, D3 |
| DC5 | **Le pays et les proxies** : audience, interface, heures et sortie réseau au même pays (recommandation : tout aux États-Unis) | A6 |
| DC6 | **Les stats pilotent-elles le choix du contenu ?** | B10 |
| DC7 | En maintien, un reel et un carrousel neufs par modèle et par jour : peut-il les fournir ? Et les dix points ouverts sur la publication (`questions_associe.md` section 10) | B14, maintien |

---

## 4. Phase 1 : sans attendre (~11 jours, plus 4,5 selon les captures et le facultatif)

Rien ici ne demande de décision ni de téléphone. Ordre conseillé : R1 à R4 d'abord (petits, ils
réduisent le risque du reste), puis D7 et D5b, puis D4, puis le reste du refactor.

### Fin du refactor de conception (PASSATION 7.7)

Filet commun à chaque tâche : ruff, format, mypy et pytest verts ; l'essai du moteur en rejeu, graine
fixe, joue exactement la même chose qu'avant (`uv run python outils/essai_reel.py --rejeu --moteur
--graine 7 --plafond-credits 5000 --minutes 6`) ; l'empreinte du simulateur inchangée.

- [x] **R1. Constructeur d'`ExecutantReel`** (20 paramètres) · C · 1 j
  - Regrouper en une dataclass `Catalogues` et une petite dataclass de permissions (`publier`,
    `publication_a_blanc`, `partager_les_notes`, `note_a_blanc`, `musique_post`).
  - Mettre à jour les 23 constructions des tests, et les 3 du code et des outils.
  - Fini quand le constructeur prend au plus 8 paramètres et que le rejeu est identique.
  - **Fait le 2026-12-09** : `ExecutantReel(appareil, catalogues, *, permissions, main,
    dossier_echecs, attendre, horloge, stabilisation_s)`, 8 paramètres. `Permissions`
    (`action/reel/permissions.py`) sert aussi à `PosteAppareil` ; les `Catalogues` sont copiés,
    deux exécutants ne se les partagent jamais. Rejeu identique.
- [x] **R2. Branches de surface restantes** · C · 0,5 j
  - `action/reel/surfaces/reels.py` (4 branches) et `surfaces/signet.py` (2) testent encore la
    surface courante. Les inscrire dans la table `(nom, surface)` comme les autres.
  - Fini quand aucune surface ne teste plus `self._surface`.
  - **Fait le 2026-12-09** : les trois refus en plein écran (remonter, repasser, ouvrir un profil)
    sont dans la table de `PleinEcran` ; le retour depuis un profil a deux entrées,
    `("revenir_en_arriere", FIL)` et `None` ; l'enregistrement est coupé en fil, plein écran et
    Reels. Plus aucune surface ne teste la surface courante. Rejeu identique.
- [x] **R3. Les stats ALI en capacité** · C · 0,5 j
  - `interface/appareils.py` importe encore `PlateformeAli` pour le suivi Instagram. Même
    traitement que `consommation_agence` : une méthode du contrat `Plateforme`, implémentée par ALI
    et par le rejeu.
  - Fini quand `interface` n'importe plus rien de `transport.aliremote` hors de la fabrique.
  - **Fait le 2026-12-09** : `Plateforme.suivi_instagram()` rend un `SuiviComptes` (contrat
    dans `transport/suivi.py`) ; ALI l'implémente, le rejeu rend `None`. Les stats restent lues
    chez ALI quelle que soit `INSTA_PLATEFORME` (ce sont les chiffres de l'agence) : l'interface
    ouvre `aliremote` par la fabrique au lieu d'importer l'adaptateur. Le test d'architecture
    n'exempte plus l'interface : hors du transport, on n'importe que ses contrats.
- [x] **R4. Test de budget** dans `tests/test_architecture.py` · C · 0,5 j
  - Plafonds : lignes par classe, paramètres de constructeur, imports internes par module. Les
    dépassements actuels sont listés en dérogations datées, comme `EXCEPTIONS_DEPENDANCES`.
  - Fini quand un nouveau dépassement fait échouer la suite.
  - **Fait le 2026-12-09** : `test_le_budget_de_taille_est_tenu`, plafonds de 300 lignes par
    classe, 8 paramètres de constructeur, 15 modules internes importés. Dix dépassements
    d'aujourd'hui en dérogations datées, plafonnées à leur valeur du jour (cliquet) : grossir
    au-delà fait échouer la suite, une dérogation devenue inutile aussi.
- [x] **R5. Défauts relevés au graphe du 2026-12-06** · C · 2,5 j
  - `MoteurSession` (`session/moteur.py`, ~590 lignes, 20 méthodes) mêle l'interprétation de
    l'arbre de comportement et l'ordonnancement de ce qui s'intercale entre deux activités
    (publications, consultations, actions uniques). Extraire ce second rôle dans son module.
    **Fait le 2026-12-09** (`900baa5`) : `session/intercalaires.py`, `session/quotas.py`,
    `session/fil.py`. Le reste de R5 est à faire.
  - Statuts de session de `persistance/journees.py` (`PREVUE`, `EN_COURS`, `FAITE`, `MANQUEE`) en
    `StrEnum`, aux mêmes valeurs, pour ne rien changer aux journaux écrits.
  - Objets paramètres pour `placer_publications` et `affecter_compte` (9 paramètres), et pour les
    constructeurs de `FluxAli` (10) et `AppareilAli` (9).
  - Journalisation : `action/` appelle `structlog` directement (11 modules) au lieu de
    `configuration.journal` ; le journal du moteur s'appelle encore `simulation.moteur` (le garder
    comme alias si un outil le lit).
  - **Reste fait le 2026-12-09** : `StatutSession` (`StrEnum`, mêmes valeurs dans les journaux) ;
    `affecter_compte(contexte, affectation, remplacer)` reçoit une `Affectation` ;
    `placer_publications` reçoit un `PublicationsDuJour` (et `_construire` un contexte interne,
    4 paramètres au lieu de 9) ; `ReglagesCanaux` ramène `FluxAli` et `AppareilAli` à 6
    paramètres, leurs dérogations au budget sont retirées ; `action/` passe par
    `configuration.journal` ; le journal `simulation.moteur` n'existe plus (le moteur n'en a
    plus depuis `900baa5`, aucun outil ne le lisait). Empreinte et rejeu identiques. Le clone de la perception
    (`vignette_du_fichier` / `grille_du_fichier`) attend `captures/` (R6).
- [ ] **R6. Fonctions encore denses** · C · 1,5 j, **avec `captures/` complet seulement** (DB7)
  - `perception/ecran_post.py` `lire_ecran_post` (complexité 36), `transport/capacites.py` `_refus`
    (30), `perception/ecran_messages.py` `lire_ecran_messages` (24), contrôles de
    `scenario/chargeur.py`. Le clone `ecran_creation.vignette_du_fichier` /
    `ecran_post.grille_du_fichier`.
  - Pour la perception, le filet est le corpus de captures : sans lui, ne pas y toucher.
  - **En partie fait le 2026-12-09, sans `captures/`** : le recadrage de media recopié trois fois
    (`vignette_du_fichier`, `grille_du_fichier`, `_image_dans_case`) est dans
    `perception/media.py` (extraction mécanique de code identique, tests verts) ;
    `transport/capacites.py` `_refus` passe de 27 à 12 (un contrôle par primitive) ; les
    contrôles de `scenario/chargeur.py` partagent `_Verification.inconnus` et passent sous 13,
    sauf `_valider_publications` et `regles_depuis_donnees` (15). **Reste, avec `captures/`
    complet** : `lire_ecran_post` et `lire_ecran_messages`.
- [x] **R7. Typage des réponses de l'interface** · C · 3 j · *facultatif avant la V1*
  - Environ 165 `dict[str, Any]`, surtout dans `interface/appareils.py` et les bilans. Des modèles
    de réponse typés, sérialisés au bord, pour toute la couche d'un coup, OpenAPI régénéré.
  - **Fait le 2026-12-09, en `TypedDict`** : une cinquantaine de formes typées ; `dict[str, Any]`
    dans l'interface de 82 à 27 (restent les corps de requête, les `vers_dict()` d'autres paquets,
    le schéma OpenAPI). Aucune réponse ne change. L'OpenAPI n'est pas régénérée : il faudrait un
    modèle d'enveloppe générique autour de chaque route, un changement de contrat de l'API à
    décider à part. Détail : `documentation/refactor_conception_2026-12.md`, section 7.

### Robustesse de la flotte

- [x] **D7. Incidents et quarantaine** · C · 2,5 j
  - **Fait le 2026-12-10**, conception validée par Baptiste le même jour :
    `documentation/conception/incidents_quarantaine.md`. La définition d'un incident y figure
    (et dans `orchestration/incidents.py`) : un écran sans issue après le geste de retour, ou un
    compte en difficulté (quarantaine immédiate). Chaque `SessionInterrompue` porte une nature ;
    `SessionDuJour.fin` note comment chaque session s'est terminée ; registre
    `donnees/incidents/<compte>.json` ; 3 incidents de suite (`INSTA_INCIDENTS_AVANT_QUARANTAINE`)
    gèlent le compte ; `insta compte quarantaine lister|mettre|lever`, `GET /flotte/quarantaines`,
    `PUT` et `DELETE /comptes/{compte}/quarantaine` (opérateur) ; alerte au rapport de flotte.
    `tests/test_quarantaine.py`. Le site, onglet Flotte, montre le statut et la quarantaine de
    chaque compte, et permet de geler, lever et vérifier (2026-12-18). Reste : relever les
    écrans d'un compte en difficulté (rien ne lève encore la nature `compte`). À vérifier en A5 :
    le balayage depuis le bord gauche comme geste de retour.
  - Classer les fins de session : session normale, échecs répétés, écran inconnu, téléphone pas
    prêt, plafond atteint, compte en difficulté (déconnecté, bloqué, « Try again later », vérification
    demandée). Les signes de compte en difficulté sont à relever sur le téléphone quand ils
    apparaissent ; d'ici là, les écrans inconnus et les échecs répétés suffisent à déclencher.
  - Un compte en difficulté passe en **quarantaine** : plus de session tant qu'un humain ne l'a pas
    levée. Proposition, à valider avec Baptiste avant le code : `insta compte quarantaine lever
    <compte>`, sa route et un bouton dans l'onglet Flotte. Le rapport de flotte l'affiche en alerte.
  - Avant chaque session, l'organisateur lit l'état du compte (quarantaine, journée close).
  - Fini quand une session qui rencontre trois fois un écran inconnu met le compte en quarantaine,
    en simulation, et que le rapport le dit.
- [x] **D5b. `max_active_devices`** de la clé ALI · C · 0,5 j
  - Lire la limite de téléphones actifs en même temps ; l'organisateur et le superviseur attendent
    plutôt que de dépasser. Fini quand un lancement au-delà de la limite attend et se journalise.
  - **Sans objet, constaté le 2026-12-10** : `max_active_devices` est une notion d'iRemotech. ALI
    ne limite pas le nombre de téléphones actifs (doc `api/conventions`). Ses limites sont un débit
    de 20 appels/s par clé, déjà repris par `LimiteDebit` et `Retry-After`, le plafond de crédits
    (D5) et 10 flux d'images par clé, que les sessions n'ouvrent pas. À surveiller pendant D10 :
    à vingt téléphones, les `plateforme.limite_debit` du journal.
- [x] **D4. Le superviseur de flotte** · C · 3 j (le code ; le déploiement est en phase 6)
  - Un processus par téléphone, lancés et surveillés ensemble ; redémarrage après une chute ; arrêt
    propre (Instagram fermé, médias retirés, journée reprise au relancement).
  - S'appuie sur le pilote d'organisateurs existant (`interface/organisateurs.py`, processus fils ou
    systemd) plutôt que d'en écrire un second.
  - Fini quand, en rejeu, trois téléphones tournent, qu'un processus tué redémarre et reprend sa
    journée, et qu'un arrêt laisse chaque téléphone propre.
  - **Fait le 2026-12-10, recadré** : le superviseur existe déjà, c'est systemd
    (`deploiement/systemd/insta-organisateur@.service`, un organisateur par téléphone, arrêt par
    SIGINT qui ferme Instagram, relance après une chute). Il manquait le ménage après un arrêt
    brutal : `orchestration/menage.py`, appelé au lancement de chaque journée (Instagram fermé si
    une session est restée `en_cours`, sessions coupées et médias d'un jour passé rendus).
    `tests/test_menage.py` : trois téléphones, un seul tué, un seul remis en ordre, journées
    reprises et closes. Le pilote en processus fils (`PiloteProcessus`, sans systemd)
    ne relance pas un organisateur tombé : laissé ainsi, décision de Baptiste du 2026-12-18.

- [ ] **D11. La pastille « Statut du compte »** · C+T · ~2,5 j restants
  - Décision de Baptiste du 2026-12-11 : une fois par jour, à la fin d'une session tirée au hasard,
    lire la pastille d'Instagram ; orange ou rouge, le compte passe `flagge` et en quarantaine. Pas
    d'automatisation ALI. Détail et relevé commencé : `PASSATION.md` 7.9.
  - Déjà là : la route des statuts (`GET /flotte/statuts`, `7a6f636`), qui l'affichera.
  - **Bloquée** sur DB12 : il faut une capture de la page avant d'écrire le lecteur. Le 1953 semblait
    sans Internet le 2026-12-11.

---

## 5. Phase 2 : le serveur et la première vraie journée (~2 jours + 1 journée)

Dépend de DB1.

- [ ] **D1. Installer le serveur** · B puis C · 1 j
  - Suivre `exploitation/mode_distant.md` section 5 : `deploiement/installer_serveur.sh`, clé de
    déploiement GitHub, `deploiement/env.distant.exemple` rempli, passkeys inscrites sur le vrai
    domaine, organisateur en service (`--jours 0`, sans fin).
  - Fini quand le site répond en HTTPS sur le domaine et qu'une connexion par passkey marche.
- [ ] **A5. Première vraie journée d'`avacamroll7` sur le 1953** · C+T · 1 j + la journée
  - **Avant tout, DB7** : sans son état (`donnees/comptes/`), le compte repartirait avec une autre
    personnalité et sans historique.
  - Valide d'un coup les corrections du 16 au 20 novembre et tout le refactor (jamais joué sur un
    téléphone).
  - Après la journée, lire le journal et `donnees/echecs/` et vérifier (PASSATION 7.1) :
    1. aucun « pas en plein écran » ni « pas de barre d'onglets » en boucle après une recherche ;
    2. les likes en plein écran tombent sur le cœur, aucune feuille « Likes » ouverte ;
    3. aucune pub aimée, et les captures `*_publicite.jpg` sont toutes de vraies pubs ;
    4. dans le fil, aucune pub passée sans être reconnue ;
    5. le coût réel par session reste proche de l'estimation (~112 crédits par minute) ;
    6. le rapport du matin (`insta flotte rapport`) est cohérent avec le journal.
  - Chaque défaut trouvé devient une tâche ici, corrigée avant la journée suivante.
- [ ] **B5v. Journée à blanc de la chaîne de contenu** · C+T · la journée
  - `INSTA_PUBLICATION_A_BLANC=true`, une bibliothèque d'essai : dépôt le matin, publications jouées
    jusqu'au dernier écran sans « Share », retrait le soir, registre de dérivation à jour.
  - Fini quand le rapport du matin ne signale ni dépôt raté ni média resté sur le téléphone.

---

## 6. Phase 3 : le jalon A (~5 jours + 3 jours de calendrier)

Dépend de la phase 2, de DB3, DC2, DC3, DC5.

- [ ] **A2. Les actions de profil dans l'exécutant** · C+T · 4 à 6 j
  - Relever sur le compte de test, capture lue avant chaque geste : le profil, « Edit profile », les
    champs nom, nom d'utilisateur, bio ; le parcours « Switch to professional account » jusqu'au
    bout (catégorie, type de compte, écrans de suggestion à passer).
  - Perception : un lecteur d'écran par écran nouveau, dans `perception/`, testé sur les captures du
    relevé, comme `ecran_post.py`.
  - Exécutant : une surface `profil` étendue (ou `edition_profil`) qui joue `definir_pseudo`,
    `definir_nom_utilisateur`, `definir_bio`, `passer_en_compte_professionnel` ; saisie par
    `Texte` ; les valeurs viennent de l'affectation du compte (nouveau champ, rempli par A3).
  - Post-condition lue sur le profil après chaque action ; une action ratée est retentée le
    lendemain et journalisée (déjà prévu par le moteur depuis A1).
  - Fini quand les quatre actions sortent de `NON_SUPPORTEES` (`tests/test_couverture_executant.py`)
    et passent sur le compte de test.
- [ ] **A3. Les valeurs à saisir** · Cl puis C · 0,5 j
  - Porter les valeurs du client dans les affectations (`insta affectation ajouter`, champs de
    profil), validées (longueur, caractères permis par Instagram).
- [ ] **A4. Le premier login** · B, Cl · 0 si manuel
  - Pour le jalon A : comptes créés et connectés à la main sur le téléphone, puis affectés. Si le
    client veut l'automatiser, c'est un chantier à part (emails, inscription), hors de cette
    roadmap tant qu'il n'est pas décidé.
- [ ] **A6. Le réseau** · B, Cl
  - IP, opérateur et heure du téléphone d'accord avec le pays choisi (le 1953 sort en 4G roumaine
    réglé sur le Pacifique). Fini quand une sonde montre les trois cohérents.
- [ ] **A7. Test d'acceptation du jalon A** · C+T · 3 jours de calendrier
  - Un compte neuf, affecté, joue J0, J1 et J2 sur le serveur. Chaque soir : rapport de flotte au
    vert, journal relu, profil vérifié à l'écran.

---

## 7. Phase 4 : la publication réelle (~11 jours)

Dépend de la phase 2, de DB2 et de DC1 (une bibliothèque d'essai suffit pour B8).

- [ ] **B8. Première vraie publication** · B, C+T · 1 j
  - L'outil `outils/essai_publication.py` est toujours à blanc : lui ajouter une option `--publier`,
    qui exige une confirmation tapée (le nom du compte) avant de toucher « Share ».
    **Fait le 2026-12-10** : `--publier --compte <compte>`, confirmation au clavier dans un
    terminal seulement (un tube ou un agent est refusé), avant tout dépôt. Relevé de 30 s après
    le partage avant de fermer Instagram, pour ne pas couper l'envoi. Jamais lancé.
  - Sur accord explicite de Baptiste : une story, puis un post, sur le 1953. Relever l'écran d'après
    « Share » (envoi en cours, succès) ; vérifier à l'écran et dans `insta stats publications`.
- [ ] **B4. Post-conditions de publication** · C+T · 2 j
  - Aujourd'hui seul le retour au fil est vérifié. Vérifier que le post apparaît dans la grille du
    profil, la story dans l'anneau, la une sous la bio ; sinon la publication est « non confirmée »
    et le rapport l'affiche.
- [ ] **B3. Épinglage à la une (J8)** · C+T · 2 j · dépend de DC1 (titres)
  - Après la story, l'ajouter à une story à la une sous le titre fourni (nouvelle une ou une
    existante). Le moteur l'annonce déjà (« epinglee a la une ») ; l'exécutant l'ignore.
- [ ] **B2. Le reel** · C+T · 3 j
  - Vidéo de test neutre fabriquée le 2026-12-18 (DB5) :
    `captures/releve_publication/medias/neutre_reel.mp4`, un dégradé muet de 8 s en 1080 x 1920,
    hors dépôt. Le relevé attend le téléphone.
  - Relever le parcours REEL (choix de la vidéo, couverture, musique, légende) jusqu'au dernier écran
    sans publier ; perception, exécutant ; essai à blanc ; `publier_reel` sort de `NON_SUPPORTEES`.
- [x] **B6. La moulinette ffmpeg** · C
  - **Codée et essayée en local le 2026-12-19**, recette validée par Baptiste le même jour (rognage de
    1 à 3 %, luminosité, contraste et couleurs à ±3 %, qualité variable, métadonnées retirées ; ni
    miroir, ni changement de vitesse). `contenu/moulinette.py` porte la recette et le tirage,
    `contenu/variantes.py` le traitement : photos par Pillow (orientation et couleurs d'iPhone
    comprises), vidéos par ffmpeg avec `typed-ffmpeg-v6`. `MoulinetteMinimale` est supprimée.
  - Une source refusée est rendue au registre et la suivante est prise. Refusés : vidéo HDR et photo
    HEIC, à faire exporter en SDR et en JPEG par le client.
  - Essai : `uv run python outils/simulation_moulinette.py`. Neuf comptes de J0 à J11, 252
    publications sur 252, tous les contrôles passent, 38 s sur le Mac.
  - À voir ailleurs : le dépôt chez ALI (B5v), l'écran du reel (B2), la vitesse sur le VPS
    (A5 ; repli : `preset="veryfast"`).
- [ ] **B10. Les stats dans les relevés** · C · 1 à 2 j · dépend de DC6
  - Brancher le suivi d'ALI sur les relevés du registre (vues, likes, commentaires par
    publication), que la simulation laisse vides. Nécessaire seulement si les stats pilotent le
    contenu.
- [ ] **B9. La galerie propre** · B · 0,5 j
  - Effacer les trois copies orphelines si Baptiste le décide ; vérifier après B5v que le retrait
    par l'API ne laisse rien.

---

## 8. Phase 5 : l'engagement public, puis le jalon B (~10 jours + 12 jours de calendrier)

Dépend de DB4, puis des phases 3 et 4.

- [ ] **T7. Lecture de texte** · C · 2 j
  - Seulement pour les écrans qui l'exigent : le pseudo du profil ouvert (identité de la personne
    suivie, D6) et le bouton « Following » (post-condition du follow). Tesseract sur le serveur ; le
    reste continue à se lire par couleurs et formes.
- [ ] **B12. `suivre_compte`** · C+T · 3 j
  - Tap sur « Follow » depuis un profil que le moteur a choisi d'ouvrir ; post-condition
    « Following » lue, puis relue une seconde plus tard (un retour silencieux à « Follow » signale une
    limitation) ; trois échecs : le compte part en quarantaine (D7).
  - Chaque abonnement journalisé avec le pseudo lu.
- [ ] **B13. Repost, réaction à une story, like d'un commentaire** · C+T · 4 j
  - `republier_contenu` (bouton Repost, deux par jour au plus), `reagir_story`, `aimer_commentaire` ;
    relevé, perception, exécutant, post-condition, chacun sort de `NON_SUPPORTEES`.
- [ ] **D6m. Mesure des abonnements communs** · C · 1 j
  - Décision du 2026-12-02 : rien n'est imposé, on mesure. Le rapport de flotte montre, par niche, la
    plus grande part d'abonnements communs entre deux comptes, et les débuts de session à moins de
    25 minutes. Une règle ne s'ajoute que si la mesure montre une forte ressemblance.
  - **Les débuts de session, faits le 2026-12-18** : `interface/operations/ressemblance.py`, clé
    `sessions_proches` du rapport, jamais une alerte. **Reste la part d'abonnements communs**, qui
    attend B12 : aucun abonnement n'est encore joué ni journalisé.
- [ ] **B14. Test d'acceptation du jalon B** · C+T · 12 jours de calendrier
  - Un compte joue J0 à J11 sur le serveur. Chaque jour : rapport au vert ; chaque publication
    vérifiée à l'écran et dans le suivi d'ALI ; aucune source publiée deux fois (registre).

---

## 9. Phase 6 : la flotte, puis le jalon D (~9 jours + 1 semaine)

Dépend de DC4 et DB9 (si plusieurs comptes par téléphone), de D3 et de la phase 5.

- [ ] **D3. Le parc** · B, Cl
  - Combien d'iPhones (20 comptes = 7 à 10 téléphones à 2 ou 3 comptes, ou 20 seuls), loués chez ALI
    (49 $ par mois chacun) ; forfait de crédits correspondant.
- [ ] **D2. Plusieurs comptes par téléphone** · C+T · 4 à 6 j · si DC4 le demande
  - Relire `conception/changement_de_compte.md`. Automatisation ALI `warmup_switch_account` (DB9) ;
    écrire `PosteAppareil.preparer_compte` (`orchestration/poste.py`, vide aujourd'hui) ; lever le
    refus d'`insta organiser` sur un téléphone à plusieurs comptes après une sonde ; jamais deux
    comptes du même téléphone en même temps ; forfait partagé.
- [ ] **D9. La règle des 48 heures** · C · 2 j · dépend de DC3
  - Jamais deux créations sur un même téléphone à moins de 48 heures ; file des comptes chauds à
    affecter.
- [ ] **D4d. Déployer le superviseur** sur le serveur · C · 1 j
  - Le superviseur de la phase 1 en service, un organisateur par téléphone, relance automatique.
- [ ] **T9. Documentation d'exploitation finale** · C · 1 j
  - Installer, lancer une flotte, lire le rapport du matin, que faire sur chaque type d'incident,
    lever une quarantaine.
  - **Première version le 2026-12-18** : `exploitation/guide_flotte.md`. À corriger après A5, puis
    après D10, avant de cocher.
- [ ] **D10. Test d'acceptation du jalon D** · C+T · 1 semaine de calendrier
  - Vingt comptes une journée : rapport du matin au vert, aucun dépassement de forfait (téléphone et
    agence) ; un processus tué volontairement laisse un téléphone propre et reprend.

---

## 10. Dettes à traiter en route

| # | Dette | Qui | Quand |
|---|---|---|---|
| T2 | Copier `captures/` et `donnees/` du PC Windows ; confirmer l'empreinte du simulateur sous Windows | B | dès que possible (DB7) |
| T3 | Un pseudo suivi d'un badge vérifié n'est pas toujours lu (sans danger) | C | avec `captures/` |
| T4 | Une pub capturée en plein défilement n'est pas reconnue sur cette capture-là | C | avec `captures/`, avant A5 si possible |
| T5 | Remesurer le temps de lecture d'une capture des Reels sur le vrai corpus | C | avec `captures/` |
| T8 | Serveur de localisation (modèle de vision) | C | seulement au premier écran inconnu en production |
| T12 | AssistiveTouch retrouvé à sa forme, et Instagram fermé par sa carte quand `app_close` la manque (corrigés le 2026-12-11) : vérifiés sur captures et en rejeu, à voir en réel | T | premier passage sur le 1953 |
| T13 | [x] **Le registre de dérivation ne supportait pas plusieurs organisateurs à la fois.** **Fait le 2026-12-19**, conception validée par Baptiste : verrou entre processus (`configuration/verrou.py`) et relecture du JSON à chaque changement ; choisir et réserver une source se font d'un seul tenant, la transformation hors du verrou. `tests/test_registre_partage.py` lance huit vrais processus. Passer à SQLite vers 20 000 entrées : tout le fichier est réécrit à chaque changement (70 ms à 5 000 entrées, 0,75 s à 50 000). Une seule machine | C | fait |
| T14 | `donnees/medias/` garde toutes les variantes : environ 22 Mo par compte sur un warmup d'essai, bien plus avec un reel par jour. À vider une fois la journée close | C | avant D10 |
| T10 | Le centre de notifications d'iOS ouvert une fois à la sortie d'un carrousel (capture 78) : cause inconnue | C+T | si ça se reproduit |
| T11 | Garder le graphe à jour (`graphify . --update`) après chaque chantier, s'il sert | C | en continu |

---

## 11. Risques, par ordre de gravité

1. **Le serveur tarde.** Tout ce qui est réel attend ; seule la phase 1 avance. Parade : la phase 1
   est dimensionnée pour occuper ce temps.
2. **Le refactor n'a jamais tourné sur un téléphone.** Il est vérifié en rejeu et par les tests, pas
   en réel. Parade : A5 avant tout nouveau chantier réel, et rien d'autre ce jour-là.
3. **Instagram limite ou bloque un compte** pendant B14 ou D10. Parade : D7 (quarantaine), un compte
   de réserve, et la lecture du journal chaque soir.
4. **La bibliothèque du client arrive tard ou incomplète.** Le jalon B ne peut pas se valider sans
   elle. Parade : B8 et B5v se font avec une bibliothèque d'essai.
5. **Un écran change** (mise à jour d'Instagram). Parade : les captures d'échec gardées, T8 en
   dernier recours.

---

## 12. Comment tenir cette roadmap

- Une tâche finie : cocher sa case, ajouter la date et le commit, et une ligne en `PASSATION.md`
  section 7 si elle change ce qu'un repreneur doit savoir.
- Une tâche nouvelle : lui donner un identifiant dans la phase où elle bloque, jamais une liste à
  part.
- Une décision prise (phase 0) : la noter dans `decisions.md` et retirer sa ligne d'ici.
- Les efforts se réévaluent à la fin de chaque phase.
