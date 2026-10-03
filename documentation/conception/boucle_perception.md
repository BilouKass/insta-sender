# Ce que le logiciel voit

Question posée le 2026-09-12 : le logiciel est-il aveugle, ou dispose-t-il d'un retour ?

Réponse courte : il n'est pas aveugle, et c'est la partie la plus lourde du projet. Mais il ne regarde
pas tout, tout le temps, parce que regarder coûte de l'argent et abîme le rythme.

---

## 1. La boucle

Le moteur ne se contente jamais d'émettre un geste. Chaque action suit quatre temps.

```
    observer  ->  decider  ->  agir  ->  verifier
       ^                                     |
       +-------------------------------------+
```

En pseudo-code, une itération de l'arbre de comportement :

```python
etat = reconnaitre(capteur.observer(action.besoin_perception), catalogue)

if etat.ecran is Ecran.INCONNU:
    return recuperer(etat)  # interruption, popup, checkpoint

if not action.precondition(contexte | etat):
    return ResultatAction.IGNOREE  # l'element n'est pas la, on n'invente pas

trajectoire = moteur_gestes.produire(action, etat.elements[action.cible])
pilote.jouer(trajectoire)  # envoi en bloc, rejeu local

etat_apres = reconnaitre(capteur.observer(action.besoin_verification), catalogue)
return action.post_condition(etat_apres)
```

Trois points méritent d'être soulignés.

**On ne tape jamais en aveugle sur des coordonnées.** Les positions viennent de la hiérarchie ou de la
reconnaissance visuelle, jamais d'une coordonnée en dur. Un test de construction devra d'ailleurs faire
échouer la présence d'une coordonnée absolue hors du catalogue de sélecteurs. Il n'existe pas encore,
faute de pilote.

**On ne considère jamais une action comme faite sans l'avoir vérifiée.** C'est le point le plus
important de tout ce document, voir la section 3.

**Un écran inconnu est un état explicite**, pas un plantage. C'est le point d'entrée de la récupération.

---

## 2. Trois capteurs, trois coûts

Le retour n'est pas binaire. Il existe trois façons de regarder, et elles n'ont pas le même prix.

| Capteur | Coût | Ce qu'il donne |
|---|---|---|
| Système, via `dumpsys` | environ 100 ms | quelle application est au premier plan, suis-je toujours dans Instagram, y a-t-il une fenêtre par-dessus |
| Image, via le flux vidéo | quelques millisecondes une fois le flux ouvert | l'écran a-t-il changé, un gabarit connu est-il présent, où |
| Hiérarchie XML | 0,5 à 2 secondes | la sémantique complète : textes, état des boutons, compteurs, identifiants |

Chaque action déclare le capteur **minimal** qui lui suffit, et une action qui réclame le XML doit le
justifier. Concrètement :

| Moment | Capteur utilisé | Pourquoi |
|---|---|---|
| Faire défiler les reels | image | il suffit de savoir que l'écran a changé et qu'un nouveau reel est chargé |
| Décider de s'abonner | XML | il faut lire si le bouton dit « Follow » ou « Following » |
| Vérifier l'abonnement | XML, sur le sous-arbre du bouton seulement | la sémantique est indispensable |
| Détecter une interruption | image, puis XML si l'image ne suffit pas | l'image attrape 90 % des popups pour presque rien |
| Contrôle de santé en début de session | système puis XML | une fois par session, le coût est négligeable |

### Pourquoi ce n'est pas une optimisation prématurée

Une session de reels de cinq minutes contient environ trente-sept balayages. Un dump avant chacun
coûterait environ cinquante-cinq secondes.

| | Sans dump systématique | Avec dump avant chaque balayage |
|---|---|---|
| Durée de session | 5 min 0 s | 5 min 55 s |
| Surcoût de facturation | référence | **+18 %** |
| Rythme observable | humain | pauses de 1,5 s avant chaque balayage |

Le second problème est pire que le premier. Une pause d'une seconde et demie systématiquement placée
juste avant chaque balayage est un motif parfaitement régulier, et donc exactement ce qu'on cherche à
éviter. Le coût de la perception n'est pas seulement financier, il est comportemental.

