# L'API HTTP

Écrite du 2026-11-09, en cinq phases sur la branche `api-web`. Elle permet à un site web de piloter
tout l'outil : le fichier de règles, les comptes, les paramètres et les simulations. Chaque route
appelle la même opération que la commande `insta` correspondante (`insta_sender/interface/operations/`),
rend la même enveloppe JSON et porte les mêmes codes d'erreur. Le schéma OpenAPI complet est dans
`openapi.json`, à côté de ce fichier, et le serveur le sert à `/openapi.json` et `/docs`.

Décisions prises avec Baptiste le 2026-11-09 :

- le site tourne en local d'abord, sur un serveur distant plus tard ; pas de HTTPS pour l'instant,
  mais l'adresse, le port et l'URL du site se règlent ;
- en local, l'API modifie aussi les paramètres, `.env` compris ; à distance, il faudra un JWT ;
- **aucune section du fichier de règles n'est protégée**, interdictions comprises : le client règle
  lui-même le protocole et a les pleins pouvoirs. La validation sémantique, elle, s'applique toujours ;
- le fichier se modifie par lots d'opérations ciblées plutôt qu'en renvoyant tout le fichier
  régénéré par la page, pour garder ses commentaires et sa mise en page ; le texte brut reste
  possible pour un éditeur avancé.

---

## 1. Lancer

```bash
uv sync --extra api
uv run insta api servir                      # http://127.0.0.1:8765
uv run insta api servir --port 8766
uv run insta api schema --sortie documentation/conception/openapi.json
```

| Variable | Défaut | Rôle |
|---|---|---|
| `INSTA_API_HOTE` | `127.0.0.1` | adresse d'écoute ; une adresse locale en mode `local` |
| `INSTA_API_PORT` | `8765` | port |
| `INSTA_API_ORIGINES` | `["http://localhost:5173", "http://127.0.0.1:5173"]` | URL du site autorisées par le CORS, en JSON |
| `INSTA_API_MODE` | `local` | `local`, sans jeton ; `distant`, jeton obligatoire, HTTPS derrière Caddy (section 11) |
| `INSTA_API_JWT_SECRET` | aucun | secret des jetons de session, 32 caractères au moins |
| `INSTA_API_DOMAINE` | aucun | domaine du serveur en mode distant ; les passkeys y sont liées |
| `INSTA_API_PILOTE_ORGANISATEUR` | `processus` | comment l'API lance un organisateur : processus fils, ou service `systemd` |

Ces paramètres sont lus au démarrage : les changer demande de relancer le serveur. Tous les
autres, fichier de règles, dépôt, dossier des données, se relisent à chaque requête.

## 2. Sécurité

En mode `local`, l'API n'a pas de jeton. Trois protections la remplacent :

- **elle n'écoute que sur une adresse locale** (`127.0.0.1`, `::1`, `localhost`, toute adresse de
  bouclage) ; `INSTA_API_HOTE=0.0.0.0` fait refuser le démarrage, puisque toute machine du réseau
  piloterait l'outil ;
- **l'en-tête `Host` doit nommer la machine locale**, sinon `api.hote_refuse`. Sans ce contrôle, une
  page quelconque ouverte dans le navigateur pourrait faire pointer son propre nom de domaine sur
  `127.0.0.1` (DNS rebinding) et appeler l'API comme si elle était le site ;
- **seules les origines de `INSTA_API_ORIGINES` passent le CORS** ; l'en-tête `ETag` leur est exposé.

Le mode `distant` (écrit le 2026-11-15) ajoute les jetons, les rôles, le HTTPS et le journal
d'audit : voir la section 11.

## 3. Enveloppe et codes d'erreur

Toute réponse, réussite ou échec, a la même forme :

```json
{"ok": true, "donnees": {...}, "erreurs": []}
{"ok": false, "donnees": {}, "erreurs": [{"code": "regles.version_perimee", "message": "..."}]}
```

Le code est stable, le message est pour un humain. Le statut HTTP vient du premier code :

