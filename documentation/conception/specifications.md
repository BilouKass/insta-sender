# Spécifications. V1 warmup

V1 désigne ici le périmètre warmup, qui couvre V0 à V3 bis de la feuille de route.

**Révisé le 2026-09-21 : la publication fait partie du warmup.** Un malentendu avec le client avait
fait croire que le compte ne publiait rien pendant le warmup, et la publication avait été sortie du
périmètre le 2026-09-12. C'est faux : le client la programme dès le jour 3 de son protocole, et elle
fait partie de ce qui installe le compte. Le compte publie un post et deux stories par jour de J3 à
J11, épingle ses premières stories à la une à J8 et publie son premier reel à J11. Toutes ces
publications passent par notre exécuteur. Calendrier et règles en section 1 bis.

---

## 1. Périmètre

### Dans le périmètre

- Le programme J0 à J11, avec héritage entre jours, actions uniques idempotentes, capacités débloquées
  et interdictions absolues.
- Le placement des sessions dans la journée et la non-répétition. Seule la contrainte sur les minutes
  par jour est appliquée aujourd'hui, en mode `etendue_min` depuis le 2026-09-17 : les deux derniers
  budgets et celui du jour ne tiennent jamais tous dans une minute. Celles sur le nombre de sessions,
  les abonnements par jour et leur répartition par créneau sont déclarées et validées, pas encore
  appliquées.
- La personnalité statistique par compte : un profil tiré une fois à la création (facteurs latents,
  bruit propre à chaque trait, jour de rupture), une humeur qui avance chaque jour en gardant une part
  de la veille, et des ajustements du jour lus par le planificateur et le moteur. Un trait déplace une
  loi sur son échelle naturelle et ne touche jamais un quota, une capacité ni une interdiction.
- Le jour de rupture, après le warmup seulement : un ou deux jours fixes de la semaine (samedi,
  dimanche ou les deux pour les comptes du week-end, sinon un jour de semaine) où le compte a plus de
  temps, avec une intensité tirée à chaque jour de rupture, parfois nulle. Ce jour-là seul le budget
  peut dépasser 25 minutes, jusqu'à 30.
- L'état de compte persistant : profil, humeur, derniers budgets, mémoire des quotas, dernier jour et
  dernière date. Le dépôt qui le conserve entre deux journées, aujourd'hui un fichier JSON par compte
  derrière une interface que SQLite implémentera plus tard.
- La navigation et la consommation : fil, reels, recherche, profil, boucle de vidéo, retour en arrière.
- L'engagement : suivre, aimer un contenu, l'enregistrer, regarder les stories à la une, parcourir les
  posts récents, consulter les abonnements, republier un contenu sur le fil comme sur les reels, réagir
  à une story, aimer un commentaire.
- La note musicale à partir de J4 : une musique prise dans les suggestions d'Instagram, sans texte. Elle
  ne demande ni média du client ni génération de texte, c'est donc une action de warmup et non une
  publication.
- Les actions uniques de profil : pseudo et nom d'utilisateur à J1, passage en compte professionnel à
  J2, bio à J6. Les textes viennent des données de profil fournies par le client pour chaque compte.
- **La publication pendant le warmup** : un post, une story modèle et une story lifestyle par jour de J3
  à J11, les stories du jour 8 épinglées à la une, le premier reel à J11, puis un carrousel et un reel
  par jour en maintien. Calendrier et règles en section 1 bis.
- **La source de contenu** : bibliothèque des sources faites main, moulinette ffmpeg fournie par
  Baptiste, registre de dérivation. Détail dans `source_contenu.md`.
- La perception, sur image seule depuis le 2026-10-15 : classification d'écran, catalogue de gabarits
  versionné, lecture de texte sur les zones qui l'exigent, règles d'interruption.
- Les gestes : trajectoires générées, pilote pointeur par WebSocket ou repli REST, corpus et modèle
  de donneur.
- L'orchestration : canaux ouverts et fermés proprement, forfait du jour de chaque iPhone, incidents,
  file de travaux. Ni allumage ni extinction : l'iPhone est toujours en ligne.
- Le simulateur et la validation du fichier de règles.
- La ligne de commande à sortie JSON.

### Hors périmètre, mais branché

- **Décorrélation de flotte**. Ses contraintes sont déclarées dans le fichier de règles mais pas
  appliquées. Elles supposent un registre partagé entre comptes et relèvent de V5. Une exception entre
  dans le périmètre avec la publication : deux comptes du même modèle ne publient jamais la même source
  le même jour. Sans elle, le parc publierait des jumeaux dès J3.
- **Génération de texte** pour les réponses aux commentaires et aux messages, et pour les légendes si
  le client ne les fournit pas. Par défaut, il les fournit avec ses médias.
- **Lecture des Insights**. Le passage en compte professionnel est déclaré au jour 2 et sera exécuté.
  Rien ne sera lu en V1.
- **Le rythme de publication au-delà de mille abonnés** : reels d'essai, puis deux reels par jour si le
  compte performe. Il suppose de lire le nombre d'abonnés et les performances, donc les Insights. Le
  rythme d'entrée en maintien, un carrousel et un reel par jour, est dans le périmètre.
- **Création de comptes**. Un compte entre dans le système déjà créé et connecté.

### Ce qui avait été retiré, et revient

Le gel du 2026-09-12 retirait au protocole les neuf posts, les stories quotidiennes et le premier reel,
et rendait le jour 8 impossible. Tout revient. Le jour 8 redevient possible : une story à la une est
une story que le compte publie et qu'il épingle en plus sur son profil.

---

## 1 bis. Les règles de publication

Chaque règle cite ce qui la fonde : « client » renvoie à `reponde_client.md`, « décidé » à
`decisions.md`. Ce que le client n'a pas dit est marqué **défaut**, et repris dans les questions de la
section 1 bis.6. Chaque défaut se change en une ligne du fichier de règles.

### 1 bis.1 Le calendrier

| Jour | Post | Story modèle | Story lifestyle | En plus | Fondement |
|---|---|---|---|---|---|
| J0 | 0 | 0 | 0 | aucune photo de profil | client, jour 0 : « ne pas mettre de pp » |
| J1, J2 | 0 | 0 | 0 | | client : consommation seule |
| J3 | 1 | 1 | 1 | | client : « Premier post également », « ensuite mettre une storie modèle, et une storie lifestyle » |
| J4 à J7 | 1 | 1 | 1 | | client : « Exactement la même chose que le jour 3. Post / Stories modèle, life style » |
| J8 | 1 | 1 | 1 | les deux stories du jour épinglées à la une | client : action unique du jour 8 |
| J9, J10 | 1 | 1 | 1 | | client : « Exactement la même chose » |
| J11 | 1 | 1 | 1 | premier reel | client : récapitulatif « j11 = 1 post » et « post du premier reels » |
| **Total** | **9** | **9** | **9** | 1 reel, 2 stories à la une | client : « un total de 9 posts » |

Soit 28 publications par compte pendant le warmup. Les stories à la une n'en ajoutent pas : ce sont
deux des stories du jour 8, épinglées en plus sur le profil.

Deux lectures sont des défauts, pas des citations.

- **Les stories continuent à J11.** Le client écrit « exactement la même chose » de J4 à J10 et ne le
  répète pas pour J11. On les garde, comme le programme le déclare déjà.
- **À J11, le post et le premier reel sont deux publications.** Le récapitulatif compte un post à J11,
  et le jour 11 ajoute « post du premier reels ». On lit un post photo plus un reel, comme
  `decisions.md` depuis le 2026-09-12. L'autre lecture, où le reel est le post du jour, donnerait huit
  posts photo et un reel.

Après le warmup, en maintien :

| Phase | Par jour | Fondement |
|---|---|---|
| Avant mille abonnés | 1 carrousel et 1 reel | client, 1.3 : « un carrousel + un reels pour commencer » |
| Au-delà de mille abonnés, si le compte performe | des reels d'essai et 2 reels | client, 1.3 : « reels d'essaies + 2 reels normaux par jours » |

« Par jour » est explicite pour les deux reels, pas pour « un carrousel + un reels » : **défaut**, on
lit aussi par jour, comme le fichier de règles. Aucune story n'est mentionnée après J11 : **défaut**,
aucune story imposée en maintien. Le passage au-delà de mille abonnés suppose les Insights, hors V1.

### 1 bis.2 Ce qu'est chaque publication

