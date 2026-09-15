# Le prototype de règles : porté

**PORTAGE TERMINÉ le 2026-09-12.** Le répertoire `conception/regles/` a été supprimé, son contenu vit
désormais dans `insta_sender/scenario/`. Ce document est conservé comme trace du raisonnement : ce qui
a été gardé, ce qui a été jeté, et pourquoi.

Ce qui a effectivement été fait, par rapport au plan de la section 5 :

| Étape | État |
|---|---|
| `expressions.py` recopié, registre de variables étendu | fait. Registre réduit le 2026-09-15 aux 17 variables réellement alimentées |
| Schéma recopié sans les lois en doublon | fait |
| `programme.py` écrit de zéro | fait |
| Contraintes reliées au schéma | fait pour la déclaration. Seule la contrainte sur `minutes_par_jour` est appliquée. Les autres contraintes de non-répétition restent à écrire en V1. La décorrélation de flotte attend la V5. |
| `plan_journee.py` écrit de zéro | fait |
| Quotas en jours et semaines, plafond tiré | fait |
| Moteur recâblé sur `Aleatoire` | fait, dans `insta_sender/simulation/moteur.py` |
| Exemple YAML réécrit sur le protocole client | fait, `regles/warmup_client.yaml` |
| `conception/` supprimé | fait |

Trois ajouts non prévus au plan initial, tous issus de relectures : le modèle de visionnage d'un contenu,
la distinction entre reels et publications, et les poids de branche pilotables par un modèle. Détail dans
`format_regles.md`.

---

## Verdict d'origine, rendu le 2026-09-12 après lecture complète

**Environ deux tiers du prototype sont réutilisables tels quels ou presque.** Le format est bon, la
validation est sérieuse, et le mini-langage d'expressions est directement transposable. Ce qui manque,
c'est tout ce que le protocole du client a apporté depuis, et ce qui est à jeter, ce sont les doublons
avec la couche comportement déjà écrite.

Un point décisif : **`schema_regles.py` ne contient aucune logique de tirage.** C'est du schéma pydantic
et de la validation sémantique, rien d'autre. Toute la mécanique aléatoire vit dans le simulateur. Cette
séparation, probablement involontaire, est exactement celle qu'il fallait, et c'est elle qui rend le
portage facile.

---

## 1. Ce qu'il y a dedans

| Fichier | Lignes | Nature |
|---|---|---|
| `schema_regles.py` | 700 | modèles pydantic et validation sémantique, sans aucun tirage |
| `expressions.py` | 193 | mini-langage des gardes, liste blanche syntaxique |
| `simulation_a_blanc.py` | 691 | moteur de tirage et simulateur agrégé |
| `exemple_regles_warmup.yaml` | 680 | jeu de règles complet et valide |
| `schema_regles.json` | 2394 | schéma JSON généré, pour l'autocomplétion |

Et il tourne. Dix mille sessions simulées sortent des statistiques agrégées par créneau, des taux de like
par tranche de temps de visionnage, la répartition des branches d'exploration, et les quotas atteints.

---

## 2. À garder presque tel quel

**`expressions.py`, en entier.** Mots-clés en français traduits avant analyse, liste blanche de nœuds
syntaxiques, contexte plat obligatoire, registre des variables connues. Une faute de frappe échoue au
chargement. C'est exactement ce qui était spécifié, et c'est du travail fait.

**L'arbre de comportement**, c'est-à-dire `Noeud`, `Boucle`, `Branche`, `ChoixPondere` et `Activite`.
C'est la partie la plus difficile du format et elle est bien faite. Le validateur « exactement une forme
parmi action, sous_activite, boucle, choix_pondere, sequence » est la bonne contrainte, et les
décorateurs couvrent déjà les besoins du client : `si`, `probabilite`, `quotas`, `repetitions`, `duree`,
`pause_apres`, `geste`, `memoriser`, `effets`, `enchainer`, `consomme_du_temps`.

**Les modèles de probabilité** : `constante`, `paliers`, `logistique`, `cas`, plus les modulateurs par
facteur ou par paliers et la borne dure. Ils correspondent ligne pour ligne à ce que demande le
protocole, notamment la logistique pour le like conditionné au temps de visionnage.

**L'héritage de profils** avec `resoudre_chemin` et `appliquer_surcharge`, y compris le sélecteur de
liste `cle[champ=valeur]`. C'est sophistiqué et ça marche.

**Les variantes A/B pondérées**, prévues et validées.

**`valider_semantique`**, environ 130 lignes de vérifications croisées : références résolvables, sommes
de poids, activités citées existantes, cycles d'héritage, compilation de toutes les expressions.

**La politique de gestes** avec repli progressif, pondération et anti-rejeu avec bruit spatial, temporel
et angulaire.

---

## 3. À jeter

**Les classes de lois.** Environ 110 lignes qui redéfinissent `LoiConstante`, `LoiUniforme`,
`LoiNormaleTronquee`, `LoiLognormale`, `LoiExponentielle`, `LoiPoisson`, `LoiNegativeBinomiale`,
`LoiCategorielle` et `LoiMelange`. Elles font doublon avec `insta_sender/comportement/distributions.py`,
qui est testé, qui valide plus strictement, et qui consomme l'aléatoire injecté.

Deux exceptions à récupérer, parce qu'elles n'existent pas encore de mon côté :