| Code | Statut | Sens |
|---|---|---|
| `argument` | 400 | requête mal formée : corps, paramètre, plage de jours, date |
| `regles.operation` | 400 | opération mal formée ou impossible : `ajouter` sur une clé existante, position hors liste |
| `parametres.inconnus` | 400 | paramètre qui n'existe pas |
| `api.hote_refuse` | 400 | en-tête `Host` étranger |
| `api.interdit` | 403 | mode distant : le rôle de la personne ne suffit pas pour cette route |
| `api.https_requis` | 403 | mode distant : requête arrivée sans HTTPS |
| `auth.requise` | 401 | mode distant : jeton absent, faux, expiré, révoqué, ou d'un utilisateur retiré |
| `auth.refusee` | 401 | connexion refusée ; la raison exacte ne va qu'au journal d'audit |
| `auth.limite_debit` | 429 | trop d'essais de connexion : 30 par minute par adresse, 10 par nom |
| `auth.non_configuree` | 503 | `INSTA_API_JWT_SECRET` absent ou trop court |
| `invitation.invalide` | 410 | lien d'invitation inconnu, déjà utilisé ou expiré |
| `utilisateur.inconnu` | 404 | aucun utilisateur de ce nom |
| `utilisateur.existant` | 409 | nom déjà pris (sans `remplacer`), clé SSH ou passkey déjà enregistrée |
| `utilisateur.invalide` | 422 | nom, rôle ou clé refusés ; dernier admin qu'on voudrait retirer ou rétrograder |
| `organisateur.deja_lance` | 409 | un organisateur tourne déjà pour ce téléphone |
| `organisateur.non_lance` | 409 | aucun organisateur ne tourne pour ce téléphone |
| `fichier.introuvable` | 404 | fichier absent |
| `compte.inconnu` | 404 | compte absent du dépôt |
| `affectation.inconnue` | 404 | compte affecté à aucun téléphone, ou téléphone sans compte |
| `affectation.existante` | 409 | compte déjà affecté (sans `remplacer`), ou pseudo déjà pris par un autre compte |
| `affectation.telephone_plein` | 409 | le téléphone porte déjà cinq comptes |
| `affectation.invalide` | 422 | identifiant, pseudo Instagram, fuseau ou niche impropre, niche absente de `regles/niches.yaml` |
| `regles.chemin` | 404 | aucun élément à ce chemin |
| `regles.version_inconnue` | 404 | version absente de l'historique |
| `travail.inconnu` | 404 | simulation inconnue, oubliée, ou serveur relancé |
| `api.route_inconnue` | 404 | route inexistante |
| `api.methode` | 405 | méthode non prise en charge sur cette route |
| `regles.version_perimee` | 412 | le fichier a changé depuis la lecture : relire, puis recommencer |
| `regles.structure` | 422 | le résultat ne respecte pas le schéma ; `donnees.champs` nomme les champs |
| `regles.semantique` | 422 | le résultat est incohérent : somme de poids, référence inconnue, action interdite ; avec la ligne |
| `parametres.invalides` | 422 | paramètre refusé ; aucune valeur n'est recopiée dans le message |
| `regles.version_requise` | 428 | écriture sans `If-Match` |
| `interne` | 500 | erreur imprévue, détaillée dans le journal |
| `dependance.manquante` | 500 | extra non installé : `uv sync --extra api` |
| `non_ecrit` | 501 | fonction pas encore écrite |
| `interrompu` | 503 | interruption |

Les téléphones (section 9 bis) ajoutent les codes de la plateforme :

| Code | Statut | Sens |
|---|---|---|
| `appareil.inconnu` | 404 | aucun téléphone de ce nom pour cette clé |
| `appareil.controle_repris` | 409 | une personne ou une automatisation tient le téléphone ; rien n'a été envoyé |
| `appareil.session_requise` | 409 | action sans avoir pris la main |
| `appareil.sans_flux` | 409 | la plateforme ne fournit pas de flux pour ce téléphone |
| `primitive.non_supportee` | 422 | action que ce téléphone ne sait pas jouer ; rien n'a été envoyé |
| `plateforme.acces_refuse` | 403 | clé absente, invalide, ou qui n'atteint pas ce téléphone |
| `plateforme.limite_debit` | 429 | trop de demandes ; la plateforme dit quand reprendre |
| `plateforme.forfait_epuise` | 429 | crédits du jour ou plafond de session atteints |
| `plateforme.erreur` | 502 | refus de la plateforme sans code connu ; le message cite son `X-Request-Id` |
| `appareil.hors_ligne` | 503 | téléphone injoignable |
| `appareil.diffusion_coupee` | 503 | l'écran n'est plus recopié vers la plateforme |
| `plateforme.indisponible` | 503 | plateforme inconnue, ou adaptateur pas encore écrit |
| `appareil.sans_reponse` | 504 | le téléphone n'a pas répondu à temps ; rien n'a été fait |
| `appareil.canal_perdu` | 503 | le canal temps réel du pointeur est tombé ; rouvrir, ou rester sur le REST |
| `persistance.corrompue` | 500 | un fichier d'état (compte, registre) existe mais ne se relit pas ; `donnees.fichier` le nomme |
| `persistance.verrou` | 503 | un autre processus garde le registre depuis plus de 30 s ; `donnees.fichier` nomme le verrou |
| `plateforme.injoignable` | 504 | aucune réponse exploitable de la plateforme ; si `donnees.effet_incertain` vaut vrai, le téléphone a peut-être agi : relire l'écran avant de rejouer |

