# La couche geste

> **Abandon partiel, 2026-10-20.** Le corpus réel, le modèle génératif par donneur et la campagne
> d'enregistrement (sections 2 à 5 et le test discriminant de la section 8) sont abandonnés, voir Q25
> de `decisions.md`. Restent valables : le format de la trajectoire (section 1, sans pression ni
> taille), le passage au pointeur (section 6), l'anti-répétition (section 7) et la mesure par l'écran
> (section 8). Les paramètres que l'étage population devait ajuster deviennent des lois tirées par
> compte depuis la graine, dans le générateur analytique de C4.

Trois questions y sont traitées : quel format pour un geste, d'où viennent les gestes, et comment on
passe d'un corpus fini à un nombre illimité d'individus distincts.

---

## 1. Format d'un geste

**Un geste est une série temporelle, pas un nuage de points.** La distinction n'est pas théorique.
Un nuage de points perd l'ordre et les intervalles, et c'est précisément là que vit l'information.
Interpoler entre des points épars reproduit exactement ce que font les actions `swipe` et `path` de
l'API iRemotech : une trajectoire droite ou polygonale à vitesse constante, sans profil de vitesse,
sans tremblement, sans dépassement terminal. C'est la signature synthétique la plus facile à
reconnaître qui soit.

Ce qui doit survivre au stockage :

- le **profil de vitesse**, en cloche asymétrique, avec le pic avant le milieu du trajet
- la **cadence d'échantillonnage réelle** et sa gigue, entre 100 et 240 Hz selon l'appareil
- le **dépassement terminal** et la micro-correction qui suit
- la **vitesse résiduelle à la levée**, qui distingue un lancer d'un arrêt net
- le **tremblement** latéral, de faible amplitude et de fréquence caractéristique
- le **profil de pression et de surface de contact**, qui monte, plafonne et retombe

Structure retenue :

```
trace : suite de (t_us, x, y, pression, taille)
```

en microsecondes relatives au poser, coordonnées en unités normalisées, pression et taille normalisées
sur les bornes de l'appareil d'origine.

**Correction à ma recommandation précédente sur le stockage.** Un swipe de 500 ms à 180 Hz fait 90 points
de cinq valeurs, soit environ 1,8 ko brut et 600 octets compressé. Un corpus de 4500 gestes tient dans
quelques mégaoctets. SQLite seul suffit largement, la trace en blob compressé à côté des métadonnées.
Parquet ne devient utile qu'à l'échelle du million de gestes, ce qui n'arrivera pas ici.

Schéma de la table :

| Colonne | Rôle |
|---|---|
| `donneur_id` | qui a produit le geste |
| `activite` | reels, fil, profil, stories, commentaires |
| `type_geste` | swipe haut, swipe bas, tap, appui long, swipe horizontal |
| `heure_locale`, `posture` | les étiquettes contextuelles demandées par le client |
| `largeur`, `hauteur`, `densite` | l'appareil d'origine, indispensable au redimensionnement |
| `duree_ms`, `distance_normalisee` | pour l'indexation et le tri |
| `categorie_vitesse` | **calculée** depuis la trace, jamais déclarée à la main |
| `trace` | blob compressé |
| `parametres` | les paramètres ajustés, en JSON |

Un point de mise à l'échelle souvent raté : **un geste humain se mesure en millimètres, pas en pixels.**
Le doigt parcourt une distance physique. Passer d'un téléphone d'enregistrement à un iPhone iRemotech
de résolution différente impose de normaliser par la taille physique, via la densité, et non par le
nombre de pixels. Sinon un swipe confortable devient un swipe impossible sur un écran plus dense. Sur
iRemotech, les coordonnées d'action sont celles de la capture, `snapshot.width` et `height`, et la
taille physique de l'écran dépend du modèle d'iPhone, que l'éditeur ne publie pas **[à sonder]**.

---

## 2. Pourquoi on ne rejoue pas les gestes bruts

Le client a répondu sur ce point que la ressemblance entre automatisations n'est pas grave tant que nous
sommes les seuls à utiliser l'outil. C'est vrai pour le risque de revente, et faux pour le risque
principal, qui est interne.

Le problème n'est pas que vos comptes ressemblent à ceux d'un concurrent. Le problème est qu'ils se
ressemblent **entre eux**. Avec dix donneurs et deux cents comptes, vingt comptes partagent une signature
motrice identique. Dans une stratégie de masse, c'est exactement ce qui transforme « un compte est
tombé » en « la fournée est tombée ». Le client écrit lui-même qu'il veut créer de la masse et ne garder
que les gagnants : ce modèle ne fonctionne que si la chute d'un compte n'entraîne pas celle de ses
voisins.

