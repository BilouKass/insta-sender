# V0 et le premier contact

Spécification validée le 2026-10-01, le jour de l'ouverture de l'accès GeeLark, plan Base. Elle couvre
le chemin entre « j'ai un accès » et « un téléphone exécute un parcours de navigation piloté par le
graphe d'écrans, chaque écran confirmé, puis s'éteint avec ses minutes comptées ». Ce n'est pas encore
le jalon A, J0 à J2 réels : c'est ce qui le rend possible sans réécriture.

Elle suppose lus `architecture.md`, `boucle_perception.md`, `specifications.md` section 2 pour les
contrats, et `plateforme_geelark.md` pour les faits vérifiés sur l'API.

---

## 1. Ce qui existe et ce qui manque

| Couche | État au 2026-10-02 |
|---|---|
| Scénario, comportement, simulation, contenu, état persistant | écrits |
| Graphe d'écrans, pile, procédure d'échappement | écrits le 2026-09-27, `perception/ecrans.py` |
| **Phase 1 : configuration, client API, appareil, lien ADB, baux, balayage, connexion, ligne de commande** | **écrite le 2026-10-01, revue et corrigée le 2026-10-02**, voir la fin de la phase 1 |
| Contrats `PiloteTactile`, `Capteur`, `reconnaitre`, `Action` | spécifiés, pas écrits |
| Sonde | `outils/sonde_appareil.sh` interroge, rien ne dépouille : phase 2. Une première sonde a été jouée et dépouillée à la main le 2026-10-03, `mesures/sonde_2026-10-03.md` |
| `geste/`, `action/`, `orchestration/` | absents : phases 3 et 4 |
| Capteurs, classificateur, catalogue de sélecteurs, corpus de dumps | absents : phase 3 |
| Faux Instagram pour tester l'exécuteur hors ligne | absent : phase 4 |

Le 2026-10-03, la séquence de la phase 1 a touché un vrai téléphone pour la première fois, jouée
par un script de sonde sur l'API brute. Elle a démenti deux hypothèses du client : `/phone/stop`
répond sans `successDetails`, et un second `/phone/start` sur un téléphone allumé est un succès,
pas 43009. La première avait été corrigée le jour même, juste avant l'essai, par un repli qui lit les réussites en
complément des échecs ; la seconde ne casse rien. Le premier `insta telephone cycle` réel, par le
code de la phase 1 lui-même, est la validation qui reste.

---

## 2. Décisions prises le 2026-10-01

| Sujet | Décision | Pourquoi |
|---|---|---|
| Version d'Android et région | **Android 15, États-Unis** | La région US n'existe qu'en 15. L'architecture recommande une identité américaine partout, proxy et fuseau compris. Le root couvre 12 à 16, le masquage d'accessibilité couvre 15. Si le profil 15 refuse l'ADB, repli temporaire sur 13 à Singapour pour V0 |
| Premier login Instagram | **la tâche GeeLark `instagramLogin`**, derrière une interface `ConnexionInstagram` | Baptiste juge leur parcours de connexion solide, et c'est la partie la plus fragile à réécrire. L'interface garde une implémentation maison branchable sans toucher à l'exécuteur, si la leur se révèle insuffisante |
| Authentification API | jeton Bearer, `GEELARK_TOKEN` dans l'environnement ; ou, depuis le 2026-10-02, la paire `GEELARK_APP_ID` et `GEELARK_API_KEY` du mode clé, la CLI choisissant le mode d'après les variables posées | Décision Q13, aucun secret dans le dépôt. Les deux modes ont été vérifiés sur l'API réelle le 2026-10-02 ; le `.env` initial portait la clé sous le nom du jeton, ce que la révision rend impossible à confondre |
| Proxy du téléphone de test | aucun pour la sonde, un résidentiel US avant le login | La sonde ne touche pas Instagram |
| Empreinte uiautomator2 | acceptée en V0, mesurée | La sonde liste ce qui est visible avant et après l'installation |
| Orchestrateur pendant V0 | le PC Windows de Baptiste | La latence depuis la France est la vraie contrainte, autant la mesurer |
| Application sonde tactile | écrite seulement si evdev est confirmé inscriptible | Sinon elle n'a rien à mesurer avant V4 |