Pour toute erreur de plateforme, `donnees` porte ce qui aide à réagir, quand il est connu :
`code_plateforme` (le code d'origine), `reessayer_dans_s` (le délai annoncé) et `effet_incertain`.

Une autre erreur HTTP du serveur sort en `api.http` avec son statut.

## 4. Les routes

| Méthode et route | Commande | Rôle |
|---|---|---|
| `GET /etat` | aucune | version de l'outil, mode, fichier de règles et sa version |
| `GET /regles` | `regles lire` | le document en JSON, un élément (`?chemin=`, `?morceau=`) ou le texte (`?texte=true`) ; `ETag` |
| `GET /regles/schema` | `regles schema` | le schéma JSON du fichier, pour générer les formulaires |
| `POST /regles/valider` | `regles valider` | valide un texte sans l'écrire, ou le fichier courant, avec un profil au besoin |
| `PATCH /regles` | `regles modifier` | lot d'opérations ; `If-Match`, `?a_blanc=true` |
| `PUT /regles/texte` | `regles remplacer` | remplace tout le fichier par un texte YAML ; `If-Match` |
| `GET /regles/historique` | `regles historique` | les écritures, la plus récente d'abord |
| `POST /regles/restaurer` | `regles restaurer` | remet une version de l'historique ; `If-Match` |
| `GET /comptes` | `compte lister` | les comptes du dépôt |
| `GET /comptes/{identifiant}` | `compte etat` | l'état complet d'un compte |
| `GET /flotte/rapport` | `flotte rapport` | le rapport du matin d'une journée (hier par défaut, `?jour=`) : sessions, publications, médias, échecs, crédits, abonnés et alertes ; `?sans_reseau=true` n'interroge pas ALI |
| `GET /flotte/quarantaines` | `compte quarantaine lister` | chaque compte affecté, son compteur d'incidents de suite, le seuil et sa quarantaine éventuelle, avec ses trois derniers incidents (D7) |
| `PUT /comptes/{compte}/quarantaine` | `compte quarantaine mettre` | gèle le compte : plus aucune session tant qu'on ne l'a pas levée ; corps `{"raison": "…"}` ; rôle `operateur`, inscrit au journal d'audit |
| `DELETE /comptes/{compte}/quarantaine` | `compte quarantaine lever` | lève la quarantaine, remet le compteur à zéro et la santé du compte à `inconnue` ; `?raison=…` ; rôle `operateur`, inscrit au journal d'audit |
| `GET /flotte/statuts` | `compte statut lister` | le statut de chaque compte affecté : `statut` (`deconnecte` ou `flagge` si la santé est grave, sinon la phase `non_demarre`, `warmup` ou `daily`), `phase` et `jour_protocole` calculés depuis le jour 0 de l'affectation et le programme des règles, `sante` observée (`inconnue`, `ok`, `flagge`, `deconnecte`) avec sa source et sa date, la quarantaine et les chiffres de la dernière vérification (statut ALI, abonnés, vues, nouvelles vues sur 24 h, publications) |
| `GET /comptes/{compte}/statut` | `compte statut voir` | le statut d'un compte affecté, même forme ; `compte.inconnu` sinon |
| `POST /flotte/statuts/verification` | `compte statut verifier` | la vérification : lit le suivi Instagram d'ALI (gratuit, aucun téléphone touché) et met à jour la santé ; corps `{"compte": "…"}`, tous les comptes affectés sans lui. `unavailable` deux jours de suite rend le compte `deconnecte` ; `active` rend `ok` une santé inconnue ; une santé grave gèle le compte (quarantaine par `verification`) et ne se lève qu'avec elle. Lancée chaque matin par `insta-verification.timer` ; rôle `operateur`, inscrite au journal d'audit |
| `GET /bibliotheque` | `bibliotheque lister` | la bibliothèque de contenu (`INSTA_BIBLIOTHEQUE`) : les sources par modèle et par type, leurs fichiers, légende et publications au registre de dérivation, et par compte affecté à un modèle, les sources de chaque type qu'il n'a jamais prises |
| `GET /bibliotheque/vignette` | aucune | une vignette JPEG d'un fichier image d'une source, `?source=&rang=&taille=` (32 à 640 px) ; une vidéo n'en a pas. Accepte le ticket d'image, comme la capture |
| `GET /stats/comptes` | `stats comptes` | les comptes suivis par ALI : abonnés et leur variation, vues, posts, `?fenetre=24h\|7d\|30d\|90d\|all` ; il faut la clé ALI |
| `GET /stats/publications` | `stats publications` | les posts et reels suivis, vues, likes, commentaires ; `?pseudo=&fenetre=&tri=&limite=` (200 au plus) |
| `GET /affectations` | `affectation lister` | quel compte vit sur quel téléphone, sous quel pseudo, dans quel fuseau, depuis quel jour 0, dans quelle niche, avec quel modèle de contenu |
| `PUT /affectations/{compte}` | `affectation ajouter` | place le compte sur un téléphone ; `remplacer` pour en changer |
| `DELETE /affectations/{compte}` | `affectation retirer` | retire le compte de son téléphone ; son état au dépôt reste |
| `GET /parametres` | `parametres lire` | les paramètres en vigueur ; un secret ne dit que s'il est défini |
| `PATCH /parametres` | `parametres modifier` | écrit dans `.env`, en mode local |
| `POST /simulations` | `simuler` | met une simulation en file ; 202 et `Location` |
| `GET /simulations` | aucune | les simulations connues, sans leurs rapports |
| `GET /simulations/{identifiant}` | aucune | l'état d'une simulation, puis son rapport |

`insta api servir` et `insta api schema` n'ont pas de route : l'une lance le serveur, l'autre écrit
ce qu'il sert déjà à `/openapi.json`. Le test `tests/test_parite_api.py` échoue si une commande ou une
route est ajoutée sans son pendant, ou sans figurer dans ces exceptions.

## 5. Modifier le fichier de règles

### Versions

La version d'un fichier est le début du sha256 de son texte, fins de ligne normalisées, seize
caractères hexadécimaux. Toute réponse qui la porte la donne aussi en `ETag`. Une écriture la renvoie
en `If-Match` :

1. `GET /regles` : le document, et `ETag: "8373b3ec437556fb"` ;
2. `PATCH /regles` avec `If-Match: "8373b3ec437556fb"` : écrit, rend la nouvelle version ;
3. si le fichier a changé entre-temps, à la main, par un autre onglet ou par l'agent, la réponse est
   412 `regles.version_perimee` et rien n'est écrit ; le site relit et recommence.

`If-Match: *` force l'écriture. Sans `If-Match`, 428. `?a_blanc=true` valide et rend le diff sans rien
écrire, et n'exige pas de version.

### Chemins

Un chemin désigne un élément comme les surcharges de profil :

| Chemin | Désigne |
|---|---|
| `personnalite.humeur.memoire` | une clé de dictionnaire |
| `programme.8.stories_a_la_une` | dans `programme`, le jour **numéro** 8, pas la neuvième position |
| `creneaux_horaires.soir.poids` | dans une liste d'objets nommés, l'objet dont `nom` vaut `soir` |
| `interdictions.0` | dans une autre liste, une position |
| `distributions.follows_par_jour.valeurs.1` | une clé entière, ici `1` dans `{1: 0.35, …}` |
| `["profils", "prudent", "surcharges", "distributions.follows_par_jour.valeurs"]` | la forme en liste, pour une clé qui contient elle-même un point |

En lecture, `GET /regles?chemin=…` ou, pour la forme en liste, `?morceau=profils&morceau=prudent&…`.

### Opérations

```json
{"operations": [
  {"op": "definir",   "chemin": "plans_journee.standard.enchainement.transitions.parcourir_reels.parcourir_reels", "valeur": 0.40},
  {"op": "definir",   "chemin": "plans_journee.standard.enchainement.transitions.parcourir_reels.parcourir_fil",   "valeur": 0.31},
  {"op": "ajouter",   "chemin": "interdictions.-", "valeur": "nouvelle_action_interdite"},
  {"op": "ajouter",   "chemin": "profils.audacieux", "valeur": {"description": "montée rapide", "surcharges": {}}},
  {"op": "supprimer", "chemin": "profils.prudent"}
]}
```

- `definir` remplace une valeur **existante** ; une faute de frappe dans le chemin donne
  `regles.chemin` plutôt qu'une clé inventée ;
- `ajouter` crée une clé absente, ou insère dans une liste à une position, `-` pour la fin ;
- `supprimer` retire une clé ou un élément.

**Le lot est appliqué en entier puis validé une fois**, comme un fichier ouvert par `charger_regles`,
avec en plus chaque profil et chaque bras de variante. C'est ce qui permet de rééquilibrer des poids
qui doivent sommer à un : changés un par un, ils seraient toujours refusés. Un lot refusé n'écrit
rien, et le message nomme l'opération fautive par son rang, ou la ligne du fichier.

### Ce que l'écriture garde

Le fichier est réécrit en ne touchant que les lignes qui changent. Les commentaires, l'alignement en
colonnes des tables, les dictionnaires coupés à la main sur deux lignes et les fins de ligne CRLF
restent. Seule la ligne modifiée prend la mise en page de ruamel. Un élément ajouté en fin de bloc
s'écrit avant l'en-tête de la section suivante, et supprimer le dernier élément d'un bloc garde cet
en-tête. Si l'écriture ligne à ligne ne redonne pas exactement le document attendu, l'outil écrit la
sortie complète de ruamel plutôt qu'un fichier faux, et le note au journal.

### Texte brut, historique, restauration

`PUT /regles/texte` remplace tout le fichier par le YAML envoyé, après la même validation : les
commentaires sont ceux du texte, rien n'est régénéré. `POST /regles/valider` avec un `texte` le valide
sans l'écrire.

Avant chaque écriture, le texte remplacé est copié dans `donnees/regles_historique/<version>.yaml`
et une ligne s'ajoute à `journal.jsonl` : horodatage, versions avant et après, nature et opérations.
`POST /regles/restaurer` avec `{"version": "…"}` remet une version ; c'est une écriture comme une
autre, journalisée, restaurable à son tour.

## 6. Paramètres

`GET /parametres` rend chaque paramètre avec sa variable, sa description, s'il est lu au démarrage
et s'il est masqué par l'environnement. Un secret, clé ALI Remote ou secret JWT, ne dit que s'il
est défini, jamais sa valeur.

`PATCH /parametres` avec `{"valeurs": {"api_port": 8766, "aliremote_cle": "…", "niveau_journal": null}}` :

- la validation porte sur l'ensemble des paramètres après changement ;
- seules les lignes `INSTA_*` visées changent dans `.env` ; commentaires et clés d'autres outils
  restent, et une variable écrite deux fois n'en garde qu'une ;
- `null` retire la ligne, et le paramètre reprend sa valeur par défaut ;
- la réponse liste les paramètres lus au démarrage (`au_demarrage`) et ceux qu'une variable
  d'environnement du processus masque (`masques_par_environnement`) : les écrire ne change rien
  tant que cette variable existe.

## 7. Simulations

```text
POST /simulations {"comptes": 100, "jours": "0-11", "profil": null, "debut": "2026-09-12"}
  → 202, Location: /simulations/757e57c31256
GET /simulations/757e57c31256   → etat : en_attente, en_cours, puis termine ou echoue
```

La demande est contrôlée avant d'entrer en file : plage de jours, date, profil. Une seule simulation
tourne à la fois, les suivantes attendent : chacune occupe déjà tous les cœurs. Une fois `termine`,
`resultat` porte le rapport complet, celui de `insta simuler`, avec `version_regles`, la version du
fichier simulé. Le site ne choisit pas le chemin d'un rapport sur le disque.

## 8. Exemple côté site

```js
const API = "http://127.0.0.1:8765";   // reglable cote site

async function modifier(operations) {
  const lecture = await fetch(`${API}/regles`);
  const version = lecture.headers.get("ETag");
  const reponse = await fetch(`${API}/regles`, {
    method: "PATCH",
    headers: {"Content-Type": "application/json", "If-Match": version},
    body: JSON.stringify({operations}),
  });
  const corps = await reponse.json();
  if (!corps.ok) throw corps.erreurs;          // [{code, message}]
  return corps.donnees;                        // {version, diff, ecrit, ...}
}
```

## 9. La page de démonstration

```bash
uv run insta api servir --bac-a-sable      # puis http://127.0.0.1:8765/
```

Le serveur sert aussi une page de démonstration sur `/demo/`, et `/` y redirige. Écrite en HTML, CSS
et JavaScript sans dépendance (`insta_sender/interface/demo/`), elle appelle l'API exactement comme le
futur site le fera, et sert de référence pour l'écrire. Neuf onglets :

- **État** : le serveur, son mode, le fichier de règles et sa version, et si l'on est en bac à sable ;
- **Flotte** (2026-12-02) : le rapport du matin d'une journée (alertes en tête, crédits de l'agence et
  des téléphones, tableau par compte avec abonnés), les organisateurs par téléphone avec leurs
  sessions du jour, à lancer ou arrêter, et les affectations, à ajouter, modifier ou retirer ;