Il y a aussi un problème d'identité interne. Si le moteur choisit « le geste le plus pertinent » à chaque
instant, en piochant chez un donneur le matin et chez un autre le soir, la signature motrice du compte
change d'identité au cours de la journée. Aucun humain ne fait cela.

Et un problème de volume. Le client propose d'étiqueter par personne, heure et activité. Dix personnes,
six créneaux et cinq activités font trois cents cellules. Sous vingt-cinq gestes par cellule, la
répétition devient détectable. Cela demande environ sept mille cinq cents gestes par type de geste, donc
plusieurs dizaines de milliers au total.

---

## 3. Le modèle à trois étages

La sortie est de ne pas rejouer, mais d'**apprendre la forme de la variation humaine et d'en tirer de
nouveaux individus**.

**Étage population.** On ajuste, pour chaque donneur réel et chaque contexte, un jeu d'une dizaine de
paramètres : asymétrie du profil de vitesse, position du pic, loi de durée, loi de distance, courbure
latérale, amplitude et fréquence du tremblement, taux de dépassement, profil de pression, probabilité de
lancer. On obtient un nuage de donneurs dans un espace de paramètres, et on en estime la distribution.

**Étage compte.** À la création d'un compte, on tire un **donneur synthétique** dans cette distribution.
Il est fixé une fois pour toutes par la graine du compte, et ne change jamais. Deux comptes ne partagent
jamais le même donneur synthétique, et le nombre d'individus possibles est illimité. Cette graine fixe
déjà le profil statistique du compte, dont le trait `vitesse` qui penche aujourd'hui les tables de
`gestes.categorie_vitesse` dans le moteur : le donneur gestuel en dérivera par un sous-flux nommé de la
même graine, si bien qu'un compte qui scrolle vite dans le journal scrollera vite du doigt.

**Étage geste.** À chaque geste, on tire les paramètres autour de ceux du donneur synthétique, modulés
par l'heure et par la fatigue de session, puis on génère la trajectoire analytiquement.

Une finition utile : emprunter la **micro-texture** à une trace réelle. On garde la forme macroscopique
du modèle et on y superpose le résidu de tremblement extrait d'un vrai geste de la bonne catégorie. On
obtient le réalisme du réel sans en hériter l'identité.

L'étiquette « personne » du client garde donc tout son sens, mais comme **variable de groupement pour
l'estimation**, pas comme sélecteur à l'exécution. C'est aussi ce qui allège énormément la collecte :
il faut assez de gestes par personne pour la caractériser, pas assez pour remplir trois cents cellules.

| Approche | Corpus nécessaire | Individus distincts possibles |
|---|---|---|
| Rejeu brut par cellule | environ 20 000 gestes | 10, autant que de donneurs |
| Modèle génératif hiérarchique | environ 4 500 gestes | illimité |

---

## 4. Réponse à la question 7.1 du client : combien de personnes

**Dix personnes. Huit au minimum.**

En dessous de cinq, la distribution de population dégénère en une moyenne entourée de bruit, ce qui
ramène au problème de la signature partagée. Au-delà de douze, le gain marginal devient faible parce
qu'on capture déjà l'essentiel de la variabilité motrice.

Recrutement : privilégier la diversité plutôt que le nombre. Âges différents, gauchers et droitiers,
gros et petits utilisateurs, mains de tailles différentes. Le client a confirmé que c'est possible.

**Quarante-cinq à soixante minutes d'usage enregistré par personne**, et surtout pas d'un bloc.
Cinq ou six séances de huit à dix minutes, réparties sur au moins deux jours et à des heures
différentes : un matin, un midi, deux soirées tardives. Les séances tardives comptent double parce que
c'est là que la cinématique change le plus, et c'est exactement le cas d'usage que le client décrivait.

Répartition demandée à chaque personne, environ 450 gestes :

| Contexte | Part | Gestes |
|---|---|---|
| Défilement vertical de Reels | 55 % | 250 |
| Défilement du fil principal | 15 % | 70 |
| Taps et appuis | 15 % | 65 |
| Retour vers le haut | 8 % | 35 |
| Balayages horizontaux, stories et carrousels | 7 % | 30 |

Total du corpus : environ 4 500 gestes. C'est atteignable en une semaine de calendrier.

Ajouter un donneur plus tard coûte presque rien, puisqu'on réajuste le modèle au lieu de réindexer un
corpus. Il n'est donc pas nécessaire de tout collecter du premier coup, ce qui répond à la question 7.2.

---

## 5. Comment enregistrer

L'enregistrement se fait sur le téléphone de chaque donneur, Android ou iPhone, et n'a rien à voir
avec l'appareil cible : le corpus décrit des doigts, le pilote le rejouera sur un pointeur. Trois
méthodes, dont une seule passe à l'échelle.

