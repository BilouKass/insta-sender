# Questions de cadrage

Réponds en citant le numéro. « défaut » suffit quand la proposition te va.
Les questions marquées **[BLOQUANT]** empêchent d'écrire du code utile tant qu'elles sont ouvertes.

---

## Préalable : ce que la recherche a déjà tranché

Ces points ne sont plus des questions, ils sont établis. Ils changent trois de tes prémisses.

**Le root existe sur GeeLark et s'active par API** (`/root/setStatus`, Android 12 à 16, erreur 43016 si
le profil ne le supporte pas). Il existe même un root granulaire par application (`/app/root`). Ta
question « ou pas le /dev/input si un accès root existe » a donc une réponse de principe : oui. Reste à
vérifier sur un vrai profil que ce root donne un `su` utilisable depuis un shell ADB et que `/dev/input`
est réellement inscriptible sous SELinux. C'est ce que fait `outils/sonde_appareil.sh`.

**Les resource-id d'Instagram ne sont pas obfusqués.** C'est une croyance répandue et fausse : l'app
Android expose des identifiants stables du type `com.instagram.android:id/...`. La couche perception est
donc beaucoup moins fragile que prévu. Ce qui casse réellement, ce sont les changements de version et
les tests A/B, pas l'obfuscation.

**Il n'y a pas de région Europe chez GeeLark.** Seulement Chine, Singapour et États-Unis. Depuis la
France, le temps d'aller-retour sera de 150 à 250 ms avec de la gigue. Conséquence directe et non
négociable : un geste ne peut pas être piloté point par point depuis ton PC. Il doit être calculé
entièrement à l'avance puis rejoué par un agent local sur le téléphone. C'est une contrainte de
conception du format de trajectoire, pas une optimisation à faire plus tard.

**Le temps d'allumage est facturé à la minute** (0,007 $/min, soit 0,42 $/h). La durée des sessions est
une ligne budgétaire, pas seulement un paramètre de réalisme.

**GeeLark expose déjà `/rpa/task/instagramWarmup`.** Tu construis donc un remplaçant à une boîte noire
existante. Utile comme point de comparaison, et son parcours de login est réutilisable.

Détail non résolu : le tableau de bord GeeLark annonçait à un moment l'ADB pour Android 11 et 12
seulement, le changelog l'annonce ensuite pour 9, puis 11 à 16. À revérifier au moment de choisir la
version.

---

## Axe A — Infrastructure et accès

**Q1 [BLOQUANT]** As-tu un compte GeeLark, et sur quel plan ?
Le plan Free n'a **aucun accès API** : rien n'est testable. Le plan Base ouvre l'API et l'ADB et suffit.
Le plan Pro ajoute la création par lots de 100 profils.
*Impact code* : le mode d'authentification décide de l'implémentation du client HTTP, en-tête statique
pour le jeton Bearer contre calcul de signature SHA256 par requête pour le mode clé.
*Défaut proposé* : plan Base, jeton Bearer, mais le client expose les deux modes derrière une interface
commune.

**Q2 [BLOQUANT]** Peux-tu lancer `outils/sonde_appareil.sh` sur un profil réel et me coller la sortie ?
Il faut d'abord créer un profil, le démarrer, activer le root, activer l'ADB, se connecter.
Les blocs 2 et 3 décident de tout : `su -c id` renvoie-t-il uid=0, `getevent -pl` montre-t-il un
digitizer avec des bornes ABS crédibles et une pression multipoint ?
*Impact code* : c'est le choix entre écriture binaire directe dans `/dev/input`, agent minitouch, et
repli uiautomator2. La sortie fixe aussi la résolution, la densité et l'architecture processeur, dont
dépend tout le module de mise à l'échelle des gestes.
*Défaut proposé* : tu crées un profil Android 13 et lances la sonde ; en attendant j'écris l'interface
abstraite et le pilote de repli, qui sont nécessaires dans tous les cas.