- **Contenu** (2026-12-02) : le stock de chaque compte, puis la bibliothèque par modèle et par type,
  avec vignettes, légendes et publications ; les stats Instagram du suivi d'ALI, comptes et
  publications ;
- **Règles** : l'arbre du document, déplié à la demande ; un inspecteur qui lit un élément et sa
  ligne ; un lot d'opérations avec aperçu du diff et application par `If-Match` ; six exemples à
  rejouer, acceptés ou refusés exprès (poids qui doivent sommer à un, action interdite, clé qui
  contient un point, profil ajouté, créneau visé par son nom) ; un bouton qui modifie le fichier
  « ailleurs » pour montrer le 412 et la relecture ; le texte brut, l'historique et la restauration ;
  le schéma ;
- **Comptes** : la liste et l'état complet d'un compte, et le 404 d'un compte inconnu ;
- **Paramètres** : un formulaire tiré de `GET /parametres`, secrets en écriture seule, avertissements
  « lu au démarrage » et « masqué par l'environnement », case pour retirer une ligne du `.env` ;
- **Simulations** : lancement, suivi de l'état chaque seconde, rapport avec moyennes par jour,
  histogramme et coût ;
- **Téléphones** : le flux en direct, une capture, la prise de main, et le pilotage sur l'image
  (clic, glisser, appui tenu, molette, boutons, texte), voir la section 9 bis ; les médias déposés,
  à retirer, et le dépôt d'un fichier ;
