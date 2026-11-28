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
pilote.jouer(trajectoire)  # positions diffusees sur le canal de controle

etat_apres = reconnaitre(capteur.observer(action.besoin_verification), catalogue)
return action.post_condition(etat_apres)
```

Trois points méritent d'être soulignés.

**On ne tape jamais en aveugle sur des coordonnées.** Les positions viennent de la reconnaissance
visuelle sur la capture, un gabarit ou une zone retrouvés dans l'image, jamais d'une coordonnée en
dur. Une zone du catalogue n'est qu'une attente : elle se vérifie sur l'image avant qu'on y touche.
Un test de construction devra d'ailleurs faire
échouer la présence d'une coordonnée absolue hors du catalogue de gabarits. Il n'existe pas encore,
faute de pilote.

**On ne considère jamais une action comme faite sans l'avoir vérifiée.** C'est le point le plus
important de tout ce document, voir la section 3.

**Un écran inconnu est un état explicite**, pas un plantage. C'est le point d'entrée de la récupération.

---

## 2. Un seul capteur, trois façons de regarder

Révisé le 2026-10-15 pour iRemotech. L'appareil ne livre qu'une chose : des images JPEG. Il n'y a ni
hiérarchie d'interface, ni information système, ni texte. Le retour n'est pourtant pas binaire : il
existe trois façons de regarder la même image, et elles n'ont pas le même prix.

| Façon de regarder | Coût | Ce qu'elle donne |
|---|---|---|
| Flux, dernière trame reçue | aucun aller-retour, la trame est déjà là ; une trame du forfait de 72 000 par jour, qu'on la regarde ou non | l'écran a-t-il changé, un gabarit connu est-il présent, où |
| Capture à la demande, `GET /devices/{id}/snapshot` | un aller-retour HTTP, latence non chiffrée **[à sonder]** ; une unité du compteur `snapshots` | une image à l'instant voulu, indépendante de la cadence du flux |
| Lecture de texte sur une zone de l'image | du calcul local, de l'ordre de 50 à 300 ms selon la zone et le moteur **[à sonder]** | le libellé d'un bouton, un compteur, une légende, un nom : la seule sémantique disponible |

Le flux pousse des trames **quand l'écran change**, à débit limité, abandonne les trames périmées et
renvoie la dernière trame après quelques secondes d'immobilité. Sa cadence réelle n'est pas publiée
**[à sonder]**. La capture à la demande est là pour les moments où l'on veut l'image maintenant, pas
la dernière que le flux a bien voulu pousser.

Chaque action déclare le besoin **minimal** qui lui suffit, et une action qui réclame une lecture de
texte doit le justifier. Concrètement :

| Moment | Besoin déclaré | Pourquoi |
|---|---|---|
| Faire défiler les reels | flux | il suffit de savoir que l'écran a changé et qu'un nouveau reel est chargé |
| Décider de s'abonner | flux, puis lecture de texte sur la zone du bouton | il faut savoir si le bouton dit « Follow » ou « Following » ; sa couleur ou son gabarit peut suffire, le texte tranche |
| Vérifier l'abonnement | capture, puis lecture de texte sur la zone du bouton | la sémantique est indispensable, et on veut l'image d'après l'action, pas une trame d'avant |
| Détecter une interruption | flux | un gabarit attrape la plupart des fenêtres pour presque rien |
| Contrôle de santé en début de session | capture, et l'automatisation `account_status` hors session | une fois par session, le coût est négligeable |

### Pourquoi ce n'est pas une optimisation prématurée

Sur GeeLark, l'argument était financier et comportemental : un dump de hiérarchie coûtait 1,5 s, et
le faire avant chacun des trente-sept balayages d'une session de cinq minutes ajoutait 18 % de
facturation et, pire, une pause régulière avant chaque geste. Sur iRemotech le temps n'est plus
facturé, mais l'argument comportemental reste entier, et il se déplace.

Lire la dernière trame du flux ne coûte rien en temps : la perception courante ne crée aucune pause.
Ce qui en crée, c'est une capture à la demande, un aller-retour réseau de latence inconnue, et une
lecture de texte, du calcul de quelques dizaines à quelques centaines de millisecondes. Placer l'une ou
l'autre systématiquement avant chaque balayage reproduirait le motif régulier qu'on cherche à éviter.
Et le forfait du jour, 72 000 trames, est consommé par le flux que l'on regarde ou non : une session de
25 minutes à deux trames par seconde en prend 3 000, un flux laissé ouvert toute la journée les
épuiserait.

| | Flux seul pendant le défilement | Capture et lecture de texte avant chaque balayage |
|---|---|---|
| Pause avant un geste | aucune | un aller-retour plus une lecture, régulièrement placés |
| Rythme observable | humain | motif périodique |
| Compteur `snapshots` | inchangé | 37 captures de plus par session de cinq minutes |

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

**Si la vidéo a réellement joué, presque.** On mesure du temps écoulé sur un écran, on ne décode pas
la vidéo. Mais le flux iRemotech pousse une trame quand l'écran change : un reel qui joue produit des
trames, un reel figé sur un chargement n'en produit plus, et le flux renvoie la même trame après
quelques secondes d'immobilité. C'est un signal faible et gratuit, que la hiérarchie d'interface ne
donnait pas. Il reste à vérifier qu'il est lisible à la cadence réelle du flux **[à sonder]**.

**Si le compte est bridé sans message.** Aucun écran ne l'annonce. On ne peut que l'inférer d'une série
d'échecs silencieux, ce qui est précisément l'intérêt de les compter.

**Si le contenu appartient à la niche visée.** Le fichier de règles utilise une variable
`contenu_dans_niche` pour décider de boucler une vidéo deux ou trois fois. Cette variable suppose de
lire la légende ou les hashtags, donc une lecture de texte sur la capture, donc un coût de calcul et
une fiabilité qui dépend de la taille de la capture et d'un texte posé sur de la vidéo. Tant qu'on n'a
pas mesuré ce coût et cette fiabilité sur un iPhone iRemotech, c'est une hypothèse et non un acquis
**[à sonder]**, section 7.6.

**Ce qu'il y a sous le curseur.** Quand un pointeur est connecté, iOS dessine un curseur à l'écran. S'il
apparaît dans les trames JPEG, il masque quelques pixels à l'endroit même où l'on vient d'agir, et la
comparaison de gabarits doit l'exclure ou le reconnaître. Qu'il soit dans l'image, et à quoi il
ressemble, est **[à sonder]**.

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

### 7.2 Ensuite, lire le texte plutôt que les pixels, mais le texte est dans les pixels

Quand il faut quand même juger un contenu passif, le texte reste bien plus discriminant que l'image
elle-même. Mais sur iRemotech, Instagram ne livre plus de texte : il l'affiche. Tout ce qui était lu
dans la hiérarchie d'interface se lit désormais par reconnaissance de caractères sur la capture, avec
un coût de calcul et une fiabilité qui dépendent de la taille de la capture, de la police et du fond.
Tableau réévalué le 2026-10-15 pour l'image seule ; les coûts sont des ordres de grandeur
**[à sonder]**.

| Signal | D'où il vient | Coût | Discrimination |
|---|---|---|---|
| Hashtags de la légende | lecture de texte sur la zone de légende, en bas à gauche du reel ; la légende est souvent repliée derrière « more », et la déplier est un tap, donc une action | une lecture, parfois une action de plus | très forte quand lisible : `#nurselife`, `#scrubs` contre `#bikerlife`, `#yamaha` |
| Texte de la légende | idem | idem | forte, mais absente sur beaucoup de reels, et tronquée quand repliée |
| Nom de la piste audio | lecture de texte en bas de l'écran, texte qui défile et se tronque | une lecture, souvent partielle | faible, parfois révélatrice |
| Nom d'utilisateur de l'auteur | lecture de texte sur une ligne courte, police nette, mais posée sur la vidéo | une lecture | moyenne : beaucoup de comptes se nomment explicitement |
| Bio de l'auteur | navigation vers le profil, puis lecture de texte sur la bio, texte noir sur fond uni | une navigation, mais **le protocole la fait déjà** quand une vidéo a de bonnes statistiques, plus une lecture dans les meilleures conditions possibles | très forte : une bio dit presque toujours le métier |
| Contenu de l'image | capture plus inférence | 50 à 200 ms | moyenne, et ambiguë sur du contenu de modèle |