**Q3** Version d'Android pour les profils : 12, 13, 15 ou 16 ?
*Impact code* : conditionne les branches disponibles. Le root couvre 12 à 16, l'exécution shell par API
va jusqu'à 15, le masquage d'accessibilité couvre 12, 13 et 15 mais pas 14, la région US n'existe qu'en 15.
*Défaut proposé* : Android 13 partout.

**Q4** Région des téléphones et emplacement de l'orchestrateur ?
*Impact code* : sans machine proche des téléphones, la latence impose l'agent de rejeu embarqué décrit
plus haut. Avec un petit serveur à Singapour, le pilotage semi-direct redevient envisageable.
*Défaut proposé* : téléphones à Singapour, orchestrateur sur un serveur Singapour à 5-10 $/mois, ton PC
Windows restant la machine de développement.

**Q5** Combien de comptes en prototype, combien en régime de croisière, et quel budget mensuel plafond ?
*Impact code* : sous 20 comptes, un processus unique avec boucle asynchrone et SQLite suffit. Au-delà de
100, il faut une file de tâches persistante, des workers et un limiteur de débit global partagé sur les
200 requêtes/minute de l'API. Ce n'est pas la même base de code.
*Défaut proposé* : 2 téléphones en prototype, architecture dimensionnée pour 20 à 50, plafond de dépense
configurable par compte et par jour.

**Q6** Facturation à la minute avec extinction systématique, ou location mensuelle avec téléphones
toujours allumés ? Et sais-tu si la session Instagram survit à un arrêt/redémarrage du profil ?
*Impact code* : en mode à la minute, le planificateur doit orchestrer démarrage, attente, ADB, session,
extinction, et vérifier l'état de connexion à chaque ouverture. En mode permanent, tout ce code
disparaît.
*Défaut proposé* : à la minute, avec une vérification d'état obligatoire en début de session.

**Q7** La RPA native GeeLark : on la remplace intégralement, ou on lui laisse le premier login ?
*Impact code* : garder leur login évite d'implémenter le parcours de connexion, la double
authentification et les écrans de vérification, qui sont la partie la plus fragile du projet.
*Défaut proposé* : leur laisser le premier login via un adaptateur et un webhook, tout le reste maison.

**Q8** Les comptes Instagram existent-ils déjà, ou le framework doit-il les créer ?
Si création : d'où viennent les adresses e-mail et comment reçois-tu les SMS ? L'endpoint GeeLark
n'injecte un SMS que dans le téléphone, il n'en reçoit pas.
*Défaut proposé* : comptes déjà créés et connectés, création hors périmètre v1.

**Q9** Quels proxies : fournisseur, type, IP dédiée stable par compte ou rotation ?
*Impact code* : une IP tournante impose un contrôle de cohérence avant chaque session. Une IP dédiée le
rend inutile.
*Défaut proposé* : résidentiel, une IP dédiée par compte, déclarée via l'API proxy et vérifiée à chaque
ouverture de session.

**Q10** Tous les comptes visent-ils la France, ou plusieurs pays ?
*Impact code* : tout le modèle horaire se calcule en heure locale du compte. Un parc mono-pays permet un
fuseau global en configuration, un parc multi-pays impose un fuseau par compte et un contrôle de
cohérence horloge / GPS / proxy.
*Défaut proposé* : France seule en v1, mais fuseau stocké par compte dès le schéma de données.

**Q11** Version et langue de l'app Instagram : version figée ou Play Store à jour, interface française
ou anglaise ?
Note importante : tous les bots existants forcent l'anglais parce que les descriptions d'accessibilité
sont traduites. Mais forcer l'anglais sur un compte censé être français est en soi une incohérence.
*Impact code* : une version figée permet de verrouiller une table de sélecteurs par version. Une version
flottante impose des sélecteurs versionnés avec repli.
*Défaut proposé* : version figée avec interface française, table de sélecteurs estampillée du numéro de
version.

**Q12** Sur ton poste : version de Python, WSL2 ou Docker disponibles, `adb` déjà dans le PATH ?
*Défaut proposé* : Windows, Python 3.13, adb installé, cœur du code multiplateforme en Python, scripts
bash en outils annexes seulement.