| Type | Contenu | Format | Musique | Légende |
|---|---|---|---|---|
| Post | une photo de la modèle | 4:5 ou carré | oui, choisie dans Instagram au moment de publier | oui, courte |
| Story modèle | une photo ou une vidéo de la modèle | 9:16 | **défaut** : aucune | aucune |
| Story lifestyle | une photo ou une vidéo d'ambiance, la modèle n'y est pas le sujet | 9:16 | **défaut** : aucune | aucune |
| Premier reel | une vidéo | 9:16 | le son de la vidéo | **défaut** : courte, même règle que le post |
| Carrousel, maintien | 2 à 10 photos | 4:5 | **défaut** : comme le post | **défaut** : comme le post |
| Story à la une, J8 | une story du jour, publiée puis épinglée sur le profil sous un titre | comme la story | comme la story | titre fourni avec les données de profil |

Fondements. Client, jour 3 : « un seul post avec music petite description », puis « une storie modèle,
et une storie lifestyle ». La musique s'ajoute dans Instagram, pas dans le fichier : c'est déjà acté
dans `source_contenu.md`. Les formats aussi, section 4 de ce document.

**La musique d'un post** se choisit comme celle de la note musicale : parmi les suggestions
d'Instagram, après avoir écouté quelques extraits, jamais systématiquement la première.

**La légende** est courte et ne contient jamais de lien, de mention d'une autre plateforme, ni de
démarchage (client, 1.5). **Défaut** : elle est fournie par le client avec chaque source, dans la
bibliothèque ; le logiciel ne l'écrit pas en V1. Une même légende n'est jamais publiée deux fois par
un compte, ni le même jour par deux comptes du même modèle. **Défaut** : aucun hashtag.

**Une story à la une** est une story que le compte publie et qu'il épingle en plus sur son profil,
sous la bio, où elle reste après les 24 heures de la story. Ce n'est pas une publication de plus : c'est
une étape ajoutée au parcours de la story, juste après l'avoir partagée. **Défaut** : au jour 8, les
deux stories du jour sont épinglées, chacune dans sa story à la une, modèle et lifestyle, sous un titre
fourni par le client avec les données de profil. Les stories des jours suivants ne sont pas épinglées.

### 1 bis.3 Quand publier dans la journée

Le client, en tête de son protocole : « chaque actions spécifique cité plus bas doivent être faites à
des moments différents et pas de manière robotique à la suite ». Et le 2026-09-22, pour toute
publication, photo, carrousel, reel ou story : « jamais la 1er chose à faire, jamais la dernière
(scroller qq minutes avant) », dans une session existante, deux à quatre minutes avant et une à trois
minutes après. Ces consignes se traduisent en cinq règles dures et un tirage.

**Les règles dures**, qu'aucun tirage ne peut violer :

1. **Une publication a lieu dans une session déjà planifiée**, après **2 à 4 minutes** de
   consommation depuis le début de la session ou l'élément précédent, et en laisse **1 à 3 minutes**
   après elle, avant l'élément suivant ou la fin de la session. Les deux durées sont tirées pour
   chaque publication, `placement.consommation_avant_min` et `consommation_apres_min`.
2. **Deux publications ne se suivent jamais** : entre elles, le plus grand du temps exigé après la
   première et avant la seconde.
3. **L'ordre partiel du fichier de règles** : le post précède les stories du jour, déclaré par
   `precede` sur le type post. Client : « Premier post [...] ensuite mettre une storie modèle, et une
   storie lifestyle ». Le reste de l'ordre est tiré.
4. **La répartition du jour n'est jamais celle de la veille.** La répartition, c'est quelle publication
   va dans quelle session, et dans quel ordre. Si le tirage ne peut pas la tenir, elle est relâchée et
   le relâchement est journalisé.
5. **Les stats se consultent dans la session suivante**, section 1 bis.3 bis.

**Le tirage.** Chaque publication tire sa session parmi celles qui ne précèdent pas la publication
d'avant, avec un poids égal à la durée de la session, multiplié par une pénalité de 0,35 pour chaque
publication qu'elle porte déjà, et par le nombre de sessions qui restent à partir d'elle. Dans sa
session, la minute est tirée dans l'intervalle où elle tient. Sur les jours à trois sessions, le post
tombe dans la première environ une fois sur deux.

Pourquoi un tirage et pas « des sessions différentes tant que possible » : cette règle, avec la règle 3,
mettait le post dans la première session presque chaque jour à trois sessions. C'était exactement le
motif robotique que le client interdit.

**Publier passe avant la durée de la session**, tranché avec Baptiste le 2026-09-22. Le placement
essaie, dans l'ordre, du moins cher au plus cher :

1. les sessions telles que le plan de journée les a découpées ;
2. à budget constant, des minutes prises aux sessions qui ne portent rien, sans les faire passer sous
   leur plancher de trois minutes ;
3. en allongeant les sessions qui publient, de `allongement_max_min` au plus chacune, 8 minutes par
   défaut, en retenant le tirage qui ajoute le moins.

Les minutes ajoutées sont **comptées à part** dans l'estimation du coût, `simulation/cout.py` : sur
iRemotech, loué au mois, elles mesurent l'occupation de l'iPhone, et leurs actions et trames se
décomptent du forfait du jour. Une publication qui ne tient même pas ainsi n'a pas lieu : elle est rendue
« non placée », journalisée, aucune source n'est réservée pour elle, et elle n'est jamais rattrapée le
lendemain.

**Mesure du 2026-09-22**, cent vingt comptes de J3 à J14 : aucune publication non placée, mais deux
jours sur trois allongent au moins une session, de 2,4 minutes en moyenne, soit environ **12 % de
minutes d'occupation en plus**, facturées sur GeeLark, comprises dans la location mensuelle sur
iRemotech. Deux à quatre minutes avant, une à trois après, et la visite du profil
pour les stats ne tiennent pas dans des sessions de 4 à 7 minutes. Le prix est dans le fichier de
règles : resserrer les marges le fait baisser.

### 1 bis.3 bis Consulter les stats

Client, 2026-09-22 : « aller vérifier dans la session d'après les stats du précédent post (cela servira
à faire une remontée d'info) ». Pour toute publication, stories comprises.

- Les publications d'une session sont consultées dans la **session suivante** du même jour ; celles de
  la dernière session, dans la **première session du lendemain**. L'état du compte les garde d'un
  jour sur l'autre.
- **Une seule visite du profil par session**, qui passe sur chaque publication en attente : environ
  5 secondes pour ouvrir le profil, 15 par publication. Elle suit les mêmes règles qu'une publication :
  jamais en première action, 1 à 2 minutes de consommation avant, 0,5 à 1,5 après.
- Les vues d'une story ne se lisent que 24 heures : au-delà, la consultation la saute et la déclare
  expirée.
- Chaque consultation écrit un relevé dans le registre de dérivation : vues, likes, commentaires,
  partages, enregistrements. **En simulation, les chiffres restent vides** ; la perception les lira
  sur téléphone, en V3 bis. `registre.releves(compte)` est le point d'entrée de la remontée.

### 1 bis.4 Quels médias

Déjà tranché dans `source_contenu.md`, rappelé ici parce que la publication devient réelle.

- **Uniquement le contenu fait main du client et de sa modèle.** Aucune reprise de contenu tiers.
- **Chaque exemplaire passe par la moulinette**, avec des paramètres tirés par notre aléatoire, dérivé
  de la graine du compte et de l'identifiant de la source.
- **Un compte ne publie jamais deux fois la même source**, tous types confondus.
- **Deux comptes du même modèle ne publient jamais la même source le même jour.** L'écart minimal, un
  jour, est un paramètre du fichier de règles.

Taille minimale de la bibliothèque, pour un compte : 9 sources de post avec leur légende, 9 de story
modèle, 9 de story lifestyle et 1 de reel, toutes distinctes. Avec 9 sources par type, jusqu'à neuf
comptes du même modèle peuvent faire leur warmup en même temps, chacun dans un ordre différent.
Au-delà, il faut une source de plus par type et par compte simultané. Pour le reel de J11, autant de
sources que de comptes du même modèle qui atteignent J11 le même jour.

**En maintien, le besoin ne s'arrête plus.** Chaque compte consomme chaque jour un reel et un carrousel
qu'il n'a jamais publiés. Les comptes d'un même modèle peuvent se partager les sources, à des jours
différents. Le besoin se compte donc par modèle et non par compte : après D jours de maintien, il faut
au moins max(D, N) sources de reel et autant de carrousels, N étant le nombre de comptes du modèle en
maintien. En clair, **le client doit fournir au moins un reel et un carrousel neufs par modèle et par
jour**, tant que des comptes de ce modèle sont en maintien. Une bibliothèque épuisée ne bloque rien : la
publication est journalisée comme manquée, sans source, et le compte continue de consommer.