- `LoiCategorielleConditionnelle`, indexée par créneau horaire. C'est elle qui porte la phrase du client
  sur la vitesse de scroll qui change selon l'heure.
- `Persistance`, avec son `p_conserver`. Sans elle la catégorie de vitesse changerait à chaque balayage,
  alors qu'un humain scrolle vite pendant huit balayages puis ralentit.

**Le moteur de tirage du simulateur.** Il utilise `random.Random`, ce qui viole le principe sept et
échouerait au test d'architecture. Il faut le recâbler sur `Aleatoire`, ce qui n'est pas un
inconvénient : on y gagne les sous-flux nommés et la reproductibilité par graine de session.

**Les valeurs de l'exemple YAML.** La structure est bonne, les nombres ne le sont pas. Le prototype
tablait sur 120 likes et 35 abonnements par jour, là où le client demande un à trois abonnements et
demandait alors des likes rares. Cette cible de like a été revue le 2026-09-15 : 20 à 30 % des reels
regardés une fois le warmup installé. Le moteur mesure une médiane de 17 likes par jour de J8 à J11.
Le fichier d'exemple est un squelette à reremplir, pas un point de départ.

---

## 4. Ce qui manque, et c'est le vrai travail

Tout ce qui vient du protocole client, arrivé après la rédaction du prototype.

| Manque | Ce que ça implique |
|---|---|
| **`programme`** | la section J0 à J11 n'existe pas du tout. C'est le plus gros ajout. |
| **`herite_de` entre jours** | l'héritage existe pour les profils, pas pour les jours. « Exactement la même chose que le jour précédent » n'est pas exprimable. |
| **`actions_uniques`** | pseudo, nom d'utilisateur, compte professionnel, bio. Aucune notion d'action jouée une seule fois dans la vie d'un compte. |
| **`capacites`** | rien ne permet de dire qu'aimer est impossible avant le jour 3. Aujourd'hui on ne pourrait que mettre la probabilité à zéro, ce qui n'est pas la même garantie. |
| **`interdictions`** | aucune liste noire absolue. Le « ne jamais commenter » du client ne serait qu'une probabilité basse. |
| **`contraintes`** | ni non-répétition ni décorrélation de flotte. C'est la demande la plus répétée du client, et c'est déjà codé dans `insta_sender/comportement/contraintes.py`, il n'y a que la liaison au schéma à écrire. |
| **Plan de journée** | `PlanSession` décrit une session isolée. Il manque l'étage au-dessus : un budget quotidien de minutes, découpé en deux à quatre sessions avec plancher. La médiane du simulateur est à deux minutes par session, le client en veut cinq à huit. Depuis le 2026-09-15, `PlanSession` et la section `plans_session` sont retirés : `ouvrir_application` et `fermer_application` n'étaient jamais exécutés. |
| **Fenêtres de quota longues** | l'expression régulière n'accepte que des minutes et des heures. Les trois likes de commentaire par semaine du client ne s'écrivent pas. |
| **Plafond de quota tiré** | `maximum` est un entier fixe. Un plafond toujours identique est un motif, il doit pouvoir être tiré dans une loi. |
| **Points de branchement de la publication** | pas de `publications:` par jour, donc rien pour `PublicateurInactif`. |

---

## 5. Plan de portage

Destination : `insta_sender/scenario/`. Les lois viennent de `insta_sender/comportement/distributions.py`,
les contraintes de `insta_sender/comportement/contraintes.py`, l'aléatoire de
`insta_sender/comportement/aleatoire.py`.

1. **`expressions.py`** recopié, avec le registre des variables étendu aux variables du protocole client :
   `jour_protocole`, `contenu_dans_niche`, `engagement_visible_eleve`. La fonction `capacite_active`
   rejoint les appels autorisés.
2. **`schema_regles.py`** recopié en retirant les classes de lois, en important `Loi` depuis la couche
   comportement, et en récupérant la catégorielle conditionnelle et la persistance.
3. **`programme.py`** écrit de zéro : jours, héritage, actions uniques, capacités, interdictions.
4. **`contraintes`** reliées au schéma, le code existe déjà.
5. **`plan_journee.py`** écrit de zéro : budget quotidien, découpage Dirichlet avec plancher, placement
   dans les créneaux.
6. **`quotas`** étendus aux fenêtres en jours et semaines, et au plafond tiré.
7. **Simulateur** recâblé sur `Aleatoire`, puis enrichi de la table de conformité au protocole client,
   décrite en section 5 de `format_regles.md`.
8. **Exemple YAML** réécrit sur le protocole du client, en gardant la structure du prototype.
9. `conception/` supprimé du dépôt une fois le portage fini.

---

## 6. Ce que ça change sur l'estimation

La V1 était estimée à trois semaines. Le prototype en enlève une bonne partie : le format, la validation
sémantique, le mini-langage et l'arbre de comportement représentaient à eux seuls plus de la moitié du
travail, et ils sont faits.

Il reste le programme J0 à J11, le plan de journée, la liaison des contraintes et la réécriture du
simulateur sur l'aléatoire injecté. Une semaine et demie à deux semaines est un objectif réaliste.

Le vrai risque n'est pas technique, il est de tentation : reprendre l'exemple YAML tel quel parce qu'il
est complet et qu'il valide. Ses nombres décrivent un tout autre régime que celui du client, et un
fichier qui valide n'est pas un fichier qui dit ce qu'on veut. C'est exactement ce que la table de
conformité est là pour attraper.