Le point important reste la ligne « bio de l'auteur », et il se renforce. Le client demande déjà
d'ouvrir le profil quand une vidéo performe, d'y regarder les stories à la une et les posts récents.
Cette navigation a lieu de toute façon pour des raisons de comportement. Il suffit d'en profiter pour
lire la bio, et la bio est le texte le plus facile à lire de toute l'application : noir sur fond uni,
police standard, aucune vidéo derrière. Le signal le plus fiable est presque gratuit parce qu'on
passait déjà par là, et c'est aussi le mieux lisible.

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

**Pour rien d'autre.** Il n'existe aucun endroit du système où une erreur de classification de niche
coûte un compte. C'est la raison pour laquelle investir dans un classifieur d'image resterait un
mauvais placement.

Il faut toutefois distinguer deux choses que la phrase précédente confondait quand la hiérarchie
d'interface existait. La **lecture de texte** sur la capture n'est plus un confort : c'est le seul
accès à la sémantique, pour la niche comme pour l'état d'un bouton, un compteur ou une bio. Elle est
de l'infrastructure, et elle se mesure sur chaque écran. Le **classifieur d'image**, lui, reste un
outil d'échantillonnage, et le paragraphe ci-dessus vaut pour lui seul.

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

Rien de ce qui précède n'est vérifié sur un vrai téléphone. Quatre chiffres à relever pendant la sonde
d'un mois sur un iPhone iRemotech (section 9 de `plateforme_iremotech.md`), et qui décident de tout ce
chapitre.