- **Journal API** : chaque requête de la page, ses en-têtes de version, son corps et la réponse.

**Le bac à sable.** `--bac-a-sable` refait à chaque lancement `donnees/bac_a_sable/` : une copie des
règles, un `.env` vide et trois comptes de démonstration (`demo_1` à `demo_3`). Le serveur ne lit ni
n'écrit alors les vrais fichiers ; un bandeau vert le dit. Sans le drapeau, la page modifie les vrais
fichiers, et un bandeau orange le rappelle. Le dossier n'est effacé que s'il porte la marque
`.bac_a_sable`.

`tests/test_demo.py` vérifie que chaque route appelée par la page existe et que chaque élément visé
par son script existe dans le HTML. Le reste a été parcouru dans un navigateur le 2026-11-09.

## 9 bis. Téléphones : flux et contrôle

Ajouté le 2026-11-10. Les téléphones de la plateforme que désigne `INSTA_PLATEFORME` (`rejeu`,
`aliremote`, `iremotech` demain), à travers le contrat `Appareil` : la même page marche sur toutes.
Le bac à sable impose le rejeu, qui dessine un écran synthétique.

| Route | Rôle |
|---|---|
| `GET /appareils` | les téléphones : en ligne, diffuse, version d'iOS |
| `GET /appareils/{identifiant}` | état, qui le tient, capacités, crédits du jour, session et flux du serveur |
| `GET /appareils/{identifiant}/capture` | une image JPEG (10 crédits chez ALI) |
| `GET /appareils/{identifiant}/flux` | le flux en `multipart/x-mixed-replace` : `<img src>` l'affiche tel quel |
| `POST /appareils/{identifiant}/session` | prendre la main, `{"etiquette": "..."}` visible par l'équipe |
| `DELETE /appareils/{identifiant}/session` | rendre la main |
| `POST /appareils/{identifiant}/actions` | une action en pixels de capture, voir ci-dessous |
| `GET /appareils/{identifiant}/medias` | les fichiers que nous avons déposés dans la galerie, et où en est chacun (`appareil media lister`) |
| `POST /appareils/{identifiant}/medias` | dépose le corps brut (`application/octet-stream`) nommé `?nom=photo.jpg` : 50 crédits chez ALI, la réponse attend la livraison (des minutes). Extensions jpg, jpeg, png, heic, mp4, mov ; 200 Mo au plus ; le fichier n'est gardé sur le serveur que le temps de l'envoi (`appareil media envoyer`) |
| `DELETE /appareils/{identifiant}/medias/{reference}` | retire de la galerie un fichier déposé, et attend la confirmation (`appareil media retirer`) |

