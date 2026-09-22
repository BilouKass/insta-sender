# Questions de cadrage — à remplir avant le développement

Document à transmettre tel quel. Aucune connaissance technique n'est nécessaire pour répondre.

Le but n'est pas de te faire valider des choix informatiques, c'est l'inverse : décrire ce que l'outil
doit accomplir et comment on s'en servira. Chaque réponse ferme une porte et en ouvre une autre côté
développement, et certaines de ces portes sont très coûteuses à rouvrir plus tard.

Réponds en une ou deux phrases par question. « Je ne sais pas encore » est une réponse valable et
utile : elle me dit où prévoir de la souplesse.

---

## 1. À quoi servent les comptes une fois prêts

**1.1** Décris une semaine type d'un compte arrivé à maturité. Que se passe-t-il concrètement dessus,
jour par jour ?

**1.2** Qui publie ? Toi, une personne dédiée, plusieurs personnes, une agence ?

**1.3** Combien de publications par semaine et par compte ?

**1.4** Faut-il répondre aux commentaires et aux messages privés ? Si oui, qui s'en charge et sous quel
délai ?

**1.5** Le compte doit-il vendre quelque chose, envoyer les gens vers un site, ou simplement exister et
grossir ?

**1.6** Quand une personne prendra la main sur un compte, elle le fera depuis quoi ? Son propre
téléphone, l'interface web du fournisseur de téléphones, ou notre outil ?
*Cette question a l'air anodine et ne l'est pas.* Nos comptes seront préparés par un système qui imite
le comportement d'un humain sur un écran tactile. Si un humain reprend ensuite le compte à la souris via
une interface web, la manière d'interagir change brutalement du jour au lendemain. Il faut savoir à
l'avance si on doit prévoir un chemin pour que la reprise humaine passe par le même canal.

---

## 2. Le public visé

**2.1** Dans quels pays vivent les gens que ces comptes doivent toucher ? Un seul pays, ou plusieurs ?

**2.2** Dans quelle langue publie-t-on ? Une seule ou plusieurs ?

**2.3** Attention, ce n'est pas la même question : dans quel pays doivent **habiter** les comptes
eux-mêmes ? Un compte peut viser un public américain tout en étant présenté comme français, ou l'inverse.
*Pourquoi c'est important :* si les comptes vivent dans plusieurs pays, chacun doit avoir son propre
fuseau horaire, sa propre langue d'interface et sa propre connexion internet localisée. Cela multiplie le
travail de préparation par le nombre de pays. Un seul pays au départ est beaucoup plus simple.

**2.4** Quel est le sujet des comptes ? Un thème unique, ou plusieurs thèmes différents ?

**2.5** Deux comptes du parc doivent-ils avoir l'air d'appartenir à deux personnes clairement
différentes, ou peuvent-ils se ressembler ?

---

## 3. Le volume et l'argent

**3.1** Combien de comptes actifs veux-tu dans 3 mois, dans 6 mois, dans 12 mois ? Un ordre de grandeur
suffit, mais donne un chiffre.
*Pourquoi c'est important :* c'est la question qui change le plus la façon de construire l'outil. Dix
comptes et mille comptes ne se pilotent pas avec la même machinerie, et bâtir la machinerie des mille
alors qu'on en fera dix coûte des semaines pour rien.

**3.2** Combien es-tu prêt à dépenser par mois en infrastructure au démarrage ? Et quel est le plafond
que tu ne veux pas dépasser ?

**3.3** Combien vaut un compte mûr, pour nous ? Et combien nous coûte d'en perdre un, en temps et en
argent ?

**3.4** Perdre un compte, c'est un incident grave qui doit déclencher une alerte, ou un coût normal
qu'on absorbe ?
*Pourquoi c'est important :* cela décide si l'outil s'arrête et prévient au premier problème, ou s'il
continue et compte les pertes. Les deux se défendent, mais il faut choisir.

---

## 4. Le rythme et la patience

**4.1** Combien de temps es-tu prêt à attendre entre la mise en route d'un compte et sa première
utilisation réelle ? Une semaine, trois semaines, deux mois ?