- Quelles sont les dimensions de la capture, `snapshot.width` et `height`, et une légende de reel y
  est-elle lisible par reconnaissance de caractères ? Si la majorité des hashtags se lit, le lexique
  suffit et le classifieur d'image devient inutile.
- Combien coûte une lecture de texte sur l'écran Reels précisément, texte posé sur de la vidéo, et
  quelle part des lectures est juste ? Et la même mesure sur une bio, le cas facile.
- Quelle latence pour une capture à la demande, et quelle cadence réelle pour le flux ?
- Le curseur iOS apparaît-il dans les trames, et où ?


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
demonstrateur client**, et c'est le choix assume tant que la sonde iRemotech
n'a pas eu lieu. Mais en execution reelle il faudra l'observer.

### La methode : deux captures et une regle de trois

La barre de progression d'un reel avance a vitesse constante sur la largeur de
l'ecran. Deux captures separees d'un intervalle connu suffisent donc :

```
duree_du_reel = (largeur_ecran / distance_parcourue) * intervalle_entre_captures
```

Avantages : aucun modele de vision, aucune lecture de texte, deux images qu'on a
de toute facon. Il suffit de reperer la ligne de pixels de la barre et son
extremite droite. La methode survit telle quelle au passage a iRemotech, c'est
meme la seule du chapitre qui ne perd rien.

### Ce qu'il faut verifier avant de s'en servir

**D'ou viennent les deux images, et a quel instant.** Sur iRemotech, deux voies.
Deux trames du flux : gratuites en temps, mais le flux pousse quand l'ecran
change et abandonne les trames perimees, donc l'intervalle entre deux trames
n'est pas choisi par nous, et l'heure de capture n'est connue qu'a la reception,
gigue reseau comprise. Deux captures a la demande, `GET /devices/{id}/snapshot`,
separees d'un intervalle que nous fixons : l'intervalle est maitrise a la latence
pres, et chacune consomme une unite du compteur `snapshots`. Laquelle est assez
precise est **[a sonder]** ; la regle de trois s'accommode d'une incertitude sur
l'intervalle tant qu'il est long devant elle, d'ou l'interet d'intervalles de
deux ou trois secondes plutot que d'une.

**La barre est-elle toujours visible ?** Sur certains ecrans elle s'estompe apres
quelques secondes d'inactivite. Si elle disparait, la mesure doit se faire tot,
juste apres le chargement.

**Precision selon la longueur.** Avec un intervalle d'une seconde et une capture
de 1080 pixels de large, a refaire avec la largeur reelle de la capture
iRemotech, qui n'est pas publiee **[a sonder]** :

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