Actions, distinguées par `type` : `tap` (`x`, `y`), `appui_long` (`appui_ms`), `balayage` (`x1`,
`y1`, `x2`, `y2`), `defilement` (`dy`, positif vers le bas), `texte`, `touche` (`accueil`,
`multitache`, `verrouillage`, `entree`, `effacer`), `recentrer`. La réponse est l'accusé de la
plateforme, `confirme` et `effet_observe` : jamais la preuve que l'écran a changé.

Le corps ne contrôle que la forme (type connu, champs présents, pixels positifs, texte non vide) :
une action mal formée est un `argument` (400). Les bornes qui dépendent du téléphone, longueur du
texte, durée d'appui, position dans l'écran, sont vérifiées à l'appel par ses capacités, avant tout
envoi : `primitive.non_supportee` (422). Le même modèle, `interface/actions.py`, lit l'action de
`insta appareil action`.

**Pourquoi le serveur relaie.** ALI propose une session « live » qu'un navigateur ouvrirait seul,
mais il lui faudrait un jeton tiré de notre clé, limité aux origines déclarées chez ALI, et l'écran ne
marcherait que pour ALI. Ici le serveur ouvre le flux, le relaie en MJPEG et joue les actions : la
clé ne quitte jamais `.env`.

**Garde-fous.**
- Un flux par téléphone, partagé entre les onglets ; il se ferme quand le dernier spectateur part,
  et un spectateur qui ne lit plus est évincé au bout de 10 s. Chaque spectateur est coupé au bout
  de `INSTA_API_FLUX_MAX_MINUTES` (10 par défaut, soit 200 crédits chez ALI). La page coupe le flux
  quand on quitte l'onglet.
- Pas d'action sans session : 409 `appareil.session_requise`. Une session sans action est rendue
  au bout de 2 minutes. Les actions d'un téléphone passent une à une.
- On ne prend jamais la main : un téléphone tenu par une personne ou une automatisation répond 409
  `appareil.controle_repris`, sans rien envoyer.