**4.2** Tu préfères dix comptes très solides, ou cinquante comptes plus fragiles ?

**4.3** À quelle date veux-tu voir le premier compte réellement utilisé ? Une date, même approximative.

---

## 5. Qui se sert de l'outil

**5.1** Qui utilisera l'outil au quotidien ? Toi, moi, un employé, personne parce que ça tourne seul ?

**5.2** Cette personne doit-elle pouvoir modifier elle-même le comportement des comptes, ou seulement
lancer l'outil et regarder le résultat ?
*Pourquoi c'est important :* si quelqu'un de non technique doit régler le comportement, il faut lui
construire une interface compréhensible et des garde-fous. C'est un travail à part entière, à budgéter.

**5.3** Le matin, en trois informations maximum, que veux-tu voir sur un écran pour savoir que tout va
bien ?

**5.4** Que doit-il se passer si un compte a un problème à trois heures du matin ? On te réveille, on
attend le matin, on ne fait rien de particulier ?

---

## 6. La nature de l'outil

**6.1** Est-ce un outil interne que nous seuls utiliserons, ou un produit que nous vendrons à d'autres ?
*C'est la question qui change le plus de choses dans ce document.* Un outil interne peut prendre des
raccourcis partout. Un produit vendu doit être installable par quelqu'un d'autre, configurable sans
notre aide, et surtout il ne peut pas partager entre tous ses clients les mêmes données de comportement,
sous peine que tous les comptes de tous les clients se ressemblent.

**6.2** Si nous le vendons : à qui, et l'utiliseraient-ils depuis chez eux ou via un service en ligne
que nous hébergeons ?

**6.3** Y a-t-il des choses que l'outil ne doit jamais faire, même si c'est techniquement possible ?

**6.4** À quel point la discrétion prime-t-elle sur la vitesse ? Autrement dit, préfères-tu un outil lent
et prudent, ou rapide et plus exposé ?

---

## 7. L'enregistrement des comportements humains

Une partie du projet consiste à enregistrer de vraies personnes en train d'utiliser Instagram, pour que
les comptes se comportent ensuite de façon crédible. Ces questions portent sur cette collecte.

**7.1** Combien de personnes peux-tu réunir pour cet enregistrement, et pendant combien de jours ?

**7.2** Ces personnes seront-elles à nouveau disponibles plus tard pour compléter la collecte, ou est-ce
une occasion unique ?
*Pourquoi c'est important :* si c'est unique, il faut collecter beaucoup plus large dès la première fois,
parce qu'on ne pourra pas revenir combler les trous.

**7.3** Peux-tu obtenir des profils variés : âges différents, gauchers et droitiers, gros et petits
utilisateurs d'Instagram ?
*Pourquoi c'est important :* si toutes les personnes enregistrées se ressemblent, tous nos comptes se
ressembleront aussi.

**7.4** Ces personnes seront-elles informées que leur façon d'utiliser leur téléphone est enregistrée et
réutilisée, et donneront-elles leur accord par écrit ?
*Pourquoi c'est important :* la façon dont une personne bouge le doigt sur un écran est une donnée
personnelle au sens du règlement européen sur les données. Un accord écrit et une note expliquant ce
qu'on collecte et pour quoi coûtent une heure à préparer et évitent un vrai problème plus tard.

**7.5** Quelles activités précises doivent-elles réaliser pendant l'enregistrement, et à quels moments de
la journée ? Par exemple : parcourir les Reels le soir au lit, parcourir le fil d'actualité le matin.

---

## 8. Ce que tu veux vraiment

**8.1** En une phrase, sans parler d'outil ni de technique : quel est le résultat que tu veux obtenir
dans un an ?

**8.2** Qu'est-ce qui te ferait dire, dans six mois, que ce projet a été une perte de temps ?

---

## 9. D'où vient le contenu publié

Nouvelle série, ajoutée après ta première réponse. Tu as confirmé que tout est automatisé et que tu ne
postes pas toi-même, ce qui rend cette question centrale : il faut bien que les vidéos et les photos
viennent de quelque part.