Consequence pratique : **le catalogue de gabarits devra etre versionne par
version d'application et par taille de capture**, et la position des onglets
n'est pas un invariant.

### Ce que contient chaque surface

| Surface | Contenu | Consequence pour le modele |
|---|---|---|
| Onglet Reels | **uniquement des reels**, file verticale | une seule dynamique de visionnage |
| Resultats de recherche | **en pratique uniquement des reels** pour un compte qui consomme du reel | on y ouvre un reel et on retrouve la meme dynamique, mais pas la meme surface : voir plus bas |
| Fil d'accueil | melange : photos, carrousels, videos carrees, reels, publicites | quatre dynamiques distinctes |

### Le fil d'accueil sur le 1953, releve du 2026-11-13

Quinze captures du fil (`captures/releve_1953_fil/`, hors depot), lues par
`insta_sender/perception/ecran_fil.py` et jouees par l'executant reel (chantier F).

- **Le fil est plein de choses a ne pas toucher.** Presque chaque en-tete porte un
  bouton « Follow » (posts suggeres, publicites « Ad », « Paid partnership ») ; des
  encarts « Try it » et des rangees de cartes s'intercalent ; un reel integre qui
  finit affiche « Watch more reels » et « Watch again ». Aucun geste ne part dans la
  colonne de droite : les balayages restent dans x 150 a 480, les taps visent le coeur
  (bord gauche) ou le debut d'un pseudo.
- **L'inertie triple le trait** : un balayage de 300 px fait defiler environ 900 px.
  On ne vise donc pas un post : on lance le fil, et l'on lit ou l'on est arrive.
- **La rangee d'actions est le repere stable** : coeur a gauche, signet a droite, sur
  fond blanc, quelle que soit la largeur des compteurs. Le signet se trouve par
  correlation (0,99 ou plus sur les dix rangees, 0,38 au plus ailleurs).
- **Le post courant est une convention** : la rangee la plus basse qu'on peut toucher
  (son post occupe le plus d'ecran au-dessus d'elle). Un carrousel se reconnait au
  point bleu sous son image.
- **Le moteur tire le format sans voir l'ecran** (photo, carrousel, video, reel). En
  reel, c'est l'ecran qui decide : regarder attend, quel que soit le format ; une
  diapositive de carrousel ne se balaie que devant un vrai carrousel, sinon elle se
  regarde. Le temps passe est le meme, les gestes suivent ce qui est affiche.
- **Limites connues** : un en-tete pose sur une video (reels integres) a du texte
  blanc et ne se lit pas, son profil ne s'ouvre pas ; un coeur sous AssistiveTouch ne
  se tape pas ; une publicite ne se distingue pas d'un post, et peut etre aimee (le
  profil ouvert a l'essai etait celui du compte « instagram », depuis une publicite).
- **Essai du 2026-11-13** (`outils/essai_reel.py --moteur --activite parcourir_fil`,
  4 minutes, 566 credits) : accueil 3 sur 3, defilements 10 sur 10, deux profils
  ouverts depuis un en-tete puis quittes vers le fil, stories a la une et posts
  joues ; deux « pseudo introuvable » en haut du fil (stories et encart, aucun
  auteur), un like refuse sous AssistiveTouch. Sonde ciblee ensuite : un like fait
  (coeur rouge des la premiere relecture) et une diapositive passee (point bleu de
  366 a 385, rangee immobile). Retaper l'accueil remonte en haut du fil, ou il n'y a
  rien a aimer ni a ouvrir : c'est le comportement voulu (retaper l'onglet), il coute
  un defilement de plus.

### La recherche sur le 1953, releve du 2026-11-14

Treize captures (`captures/releve_1953_recherche/`, hors depot), lues par
`insta_sender/perception/ecran_recherche.py` et jouees par l'executant reel.