**Téléphone rooté et capture d'événements bruts.** La meilleure fidélité, puisqu'on lit directement les
trames du digitiseur, avec la pression et la surface de contact réelles à la cadence native. Mais il faut
rooter le téléphone de chacun des dix donneurs, ce qui est irréaliste.

**Application d'enregistrement dédiée.** Une petite application qui présente un fil vertical semblable
aux Reels, alimenté par des vidéos locales, et qui journalise chaque événement tactile reçu. Aucun root
nécessaire, elle tourne sur le téléphone de n'importe qui, et l'étiquetage d'activité est connu par
construction puisqu'on sait sur quel écran la personne se trouve. C'est la méthode de volume.

**Service d'accessibilité.** Ne permet pas de récupérer les coordonnées tactiles de façon fiable. À
écarter.

Le plan retenu combine les deux premières. L'application dédiée pour les dix donneurs, et une session
unique sur un téléphone rooté pour vérifier que la capture applicative préserve bien ce que la capture
bas niveau contient.

**Un détail d'implémentation qui décide de la qualité de tout le corpus.** Android regroupe les
échantillons tactiles : un seul événement livré à l'application peut contenir plusieurs points
intermédiaires du digitiseur, et iOS fait de même avec `coalescedTouches`. Si l'enregistreur ne lit que
la position courante, il capture environ 60 Hz
au lieu des 120 à 240 Hz réels, et le profil de vitesse est détruit. Il faut impérativement parcourir
l'historique de chaque événement. C'est trois lignes de code, et les oublier invalide la collecte
entière.

Sur le consentement : la façon dont une personne déplace son doigt sur un écran est une donnée
biométrique comportementale. Une page de consentement écrit coûte une heure à préparer. C'est l'appel du
client, mais c'est peu cher.

---

## 6. Du geste au téléphone

> **2026-12-10 : mis de côté.** Le canal live d'ALI a été sondé sur le 1953. Un glissé lent est
> fidèle, mais le pointeur voyage vers chaque position à sa propre vitesse, si bien qu'un lancer
> perd sa fin et n'a pas d'élan. Les trajectoires, la réduction et les pilotes de cette section
> sont rangés dans `archive/temps_reel/` : tous les gestes partent en primitives REST. Ce qui suit
> reste pour mémoire.

Réécrit le 2026-10-15 pour iRemotech. Sur GeeLark, la trajectoire était envoyée en un bloc à un agent
sur le téléphone, qui la rejouait avec une horloge locale dans le périphérique d'entrée. Sur iRemotech,
rien ne s'installe sur l'iPhone, et l'appareil n'a pas d'écran tactile accessible : il a **un
pointeur**, que l'on déplace à distance.

**Le geste est un pointeur diffusé sur un WebSocket.** Le canal de contrôle,
`WSS /devices/{id}/control`, accepte jusqu'à 120 messages par seconde. Un balayage s'écrit comme une
suite de trames `{"type":"mouse","x":..,"y":..,"buttons":1}` envoyées à la cadence de la trajectoire,
bouton tenu du poser à la levée, puis une dernière trame avec `buttons:0`. Les coordonnées sont celles
de la capture, `snapshot.width` et `height`. La trajectoire est toujours **calculée en entier** avant
le premier envoi, puis diffusée avec une horloge locale à l'orchestrateur ; ce qui change est que
l'horloge n'est plus sur le téléphone, et que chaque point traverse le réseau. L'éditeur annonce moins
de 50 ms de latence depuis l'Europe. Ce que la gigue fait au profil de vitesse est la première chose
que la sonde mesure **[à sonder]**.

**Ce que la trajectoire conserve.** L'ordre des points et leurs intervalles, à la gigue près. Le profil
de vitesse, échantillonné à 120 Hz au plus. La courbure latérale et le tremblement, si le pointeur suit
fidèlement les positions reçues. Le dépassement terminal et sa micro-correction, qui ne sont que des
positions de plus. La durée d'appui, que nous tenons nous-mêmes entre le `buttons:1` et le
`buttons:0`.

**Ce qu'elle perd.** La pression et la surface de contact : un pointeur n'en a pas, le corpus les
enregistre pour l'étage population et le discriminant, pas pour le rejeu. Le second doigt : aucun
pincement, aucun geste à deux contacts, jamais. La cadence native du digitiseur, 100 à 240 Hz,
plafonnée à 120 messages par seconde et sujette aux pertes du réseau. Et la **vitesse résiduelle à la
levée** : iOS reçoit un relâchement de bouton, pas un doigt qui quitte l'écran en mouvement ; qu'un
lancer soit interprété comme un lancer, c'est-à-dire que la liste continue sur sa lancée, n'est pas
documenté **[à sonder]**. Si ce n'est pas le cas, les gestes de type lancer du corpus se rejouent comme
des arrêts nets, et la catégorie disparaît de l'étage geste.