C'est la même logique qu'un humain : on jette un œil en permanence, on regarde attentivement seulement
au moment de faire quelque chose qui compte.

---

## 3. La post-condition, ou pourquoi le retour est vital

Instagram ne dit pas toujours non. Une limitation se manifeste très souvent par un **échec silencieux** :
on appuie sur « Follow », rien ne se passe visiblement, et le bouton revient à son état initial une
seconde plus tard.

Sans vérification, le journal écrit « trois abonnements réalisés » alors qu'aucun n'est passé. Les
conséquences ne s'arrêtent pas au journal.

- Les quotas comptent des consommations qui n'ont pas eu lieu.
- Les contraintes de non-répétition s'appuient sur un historique faux.
- Le registre partagé des cibles, prévu pour V5, interdirait à un compte frère de suivre une personne
  que personne n'a suivie.
- Et surtout, on ne détecte pas que le compte est en train de se faire brider, donc on continue.

D'où les quatre issues distinctes d'une action, et la règle qu'une action sans post-condition
observable ne doit pas exister :

| Issue | Signification | Suite |
|---|---|---|
| `REUSSIE` | post-condition vraie | on continue, consommation du quota enregistrée |
| `ECHEC_SILENCIEUX` | l'action est partie, la post-condition est fausse | compteur d'incidents, et au troisième d'affilée, arrêt et quarantaine |
| `BLOQUEE` | refus visible à l'écran | arrêt immédiat, classe compte |
| `INTERROMPUE` | un écran inattendu est apparu | récupération, puis reprise ou abandon |

Ces issues concernent l'exécuteur sur téléphone, pas encore écrit. Le moteur de simulation journalise
une action faite ou l'une de cinq raisons de ne pas agir.

---

## 4. Ce que le logiciel ne peut pas voir

À connaître, pour ne pas se raconter d'histoires.

**Si la vidéo a réellement joué.** On mesure du temps écoulé sur un écran, on ne décode pas le flux.
Un reel figé sur un chargement ressemble, de notre point de vue, à un reel regardé.

**Si le compte est bridé sans message.** Aucun écran ne l'annonce. On ne peut que l'inférer d'une série
d'échecs silencieux, ce qui est précisément l'intérêt de les compter.

**Si le contenu appartient à la niche visée.** Le fichier de règles utilise une variable
`contenu_dans_niche` pour décider de boucler une vidéo deux ou trois fois. Cette variable suppose de
lire la légende ou les hashtags, donc un dump XML, donc un coût. Tant qu'on n'a pas mesuré ce coût sur
un vrai téléphone, c'est une hypothèse et non un acquis. C'est l'un des points que la première sonde
doit trancher.

**Les statistiques du compte.** Hors périmètre V1. Le passage en compte professionnel est déclaré au
jour 2 et sera exécuté par le pilote, mais rien n'est prévu pour lire les statistiques.

---

## 5. Le retour différé

Tout ce qui précède est du retour immédiat, consommé pendant la session. Il existe un second circuit,
plus lent, qui ne change pas la décision en cours mais nourrit les suivantes.

Il est prévu que le journal des actions alimente l'historique de non-répétition et le registre partagé
des cibles. Aujourd'hui, le moteur compte chaque quota au moment où il émet l'action, et journalise
cette action en parallèle. Seule la contrainte de non-répétition sur les minutes par jour est appliquée.
Elle lit les budgets planifiés des jours précédents, conservés dans l'état du compte, pas le journal.
Depuis le 2026-09-17, elle est en mode `etendue_min` : les deux derniers budgets et celui du jour ne
tiennent jamais tous dans une minute. L'ancien mode, deux minutes d'écart avec chacun des trois
derniers jours, forçait une alternance jour haut, jour bas. Les autres contraintes de non-répétition
sont déclarées, pas appliquées. Les contraintes de flotte, prévues pour V5, supposent un registre
partagé entre comptes et ne sont pas appliquées. L'état du compte porte aussi l'humeur de la veille et
les quotas consommés : c'est le second circuit qui existe déjà, du jour au lendemain. Plus tard, hors
périmètre V1, le journal alimentera aussi la réestimation des distributions et le choix du contenu par
les performances.