---

## 3. Ce que le téléphone doit nous apprendre

Chaque mesure décide quelque chose. Elles sortent de la phase 2, dans un compte rendu daté sous
`documentation/mesures/`.

| Mesure | Décide |
|---|---|
| `su -c id` donne uid 0 | pilote evdev possible ou non |
| `/dev/input` inscriptible, bornes ABS du digitiseur | evdev contre minitouch contre uiautomator2 |
| Aller-retour ADB en millisecondes, sur 50 appels | agent embarqué obligatoire ou non |
| Coût d'un `uiautomator dump` sur le lanceur, puis sur chaque écran d'Instagram, Reels en premier | le budget de perception par action |
| Coût d'une capture `screencap`, démarrage de scrcpy | capteur image : flux ou captures |
| Résolution, densité, ABI, version d'Instagram | mise à l'échelle des gestes, nom du fichier de catalogue |
| Paquets, services d'accessibilité et ports visibles avant et après uiautomator2 | ce que l'application peut énumérer |

Et les observations que le graphe d'écrans a laissées ouvertes, à relever sur l'application :

- `profil_autre` garde-t-il la barre du bas ? Déclaré sans barre par prudence.
- Retaper l'onglet actif rafraîchit-il la file ? Assumé le 2026-09-27.
- Un retour depuis un onglet sort-il de l'application ? La pile le suppose.
- Les libellés de la note selon la version, et une note musicale sans texte passe-t-elle ?
- La barre de progression d'un reel reste-t-elle visible, pour la mesure de longueur ?
- Quelle part des reels expose des hashtags lisibles dans le dump ?
- `Save` sur un reel passe-t-il par la feuille d'options ?

---

## 4. Les quatre phases

Chacune se valide seule et laisse le dépôt vert.

### Phase 1. Client API et cycle de vie du téléphone

| Fichier | Rôle |
|---|---|
| `configuration/parametres.py` | `pydantic-settings` : jeton, URL de base, délais, chemin d'adb, dossier des baux. Aucun secret en dur |
| `configuration/journalisation.py` | structlog, JSON sur l'erreur standard, un événement par appel et par action |
| `transport/client_geelark.py` | POST + JSON, `traceId` UUID v4, Bearer, enveloppe `{traceId, code, msg, data}`, `code == 0`. Limiteur 200 par minute et 24 000 par heure derrière une interface, en mémoire pour V0. Reprises `tenacity` sur les erreurs transitoires seulement. Erreurs typées à code stable. Identifiants par lot. Chaque appel journalisé |
| `transport/session_adb.py` | `adb connect`, `glogin` rejoué à chaque connexion, santé du lien, reconnexion |
| `transport/appareil.py` | le `Protocol Appareil` spécifié, `CapacitesAppareil` sérialisable |
| `transport/appareil_geelark.py` | `demarrer` = start, root, ADB, coordonnées, connect, glogin ; `arreter` ; `shell`, `pousser`, `tirer`, `capture_ecran` ; `minutes_facturees` depuis l'horloge d'allumage |
| `transport/connexion.py` | `Protocol ConnexionInstagram` : `connecter(compte, appareil)`, `verifier(appareil)`. `ConnexionGeelark` lance la tâche `instagramLogin` et attend son issue. `ConnexionMaison` est le point de branchement, non écrit, qui déroulera notre propre parcours quand il existera |
| `persistance/baux.py` | un bail par téléphone allumé : identifiant, processus, horodatage. Balayage au démarrage de toute commande |
| `interface/cli.py` | `insta telephone demarrer, eteindre, statut, eteindre-tout`, `insta compte connecter`, enveloppe JSON `{"ok", "donnees", "erreurs"}` |