**Q13** Où vivent les données et les secrets ?
*Défaut proposé* : SQLite pour l'état, Parquet pour la base de gestes, secrets dans un fichier
d'environnement hors dépôt, interface dépôt permettant de basculer sur PostgreSQL plus tard.
**Tranché le 2026-09-17** : interface dépôt `DepotComptes` dans `insta_sender/persistance/depot.py`,
première implémentation `DepotFichiers` en un JSON par compte, SQLite ensuite derrière la même
interface, pas de Parquet. Secrets dans l'environnement, hors dépôt.

---

## Axe B — Produit et objectif

**Q14 [BLOQUANT]** Que fais-tu des comptes une fois chauds ?
*Impact code* : c'est l'état terminal du système. Soit le warmup se termine et exporte un compte figé,
soit il enchaîne sur un mode exploitation avec son propre catalogue d'actions et son planificateur. Deux
machines à états différentes, à décider maintenant.
*Défaut proposé* : publication régulière, avec une activité de consommation maintenue en arrière-plan et
en intensité réduite.

**Q15 [BLOQUANT]** Ce sont tes comptes, ou des comptes de clients ?
*Impact code* : en multi-client il faut dès la v1 un cloisonnement par locataire sur les profils, les
règles, les proxies, les journaux et les coûts. En usage personnel, une simple table suffit et on
économise une couche entière.
*Défaut proposé* : tes propres comptes, mono-locataire, avec un champ propriétaire présent mais inutilisé.

**Q16 [BLOQUANT]** Combien de comptes à 3 mois et à 12 mois ?
Recoupe Q5 mais sur l'horizon long, c'est ce qui décide de l'architecture d'exécution.
*Défaut proposé* : 5 à 10 pour valider, dimensionné pour tenir 100 sans réécriture.

**Q17** À quoi reconnais-tu concrètement qu'un compte est chaud ?
*Impact code* : c'est la fonction qui décide de la sortie du warmup. Un compteur de jours, ou une sonde
active avec action test et score de maturité journalisé.
*Défaut proposé* : au moins 14 jours d'activité, aucun écran de vérification sur les 10 dernières
sessions, et un test d'action réussi en fin de période.

**Q18** Sur combien de jours s'étale le warmup, et à quel volume quotidien à la fin ?
*Défaut proposé* : 21 jours, montée progressive vers 3 à 5 sessions par jour totalisant 20 à 40 minutes.

**Q19** Quelles actions engageantes pendant le warmup, et avec quels plafonds journaliers ?
*Impact code* : chaque action est un scénario à implémenter **et** à percevoir séparément, avec
vérification que l'action a bien pris.
*Défaut proposé* : like, enregistrement, visite de profil et abonnement, plafonds bas en montée
progressive. Commentaires et messages privés hors périmètre.

**Q20** Le warmup oriente-t-il activement l'algorithme (recherche de hashtags, visite de comptes
sources), ou consomme-t-il seulement le feed tel qu'il vient ?
*Impact code* : le ciblage actif ajoute un module de ciblage, une mémoire de ce qui a été visité, et
beaucoup plus de perception d'écran.
*Défaut proposé* : consommation passive en phase 1, ciblage actif en phase 2.

**Q21** Une seule thématique, ou plusieurs personas ?
*Défaut proposé* : 2 à 3 personas, fichier de règles de base plus surcharges, ce qui valide le mécanisme
d'héritage sans exploser la complexité.

**Q22** Quel taux de perte de comptes est acceptable, et que fait le système quand un compte prend un
écran de vérification ?
*Impact code* : définit la politique d'échec et l'existence d'un coupe-circuit global de la flotte.
*Défaut proposé* : quarantaine immédiate du compte, gel de la flotte au-delà de 3 incidents en 24 h.
Recommandation ferme : **jamais** de tentative de résolution automatique d'un écran de vérification.

**Q23** Combien de temps de dev avant de vouloir un premier résultat, et tu maintiens seul ?
*Défaut proposé* : premier résultat en 2 semaines en mode dégradé, montée en fidélité par itérations.