C'est pour cela que le journal enregistre le résultat vérifié et non l'intention. Un système qui
journalise ce qu'il a voulu faire plutôt que ce qui s'est passé produit des statistiques fausses, et une
boucle d'apprentissage bâtie dessus apprend le contraire de ce qu'il faudrait.

---

## 6. La conséquence sur les tests

`reconnaitre()` est une **fonction pure** : `(observation, catalogue) -> EtatEcran`. Aucun accès
appareil, aucune entrée-sortie.

C'est ce qui permet d'enregistrer des observations réelles une fois, puis de rejouer toute la logique de
perception, de décision et de vérification hors ligne, sans téléphone, sans compte et sans dépense.
Toute exception à cette règle détruit la stratégie de test, et c'est pourquoi elle est écrite comme une
contrainte et non comme une préférence.

---

## 7. Reconnaître la niche : motarde ou infirmière ?

Question posée le 2026-09-12. Elle mérite sa section, parce que la réponse intuitive est mauvaise.

### 7.1 D'abord, ne pas classer : aller chercher

La réponse la moins chère et la plus fiable n'est pas un classifieur, c'est la navigation.

Le protocole client dit déjà, au jour 3, d'aller dans la barre de recherche et de taper `#infirmiere`,
puis de chercher des profils connus de la niche. **Tout contenu atteint par ce chemin appartient à la
niche par construction.** Aucune analyse n'est nécessaire, on sait ce qu'on est allé chercher.

C'est un renversement important : la question « comment reconnaître une infirmière » ne se pose que pour
le contenu **passif**, celui que l'algorithme pousse tout seul dans le fil et les reels. Et ce contenu
passif est précisément celui qu'on cherche à influencer, pas celui sur lequel on doit agir finement.

Conséquence de conception : privilégier les activités de recherche pendant les premiers jours, où la
niche n'est pas encore établie et où le fil ne propose rien d'exploitable. Le classifieur ne sert qu'à
mesurer les progrès, pas à décider.

### 7.2 Ensuite, lire le texte plutôt que les pixels

Quand il faut quand même juger un contenu passif, l'image est le dernier endroit où regarder. Instagram
livre du texte, et le texte est bien plus discriminant que les pixels.

| Signal | D'où il vient | Coût | Discrimination |
|---|---|---|---|
| Hashtags de la légende | dump XML | inclus dans un dump déjà nécessaire | très forte : `#nurselife`, `#scrubs` contre `#bikerlife`, `#yamaha` |
| Texte de la légende | dump XML | idem | forte, mais absente sur beaucoup de reels |
| Nom de la piste audio | dump XML | idem | faible, parfois révélatrice |
| Nom d'utilisateur de l'auteur | dump XML | idem | moyenne : beaucoup de comptes se nomment explicitement |
| Bio de l'auteur | navigation vers le profil | une navigation, mais **le protocole la fait déjà** quand une vidéo a de bonnes statistiques | très forte : une bio dit presque toujours le métier |
| Contenu de l'image | capture plus inférence | une capture plus 50 à 200 ms | moyenne, et ambiguë sur du contenu de modèle |

Le point important est la ligne « bio de l'auteur ». Le client demande déjà d'ouvrir le profil quand une
vidéo performe, d'y regarder les stories à la une et les posts récents. Cette navigation a lieu de toute
façon pour des raisons de comportement. Il suffit d'en profiter pour lire la bio : le signal le plus
fiable est gratuit parce qu'on passait déjà par là.

### 7.3 Le lexique vit dans un fichier, pas dans le code

Le vocabulaire d'une niche change avec la niche, et le client la connaît mieux que nous. Il n'a donc
rien à faire dans le code Python.