**9.1** Qui produit les médias au départ ? La modèle qui shoote son contenu, toi qui les récupères
ailleurs, un mélange des deux ?

**9.2** Est-ce que la **même** vidéo doit pouvoir être publiée sur plusieurs comptes à la fois ?
*Pourquoi c'est important :* c'est la question la plus structurante de cette série. Si oui, il faut un
module qui fabrique une variante unique du fichier pour chaque compte, sinon Instagram reconnaît le
doublon et la portée s'effondre. Si non, il faut autant de médias originaux que de publications, et le
tableau ci-dessous devient ton vrai goulot d'étranglement.

| Parc | Médias pour les 11 jours de warmup | Médias par jour ensuite |
|---|---|---|
| 10 comptes | 90 | 10 à 30 |
| 50 comptes | 450 | 50 à 150 |
| 200 comptes | 1 800 | 200 à 600 |

**9.3** Combien de médias originaux peux-tu réellement fournir par semaine, aujourd'hui ?
Un chiffre, même approximatif. C'est lui qui dit combien de comptes le système peut nourrir.

**9.4** Es-tu prêt à ce que le logiciel **choisisse seul** quoi publier et quand, ou veux-tu valider
avant chaque publication ?
*Pourquoi c'est important :* la validation manuelle plafonne le parc à ce qu'une personne peut relire
chaque jour. L'autonomie complète demande une logique de choix, donc du temps de développement en plus.

**9.5** Si le logiciel choisit seul, sur quel critère veux-tu qu'il décide ? Par exemple : essayer un peu
de tout puis pousser ce qui fait le plus de vues, suivre un calendrier que tu fixes, ou alterner les
formats.
*Pourquoi c'est important :* tu as déjà décrit une logique proche, avec des reels d'essai puis davantage
de reels si le compte performe. On peut la coder, mais il faut la formuler précisément, et elle n'apprend
quelque chose qu'à partir d'une dizaine de comptes.

> **Répondu le 2026-09-15.** Le contenu est fait main, puis passe dans une moulinette : une librairie
> fournie par Baptiste, que le logiciel appelle lui-même pour rendre chaque exemplaire différent. Les
> questions 9.6 et 9.6 bis n'ont donc plus d'objet. Elles restent ici pour mémoire. La remarque 9.6 ter
> reste vraie.

**9.6** Est-ce que le logiciel doit spoofer lui-même avant de poster sur plusieurs comptes, ou est-ce que
tu fournis déjà les variantes toutes faites ?
*Pourquoi c'est important :* tu possèdes déjà des outils qui modifient légèrement une vidéo. Deux
scénarios très différents en découlent. Soit tu prépares les variantes de ton côté et tu les déposes,
auquel cas le logiciel n'a rien à faire de plus, mais il faut que quelqu'un fabrique 450 variantes à
l'avance pour lancer cinquante comptes. Soit le logiciel appelle ton outil au moment où il en a besoin,
auquel cas il en produit exactement ce qu'il faut quand il le faut, mais il faut que ton outil puisse être
piloté par un programme.

**9.6 bis** Quelques précisions sur ton outil de spoof, pour savoir lequel des deux est possible :

- Comment s'appelle-t-il, ou est-il fait maison ?
- S'utilise-t-il uniquement à la souris, ou peut-on le lancer en ligne de commande ?
- Peut-il fabriquer plusieurs variantes d'une même vidéo en une seule fois, et combien ?
- Deux passages sur la même vidéo donnent-ils deux résultats différents, ou toujours le même ?
- Sort-il un récapitulatif indiquant quelle variante vient de quelle source ?
- Traite-t-il aussi les images, ou seulement les vidéos ?
- Touche-t-il au son ?
- Y a-t-il un coût par fichier traité ?

Les trois premières suffisent à trancher. Si tu préfères, montre-moi simplement l'outil en fonctionnement
pendant dix minutes, j'y verrai plus vite que par une liste de questions.