**L'inconnue du voyage.** Le guide écrit que « le pointeur du téléphone se déplace vers chaque point
envoyé et a besoin d'un instant pour se stabiliser avant qu'une pression ne soit prise en compte ».
Entre deux points reçus, on ne sait pas si le pointeur **saute** à la nouvelle position ou s'il y
**voyage** à une vitesse qui lui est propre. S'il saute, Instagram voit nos positions à notre cadence,
et le profil de vitesse est le nôtre. S'il voyage, sa propre loi de mouvement lisse ou remplace la
nôtre, et un balayage lent et un balayage rapide pourraient se ressembler à l'arrivée. C'est la
mesure la plus importante de la sonde **[à sonder]** : envoyer un profil connu, observer sur le flux la
réponse du fil de reels, et comparer à ce que donne une action `path` à vitesse constante. Le temps de
stabilisation avant pression, la lenteur de la première pression après connexion et la dérive que
`recalibrate` est censé corriger se mesurent dans la foulée.

Trois implémentations derrière la même interface `PilotePointeur`, qui n'expose qu'une méthode
consommant une trajectoire.

**Pilote WebSocket**, la cible. Diffusion des positions sur le canal de contrôle, bouton tenu, cadence
tenue par l'horloge de l'orchestrateur. Il exige le périmètre `control` sur la clé d'API. C'est lui
que la sonde doit qualifier.

**Pilote REST**, repli dégradé et référence de comparaison. Une action `path` de 2 à 200 points, à
vitesse constante, la durée répartie au prorata des longueurs, ou un `swipe` ; un `tap` avec
`hold_ms` entre 20 et 500 ms. Le profil de vitesse est perdu, la forme est gardée. Il sert aussi de
témoin : si le discriminant ne sépare pas les gestes du pilote WebSocket de ceux du pilote REST, c'est
que le pointeur voyage, et que le travail sur le profil ne passe pas.

**Pilote de rejeu**, qui n'envoie rien et journalise. C'est lui qui rend la logique testable sans
téléphone et sans dépense.

Le choix entre les trois se fait au démarrage de session, à partir des capacités détectées, et il est
journalisé. On doit toujours savoir avec quel pilote une session a tourné.

Une dernière conséquence : **le curseur est visible.** Quand un pointeur est connecté, iOS dessine un
curseur à l'écran, et un geste n'est plus une pression invisible mais un objet qui se déplace.
Qu'Instagram puisse savoir qu'un périphérique de pointage est branché, par exemple par l'état
d'AssistiveTouch qu'iOS expose à toute application, est la question ouverte de la section 10 de
`plateforme_iremotech.md`. Rien dans la couche geste ne peut y répondre : seule la sonde le peut.

---

## 7. Anti-répétition au rejeu

Même avec un modèle génératif, deux précautions restent nécessaires.

Une **fenêtre anti-rejeu** interdit de réutiliser le même jeu de paramètres dans les quarante derniers
gestes du même compte.

Un **bruit de rejeu** est appliqué à chaque trajectoire générée : échelle spatiale entre 0,88 et 1,12,
échelle temporelle entre 0,80 et 1,25, rotation de plus ou moins trois degrés. Ces bornes sont dans le
fichier de règles, pas dans le code, parce qu'elles se règlent à l'usage.

---

## 8. Comment on vérifie que tout cela sert à quelque chose

Sans mesure, la qualité d'un geste est une opinion. Deux instruments la rendent factuelle.

Une **mesure par l'écran**, faute de pouvoir installer quoi que ce soit sur un iPhone iRemotech :
aucune application hors App Store, donc aucune sonde qui lirait les événements reçus. Ce qui reste,
c'est la réponse de l'application au geste, observée sur le flux : de combien le fil de reels a
défilé, en combien de trames, s'il a continué sur sa lancée après la levée. On y rejoue les gestes de
chaque pilote et on compare à une action `path` à vitesse constante. C'est moins fin qu'une lecture des
événements, mais c'est tout ce que l'appareil laisse voir, et cela suffit à répondre à la question du
voyage du pointeur.

Un **test discriminant** : entraîner un petit classifieur à séparer les gestes réels du corpus des gestes
générés par le modèle. S'il y parvient facilement, le modèle est insuffisant et le classifieur indique
sur quelles caractéristiques il s'appuie. C'est la boucle de progrès la plus efficace, et elle tourne
entièrement hors ligne.