- L'arrêt du serveur ferme tous les flux et rend toutes les sessions.
- Le plafond de crédits de l'adaptateur (`INSTA_ALIREMOTE_PLAFOND_CREDITS`) vaut pour chaque
  téléphone ouvert par le serveur.
- Mode local seulement, comme `PATCH /parametres` ; chaque action passe au journal avec l'étiquette
  de la session.

La plateforme s'ouvre au premier appel et vit jusqu'à l'arrêt : `plateforme`, `aliremote_*` et
`api_flux_max_minutes` sont lus au démarrage.

En ligne de commande : `insta appareil lister`, `etat ID`, `capture ID [--sortie f.jpg]`,
`action ID '{"type": "touche", "nom": "accueil"}' [--a-blanc]`. Le flux et le pilotage à la souris
restent propres à l'API.

## 10. Limites connues

- Les téléphones répondent au rythme de la plateforme : chez ALI, 5 images par seconde au plus et
  environ 0,7 s par action. Le pilotage depuis le site est lent ; le canal live reste à mesurer.

- Les simulations vivent en mémoire : elles se perdent à l'arrêt du serveur, et les cinquante
  dernières finies restent consultables. Une simulation en cours ne s'annule pas.
- Une modification du fichier prend environ une seconde et demie, presque toute en lecture et
  écriture du YAML par ruamel. Si c'est trop lent, garder le document en mémoire tant que sa version
  ne change pas.
- Supprimer le dernier élément d'une liste peut laisser seul le commentaire qui le précédait.
- Le verrou d'écriture vaut pour un processus ; entre l'API et une commande `insta` lancée en même
  temps, seule la vérification de version, faite juste avant d'écrire, protège.
- La `graine` d'un compte dépasse 2⁵³ : un client JavaScript la lit arrondie. Ne jamais la
  renvoyer à l'API depuis un `JSON.parse` du navigateur.
- Un navigateur ralentit une page masquée : le suivi d'une simulation peut y sembler lent alors que
  le serveur répond en quelques millisecondes.

## 11. Mode distant