- **Le champ dit « Search with Meta AI ».** Taper ouvre la liste des recherches
  recentes du compte (celles d'avacamroll7 disaient sa niche : #jeeplife,
  #musclecars, « country side girl »). ALI tape comme un clavier externe : pas de
  clavier a l'ecran, pas de correction automatique, le « # » passe.
- **Entree mene a une page de resultats** « For you » : un resume de Meta AI, des
  puces (For you, Profiles, Audio, Tags), une grille de deux colonnes, et en bas un
  champ « Ask a follow up » qui recouvre la barre d'onglets : zone interdite, aucun
  geste n'y part.
- **Un resultat s'ouvre dans une visionneuse plein ecran** sur fond noir, qui defile
  verticalement de post en post ; sa colonne de droite ne bouge pas (decalage 0 a -2),
  mais une photo claire derriere les icones fait tomber la correlation a 0,58 : seuil
  a 0,45 pour elle. Un reel ouvert depuis Explorer garde la mise en page des Reels,
  colonne plus basse de 98 px. Deux retours par le chevron ramenent a Explorer.
- **Le vocabulaire vient de la niche du compte** (`regles/niches.yaml`) : le moteur
  tire un type de terme puis un terme, sans reprendre un terme cherche depuis moins de
  trois jours ; une visite tape de 1 a 3 termes. La recherche gagne sa sortie,
  `quitter_recherche` : des retours jusqu'a la barre d'onglets.
- **Pas encore joue en plein ecran** : ouvrir le profil de l'auteur, remonter au
  contenu precedent. Echec sans geste, le moteur coupe l'activite.
- **Essais du 2026-11-14** (`outils/essai_reel.py --moteur --activite
  recherche_thematique --niche campagne_americaine --jour 7`) : le premier, 4 min et
  352 credits, a tape #truckgirl, ouvert un carrousel, aime un post, puis s'est perdu
  sur une photo claire (colonne lue a 0,58 sous un seuil de 0,6 : seuil abaisse a 0,45
  pour la visionneuse). Le second, 3 min et 344 credits, a tape #jeeplife puis le
  compte musclecars.nyc (retour par le chevron entre les deux), ouvert un resultat et
  defile 4 fois sur 5 ; l'echec unique, une pochette musicale passagere a la place du
  menu de la colonne. Instagram ouvert par son icone et ferme a la fin les deux fois.

### Deux surfaces pour une meme file de reels

Observe par Baptiste le 2026-09-27 sur son application, a revalider sur la version
iOS installee sur l'iPhone iRemotech avant d'ecrire un gabarit : l'application
iOS et l'application Android n'ont pas exactement la meme mise en page.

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
  pixels pres. Enregistrer et republier gardent donc un seul gabarit et aucune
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
Tout ce qui suit se revérifie sur la version iOS de l'application installée sur l'iPhone iRemotech, en
anglais, avant d'écrire le moindre gabarit.

### Enregistrer

Sur une publication, bouton Save sous le contenu. Sur un reel, menu Options puis Save. Même action pour
le fichier de règles, deux parcours pour le pilote.

L'enregistrement est privé : l'auteur ne voit qu'un compteur. Le retrait d'un enregistrement est lui
aussi compté, donc jamais de cycle enregistrer puis retirer.

Meta écrit qu'enregistrer un contenu recommandé « can help the system show you similar content in the
future ». L'enregistrement niche le compte qui le fait, pas seulement le créateur qui le reçoit.

**Relevé et sondes du 2026-11-15 sur le 1953** : le signet n'est plus dans un menu. Sur un reel, il est
dans la colonne de droite, sous le partage (x 670 à 708, y 1005 à 1049 sans bannière) ; dans la
visionneuse de la recherche, au même x, y 1169 à 1213 ; sur le fil, au bord droit de la rangée
d'actions. Vide, c'est un contour ; enregistré, il est plein, blanc sur les Reels et la visionneuse,
noir sur le fil. Un tap sur le signet enregistre, et ouvre aussitôt une feuille « Add to collection »
(« Saved » cochée, puis les collections du compte) : l'exécutant la tient pour la preuve de
l'enregistrement et la referme d'un tap au-dessus d'elle, jamais dans la feuille. Un signet déjà plein
n'est jamais touché : un second tap retirerait l'enregistrement. Sur le fil, la rangée d'un post
enregistré se reconnaît à un second modèle, le signet rempli ; et le fil attend 1,5 s après chaque
balayage, l'inertie ayant fait taper un signet qui glissait encore.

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

Ne jamais toucher « Add location », qui trahirait le GPS réel de l'iPhone, en Espagne, face à
l'identité américaine visée, ni les mentions,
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
