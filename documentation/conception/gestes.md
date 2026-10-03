# La couche geste

Trois questions y sont traitées : quel format pour un geste, d'où viennent les gestes, et comment on
passe d'un corpus fini à un nombre illimité d'individus distincts.

---

## 1. Format d'un geste

**Un geste est une série temporelle, pas un nuage de points.** La distinction n'est pas théorique.
Un nuage de points perd l'ordre et les intervalles, et c'est précisément là que vit l'information.
Interpoler entre des points épars reproduit exactement ce que fait la commande `input swipe` : une
trajectoire droite à cadence uniforme, sans profil de vitesse, sans tremblement, sans dépassement
terminal. C'est la signature synthétique la plus facile à reconnaître qui soit.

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
Le doigt parcourt une distance physique. Passer d'un téléphone d'enregistrement à un téléphone cloud de
résolution différente impose de normaliser par la taille physique, via la densité, et non par le nombre
de pixels. Sinon un swipe confortable devient un swipe impossible sur un écran plus dense.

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

Trois méthodes, dont une seule passe à l'échelle.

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
intermédiaires du digitiseur. Si l'enregistreur ne lit que la position courante, il capture environ 60 Hz
au lieu des 120 à 240 Hz réels, et le profil de vitesse est détruit. Il faut impérativement parcourir
l'historique de chaque événement. C'est trois lignes de code, et les oublier invalide la collecte
entière.

Sur le consentement : la façon dont une personne déplace son doigt sur un écran est une donnée
biométrique comportementale. Une page de consentement écrit coûte une heure à préparer. C'est l'appel du
client, mais c'est peu cher.

---

## 6. Du geste au téléphone

**La trajectoire est calculée en entier, puis envoyée en un bloc.** Le téléphone est à 150 ou 250 ms, et
la gigue réseau est du même ordre. Piloter point par point détruirait le profil de vitesse, qui est
précisément ce qu'on a passé tout ce travail à préserver. Un agent local reçoit la trajectoire et la
rejoue avec une horloge locale.

Trois implémentations derrière la même interface `PiloteTactile`, qui n'expose qu'une méthode consommant
une trajectoire.

**Pilote evdev**, la cible. Écriture directe des trames multitouch dans le périphérique d'entrée, avec
maîtrise complète de la cadence, de la pression et de la surface. Nécessite le root, confirmé disponible
par l'API GeeLark, et un contexte SELinux qui autorise l'écriture. C'est le point que la sonde doit
vérifier. **Sonde du 2026-10-03** : root confirmé, un seul nœud `/dev/input/event0`
(`crw-rw---- system input`), dont le masque annonce `ABS_MT_POSITION_X/Y`, `ABS_MT_TRACKING_ID` et
`ABS_MT_PRESSURE`, soit le protocole de type B ; le shell ADB tourne en `u:r:su:s0` et appartient au
groupe `input`. L'écriture d'une trame et les bornes ABS restent à vérifier. L'écran est en
720 × 1440 à 261 ppp : c'est la taille que la normalisation par la densité doit viser.

**Pilote minitouch**, repli intermédiaire si l'écriture directe est bloquée.

**Pilote uiautomator2**, repli dégradé sans root. Les trajectoires sont quantifiées et la pression est
perdue, mais le système fonctionne. Il sert aussi de référence de comparaison.

**Pilote de rejeu**, qui n'envoie rien et journalise. C'est lui qui rend la logique testable sans
téléphone et sans dépense.

Le choix entre les trois se fait au démarrage de session, à partir des capacités détectées, et il est
journalisé. On doit toujours savoir avec quel pilote une session a tourné.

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

Une **application sonde** installée sur un téléphone cloud, qui journalise pour chaque événement tactile
reçu la pression, la surface, le type d'outil, la source, la taille de l'historique et les horodatages.
On y rejoue les gestes de chaque pilote et on compare avec ce que produit un vrai doigt. C'est environ
une journée de travail et cela transforme chaque amélioration ultérieure en quelque chose de mesurable.

Un **test discriminant** : entraîner un petit classifieur à séparer les gestes réels du corpus des gestes
générés par le modèle. S'il y parvient facilement, le modèle est insuffisant et le classifieur indique
sur quelles caractéristiques il s'appuie. C'est la boucle de progrès la plus efficace, et elle tourne
entièrement hors ligne.