### 1 bis.5 Qui publie

**Notre exécuteur publie tout** : posts, stories, stories à la une, reels et carrousels, dans nos
sessions, avec nos gestes et nos post-conditions. Tranché le 2026-09-21. C'est le seul moyen de tenir
les règles de placement de la section 1 bis.3, de compter le temps de publication dans le budget du
jour, et de choisir la musique dans les suggestions.

La question avait été tranchée face à l'API GeeLark, qui publiait des reels mais ni story ni story à
la une, et ne choisissait pas la musique. Sur iRemotech elle ne se pose même plus : la plateforme n'a
aucune automatisation de publication, ni de connexion (fiche, section 7). Le média arrive sur l'iPhone
par `POST /devices/{id}/media/ticket`, un envoi de fichier jusqu'à 300 Mo par ticket à usage unique,
100 Mo par jour compris dans le forfait. Où il atterrit, dans la photothèque ou ailleurs, n'est pas
documenté **[à sonder]**.

Chaque publication est vérifiée par post-condition, lue sur la capture : le post et le carrousel
apparaissent dans la grille du profil, le reel dans l'onglet reels du profil, la story dans l'anneau du
compte, et une story épinglée sous la bio. Une publication non vérifiée n'est pas comptée. Le média est
effacé de l'iPhone après publication par le parcours de l'application Photos, puisqu'il n'y a pas de
shell ; ce parcours est à écrire et à vérifier par post-condition comme les autres.

### 1 bis.6 À confirmer avec le client

Les défauts ci-dessus permettent d'avancer. Les mêmes questions sont posées au client en section 10 de
`questions_associe.md`.

1. À J11, le premier reel est-il le post du jour, ou un post photo plus un reel ?
2. Les stories continuent-elles à J11, et en maintien ?
3. En maintien, « un carrousel + un reels » s'entend-il par jour ?
4. Les légendes : fournies avec les médias, ou à écrire par le logiciel ? Des hashtags ? C'est la
   question 9.8 de `questions_associe.md`, toujours sans réponse.
5. Une musique sur les stories ?
6. Au jour 8, quelles stories épingler à la une, sous quels titres, et faut-il épingler aussi les
   stories des jours suivants ?
7. **La photo de profil.** Le jour 0 l'interdit, et aucun jour ne la programme ensuite. Un compte qui
   publie neuf posts sans photo de profil détonne. À quel jour la mettre ?
8. Le temps de publication compte-t-il dans les 15 à 25 minutes du jour ?
9. En maintien, pouvez-vous fournir au moins un reel et un carrousel neufs par modèle et par jour ?
10. Scroller 2 à 4 minutes avant et 1 à 3 après chaque publication, et consulter les stats dans la
    session suivante, allonge deux jours sur trois d'environ 2,4 minutes : à peu près 12 % de temps
    d'appareil en plus. Sur GeeLark c'était une facture ; sur iRemotech, loué au mois, c'est de
    l'occupation, et des trames du forfait du jour. Est-ce accepté, ou faut-il resserrer les marges ?

---

## 2. Les contrats

Les signatures ci-dessous sont le contrat entre couches. Elles ne changent pas sans discussion, parce
que tout le reste s'y adosse.

Au 2026-09-15, seul le bloc Aléatoire (générateur, lois, tirage sous contrainte) existait dans le
code. Au 2026-09-17 s'y ajoutent `ContrainteScalaire`, `ContrainteEtendueMin`, `ajuster_loi`, le
profil, les ajustements du jour, l'état de compte, le dépôt et le déroulé d'une journée ; toutes ces
signatures ci-dessous sont celles du code. Les autres contrats sont spécifiés, pas écrits.

### Transport

Révisé le 2026-10-15 pour iRemotech. Il n'y a ni démarrage, ni extinction, ni shell, ni fichier à
pousser ou à tirer : un iPhone toujours allumé, une image, un pointeur, un envoi de média par ticket.
Chaque méthode nomme l'appel de la section 4 de `plateforme_iremotech.md` qu'elle enveloppe.

```python
class Appareil(Protocol):
    """Un iPhone iRemotech, dedie. Seule implementation prevue : AppareilIremotech."""

    identifiant: str  # l'id de GET /devices

    def capture(self) -> Observation: ...  # GET /devices/{id}/snapshot, JPEG
    def flux(self) -> Flux: ...  # WSS /devices/{id}/stream : derniere trame et son heure
    def action(self, action: ActionAppareil) -> None: ...  # POST /devices/{id}/actions
    def canal_controle(self) -> CanalControle: ...  # WSS /devices/{id}/control, 120 msg/s
    def envoyer_media(self, local: Path) -> None: ...  # POST /devices/{id}/media/ticket
    def capacites(self) -> CapacitesAppareil: ...
    def forfait_du_jour(
        self,
    ) -> ForfaitJour: ...  # GET /usage : actions, trames, captures, envois
```

`ActionAppareil` est une union discriminée des actions de `POST /devices/{id}/actions` que le projet
emploie : `tap` avec `hold_ms`, `swipe`, `path`, `long_press`, `text`, `key`, `press` (`home`),
`open_app` (`instagram`, `instagram_reel`, `instagram_explore`, `instagram_dms`,
`instagram_account_status`), `clipboard_set`, `recalibrate`. Rien d'autre : `airplane`, `open_url` et
les automatisations ne passent pas par une session.