Écrit le 2026-11-15, décisions de Baptiste : plusieurs personnes pilotent l'outil sur un serveur,
en HTTPS, connectées par une **passkey** (WebAuthn) depuis le site, ou par leur **clé SSH** depuis la
ligne de commande et les scripts. Les deux voies rendent le même jeton de session (JWT HS256 signé
par `INSTA_API_JWT_SECRET`, 30 minutes). Le serveur ne voit jamais de clé privée. L'exploitation
(ajouter quelqu'un, se connecter, révoquer, déployer) est décrite dans
`documentation/exploitation/mode_distant.md`.

### L'entrée

- l'API écoute toujours sur la machine ; **Caddy**, devant elle, sert le HTTPS sur `INSTA_API_DOMAINE`
  et transmet l'adresse du client (`X-Forwarded-For`), crue seulement venant de la machine ;
- une requête arrivée sans HTTPS est refusée, `api.https_requis`, sauf `GET /sante` ;
- l'en-tête `Host` doit nommer le domaine ; `/docs` et `/openapi.json` ne sont pas servis ;
- toute réponse porte `Strict-Transport-Security`, `X-Frame-Options: DENY`, `nosniff`, `no-referrer` ;
- le serveur refuse de démarrer sans secret de 32 caractères, sans domaine, ou sans admin qui ait
  une clé, une passkey ou une invitation en cours.

### Jeton et rôles

Toute route exige `Authorization: Bearer <jeton>`, sauf la connexion et `GET /sante`. À chaque
requête, la personne est relue dans `donnees/utilisateurs.json` : c'est son rôle du moment qui
compte, et un utilisateur retiré, réinitialisé ou dont le rôle a changé perd ses jetons aussitôt.

| Rôle | Peut |
|---|---|
| `lecture` | tout lire : règles, comptes, affectations, paramètres sans leurs secrets, simulations, organisateurs, rapport de flotte, bibliothèque et vignettes, stats du suivi d'ALI |
| `operateur` | en plus : simuler, lancer et arrêter l'organisateur, tout ce qui touche un téléphone (même lire : chaque état, capture ou flux coûte des crédits), déposer et retirer un média |
| `admin` | en plus : écrire les règles, les affectations, les paramètres (`.env`), gérer les utilisateurs, lire le journal d'audit |

La table route par route est dans `insta_sender/interface/routes/droits.py` ; une route qui n'y
figure pas exige `admin`, et un test vérifie que chacune y est. En mode `local`, rien n'est exigé :
la personne est `local`, admin.

### Se connecter

| Route | Commande | Rôle |
|---|---|---|
| `GET /sante` | aucune | le serveur répond ; sans jeton ni HTTPS |
| `GET /moi` | aucune | qui est connecté, son rôle, le mode du serveur |
| `POST /auth/defi` | `connexion` | `{"nom"}` : un message à signer, valable 60 s, à usage unique |
| `POST /auth/jeton` | `connexion` | `{"nonce", "signature"}` : la signature `ssh-keygen -Y sign -n insta-sender-connexion` du message, contre un jeton |
| `POST /auth/passkey/options` | aucune | un défi WebAuthn pour `navigator.credentials.get`, sans nom (passkeys découvrables) |
| `POST /auth/passkey/jeton` | aucune | `{"ceremonie", "reponse"}` : la signature de la passkey, contre un jeton |
| `POST /auth/invitation/options` | aucune | `{"jeton"}` du lien d'invitation : les options de `navigator.credentials.create` |
| `POST /auth/invitation/inscription` | aucune | `{"ceremonie", "reponse", "nom_passkey"}` : inscrit la passkey, consomme l'invitation, rend un jeton |
| `POST /auth/ticket` | aucune | un ticket de 2 minutes pour `?ticket=` sur la capture, le flux et la vignette (une balise `<img>` n'envoie pas d'en-tête) |

Un nom inconnu reçoit un défi comme un autre. Tout refus sort sous `auth.refusee` avec le même
message ; la vraie raison (clé inconnue, signature fausse, défi rejoué ou expiré) va au journal
d'audit. Avant de signer, `insta connexion` vérifie que le message nomme le serveur contacté et la
personne : un faux serveur ne peut pas lui faire signer une connexion à un autre. Les essais sont
limités à 30 par minute par adresse IP et 10 par nom.

Les passkeys exigent la vérification de l'utilisateur (code, empreinte, visage) ; leur compteur de
signatures est gardé. Elles sont liées au domaine : celles inscrites en local (`localhost`) ne
valent pas sur le serveur.

### Utilisateurs et audit, réservés aux admins

| Route | Commande | Rôle |
|---|---|---|
| `GET /utilisateurs` | `utilisateur lister` | rôles, empreintes des clés SSH, passkeys, invitation en cours |
| `PUT /utilisateurs/{nom}` | `utilisateur ajouter` | `{"role", "cles": [...], "remplacer"}` ; changer le rôle révoque les jetons |
| `DELETE /utilisateurs/{nom}` | `utilisateur retirer` | supprime l'utilisateur ; le dernier admin ne se retire pas |
| `POST /utilisateurs/{nom}/cles` | `utilisateur cle` | `{"cle"}` : le contenu d'un `.pub` |
| `POST /utilisateurs/{nom}/invitation` | `utilisateur inviter` | un lien à usage unique, 24 h, qui inscrit une passkey ; rendu une seule fois |
| `POST /utilisateurs/{nom}/reinitialisation` | `utilisateur reinitialiser` | retire clés, passkeys et invitation, révoque les jetons |
| `GET /audit` | `audit` | les dernières lignes du journal, `?limite=&qui=` |

Le journal `donnees/audit.jsonl` reçoit une ligne JSON par connexion (réussie ou refusée, avec la
raison), par écriture de l'API, par refus d'accès (401, 403, 429) et par changement d'utilisateur,
y compris en ligne de commande (`qui` vaut alors `local`). Une lecture réussie n'y laisse rien. Une
ligne ne porte jamais de jeton, de signature ni de corps de requête.

### Organisateurs

Écrit le 2026-11-15 (W4). Sur le serveur, l'organisateur de chaque téléphone tourne sans fin
(`insta organiser --jours 0`) ; l'API le lance et l'arrête par un pilote choisi par
`INSTA_API_PILOTE_ORGANISATEUR` : `processus` (un fils du serveur, arrêté avec lui ; en local) ou
`systemd` (le service utilisateur `insta-organisateur@<telephone>`, qui survit au serveur).

| Route | Commande | Rôle |
|---|---|---|
| `GET /organisateur` | aucune | par téléphone : l'organisateur tourne-t-il, et la journée du jour de chaque compte (numéro, sessions, statuts, à l'heure du compte) |
| `POST /organisateur/{telephone}` | `organiser` | lance l'organisateur sans fin, `{"plafond_credits": 6000}` ; `organisateur.deja_lance` s'il tourne |
| `DELETE /organisateur/{telephone}` | aucune | l'arrête comme un Ctrl+C : Instagram se ferme, la journée reprendra ; `organisateur.non_lance` s'il ne tourne pas |

L'état d'un organisateur : `actif`, `depuis`, `pid`, `pilote`, `journal`, et, avec systemd,
`en_relance` (l'organisateur a échoué et systemd attend une minute avant de le relancer : il
compte encore comme actif, on peut l'arrêter) et `relances` (relances automatiques depuis le
lancement). Un `en_relance` qui revient est un organisateur qui échoue en boucle : lire son
`journal`.

Le bac à sable de démonstration refuse de lancer un organisateur réel.