```yaml
niches:
  infirmiere:
    hashtags_forts: [nurse, nurselife, nursesofinstagram, scrubs, rn, icu]
    hashtags_faibles: [hospital, medical, healthcare, nightshift]
    mots_legende: [shift, patient, ward, scrubs, hospital]
    mots_bio: [rn, nurse, nursing, "student nurse"]
    comptes_graines: ["...", "..."]
    hashtags_exclus: [cosplay, halloween]     # une infirmiere de deguisement n'en est pas une
  motarde:
    hashtags_forts: [bikergirl, motorcycle, ducati, yamaha, motogirl]
    ...
```

Un score simple suffit : un hashtag fort vaut beaucoup, un faible un peu, un exclu annule. On obtient un
score continu entre 0 et 1, et la variable `contenu_dans_niche` du fichier de règles devient un seuil,
lui aussi réglable.

La ligne `hashtags_exclus` n'est pas anecdotique. Sur ces deux niches précisément, le déguisement et le
cosplay polluent massivement les résultats, et un lexique sans exclusions classe une infirmière
d'Halloween comme une infirmière.

### 7.4 La précision requise n'est pas la même selon l'usage

C'est ce qui rend le problème beaucoup plus facile qu'il n'en a l'air.

**Pour décider d'une action**, par exemple boucler une vidéo deux ou trois fois, la décision est déjà
probabiliste. Un classifieur à 75 % de justesse appliqué à une probabilité de 0,58 ne casse rien : il
déplace légèrement une distribution, il ne prend pas une décision binaire.

**Pour mesurer l'avancement du warmup**, c'est-à-dire quelle part du fil est devenue thématique, on
moyenne sur des centaines de contenus. Le bruit d'un classifieur imparfait s'annule, seul le biais
compte. Un classifieur médiocre mais **constant** mesure très bien une tendance.

**Pour rien d'autre.** Il n'existe aucun endroit du système où une erreur de classification coûte un
compte. C'est la raison pour laquelle investir dans un modèle de vision serait un mauvais placement.

### 7.5 Ce que la vision apporte, et quand

Un classifieur d'image à vocabulaire ouvert, du type CLIP, tourne localement sur l'orchestrateur à
partir d'une capture, sans appel réseau et sans coût par requête. Il répond à « cette image ressemble-t-elle
davantage à une infirmière en blouse ou à une motarde en cuir ».

Il ne sert que dans un cas : le contenu sans texte exploitable. Et même là, il devrait tourner sur un
**échantillon** et non sur chaque élément, puisqu'il sert à mesurer une proportion.

Un modèle de langage visuel donnerait de meilleurs résultats, mais à un coût par appel et avec un envoi
d'images hors de la machine. Sa place est hors ligne, pour construire et valider le lexique une fois,
pas dans la boucle de session.

### 7.6 À mesurer sur la première sonde

Rien de ce qui précède n'est vérifié sur un vrai téléphone. Trois chiffres à relever dès que l'accès
GeeLark est ouvert, et qui décident de tout ce chapitre.

- Quelle part des reels du fil expose des hashtags lisibles dans le dump XML ? Si c'est la majorité, le
  lexique suffit et la vision devient inutile.
- Combien coûte un dump sur l'écran Reels précisément, qui est le plus lourd de l'application ?
- Le serveur scrcpy démarre-t-il sur un cloud phone GeeLark, et quelle latence pour une image ?

Premiers chiffres, sonde du 2026-10-03 sur le lanceur et non sur Instagram : `uiautomator dump`
2,6 s pour 9,6 ko, `screencap` PNG 2,7 s pour 194 ko, une commande `adb shell` 290 à 385 ms. Un dump
par action est donc hors de prix ; les trois questions ci-dessus restent ouvertes.


---

## 8. Mesurer la longueur d'un reel

Question ouverte au 2026-09-12, avec une methode proposee par Baptiste qui tient
la route et qui ne demande aucun modele de vision.

### Pourquoi c'est necessaire

Tout le modele de visionnage repose sur la longueur du reel affiche. C'est elle
qui distingue un abandon precoce d'un visionnage complet, et c'est elle qui
explique qu'un reel long ne soit presque jamais revisionne. Sans elle, on
retombe sur un temps de visionnage tire dans le vide, sans rapport avec le
contenu.