**Q24** En v1 : peu d'actions avec une cinématique très soignée, ou beaucoup d'actions avec des gestes
seulement corrects ?
*Défaut proposé* : peu d'actions, cinématique soignée. La couche de geste est ce qui coûte le plus cher
à rattraper après coup ; ajouter une action est incrémental.

---

## Axe C — Modèle comportemental et base de gestes

**Q25 [BLOQUANT]** D'où viennent les gestes de la base ? Trois options très différentes :
enregistrement de vrais gestes via `getevent -lt` sur ton téléphone, étiquetés à la main ; synthèse
paramétrique pure calibrée à l'œil ; hybride, quelques centaines de gestes réels servant à ajuster les
paramètres d'un générateur.
*Impact code* : avec corpus réel, on écrit un enregistreur, un analyseur de traces et un estimateur de
paramètres. Sans, tout ce pipeline disparaît et il ne reste qu'un générateur analytique.
*Défaut proposé* : hybride. v1 analytique pour ne pas bloquer, enregistreur livré ensuite pour recaler
les distributions sur du réel.

**Q26** As-tu un téléphone Android physique, et est-il rootable ? Modèle, résolution, densité ?
*Impact code* : sans root sur ce téléphone, `getevent` n'est pas accessible et il faut passer par une
application de capture, avec une fidélité moindre.

**Q27** Objectif de fidélité : reproduire **ton** comportement personnel, ou une **population**
synthétique diversifiée ?
C'est un vrai piège. Un corpus enregistré par toi seul signifie que tous tes comptes héritent de la même
signature gestuelle, c'est-à-dire exactement le motif qu'un système de détection cherche.
*Défaut proposé* : population synthétique. Le corpus réel sert à caler les invariants, les
hyper-paramètres sont ensuite tirés par compte.

**Q28** Combien de gestes es-tu prêt à enregistrer ? Sous environ 25 candidats par couple
(créneau horaire × catégorie de vitesse), le rejeu devient reconnaissable par répétition.
Avec 6 créneaux et 5 catégories de vitesse, cela fait 30 couples, donc environ 750 gestes minimum par
type de geste.
*Défaut proposé* : viser 1000 à 1500 gestes annotés au total, collectés en plusieurs sessions.

**Q29** Au-delà de l'heure, quels contextes veux-tu étiqueter ? Posture (couché, assis, debout en
mouvement), main utilisée, une main ou deux.
*Impact code* : chaque dimension d'étiquetage multiplie la taille de corpus nécessaire et ajoute une clé
d'index dans la base de gestes.
*Défaut proposé* : heure et posture seulement, la posture étant largement déduite de l'heure en v1.

**Q30** Découpage horaire en tranches disjointes, ou heure traitée comme variable continue avec
interpolation entre points d'ancrage ?
Recommandation appuyée : continue. Des tranches disjointes produisent une discontinuité de comportement
à minuit pile, qui est elle-même une signature.
*Défaut proposé* : points d'ancrage horaires interpolés.
**Tranché le 2026-09-17** : continue, le chronotype est le trait `heure_de_pointe` du profil de chaque compte, qui pèse sur les créneaux et penche l'heure de départ dans le créneau, et les trois chronotypes discrets sont retirés.

**Q31** Sommeil et jours creux : veux-tu des heures interdites strictes, des jours sans activité, un
week-end différent de la semaine ?
*Défaut proposé* : plage interdite paramétrable par chronotype, plus une probabilité de jour creux.
**Tranché le 2026-09-17** : pas de jour creux ni de plage interdite par chronotype, mais un jour de rupture hebdomadaire par compte, stable, tiré dans le profil à la création, actif seulement après le warmup, une grosse part des comptes le week-end, où seul le budget peut dépasser 25 min jusqu'à 30.

**Q32** Les quotas s'expriment en valeurs absolues, ou sont-ils eux-mêmes tirés dans une loi ?
Un plafond net toujours identique est un motif. Un plafond tiré est plus discret mais complique la
simulation des garde-fous.
*Défaut proposé* : plafond tiré dans une loi, avec une borne dure absolue par-dessus.