**9.6 ter** Une chose à savoir, sans action de ta part : le spoof empêche Instagram de reconnaître deux
fichiers comme identiques. Il n'empêche pas de rapprocher deux comptes qui montrent le **même visage**.
C'est inhérent à ta stratégie, une modèle déclinée sur beaucoup de comptes, et ce n'est pas un défaut de
ton outil. Le seul levier est l'espacement : ne jamais publier deux variantes de la même vidéo le même
jour sur deux comptes, et varier quel compte reçoit quelle vidéo. Le logiciel s'en charge, mais tu dois
savoir que cette limite existe.

**9.7** Combien de temps faut-il attendre après une publication avant de savoir si elle a marché ?
*Pourquoi c'est important :* cela fixe le délai avant lequel le logiciel n'a pas le droit de tirer de
conclusion, et donc la vitesse à laquelle il peut apprendre.

**9.8** Les légendes et les hashtags : tu les fournis avec les médias, ou le logiciel doit-il les écrire ?
*Toujours sans réponse au 2026-09-21, et devenue bloquante : les posts du warmup ont une légende. Voir
10.4.*

---

## 10. La publication pendant le warmup

Ajoutée le 2026-09-21. Le compte publie pendant le warmup : un post et deux stories par jour de J3 à
J11, les deux stories du jour 8 épinglées à la une, le premier reel au jour 11. Dix points restent
à préciser. Pour la plupart, le logiciel applique un défaut en attendant ta réponse.

**10.1** Au jour 11, le premier reel remplace-t-il le post du jour, ou s'y ajoute-t-il ?
*Défaut :* il s'ajoute, donc un post photo et un reel ce jour-là.

**10.2** Les deux stories quotidiennes continuent-elles le jour 11, et après le warmup ?
*Défaut :* oui le jour 11, non après.

**10.3** Après le warmup, « un carrousel + un reels pour commencer » : par jour, ou au total ?
*Défaut :* par jour.

**10.4** La petite description des posts : tu la fournis avec chaque photo, ou le logiciel l'écrit ?
Et des hashtags ?
*Défaut :* fournie avec la photo, sans hashtag.

**10.5** Une musique sur les stories aussi, ou seulement sur les posts ?
*Défaut :* seulement sur les posts.

**10.6** Au jour 8, quelles stories épingler à la une, sous quels titres ? Et les stories des jours
suivants, on les épingle aussi ?
*Défaut :* les deux stories du jour 8, chacune dans sa story à la une, modèle et lifestyle, avec des
titres que tu fournis pour chaque compte. Les jours suivants, rien n'est épinglé.

**10.7** La photo de profil : ton protocole l'interdit au jour 0, puis ne dit plus quand la mettre.
Quel jour ?
*Pourquoi c'est important :* un compte qui publie neuf posts sans photo de profil détonne.
*Défaut :* aucun. Il faut ta réponse.

**10.8** Le temps passé à publier compte-t-il dans les 15 à 25 minutes du jour ?
*Défaut :* oui. Chaque minute en plus est facturée par GeeLark.

**10.9** Après le warmup, chaque compte publie un reel et un carrousel par jour, et ne republie jamais
un média qu'il a déjà publié. Les comptes d'un même modèle peuvent se partager les médias, à des jours
différents. Peux-tu fournir **au moins un reel et un carrousel neufs par modèle et par jour** ?
*Pourquoi c'est important :* sans cela, les publications du maintien sont sautées faute de média.
*Défaut :* aucun. Il faut ta réponse.

**10.10** Tu demandes de scroller deux à quatre minutes avant chaque publication et une à trois après,
et d'aller voir les stats dans la session suivante. Dans des sessions de quatre à sept minutes, ça ne
tient pas toujours : deux jours sur trois, une session est allongée d'environ 2,4 minutes.
*Pourquoi c'est important :* c'est à peu près 12 % de minutes GeeLark en plus, par compte.
*Défaut :* on allonge, et le coût est affiché à part. Si c'est trop cher, on peut resserrer les marges.