En simulation, la longueur est tiree dans une loi. **C'est suffisant pour le
demonstrateur client**, et c'est le choix assume tant qu'il n'y a pas d'acces
GeeLark. Mais en execution reelle il faudra l'observer.

### La methode : deux captures et une regle de trois

La barre de progression d'un reel avance a vitesse constante sur la largeur de
l'ecran. Deux captures separees d'un intervalle connu suffisent donc :

```
duree_du_reel = (largeur_ecran / distance_parcourue) * intervalle_entre_captures
```

Avantages : aucun modele de vision, aucune lecture de texte, deux captures qui
coutent quelques millisecondes chacune sur le flux video. Il suffit de reperer la
ligne de pixels de la barre et son extremite droite.

### Ce qu'il faut verifier avant de s'en servir

**La barre est-elle toujours visible ?** Sur certains ecrans elle s'estompe apres
quelques secondes d'inactivite. Si elle disparait, la mesure doit se faire tot,
juste apres le chargement.

**Precision selon la longueur.** Avec un intervalle d'une seconde sur un ecran de
1080 pixels de large :

| Longueur du reel | Deplacement de la barre | Precision |
|---|---|---|
| 6 s | 180 px | excellente |
| 30 s | 36 px | bonne |
| 90 s | 12 px | limite, prendre un intervalle plus long |

Regle simple : si le deplacement est inferieur a environ 15 pixels, refaire la
mesure avec un intervalle de deux ou trois secondes.

**La lecture n'est valide qu'en lecture continue.** Une mise en pause ou un
rechargement fausse la mesure. Un deplacement nul ou negatif doit etre traite
comme invalide, pas comme une longueur infinie.

**Le deplacement negatif est un cadeau.** Si la barre a recule entre les deux
captures, c'est que le reel a reboucle. On obtient donc gratuitement le detecteur
de rebouclage, celui-la meme dont le comportement de depassement a besoin pour
savoir quand l'utilisateur est cense etre surpris.

### Repli

Si la barre s'avere illisible, le modele fonctionne encore : on tire la longueur
dans la loi comme en simulation, et on accepte que le ratio vu soit une
estimation. On perd la coherence entre le contenu et le comportement, mais pas le
systeme.


---

## 9. Les surfaces d'Instagram et ce qu'elles contiennent

Verifie le 2026-09-12 apres une remarque de Baptiste. La distinction compte,
parce qu'elle determine ou le warmup peut rencontrer quel format.

### La barre de navigation a change

Instagram a refondu sa navigation en 2025-2026. L'ordre actuel est **Accueil,
Reels, Messages, Recherche, Profil**, la creation ayant quitte le centre au
profit des messages. Adam Mosseri l'a justifie ainsi : l'essentiel de la
croissance vient des messages, des Reels et du contenu recommande. Le changement
est presente comme definitif et non comme un test.

Consequence pratique : **le catalogue de selecteurs devra etre versionne par
version d'application**, et la position des onglets n'est pas un invariant.

### Ce que contient chaque surface

| Surface | Contenu | Consequence pour le modele |
|---|---|---|
| Onglet Reels | **uniquement des reels**, file verticale | une seule dynamique de visionnage |
| Resultats de recherche | **en pratique uniquement des reels** pour un compte qui consomme du reel | on y ouvre un reel et on retrouve la meme dynamique, mais pas la meme surface : voir plus bas |
| Fil d'accueil | melange : photos, carrousels, videos carrees, reels, publicites | quatre dynamiques distinctes |

### Deux surfaces pour une meme file de reels

Observe par Baptiste le 2026-09-27 sur son application, a revalider sur la version
installee par GeeLark avant d'ecrire un selecteur.

Un reel ouvert depuis les resultats de recherche, ou depuis la grille d'un profil,
s'affiche en **plein ecran : la barre de navigation du bas disparait**. Le meme reel
dans l'onglet Reels la garde. Elle ne revient pas en balayant, et un retour ramene a
l'ecran d'ou l'on vient, la recherche ou le profil.

Quatre consequences, toutes verifiees dans `tests/test_ecrans.py`.