**Q33** Faut-il une anti-corrélation de flotte, c'est-à-dire empêcher deux comptes d'agir en même temps
de la même manière ?
*Impact code* : ajoute une contrainte globale dans le planificateur, qui cesse d'être un simple
ordonnanceur par compte.
*Défaut proposé* : oui, décorrélation des heures de démarrage et des graines aléatoires entre comptes.

**Q34** Veux-tu une graine aléatoire enregistrée par session, pour rejouer un incident à l'identique ?
*Défaut proposé* : oui, une graine par session journalisée. C'est ce qui rend les bogues stochastiques
reproductibles, et ça ne coûte presque rien à écrire au départ.

**Q35** La boucle de réestimation, où les journaux d'exécution réalimentent l'ajustement des
distributions : v1 ou v2 ?
*Défaut proposé* : v2. En v1 on se contente de journaliser tout ce qu'il faudra pour la construire.

**Q36** Qui édite le fichier de règles au quotidien : toi seul, ou un opérateur non-développeur ?
*Impact code* : pour un opérateur il faut livrer en plus l'autocomplétion dans l'éditeur et une commande
de validation affichant les erreurs en français avec le numéro de ligne.
*Défaut proposé* : toi seul, mais le schéma JSON est généré quand même, il coûte peu et sert de doc.

**Q37** Veux-tu des variantes A/B pondérées entre jeux de règles dès la v1, pour tester une nouvelle
distribution sur une fraction du parc ?
*Défaut proposé* : oui, mécanisme prévu dans le format dès le départ, utilisé plus tard.

---

## Axe D — Choix techniques et exploitation

**Q38** Python confirmé ? uiautomator2 l'impose de fait côté pilotage.
*Défaut proposé* : Python 3.11+ pour l'orchestration et le moteur statistique.

**Q39** Convention de nommage française : accents dans les identifiants Python, ou pas ?
C'est une vraie question, Python 3 accepte les accents dans les identifiants mais c'est pénible à taper
et à rechercher.
*Impact code* : décide de la convention appliquée partout, très coûteuse à changer après coup.
*Défaut proposé* : identifiants sans accents (`duree_visionnage`, `pilote_tactile`), docstrings et
documentation avec accents, constantes de protocole conservées en anglais (`ABS_MT_SLOT`, `SYN_REPORT`).

**Q40** Format du fichier de règles : YAML ou TOML ? Et rechargement à chaud pendant une session, ou
seulement au démarrage ?
*Défaut proposé* : YAML validé par pydantic, rechargement au démarrage de chaque session seulement.

**Q41** L'agent embarqué qui rejoue les gestes sur le téléphone : binaire compilé arm64 (Rust ou C,
cadence stable, chaîne de compilation croisée à mettre en place) ou script poussé sur le téléphone
(plus simple à itérer, cadence moins fiable) ?
*Impact code* : décide s'il faut une chaîne de compilation croisée dans le projet.
*Défaut proposé* : script poussé d'abord pour débloquer, binaire Rust ensuite si la sonde confirme
l'accès direct au digitizer.

**Q42** Perception : dump XML uniquement, ou flux vidéo continu comme capteur principal avec dump XML
réservé aux moments de décision ?
*Impact code* : le dump XML coûte 0,5 à 2 s. Sur un scroll de Reels ce budget est intenable, donc le
flux vidéo devient obligatoire si tu veux un rythme réaliste.
*Défaut proposé* : hybride, flux vidéo principal, dump XML événementiel.

**Q43** Acceptes-tu l'empreinte de l'APK uiautomator2 standard, énumérable par l'application cible
(package `com.github.uiautomator`, binaire `atx-agent`, port 7912) ?
GeeLark expose un endpoint de masquage des services d'accessibilité pour une application ciblée, ce qui
couvre une partie du problème mais pas les paquets installés.
*Défaut proposé* : accepter en v1, mesurer, et décider ensuite entre repackaging et perception sans APK.

**Q44** Un processus par téléphone, ou une boucle asynchrone partagée ?
*Impact code* : un processus par téléphone est plus simple, isolé et robuste aux plantages
d'uiautomator2. La boucle partagée est plus efficace mais fragile.
*Défaut proposé* : un processus par téléphone jusqu'à 50 comptes.