**L'extinction garantie.** Un processus tué ne peut pas éteindre son téléphone. Donc trois
protections : `try/finally` et gestionnaire de signal pour les cas ordinaires ; un **bail** écrit à
l'allumage, avec l'identifiant du téléphone et du processus, et à tout démarrage de commande un
balayage qui éteint les téléphones dont le bail appartient à un processus mort ; `eteindre-tout` comme
commande de secours. Un téléphone oublié coûte 10 $ par jour.

Validation : `insta telephone demarrer` puis `shell id` puis `eteindre` sur le vrai profil, minutes
comptées et journalisées. Tests hors ligne avec un faux transport HTTP qui rejoue des réponses
enregistrées, limiteur, reprises et baux compris.

**État au 2026-10-02.** Écrite, revue par quatre lentilles indépendantes (exactitude, conformité à
l'API, sécurité, tests) puis corrigée. Écarts à ce qui précède, tous voulus :

- pas de `insta telephone demarrer` seul : un téléphone allumé par une commande qui se termine
  resterait allumé. La validation est `insta telephone cycle`, qui allume, exécute `id` et éteint
  dans la même commande ; `telephone shell --cmd` fait de même pour une commande donnée ;
- `transport/balayage.py` porte l'extinction des orphelins et `eteindre-tout`, séparée de
  l'appareil parce qu'elle ne suppose aucun lien ADB ;
- un bail enregistre l'heure de création de son processus, et vieillit : 120 minutes par défaut ;
- les appels qui créent quelque chose ne sont jamais renvoyés à l'aveugle, d'où l'issue de
  connexion `indeterminee`.

Le compte rendu de la revue et la vérification que chaque test rougit quand on réintroduit le
défaut qu'il garde sont dans `decisions.md`, lignes datées du 2026-10-02.

### Phase 2. Sonde dépouillée et banc de mesure

| Fichier | Rôle |
|---|---|
| `transport/sonde.py` | joue les blocs de `sonde_appareil.sh` par `Appareil.shell`, analyse la sortie, rend `CapacitesAppareil`, enregistré dans le dépôt |
| `transport/banc.py` | les mesures de la section 3, répétées, médiane et dispersion |
| `interface/cli.py` | `insta telephone sonder --id T`, `insta telephone mesurer --id T` |
| `documentation/mesures/sonde_<date>.md` | le compte rendu, écrit depuis la sortie JSON |

À la sortie : trois décisions dans `decisions.md`, le pilote, le capteur image, la version d'Android
confirmée.

### Phase 3. Perception minimale et corpus

| Fichier | Rôle |
|---|---|
| `perception/observation.py` | `Observation`, `BesoinPerception` ordonné par coût : `SYSTEME`, `IMAGE`, `XML` |
| `perception/capteur_systeme.py` | `dumpsys window`, paquet au premier plan |
| `perception/capteur_xml.py` | dump de hiérarchie, coût mesuré à chaque appel, cache court |
| `perception/capteur_image.py` | `screencap` d'abord, scrcpy si la phase 2 le valide |
| `perception/catalogue/instagram_<version>.yaml` | signatures d'écran par `resource-id`. La présence de la barre du bas est le premier discriminant |
| `perception/classificateur_ecran.py` | `reconnaitre(observation, catalogue) -> EtatEcran`, pure. `EtatEcran` porte un `Ecran` de `ecrans.py`, un score, les preuves, les éléments localisés, `INCONNU` explicite |
| `tests/corpus/<version>/<ecran>/` | un dump et une capture par écran du graphe, enregistrés avec `insta telephone capturer --etiquette E` |

Validation : chaque écran du corpus est reconnu, un dump hors graphe donne `INCONNU`, et le
classificateur ne touche jamais l'appareil.

### Phase 4. Premier contact : le graphe sur un vrai téléphone

| Fichier | Rôle |
|---|---|
| `geste/trajectoire.py`, `pilote_tactile.py`, `pilote_rejeu.py`, `pilote_uiautomator2.py` | tap et balayage droit à durée donnée. Seul `PiloteUiautomator2` appelle `d.click` et `d.swipe`. La fidélité est journalisée par session |
| `action/action.py` | le `Protocol Action` spécifié, complété d'un `ecran: Ecran`. Les actions de navigation sont les transitions du catalogue, `revenir_en_arriere` est le dépilement |
| `orchestration/executeur_session.py` | observer, décider, agir, vérifier, avec la pile : `confirmer(observe)` après chaque geste, `itineraire` si la pile est jetée, `echapper` avant toute publication et à la sortie d'`INCONNU` |
| `simulation/faux_instagram.py` | `Capteur` et `PiloteTactile` dont l'état est un écran et une pile ; refuse un geste sur N pour l'échec silencieux. Squelettique : chaque transition est une hypothèse jusqu'à la phase 2 |
| `interface/cli.py` | `insta session parcourir --compte C --ecrans fil,reels_onglet,recherche,profil_autre,fil --a-blanc` |

Validation hors ligne contre le faux Instagram, pile jetée et relance comprises. Validation réelle :
les cinq onglets, un profil ouvert depuis un reel, deux retours, retour au fil, chaque écran confirmé,
téléphone éteint, coût imprimé.

Hors de cette spécification, juste après : la consommation, les actions uniques de profil, J0 à J2.

---

## 5. Risques

| Risque | Probabilité | Parade |
|---|---|---|
| Pas d'ADB sur le profil Android 15 | moyenne | repli Android 13 Singapour pour V0 |
| Root activé mais `su` inutilisable, `/dev/input` fermé par SELinux | moyenne | la sonde le mesure ; uiautomator2 est le repli, V4 tranche |
| Dump XML trop cher sur Reels | forte | image d'abord, XML aux décisions, `boucle_perception.md` section 2 |
| Téléphone laissé allumé | faible, 10 $ par jour | baux, balayage, `eteindre-tout` |
| Version d'Instagram qui dérive | forte sur plusieurs mois | catalogue par version, corpus daté, taux d'`INCONNU` suivi |
| Quota API dépassé, blocage de deux heures | faible en V0 | limiteur dès la phase 1, en base avant la flotte |
| Tâche de login GeeLark insuffisante | inconnue | `ConnexionInstagram` et `ConnexionMaison` branchable |
| uiautomator2 énumérable par Instagram | inconnue | mesurée en phase 2 |
| Le faux Instagram devient une fausse vérité | moyenne | squelettique, chaque transition citée comme hypothèse |

---

## 6. Critères d'acceptation

- Un cycle complet allumer, root, ADB, glogin, shell, éteindre, depuis une commande, minutes journalisées.
- `CapacitesAppareil` enregistré pour le téléphone de test, compte rendu daté, trois décisions écrites.
- Le classificateur reconnaît tous les écrans du corpus et rend `INCONNU` hors graphe.
- Le parcours de la phase 4 passe contre le faux Instagram puis sur le vrai téléphone.
- Aucun téléphone allumé après la fin d'un processus, y compris tué pendant un parcours.
- La suite reste verte, chaque module porte sa docstring.

## 7. Coût

| Phase | Effort | Téléphone |
|---|---|---|
| 1. Client et cycle de vie | 3 à 4 soirées | moins d'une heure |
| 2. Sonde et banc | 2 soirées | 2 à 3 heures |
| 3. Perception et corpus | 4 à 5 soirées | 2 heures |
| 4. Premier contact | 4 à 5 soirées | 1 à 2 heures |

Deux à trois semaines à temps partiel, moins de 5 $ de téléphone.