- **Deux noeuds de navigation**, `reels_onglet` et `reels_plein_ecran`, pour un seul
  comportement de visionnage. Le corps de l'activite ne se duplique pas :
  `visionner_reel`, `defiler_reels` et `retour_arriere` declarent `ecran: herite`,
  c'est-a-dire l'ecran de l'activite appelante.
- **Depuis le plein ecran, aucun onglet n'est atteignable.** Il faut d'abord
  remonter. C'est la procedure d'echappement de `PileEcrans`, qui sert aussi au
  rattrapage avant une publication et a la sortie d'une interruption.
- **Le retour est un depilement, pas une arete.** Un profil ouvert depuis un reel
  plein ecran ramene a ce reel plein ecran, pas a l'onglet Reels. Un graphe d'aretes
  seul ne sait pas l'exprimer, d'ou la pile.
- **Les boutons d'interet sont au meme endroit sur les deux surfaces**, a quelques
  pixels pres. Enregistrer et republier gardent donc un seul selecteur et aucune
  action ne se duplique par surface. C'etait le risque le plus couteux, il est
  ecarte.

Le graphe vit dans `insta_sender/perception/catalogue/navigation.yaml`, versionne par
version d'application, et la pile dans `insta_sender/perception/ecrans.py`.

### Le point important, et il n'est pas structurel

La recherche n'est pas mono-format par construction. Elle le devient.

> "Instagram ranks every post by how each user usually engages, not by format.
> If someone often watches and shares videos, they'll see more videos. If they
> tap on photos, they'll see more photos."
>
> Guide de l'algorithme Instagram, Buffer, edition 2026

Autrement dit, **le melange de formats qu'un compte rencontre est un RESULTAT de
son comportement, pas un parametre de son environnement**. Un compte de warmup qui
ne consomme que du reel verra sa recherche et son fil converger vers le reel, et
de nombreux utilisateurs rapportent exactement cela.

Trois consequences.

**Le fichier de regles modelise la derive.** Les poids de format dans le fil sont
des modeles en paliers sur le jour de protocole, et non des constantes. La part
de reels passe d'environ 46 % au jour 3 à 64 % au jour 11.

**C'est un bon indicateur de reussite.** Le client demandait comment savoir qu'un
compte est chaud. La composition de son fil est une mesure plus honnete qu'un
compteur d'actions emises : elle dit ce que l'algorithme a compris, pas ce que le
bot a fait.

**C'est aussi un risque a surveiller.** Si tous les comptes du parc convergent
vers exactement la meme composition, c'est un point commun de plus entre eux. La
personnalité de chaque compte décorrèle déjà, depuis le 2026-09-17, le placement des
sessions par l'heure de pointe, le temps passé sur chaque reel par la patience, la
part de fil et de reels par le goût du fil, les profils ouverts par la curiosité et
la vitesse des gestes par le trait `vitesse`. Elle ne touche pas à la composition
du fil elle-même, qui reste un modèle en paliers commun à tous. Les personnalités
gestuelles décorrèleront les gestes quand le pilote existera. La cible, pour ce que
le client ne borne pas, est une part de variance due au compte entre 0,4 et 0,8 ;
la mesure vit dans `uv run python outils/mesure_variabilite.py` et les cibles dans
`tests/test_variabilite.py`.

### Sources

- Guide de l'algorithme Instagram 2026, Buffer, https://buffer.com/resources/instagram-algorithms/
- Refonte de la navigation, Storrito, https://storrito.com/resources/what-instagrams-navigation-redesign-actually-changed/
- Test d'une interface Reels-first en Inde et en Coree du Sud, TechCrunch, https://techcrunch.com/2025/09/29/instagram-is-testing-a-reels-first-ui-in-india-and-south-korea

Les chiffres de composition du fil restent des estimations. Seule une mesure sur
un vrai compte les remplacera.

---

## 10. Les actions d'intérêt, vues depuis l'écran

Le partage en message a été retiré du warmup le 2026-09-15. Le repost est le seul partage.