**Q45** Que veux-tu voir en exploitation ? Journal d'actions seul, captures d'écran aux moments clés,
vidéo complète des sessions ?
*Impact code* : la vidéo coûte du stockage et de la bande passante, mais c'est le seul moyen de
comprendre après coup pourquoi une session a mal tourné.
*Défaut proposé* : journal structuré systématique, capture d'écran à chaque erreur et à chaque écran
inconnu, vidéo activable par compte.

**Q46** Le mode simulation à blanc, capable d'échantillonner 10 000 sessions sans allumer un téléphone
et de sortir les histogrammes : premier module écrit, ou plus tard ?
Recommandation appuyée : premier. C'est le seul moyen de réviser les distributions sans brûler de
comptes ni de minutes facturées, et il rend le fichier de règles vérifiable.
*Défaut proposé* : premier module écrit, avant toute logique de pilotage.

**Q47** Interface : ligne de commande seule, ou tableau de bord ?
*Défaut proposé* : ligne de commande en v1, avec des données structurées en base pour brancher un
tableau de bord plus tard.

**Q48** Quelle licence pour le projet ?
*Impact code* : contrainte réelle sur la réutilisation. Plusieurs projets voisins sont sous GPLv3, ce qui
interdit leur inclusion dans un projet fermé. uiautomator2, pyclick et le CLI GeeLark sont en MIT ou
Apache 2.0, donc sans problème.
*Défaut proposé* : projet privé, aucune dépendance GPL intégrée au code.

**Q49** Chaque action doit-elle vérifier une post-condition observable ?
Le rate limit d'Instagram se manifeste souvent par un échec silencieux, sans message. Une action non
vérifiée est une action dont on ignore le résultat, ce qui corrompt le modèle statistique en aval.
*Défaut proposé* : oui, post-condition obligatoire sur toute action engageante.

**Q50** Le fichier de règles doit-il pouvoir référencer un sélecteur brut, ou uniquement des noms
logiques d'écrans et d'éléments ?
*Défaut proposé* : noms logiques uniquement, avec un test d'intégration qui fait échouer la construction
si un identifiant Instagram en dur apparaît hors du catalogue de sélecteurs. C'est la condition pour que
tes règles survivent aux mises à jour de l'app.

---

## Zones d'ombre que je ne peux pas lever sans terrain

**Z1 — Le root est-il un gain net ?** Activer le root donne la fidélité gestuelle maximale, mais un
appareil rooté peut être un signal en soi. Personne ne peut trancher depuis un bureau : il faut mesurer
sur quelques comptes. Je recommande de concevoir les deux chemins derrière une interface commune et de
décider sur données, pas sur intuition.

**Z2 — Que voit réellement l'application ?** Tout jugement sur le réalisme d'un geste est une hypothèse
tant qu'on n'a pas mesuré. Une petite application de test qui journalise les champs de chaque événement
tactile reçu transforme le débat en mesures. Environ une journée de travail, et elle rend chaque
amélioration ultérieure vérifiable.

**Z3 — Quelles variables sont réellement lisibles à l'écran ?** Le format de règles suppose de pouvoir
conditionner sur la durée d'une vidéo, l'état « déjà abonné », le nombre de commentaires. Si la durée
n'est pas lisible, la probabilité de replay doit se baser sur le temps de visionnage absolu et non sur
un ratio. À vérifier sur un dump réel.

**Z4 — Latence réelle.** Vingt mesures d'un aller-retour ADB vers Singapour, médiane et 95e centile,
suffisent à décider entre agent embarqué et pilotage direct. Tant que ce chiffre n'existe pas, tout
dimensionnement de la boucle de perception est de la spéculation.

---

## Le minimum pour démarrer

Si tu ne réponds qu'à six questions, prends celles-ci : **Q1, Q2, Q5, Q14, Q15, Q25**.
Tout le reste peut partir sur le défaut proposé et être corrigé plus tard sans réécriture.