`CapacitesAppareil` est réduit à ce que l'appareil expose et à ce que la sonde mesure : dimensions de
la capture (`snapshot.width` et `height`, l'espace de coordonnées de toutes les actions), `screen` en
points iOS, périmètres de la clé (`read`, `control`, `stream`, `upload`), modèle d'iPhone et version
d'iOS s'ils sont exposés **[à sonder]**, latence action-image mesurée, cadence du flux mesurée. C'est
lui qui décidera quel pilote sera instancié : WebSocket si `control` est accordé et que la sonde l'a
qualifié, REST sinon.

### Geste

```python
@dataclass(frozen=True)
class Trajectoire:
    """Suite de positions du pointeur. Coordonnees normalisees dans [0, 1], temps relatif au
    poser. La pression et la taille du corpus (gestes.md, section 1) ne s'y trouvent plus :
    un pointeur n'en a pas.

    points : tableau de forme (N, 3) -> t_ms, x, y
    """

    points: np.ndarray
    type_geste: TypeGeste

    def duree_ms(self) -> float: ...
    def distance_normalisee(self) -> float: ...


class PilotePointeur(Protocol):
    """Traduit une trajectoire en positions du pointeur. Ne decide jamais rien."""

    def jouer(self, trajectoire: Trajectoire) -> None: ...

    @property
    def fidelite(self) -> Fidelite: ...  # WEBSOCKET | REST | REJEU
```

Règle dure : aucune action de geste (`tap`, `double_tap`, `swipe`, `path`, `long_press`, `drag`,
`scroll`) envoyée à `POST /devices/{id}/actions` en dehors de `PiloteRest`, et aucune trame `mouse`
sur le canal de contrôle en dehors de `PiloteWebsocket`.

### Perception

```python
@dataclass(frozen=True)
class Observation:
    """Instantane d'ecran. Immuable et serialisable, donc rejouable hors ligne.
    Une image, et rien d'autre : l'appareil ne livre rien d'autre."""

    horodatage: datetime  # heure de reception, pas de capture : la gigue est dedans
    image: bytes  # JPEG
    largeur: int  # snapshot.width
    hauteur: int  # snapshot.height
    origine: OrigineObservation  # FLUX | CAPTURE


class Capteur(Protocol):
    def observer(self, besoin: BesoinPerception) -> Observation: ...


def reconnaitre(observation: Observation, catalogue: Catalogue) -> EtatEcran:
    """FONCTION PURE. Aucun acces appareil, aucune entree-sortie.

    C'est la contrainte non negociable qui rend possible le rejeu de captures enregistrees.
    Toute exception a cette regle detruit la strategie de test. La lecture de texte y a sa
    place, comme un calcul sur l'image, jamais comme un acces.
    """
```

`BesoinPerception` sera une énumération ordonnée par coût, redéfinie le 2026-10-15 : `FLUX` (la
dernière trame reçue, aucun aller-retour, une trame du forfait du jour), `CAPTURE` (une image à la
demande, un aller-retour HTTP de latence non chiffrée **[à sonder]**, une unité du compteur
`snapshots`), `TEXTE` (une capture ou une trame plus une lecture de texte sur une zone, du calcul
local de l'ordre de 50 à 300 ms **[à sonder]**). Chaque action déclarera le besoin minimal qui lui
suffit, et une action qui demandera `TEXTE` devra le justifier. Détail en section 2 de
`boucle_perception.md`.

`EtatEcran` exposera l'écran reconnu, un score, les preuves qui ont conduit à la décision, et les
éléments localisés. Il comportera toujours une valeur `INCONNU` explicite, qui sera le point d'entrée de
la récupération d'erreur.

### Action

```python
class Action(Protocol):
    """Operation atomique et verifiable."""

    nom: str
    capacite_requise: Capacite | None
    quotas: tuple[str, ...]
    besoin_perception: BesoinPerception

    def precondition(self, ctx: ContexteSession) -> bool: ...
    def executer(self, ctx: ContexteSession) -> ResultatAction: ...
    def post_condition(self, ctx: ContexteSession) -> bool: ...
```

`ResultatAction` distinguera quatre issues, et la distinction compte :
`REUSSIE`, `ECHEC_SILENCIEUX` (l'action est partie mais la post-condition est fausse, signature typique
d'une limitation), `BLOQUEE` (refus visible), `INTERROMPUE` (un écran inattendu est apparu).

Une action sans post-condition vérifiable ne doit pas exister. Si l'effet n'est pas observable, on ne
sait pas ce qui s'est passé, et le journal devient un tissu d'hypothèses.

### Aléatoire

```python
class Aleatoire:
    """Generateur injectable. Une instance par session, des sous-flux par sous-systeme."""

    def __init__(self, graine: int) -> None: ...

    @property
    def generateur(self) -> np.random.Generator: ...

    def derive(self, etiquette: str) -> Aleatoire:
        """Renvoie le sous-flux nomme, en le creant au premier appel."""

    def uniforme(self, bas: float = 0.0, haut: float = 1.0) -> float: ...
    def entier(self, bas: int, haut: int) -> int: ...
    def bernoulli(self, probabilite: float) -> bool: ...
    def choisir(self, options: Sequence[T], poids: Sequence[float] | None = None) -> T: ...
    def melanger(self, sequence: Sequence[T]) -> list[T]: ...


# distributions.py : chaque loi se tire elle-meme.
class LoiBase(BaseModel):
    def tirer(self, alea: Aleatoire) -> float: ...


# contraintes.py : le tirage contraint est une fonction, pas une methode.
class ContrainteScalaire(Protocol):
    """Ce qu'attend `tirer_sous_contrainte` : un rejet et une distance sur des scalaires."""

    def respectee(self, candidat: float, historique: Sequence[float]) -> bool: ...
    def distance(self, candidat: float, historique: Sequence[float]) -> float: ...


def tirer_sous_contrainte(
    loi: Loi,
    alea: Aleatoire,
    contrainte: ContrainteScalaire,
    historique: Sequence[float],
    tentatives: int = _TENTATIVES_PAR_DEFAUT,
) -> ResultatTirage: ...
```

`ContrainteEtendueMin` (mode `etendue_min`) et `ContrainteEcartMin` (mode `ecart_min`) satisfont
toutes deux `ContrainteScalaire`. La première exige que les K derniers jours et le candidat ne
tiennent pas tous dans `ecart_min` : c'est la série trop serrée qu'elle refuse, pas une valeur
isolée. La seconde exige que le candidat s'écarte de chacune des K dernières valeurs. Seule la
première est appliquée, sur le budget de minutes.

Le `derive` est ce qui rend la reproductibilité utilisable en pratique. Sans lui, ajouter un tirage dans
le placement des sessions change tous les gestes de la session, et comparer deux exécutions devient
impossible.

`ResultatTirage` porte la valeur, le nombre de tentatives et un indicateur `contrainte_relachee`. Le
rejet est borné : au-delà des tentatives, on garde le candidat le plus éloigné de l'historique et on le
signale.

Règle dure : aucun appel à `random` ni à `np.random` hors de cette classe. Vérifié par
`tests/test_architecture.py`.

### Compte : profil, état, dépôt, journée

Écrits le 2026-09-17. Ces signatures sont celles du code.

```python
# scenario/personnalite.py : le profil, tire une fois a la creation, jamais retire.
@dataclass(frozen=True)
class ProfilCompte:
    """facteurs : latents N(0,1) par nom. bruits : bruit propre de chaque trait, deja
    multiplie par son ecart-type. jour_rupture : jours au sens de date.weekday(), vide
    sans section rupture. version_regles : les lois de population du tirage."""

    facteurs: dict[str, float]
    bruits: dict[str, float]
    jour_rupture: tuple[int, ...]
    version_regles: str

    def noms_jour_rupture(self) -> str: ...


def tirer_profil(regles: ReglesWarmup, graine: int) -> ProfilCompte: ...
def humeur_initiale(regles: ReglesWarmup, graine: int) -> dict[str, float]: ...
def avancer_humeur(
    regles: ReglesWarmup, humeur: dict[str, float], graine: int, jour: date
) -> dict[str, float]: ...
def intensite_rupture(
    regles: ReglesWarmup, profil: ProfilCompte, graine: int, jour: date, en_maintien: bool
) -> float: ...
def ajustements_du_jour(
    regles: ReglesWarmup,
    profil: ProfilCompte,
    humeur: dict[str, float],
    intensite: float = 0.0,
) -> AjustementsJour: ...


# scenario/personnalite.py : ce que la personnalite change AUJOURD'HUI, lu par le
# planificateur et le moteur. Une instance neutre ne change rien.
@dataclass(frozen=True)
class AjustementsJour:
    traits: dict[str, float]
    lois: dict[str, Loi]  # lois de `distributions` deplacees, par nom
    decalages_logit: dict[str, float]  # modele de probabilite -> decalage en logit
    poids_creneaux: dict[str, float]  # multiplicateur par creneau, 1.0 si absent
    inclinaison_horaire: float  # positif : plus tard dans chaque creneau
    inclinaison_vitesse: float
    intensite_rupture: float  # 0 hors jour de rupture

    @classmethod
    def neutre(cls) -> AjustementsJour: ...
    @property
    def jour_de_rupture(self) -> bool: ...
    def loi(self, regles: ReglesWarmup, valeur: LoiOuRef) -> Loi: ...
    def sensibilite(self, sensibilites: dict[str, float]) -> float: ...


# comportement/distributions.py : copie d'une loi deplacee dans son unite naturelle.
# `plafond` remplace la borne haute d'une loi bornee : le jour de rupture, et lui seul.
def ajuster_loi(loi: Loi, decalage: float, plafond: float | None = None) -> Loi: ...


# scenario/plan_journee.py et session/moteur.py : les deux lecteurs des ajustements.
def planifier_journee(
    regles: ReglesWarmup,
    plan: PlanJournee,
    ajustements: AjustementsJour,
    alea: Aleatoire,
    historique_minutes: list[float],
) -> JourPlanifie: ...


class MoteurSession:
    def __init__(
        self,
        regles: ReglesWarmup,
        jour: JourEffectif,
        alea: Aleatoire,
        quotas: CompteurQuotas,
        ajustements: AjustementsJour | None = None,
        perception: PerceptionSimulee | None = None,
    ) -> None: ...


# compte/etat.py : ce qui doit survivre a la journee, et rien d'autre.
@dataclass
class EtatCompte:
    """Mis a jour EN PLACE par derouler_journee. Les dates sont en heure locale du compte."""

    identifiant: str
    graine: int
    profil: ProfilCompte
    humeur: dict[str, float]
    historique_minutes: list[float]  # les 14 derniers budgets
    quotas: HistoriqueQuotas
    dernier_jour: int | None = None
    derniere_date: date | None = None

    def noter_budget(self, minutes: float) -> None: ...
    def vers_dict(self) -> dict[str, Any]: ...

    @classmethod
    def depuis_dict(cls, donnees: dict[str, Any]) -> EtatCompte: ...


def nouvel_etat(regles: ReglesWarmup, identifiant: str) -> EtatCompte: ...


# persistance/depot.py : une interface, une implementation par fichiers JSON.
class DepotComptes(Protocol):
    """Ce que l'organisateur attend d'un depot, quelle que soit l'implementation."""

    def charger(self, identifiant: str) -> EtatCompte | None: ...
    def enregistrer(self, etat: EtatCompte) -> None: ...
    def identifiants(self) -> list[str]: ...


class DepotFichiers:
    """Un fichier JSON par compte. Ecriture par fichier temporaire puis remplacement."""

    def __init__(self, dossier: str | Path) -> None: ...


def charger_ou_creer(
    depot: DepotComptes, regles: ReglesWarmup, identifiant: str
) -> EtatCompte: ...


# session/parcours.py : le pas quotidien, unique. Rend la journee et met l'etat a jour.
def derouler_journee(
    regles: ReglesWarmup, etat: EtatCompte, numero: int, date_jour: date
) -> JourneeSimulee: ...
```

`HistoriqueQuotas` vit dans `compte/etat.py` (déplacé depuis `simulation/moteur.py`). Il appartient
au compte, pas à la journée : il porte l'instant de chaque consommation par quota (`horodatages`), les
plafonds déjà tirés par quota et par tranche de fenêtre (`plafonds`) et les instants de reprise des
actions à délai (`reprises`). Son aléatoire n'est pas enregistré, il est reconstruit depuis la graine.

`derouler_journee` est la seule implémentation du pas quotidien : le démonstrateur, les tests de
conformité et les mesures passent tous par elle. Dans l'ordre : l'humeur avance d'un jour, la rupture
du jour est tirée si le compte est en maintien et que c'est son jour, les ajustements du jour sont
calculés, la journée est planifiée puis déroulée session par session. L'état retient le budget,
l'humeur, les quotas consommés, le numéro de jour et la date. `simuler_compte(regles, identifiant,
jours, debut)` n'est que la boucle qui l'enchaîne à partir d'un état neuf ; elle n'a plus de paramètre
chronotype.

Convention d'aléatoire : celui d'une journée dérive de la graine du compte et de la date (index 0 pour
le plan du jour, index de session plus un pour chaque session), jamais d'un générateur qui traverserait
les jours. L'innovation d'humeur et l'intensité de rupture dérivent aussi de la date. Conséquence
testée dans `tests/test_persistance.py` : un compte repris depuis le dépôt déroule exactement la même
suite qu'un compte simulé d'une traite.

Pourquoi enregistrer le profil plutôt que le recalculer depuis la graine : il est reconstructible tant
que les lois de population ne changent pas. Le jour où on les change dans le fichier de règles,
recalculer changerait la personnalité de toute la flotte le même jour. Un profil enregistré ne bouge
plus, et `version_regles` dit avec quelles lois il a été tiré.

### Publication

Spécifiée le 2026-09-12 comme un simple point de branchement inerte, révisée le 2026-09-21 : la
publication est réelle pendant le warmup. **Écrit le 2026-09-21** pour la partie hors ligne : types,
placement, bibliothèque, registre, moulinette simulée, `PublicateurSimule`. Reste `PublicateurAppareil`,
en V3 bis. Les signatures ci-dessous sont celles du code.

```python
# scenario/schema.py
class TypePublication(StrEnum):
    """Liste FERMEE de ce que l'executeur sait publier, tranche le 2026-09-22. Tout le
    reste d'un type se declare dans `publication.types` du fichier de regles."""

    POST = "post"
    STORY_MODELE = "story_modele"
    STORY_LIFESTYLE = "story_lifestyle"
    REEL = "reel"
    CARROUSEL = "carrousel"  # maintien


class ProprietesType(Base):
    fichiers: tuple[int, int]
    legende: Literal["requise", "interdite", "facultative"]
    epinglable: bool = False
    precede: list[TypePublication] = []
    lettre: str
    duree_s: LoiOuRef


# scenario/placement_publications.py
@dataclass(frozen=True)
class PublicationPrevue:
    type: TypePublication
    rang: int  # rang dans la journee, aussi l'ordre chronologique
    session: int  # index de la session qui la porte
    minute_visee: float  # part a la premiere fin d'activite qui suit
    duree_s: float  # tiree au placement, epinglage compris
    avant_min: float = 0.0  # scroll exige avant, tire entre 2 et 4 minutes
    apres_min: float = 0.0  # scroll exige apres, tire entre 1 et 3 minutes
    a_la_une: bool = False


@dataclass(frozen=True)
class ConsultationPrevue:
    session: int
    minute_visee: float
    ouverture_s: float
    cibles_du_jour: tuple[int, ...]  # rangs emis dans la session precedente
    reportees: tuple[PublicationAConsulter, ...]  # de la veille, en premiere session
    durees_cibles_s: tuple[float, ...]
    avant_min: float = 0.0
    apres_min: float = 0.0


@dataclass(frozen=True)
class PublicationsDuJour:  # objet parametre depuis le 2026-12-09
    types: Sequence[TypePublication] = ()
    a_la_une: Sequence[TypePublication] = ()  # une entree par story a epingler
    a_consulter: Sequence[PublicationAConsulter] = ()
    signature_veille: str | None = None
    date_jour: date | None = None


def placer_publications(
    regles: ReglesWarmup,
    jour: JourPlanifie,
    publications: PublicationsDuJour,
    alea: Aleatoire,
    plancher_min: float = 3.0,
) -> PlacementJour:
    """PlacementJour porte les publications, les consultations, les `allongements`
    par session, les `non_placees` et les stories `expirees`."""


# simulation/cout.py
def estimer_cout(journee: JourneeSimulee, facturation: Facturation) -> CoutJournee:
    """Part de loyer du jour ; occupation : budget prevu, minutes ajoutees pour publier,
    depassement ; actions et trames contre le forfait du jour. Revise le 2026-10-15."""


# contenu/source.py
class SourceContenu(Protocol):
    def proposer(
        self, compte: str, modele: str, type_attendu: TypePublication, jour: date
    ) -> MediaPret | None:
        """Une source eligible, reservee au registre et passee a la moulinette. None si la
        bibliotheque ne le permet pas : la publication est journalisee sans source."""

    def marquer_publie(self, media: MediaPret, resultat: ResultatPublication) -> None: ...

    def liberer(self, media: MediaPret) -> None:
        """Rend la source d'une publication qui n'a jamais eu lieu."""

    def noter_releve(self, source: str, compte: str, releve: ReleveStats) -> None:
        """La remontee d'information : un releve par consultation des stats."""


# contenu/moulinette.py
class Moulinette(Protocol):
    """Librairie ffmpeg fournie par Baptiste. Parametres imposes, jamais tires en interne."""

    def transformer(
        self, source: Source, parametres: Mapping[str, Any]
    ) -> tuple[Path, ...]: ...


# contenu/publicateur.py
class Publicateur(Protocol):
    """Publie un media prepare et verifie le resultat par post-condition."""

    def publier(self, media: MediaPret, prevue: PublicationPrevue) -> ResultatPublication: ...


class PublicateurSimule:
    """Pour le simulateur : retient ce qui aurait ete publie, reussit toujours."""


class PublicateurAppareil:  # V3 bis, pas encore ecrit
    """Envoie le media par POST /devices/{id}/media/ticket, deroule le parcours Instagram
    avec nos gestes, choisit la musique dans les suggestions, saisit la legende par
    l'action text, publie, epingle la story a la une si `prevue.a_la_une`, verifie sur la
    capture, puis efface le media par le parcours de l'application Photos. Posts, stories,
    reels et carrousels."""
```

`ResultatPublication` porte l'issue (`reussie`, `echec_silencieux`, `bloquee`, `interrompue`), la
preuve relevée par la post-condition et, si elle existe, l'adresse de la publication. Une publication
restée sans source n'atteint pas le publicateur : le journal de session la note `aucune source
disponible`, sans temps passé.

Il n'y a plus de `PublicateurGeelark` : notre exécuteur publie tout, section 1 bis.5. Ni de fonction à
part pour les stories à la une : épingler est une étape du parcours de la story.

Le plan de journée découpe d'abord les sessions, puis `placer_publications` y place les publications
du jour et la consultation de leurs stats, selon les sections 1 bis.3 et 1 bis.3 bis. Le moteur de
session les émet entre deux activités, sous les activités `publication` et `stats`, avec leur durée.
Un élément attendu garde la session ouverte : publier passe avant la durée prévue. Seul le garde-fou
`max_activites` peut en laisser un en plan ; il est alors journalisé `prevue mais non emise`, et sa
source est libérée au registre. Le simulateur déroule tout avec le même moteur, et
`tests/test_publication.py` vérifie le calendrier, le scroll avant et après, et les consultations,
sans téléphone.

`SourceBibliotheque` reçoit `regles.publication.sources`, jamais un entier à part : une surcharge de
profil de l'écart entre comptes est donc toujours prise en compte.

La moulinette ne tirera pas ses paramètres. Ils viendront de l'aléatoire injecté, dérivé de la graine du
compte et de l'identifiant de la source. Le registre de dérivation les enregistrera avec le routage.
Contrat complet en section 4 de `source_contenu.md`.

---

## 3. Schéma de données

SQLite en mode WAL. Migrations en fichiers SQL numérotés, avec une table de version. Ce schéma n'est
pas encore écrit dans le code : il reste la cible.

Ce qui existe au 2026-09-17 : `persistance/depot.py` enregistre un fichier JSON par compte, la forme
exacte de `EtatCompte.vers_dict()`, derrière l'interface `DepotComptes` (décision Q13). SQLite est
écrit depuis le 2026-10-20 derrière la même interface, `persistance/sqlite.py`, avec les migrations
numérotées de `persistance/migrations.py` ; ses tables `compte`, `tirage_historique`, `quota_consomme`,
`quota_plafond` et `quota_reprise` appliquent les trois retouches ci-dessous. Le reste du schéma
ci-dessous reste une cible pour l'organisateur. Le contenu de l'état fixe déjà ce que le schéma devra
porter, et impose trois retouches par rapport au schéma ci-dessous, signalées en commentaire dans les
tables concernées :

- `compte` devra stocker le profil (`facteurs`, `bruits`, `jour_rupture`, `version_regles`) et
  l'humeur du jour, en JSON dans la ligne ou dans une table dédiée. Aujourd'hui `graine` et
  `profil_regles` ne suffisent pas : le profil ne se recalcule pas depuis la graine quand les lois de
  population ont changé.
- `quota_consomme` devra être une ligne par consommation, comme `HistoriqueQuotas.horodatages`, et non
  un compteur par tranche. Il faudra y ajouter les plafonds tirés par quota et par tranche
  (`HistoriqueQuotas.plafonds`) et les instants de reprise des actions à délai
  (`HistoriqueQuotas.reprises`).
- `tirage_historique` est la projection de `EtatCompte.historique_minutes` : une ligne par jour pour la
  clé `minutes_par_jour`, les quatorze dernières suffisent au JSON, la table peut tout garder.

```sql
CREATE TABLE version_schema (version INTEGER NOT NULL, applique_le TEXT NOT NULL);

CREATE TABLE modele (
    id            INTEGER PRIMARY KEY,
    nom           TEXT NOT NULL UNIQUE,
    niche         TEXT NOT NULL,
    langue        TEXT NOT NULL,          -- 'en'
    pays          TEXT NOT NULL,          -- 'US'
    fuseau        TEXT NOT NULL           -- 'America/New_York'
);

-- Revise le 2026-10-15 : iRemotech ne documente aucune gestion de proxy. La sortie reseau est un
-- attribut de l'iPhone (Wi-Fi heberge, SIM, sortie Wi-Fi dediee par pays). La table proxy est
-- conservee pour un eventuel second transport, sans usage sur iRemotech.
CREATE TABLE proxy (
    id            INTEGER PRIMARY KEY,
    fournisseur   TEXT NOT NULL,
    type          TEXT NOT NULL,          -- residentiel | mobile | datacenter
    pays          TEXT NOT NULL,
    reference     TEXT NOT NULL,          -- identifiant cote fournisseur
    actif         INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE telephone (
    id                     INTEGER PRIMARY KEY,
    identifiant_iremotech  TEXT NOT NULL UNIQUE,  -- l'id de GET /devices
    modele_iphone          TEXT,          -- jamais publie par l'editeur, releve par la sonde
    version_ios            TEXT,          -- idem
    largeur_capture        INTEGER NOT NULL,  -- snapshot.width : l'espace de coordonnees
    hauteur_capture        INTEGER NOT NULL,  -- snapshot.height
    reseau                 TEXT NOT NULL, -- wifi_heberge | sim | wifi_dedie:<pays>
    capacites              TEXT,          -- JSON, sortie de la sonde
    derniere_creation_le   TEXT,          -- porte la regle des 48 h
    forfait_jour           TEXT,          -- JSON, derniere lecture de GET /usage, et son heure
    minutes_cumulees       REAL NOT NULL DEFAULT 0  -- occupation, pas une facture
);

CREATE TABLE compte (
    id                INTEGER PRIMARY KEY,
    modele_id         INTEGER NOT NULL REFERENCES modele(id),
    telephone_id      INTEGER REFERENCES telephone(id),
    identifiant       TEXT NOT NULL UNIQUE,
    graine            INTEGER NOT NULL,   -- ne change JAMAIS ; tout l'aleatoire du compte en derive
    profil_regles     TEXT NOT NULL,
    cree_le           TEXT NOT NULL,
    jour_protocole    INTEGER,            -- EtatCompte.dernier_jour : NULL tant que rien n'est vecu,
                                          -- puis 0 apres J0 ; A REVOIR, l'ancien DEFAULT 0 confondait
                                          -- un compte neuf et un compte ayant vecu J0
    etat              TEXT NOT NULL,      -- en_warmup | actif | suspendu | perdu
    donneur_id        INTEGER REFERENCES donneur(id)
    -- A AJOUTER (2026-09-17) : le profil tire a la creation (facteurs, bruits, jour_rupture,
    -- version_regles), l'humeur du jour et derniere_date, en JSON ici ou dans une table dediee.
    -- Un profil enregistre ne se recalcule pas depuis la graine.
);

CREATE TABLE session (
    id                INTEGER PRIMARY KEY,
    compte_id         INTEGER NOT NULL REFERENCES compte(id),
    telephone_id      INTEGER NOT NULL REFERENCES telephone(id),
    jour_protocole    INTEGER NOT NULL,
    creneau           TEXT NOT NULL,
    prevue_a          TEXT NOT NULL,
    debut             TEXT,
    fin               TEXT,
    minutes_cibles    REAL NOT NULL,
    minutes_reelles   REAL,
    minutes_facturees REAL,               -- heritage GeeLark : occupation, non facturee sur iRemotech
    actions_consommees INTEGER,           -- sur le forfait du jour de l'iPhone
    trames_recues     INTEGER,
    captures          INTEGER,
    graine            INTEGER NOT NULL,   -- rend l'incident rejouable a l'identique
    fidelite_pilote   TEXT,               -- websocket | rest | rejeu
    issue             TEXT                -- reussie | interrompue | echouee | annulee
);

CREATE TABLE action_journal (
    id            INTEGER PRIMARY KEY,
    session_id    INTEGER NOT NULL REFERENCES session(id),
    horodatage    TEXT NOT NULL,
    action        TEXT NOT NULL,
    cible         TEXT,
    resultat      TEXT NOT NULL,          -- reussie | echec_silencieux | bloquee | interrompue
    duree_ms      INTEGER,
    details       TEXT                    -- JSON
);
CREATE INDEX idx_action_session ON action_journal(session_id);
CREATE INDEX idx_action_type ON action_journal(action, horodatage);

CREATE TABLE action_unique (
    compte_id   INTEGER NOT NULL REFERENCES compte(id),
    action      TEXT NOT NULL,
    realisee_le TEXT NOT NULL,
    PRIMARY KEY (compte_id, action)       -- l'idempotence est garantie par le schema
);

CREATE TABLE quota_consomme (
    compte_id   INTEGER NOT NULL REFERENCES compte(id),
    cle         TEXT NOT NULL,
    fenetre     TEXT NOT NULL,            -- telle que declaree : 1d | 1w | 24h ...
    debut       TEXT NOT NULL,            -- debut de la tranche ou le plafond a ete tire
    valeur      INTEGER NOT NULL DEFAULT 0, -- bilan seulement : la decision compte sur fenetre glissante
    plafond     INTEGER NOT NULL,         -- tire, donc stocke
    PRIMARY KEY (compte_id, cle, fenetre, debut)
    -- A REVOIR (2026-09-17) : HistoriqueQuotas retient l'instant de chaque consommation, pas un
    -- compteur par tranche. Cible : une ligne par consommation (compte_id, cle, instant), plus une
    -- table des plafonds tires (compte_id, cle, tranche, plafond) et une table des reprises
    -- (compte_id, action, bloquee_jusqua).
);

CREATE TABLE tirage_historique (
    compte_id   INTEGER NOT NULL REFERENCES compte(id),
    cle         TEXT NOT NULL,            -- minutes_par_jour, nb_sessions_jour, ...
    jour        TEXT NOT NULL,
    valeur      REAL NOT NULL,
    PRIMARY KEY (compte_id, cle, jour)
    -- Projection de EtatCompte.historique_minutes pour la cle minutes_par_jour.
);

CREATE TABLE cible_suivie (
    id          INTEGER PRIMARY KEY,
    compte_id   INTEGER NOT NULL REFERENCES compte(id),
    modele_id   INTEGER NOT NULL REFERENCES modele(id),
    cible       TEXT NOT NULL,
    suivie_le   TEXT NOT NULL
);
CREATE INDEX idx_cible_modele ON cible_suivie(modele_id, cible, suivie_le);
-- Cet index porte la contrainte "jamais similaire entre les comptes" :
-- avant chaque abonnement, on interroge les cibles suivies par les comptes freres.
-- Decorrelation de flotte : prevue pour V5, non appliquee en V1.

CREATE TABLE donneur (
    id            INTEGER PRIMARY KEY,
    origine       TEXT NOT NULL,          -- reel | synthetique
    reference     TEXT,
    parametres    TEXT NOT NULL           -- JSON, parametres ajustes
);

CREATE TABLE geste (
    id                    INTEGER PRIMARY KEY,
    donneur_id            INTEGER NOT NULL REFERENCES donneur(id),
    activite              TEXT NOT NULL,
    type_geste            TEXT NOT NULL,
    heure_locale          INTEGER NOT NULL,
    posture               TEXT,
    largeur               INTEGER NOT NULL,
    hauteur               INTEGER NOT NULL,
    densite               REAL NOT NULL,
    duree_ms              REAL NOT NULL,
    distance_normalisee   REAL NOT NULL,
    categorie_vitesse     TEXT NOT NULL,  -- CALCULEE, jamais declaree
    trace                 BLOB NOT NULL,
    parametres            TEXT
);
CREATE INDEX idx_geste_selection ON geste(type_geste, activite, heure_locale, categorie_vitesse);

CREATE TABLE incident (
    id            INTEGER PRIMARY KEY,
    compte_id     INTEGER REFERENCES compte(id),
    session_id    INTEGER REFERENCES session(id),
    horodatage    TEXT NOT NULL,
    classe        TEXT NOT NULL,          -- benin | technique | compte
    type          TEXT NOT NULL,
    capture       BLOB,                   -- la seule preuve possible : l'appareil ne livre rien d'autre
    traite        INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE travail (
    id            INTEGER PRIMARY KEY,
    type          TEXT NOT NULL,          -- session | sonde | releve
    cle           TEXT NOT NULL UNIQUE,   -- porte l'idempotence de la commande
    charge        TEXT NOT NULL,          -- JSON
    prevu_a       TEXT NOT NULL,
    etat          TEXT NOT NULL,          -- en_attente | en_cours | fini | echoue
    tentatives    INTEGER NOT NULL DEFAULT 0,
    processus     INTEGER,
    pris_le       TEXT
);
CREATE INDEX idx_travail_pret ON travail(etat, prevu_a);
```

La publication ajoute cinq tables, spécifiées le 2026-09-21. `source`, `source_fichier`, `variante`
et `publication` forment le registre de dérivation de `source_contenu.md`. **Pour l'instant, on
travaille en JSON** : le registre est un fichier pour tout le parc (`contenu/registre.py`,
`RegistreFichier`), et la bibliothèque un dossier rangé par modèle, type et source
(`contenu/bibliotheque.py`). Le schéma ci-dessous est la cible, derrière les mêmes interfaces.

```sql
CREATE TABLE source (
    id            INTEGER PRIMARY KEY,
    modele_id     INTEGER NOT NULL REFERENCES modele(id),
    type          TEXT NOT NULL,      -- post | story_modele | story_lifestyle | reel | carrousel
    legende       TEXT,               -- fournie par le client ; NULL pour une story
    ajoutee_le    TEXT NOT NULL,
    retiree_le    TEXT                -- une source retiree n'est plus proposee
);

-- Un fichier par source, sauf le carrousel : de deux a dix photos, dans l'ordre.
CREATE TABLE source_fichier (
    source_id     INTEGER NOT NULL REFERENCES source(id),
    rang          INTEGER NOT NULL,
    chemin        TEXT NOT NULL,
    empreinte     TEXT NOT NULL UNIQUE,
    PRIMARY KEY (source_id, rang)
);

CREATE TABLE variante (
    id                   INTEGER PRIMARY KEY,
    source_id            INTEGER NOT NULL REFERENCES source(id),
    compte_id            INTEGER NOT NULL REFERENCES compte(id),
    parametres           TEXT NOT NULL,   -- JSON, tires par notre aleatoire
    parametres_appliques TEXT NOT NULL,   -- JSON, renvoyes par la moulinette
    chemins              TEXT NOT NULL,   -- JSON : les fichiers de la variante, dans l'ordre
    empreintes           TEXT NOT NULL,   -- JSON, meme ordre
    creee_le             TEXT NOT NULL,
    UNIQUE (source_id, compte_id)         -- jamais deux fois la meme source sur un compte
);

CREATE TABLE publication (
    id              INTEGER PRIMARY KEY,
    compte_id       INTEGER NOT NULL REFERENCES compte(id),
    jour_protocole  INTEGER NOT NULL,
    date_locale     TEXT NOT NULL,        -- date de calendrier du compte, porte la regle du meme jour
    type            TEXT NOT NULL,
    variante_id     INTEGER REFERENCES variante(id),  -- NULL si aucune source disponible
    session_id      INTEGER REFERENCES session(id),
    a_la_une        INTEGER NOT NULL DEFAULT 0,       -- story epinglee en plus sur le profil
    publicateur     TEXT NOT NULL,        -- appareil | simule
    prevue_a        TEXT NOT NULL,
    publiee_a       TEXT,
    resultat        TEXT,                 -- reussie | echec_silencieux | bloquee | interrompue
    preuve          TEXT,                 -- JSON : ce que la post-condition a releve
    adresse         TEXT
);
CREATE INDEX idx_publication_jour ON publication(date_locale, type);

-- La remontee d'information : un releve par consultation des stats, NULL si non mesure.
CREATE TABLE releve (
    id              INTEGER PRIMARY KEY,
    publication_id  INTEGER NOT NULL REFERENCES publication(id),
    date_locale     TEXT NOT NULL,
    vues            INTEGER,
    likes           INTEGER,
    commentaires    INTEGER,
    partages        INTEGER,
    enregistrements INTEGER
);

CREATE TABLE donnees_profil (
    compte_id          INTEGER PRIMARY KEY REFERENCES compte(id),
    pseudo             TEXT NOT NULL,
    nom_utilisateur    TEXT NOT NULL,
    bio                TEXT NOT NULL,
    titres_stories_une TEXT NOT NULL      -- JSON : type de story -> titre
);
```

La règle « jamais la même source le même jour sur deux comptes du même modèle » se vérifie par une
jointure entre `publication`, `variante` et `compte` sur `date_locale`. Ce n'est pas une contrainte
d'unicité, parce que l'écart minimal est un paramètre du fichier de règles.

Toutes les dates seront en UTC, au format ISO 8601. La conversion en heure locale du compte se fera au
moment du calcul circadien, jamais au stockage. Deux exceptions assumées, des dates de calendrier en
heure locale du compte et non des instants : `EtatCompte.derniere_date`, comme les graines de session et
l'humeur qui en dérivent, et `publication.date_locale`, qui porte la règle du même jour. Elles seront
stockées telles quelles.

---

## 4. Ligne de commande

Écrites le 2026-10-20 dans `insta_sender/interface/cli.py` : `regles valider`, `regles schema`,
`simuler`, `compte lister`, `compte etat`. Les commandes d'appareil, de session, de flotte et de
corpus restent à écrire avec leurs chantiers. Codes d'erreur en place : `regles.structure`,
`regles.semantique`, `fichier.introuvable`, `compte.inconnu`, `parametres.invalides`, `argument`,
`interrompu`, `interne`.

Sortie JSON sur la sortie standard, journaux structurés sur l'erreur standard. Enveloppe unique :

```json
{"ok": true, "donnees": {}, "erreurs": []}
```

```
insta regles valider <fichier>          valide structure, semantique et expressions
insta regles schema [--sortie F]        emet le schema JSON pour l'editeur
insta simuler --regles F --comptes N --jours D [--rapport F]
insta compte ajouter --modele M --identifiant X [--telephone T]
insta compte lister [--etat E] [--modele M]
insta compte etat <id>
insta appareil lister                   GET /devices : les iPhones de la cle et leurs captures
insta appareil forfait [--id T]         GET /usage : ce qui reste du forfait du jour
insta appareil sonder --id T            premiere capture, premier tap, latence action-image,
                                        cadence du flux, curseur ; depouille la sonde
insta session planifier --date D        remplit la file de travaux pour la journee
insta session executer --compte C [--a-blanc]
insta flotte etat                       le rapport du matin, une seule structure
insta corpus importer --dossier D
insta corpus ajuster                    ajuste les parametres par donneur
```

Trois règles qui découlent du pilotage par un agent.

Toute commande sera **idempotente**. `session planifier` deux fois pour la même date ne créera pas deux
jeux de travaux, grâce à la clé unique de la table `travail`.

Toute erreur sortira dans `erreurs` avec un code stable, jamais en texte libre.

`--a-blanc` existera sur toute commande qui coûte de l'argent ou consomme le forfait du jour d'un
iPhone, et décrira ce qui serait fait.

Aucune commande d'allumage ni d'extinction, révisé le 2026-10-15 : un iPhone iRemotech est toujours
en ligne, et il n'y a rien à cycler.

---

## 5. Politique d'incident

| Classe | Exemples | Politique |
|---|---|---|
| Bénin | fenêtre « pas maintenant », demande de notification, bandeau de mise à jour | consommer et continuer, journaliser |
| Technique | coupure d'un WebSocket, capture vide ou noire, flux muet au-delà de quelques secondes alors qu'on agit, pointeur qui dérive (post-condition spatialement fausse) | reprise avec temporisation croissante, trois tentatives, `recalibrate` pour la dérive, puis abandon de session |
| Compte | écran de vérification, action bloquée, échec silencieux répété, drapeau levé par `account_status` | **arrêt immédiat**, capture, quarantaine du compte, aucune tentative de résolution |
| Budget | forfait du jour de l'iPhone épuisé (actions, trames, captures, envois) ou plafond de dépense atteint | fin propre de session, fermeture des canaux, refus de nouvelle session sur cet iPhone jusqu'à minuit UTC |

Le client considère les comptes comme jetables, donc la quarantaine n'ouvrira pas d'alerte bloquante :
elle sortira le compte de la file et le marquera perdu. Le coupe-circuit global reste utile pour éviter
de brûler toute une fournée sur un problème systémique. Son seuil devra figurer dans le fichier de
règles. Il n'y est pas encore.

La publication ajoute cinq cas. Une publication qui ne tient dans aucune session, même allongée, est
**non placée** : journalisée, aucune source réservée, jamais rattrapée. Une publication placée que le
garde-fou empêche de partir est **non émise** : journalisée, sa source libérée. Puis trois cas
opérationnels. Un envoi de média par ticket qui échoue est **technique** :
on retente dans une session suivante du même jour, puis on journalise la publication comme manquée.
Une bibliothèque épuisée n'est pas une erreur : la publication est journalisée sans source, sans temps
passé, et le compte continue de consommer.
Une publication refusée par Instagram, ou non vérifiée deux fois de suite, relève du **compte** : arrêt
et quarantaine, comme pour un abonnement bloqué. Une publication manquée n'est jamais rattrapée le
lendemain en doublant : le calendrier du lendemain reste celui du lendemain.

---

## 6. Critères d'acceptation

Ce qui permet de dire que la V1 est finie.

**Sur les règles.** Le fichier d'exemple valide. Cinq fautes injectées volontairement sont toutes
attrapées au chargement, avec le numéro de ligne YAML. Aucune activité ne peut déclencher une action
figurant dans les interdictions.

**Sur le simulateur.** Dix mille comptes simulés sur douze jours vérifient les propriétés tirées du
protocole client, écrites dans `tests/test_conformite_protocole.py` et `tests/test_visionnage.py`.
Depuis le 2026-09-21, `tests/test_publication.py` y ajoute le calendrier de publication et ses règles :
neuf posts, neuf stories modèle et neuf stories lifestyle de J3 à J11, les deux stories du jour 8
épinglées à la une, le premier reel à J11, aucune publication de J0 à J2 ; jamais de publication en
première ni en dernière action, jamais deux d'affilée ; le post avant les stories du jour ; jamais la
répartition de la veille ; le post pas toujours dans la première session. `tests/test_contenu.py`
vérifie, sur un parc d'un modèle, aucune source deux fois sur un compte et aucune source le même jour sur
deux comptes, avec neuf comptes lancés le même jour sur neuf sources par type.
L'absence de cible d'abonnement partagée entre deux comptes du même modèle sur sept jours relève de la
décorrélation de flotte. Elle attend V5.

**Sur la reproductibilité.** Deux exécutions à graine identique produisent des journaux d'action
identiques. Un test vérifie qu'aucun appel à `random` ou `np.random` n'existe hors de la classe
`Aleatoire`. Depuis le 2026-09-17, l'humeur du jour et l'intensité de rupture dérivent de la graine du
compte et de la date, jamais d'un générateur qui traverserait les jours : un compte repris depuis le
dépôt déroule la même suite qu'un compte simulé d'une traite. Vérifié par `tests/test_persistance.py`.
Le démonstrateur, avec `--depot DOSSIER`, relit et enregistre l'état entre deux lancements et ne rejoue
pas un jour déjà vécu.

**Sur le rejeu hors ligne.** Toute la logique de session tourne contre un corpus de captures
enregistrées, sans téléphone et sans compte. La couverture de cette voie est ce qui rend le projet
maintenable.

**Sur le réel.** Un compte déroule J0, J1 et J2 de bout en bout sur un iPhone iRemotech, avec pseudo,
nom d'utilisateur et passage en compte professionnel effectivement réalisés et vérifiés par
post-condition sur la capture. Les canaux sont fermés à la fin, y compris si la session échoue en
cours de route. Puis J3 à J11, publications comprises : chaque post, chaque story, l'épinglage à la une
du jour 8 et le premier reel publiés et vérifiés par post-condition, le média effacé de l'iPhone après
publication.

**Sur le coût.** Les actions, trames et captures consommées sont comptées par session et par iPhone
contre le forfait du jour, et une session qui l'épuiserait est coupée avant le dépassement, dont le
tarif n'est pas publié. `simulation/cout.py`, révisé le 2026-10-15, rend pour chaque journée simulée
sa part de loyer, son occupation par origine (budget prévu, minutes ajoutées pour publier, dépassement
d'une action en cours) et ses actions et trames contre le forfait du jour ; le démonstrateur les
imprime. Aucun canal ne reste ouvert après la fin d'un processus, même tué. Le temps de publication est
compté dans le budget du jour.

---

## 7. Ordre d'écriture suggéré

1. `comportement/aleatoire.py` et `comportement/distributions.py`, avec leurs tests de propriété. Tout
   en dépend.
2. `scenario/schema.py` et `scenario/chargeur.py`, jusqu'à ce que le fichier d'exemple valide.
3. `scenario/expressions.py`, le mini-langage des gardes.
4. `scenario/programme.py`, le calendrier et les déblocages de capacités.
5. `comportement/contraintes.py` : non-répétition. Seule la contrainte sur les minutes par jour est
   appliquée, par `scenario/plan_journee.py`. La décorrélation de flotte attend V5.
6. `scenario/plan_journee.py`, le placement des sessions.
7. `simulation/moteur.py` (aujourd'hui `session/moteur.py`), avec des actions factices.
8. `simulation/parcours.py` (aujourd'hui `session/parcours.py`) et la table de conformité, `tests/test_conformite_protocole.py`. **Fin de la première moitié, et rien n'a coûté un centime.**
   Depuis le 2026-09-17, `scenario/personnalite.py` (profil, humeur, rupture, ajustements du jour) et
   `compte/etat.py` (état de compte) s'intercalent ici : `parcours.py` déroule une journée à partir
   d'un état, pas d'un compte sans mémoire.
9. `depot.py` et le schéma SQL. `persistance/depot.py` est écrit en JSON, un fichier par compte,
   derrière l'interface `DepotComptes`. Reste le schéma SQL, derrière la même interface. `contenu/`
   est écrit depuis le 2026-09-21, en JSON : bibliothèque de sources, registre de dérivation,
   moulinette simulée, choix de la source, `PublicateurSimule`, et le placement des publications dans
   `scenario/placement_publications.py`.
10. Le paquet `transport` : c'est la sonde de V0, écrite comme du code du projet et non comme un
    script jetable. Écrit pour ALI Remote (décision Q1 du 2026-11-10) : contrats communs, rejeu, et
    `transport/aliremote/` (`client.py`, `traduction.py`, `appareil.py`, `flux.py`, `live.py`).
11. Le paquet `geste`, écrit : `trajectoire.py`, `reduction.py`, et `pilotes.py` avec le pilote REST,
    le pilote temps réel et le pilote de rejeu.
12. `capteur_image.py`, `lecteur_texte.py`, `catalogue`, `classificateur_ecran.py`.
13. Les actions réelles, en commençant par la navigation, puis la publication : envoi du média par
    ticket, post avec musique et légende, stories et leur épinglage à la une, reel, carrousel,
    effacement du média.
14. `executeur_session.py`, puis la ligne de commande.
