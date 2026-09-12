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
reconnaissance visuelle, jamais d'une coordonnée en dur. Un test de construction fait d'ailleurs échouer
la présence d'une coordonnée absolue hors du catalogue de sélecteurs.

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

- Les quotas se décrémentent pour des actions qui n'ont pas eu lieu.
- Les contraintes de non-répétition s'appuient sur un historique faux.
- Le registre des cibles suivies interdit à un compte frère de suivre une personne que personne n'a
  suivie.
- Et surtout, on ne détecte pas que le compte est en train de se faire brider, donc on continue.

D'où les quatre issues distinctes d'une action, et la règle qu'une action sans post-condition
observable ne doit pas exister :

| Issue | Signification | Suite |
|---|---|---|
| `REUSSIE` | post-condition vraie | on continue, quota décrémenté |
| `ECHEC_SILENCIEUX` | l'action est partie, la post-condition est fausse | compteur d'incidents, et au troisième d'affilée, arrêt et quarantaine |
| `BLOQUEE` | refus visible à l'écran | arrêt immédiat, classe compte |
| `INTERROMPUE` | un écran inattendu est apparu | récupération, puis reprise ou abandon |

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

**Les statistiques du compte.** Hors périmètre V1. Le passage en compte professionnel au jour 2 est
bien exécuté, mais rien n'est lu pour l'instant.

---

## 5. Le retour différé

Tout ce qui précède est du retour immédiat, consommé pendant la session. Il existe un second circuit,
plus lent, qui ne change pas la décision en cours mais nourrit les suivantes.

Le journal des actions alimente les quotas, l'historique de non-répétition et le registre partagé des
cibles. Plus tard, hors périmètre V1, il alimentera la réestimation des distributions et le choix du
contenu par les performances.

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
| Resultats de recherche | **en pratique uniquement des reels** pour un compte qui consomme du reel | on y ouvre un reel et on retombe dans la meme file |
| Fil d'accueil | melange : photos, carrousels, videos carrees, reels, publicites | quatre dynamiques distinctes |

### Le point important, et il n'est pas structurel

La recherche n'est pas mono-format par construction. Elle le devient.

> "Instagram ranks every post by how each user usually engages — not by format.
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
de reels passe d'environ 46 % au jour 3 a 65 % au jour 11.

**C'est un bon indicateur de reussite.** Le client demandait comment savoir qu'un
compte est chaud. La composition de son fil est une mesure plus honnete qu'un
compteur d'actions emises : elle dit ce que l'algorithme a compris, pas ce que le
bot a fait.

**C'est aussi un risque a surveiller.** Si tous les comptes du parc convergent
vers exactement la meme composition, c'est un point commun de plus entre eux. Les
chronotypes et les personnalites gestuelles decorrelent le comportement, mais rien
ne decorrele aujourd'hui la composition du fil.

### Sources

- Guide de l'algorithme Instagram 2026, Buffer, https://buffer.com/resources/instagram-algorithms/
- Refonte de la navigation, Storrito, https://storrito.com/resources/what-instagrams-navigation-redesign-actually-changed/
- Test d'une interface Reels-first en Inde et en Coree du Sud, TechCrunch, https://techcrunch.com/2025/09/29/instagram-is-testing-a-reels-first-ui-in-india-and-south-korea

Les chiffres de composition du fil restent des estimations. Seule une mesure sur
un vrai compte les remplacera.