Vérifié en ligne le 2026-09-15 : une recherche, puis une contre-vérification par un second agent chargé
de réfuter chaque affirmation. Les pages d'aide d'Instagram ne sont pas datées et changent de libellé.
Tout ce qui suit se revérifie sur la version de l'application installée sur GeeLark, en anglais, avant
d'écrire le moindre sélecteur.

### Enregistrer

Sur une publication, bouton Save sous le contenu. Sur un reel, menu Options puis Save. Même action pour
le fichier de règles, deux parcours pour le pilote.

L'enregistrement est privé : l'auteur ne voit qu'un compteur. Le retrait d'un enregistrement est lui
aussi compté, donc jamais de cycle enregistrer puis retirer.

Meta écrit qu'enregistrer un contenu recommandé « can help the system show you similar content in the
future ». L'enregistrement niche le compte qui le fait, pas seulement le créateur qui le reçoit.

### Republier

Lancé le 2025-08-06. Bouton Repost sur un reel ou une publication publics. Un texte est possible, par
une bulle près de la photo de profil, puis Save. Nous n'en mettons jamais : un texte posé sur le
contenu d'autrui est une prise de parole, et `republier_avec_texte` est interdit.

Le repost rejoint un onglet Reposts du profil, peut être recommandé aux abonnés, et apparaît dans
l'onglet Friends de Reels. Les commentaires sur un repost arrivent en messages chez celui qui republie.

Le bouton manque sur un contenu privé, sur un repost, quand l'auteur a désactivé les reposts, ou quand
la fonction n'est pas déployée pour le compte. L'exécuteur doit traiter cette absence comme un tirage
défavorable, pas comme une erreur.

Inconnu à ce jour : si l'auteur est notifié d'un repost.

### La note

Depuis la boîte de messages, en touchant sa photo en haut de l'écran, ou la bulle dont le libellé varie
selon les versions : « Note… », « Leave a note », « Your note ». Aussi depuis son propre profil. Soixante
caractères au plus, une seule note active, visible 24 heures, et une nouvelle remplace l'ancienne.

La musique s'ajoute par « Add music ». Elle n'est pas disponible dans tous les pays.

L'audience se limite aux abonnés réciproques ou aux amis proches, et un test d'avril 2026 l'ouvre à tous
les abonnés. Pour un compte neuf, le public est à peu près vide.

**Deux points non documentés**, à observer sur téléphone et à ne pas coder en dur : qu'une note
musicale passe avec un champ texte vide, et le nom de la liste de musiques suggérées. Si Share reste
grisé sans texte, la décision revient au client, parce qu'un texte même court suppose de la génération,
ou une liste fixe qui se répéterait d'un compte à l'autre.

Ne jamais toucher « Add location », qui trahirait le GPS du téléphone face au proxy, ni les mentions,
ni « Share from Spotify », qui lie un compte tiers.

Les notes acceptent des commentaires dans certains pays depuis 2026, et les « notes sur les reels » ont
existé de juillet 2024 à avril 2025. Commenter une note est interdit comme tout commentaire, d'où
`commenter_note_autrui`.

### Le seuil de 3 secondes

La fiche Reels Chaining de Meta cite un visionnage de moins de 3 secondes comme signal **négatif**. C'est
le seuil retenu pour « passé très vite » : en dessous, le compte n'aime pas le contenu, ne l'enregistre
pas et ne le republie pas.

### Sources

- Notes : https://help.instagram.com/427590629371317/ et
  https://about.instagram.com/blog/tips-and-tricks/instagram-notes-ideas, 2025-10-07
- Commentaires sur les notes : https://help.instagram.com/989055866966589/, contenu indisponible depuis
  la France
- Repost : https://about.fb.com/news/2025/08/new-instagram-features-help-you-connect/, 2025-08-06, et
  https://help.instagram.com/1743992069496286/
- Enregistrer : https://help.instagram.com/1744643532522513 et
  https://transparency.meta.com/features/explaining-ranking/ig-feed-recommendations/, 2026-06-29
- Signal négatif sous 3 secondes :
  https://transparency.meta.com/features/explaining-ranking/ig-reels-chaining/, 2025-11-11
