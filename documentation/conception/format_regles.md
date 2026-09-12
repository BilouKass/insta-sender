# Le fichier de règles

**La source de vérité est `regles/warmup_client.yaml`**, pas ce document. Ce fichier explique les
mécanismes et le pourquoi des choix. L'exemple, lui, vit dans le dépôt, il est chargé par les tests, et
il ne peut donc pas diverger.

Le format est implémenté dans `insta_sender/scenario/`. Le schéma JSON généré,
`regles/schema_regles.json`, donne l'autocomplétion dans l'éditeur.

Règle d'or : le fichier ne contient ni pixel, ni milliseconde de geste, ni code. Uniquement des lois,
des probabilités, des enchaînements et un calendrier. Le test de validité est simple. Si une phrase du
client ne peut pas s'y exprimer, le format est incomplet.

---

## 1. Les dix-sept sections

| Section | Rôle |
|---|---|
| `version_schema` | vaut `"2.0"`. La 1.0 était le prototype de conception, sans programme ni contraintes |
| `meta` | nom, version du jeu de règles, langue d'interface |
| `interdictions` | liste noire absolue qu'aucune autre section ne peut lever |
| `creneaux_horaires` | fenêtres horaires nommées, en heure locale du compte |
| `chronotypes` | personnalité horaire : quand un compte est actif |
| `distributions` | bibliothèque de lois nommées et réutilisables |
| `modeles_probabilite` | probabilités conditionnelles, avec modulateurs et bornes |
| `contraintes` | non-répétition dans le temps, décorrélation entre comptes |
| `gestes` | politique de sélection dans la base, jamais de cinématique |
| `quotas` | garde-fous sur fenêtre glissante |
| `activites` | arbres de comportement |
| `plans_journee` | budget quotidien de minutes découpé en sessions |
| `plans_session` | ce qui encadre une session |
| `programme` | le calendrier J0 à J11 |
| `maintien` | le régime permanent après le warmup |
| `profils` | surcharges nommées par chemins pointés |
| `variantes` | bras A/B pondérés |

---

## 2. Les six mécanismes qui portent la demande du client

### 2.1 L'héritage entre jours

Le client écrit « exactement la même chose que le jour précédent, plus telle action ». Le format le dit
de la même façon.

```yaml
- jour: 7
  herite_de: 6
```

Trois règles, et la troisième est celle qu'on oublie.

Ce qui est déclaré en absolu **remplace** : `capacites`, `quotas_actifs`.
Ce qui est déclaré en delta **s'ajoute** : `capacites_ajoutees`, `capacites_retirees`.
Les `actions_uniques` ne sont **jamais** héritées. Donner un pseudo arrive une fois dans la vie d'un
compte. Si le jour 2 en héritait, le compte redemanderait un pseudo tous les jours jusqu'au jour 11.

### 2.2 Les capacités débloquées

Une capacité absente du jour courant rend l'action **impossible**, pas improbable. Ce n'est pas une
probabilité mise à zéro, c'est une garantie structurelle : aucune évolution du fichier ne peut faire
liker un compte au jour 1.

### 2.3 Les interdictions absolues

Le chargeur parcourt tous les arbres de comportement et **refuse le fichier** si une activité déclenche
une action figurant dans `interdictions`. Le « ne jamais mettre de commentaire » du client n'est donc
pas une probabilité basse, c'est une impossibilité vérifiée au chargement.

### 2.4 La non-répétition

C'est la demande la plus répétée du client et celle qu'aucune bibliothèque de distributions ne couvre.
Ce n'est pas une loi, c'est un **rejet appliqué par-dessus une loi**.

| Mode | Effet | Phrase du client |
|---|---|---|
| `ecart_min` | la valeur diffère d'au moins N des K dernières | « jamais 15min, re 15min, re 15min » |
| `profil_different` | la répartition ne reproduit pas celle des K derniers jours | « jamais 3 abonnements juste sur la session du matin » |
| `disjoint` | l'ensemble tiré ne croise aucun ensemble des comptes frères | « jamais similaire entre les comptes » |

Le rejet est **borné**. Après un nombre fini de tentatives, on garde le candidat le plus éloigné et on
signale que la contrainte a été relâchée. Un relâchement fréquent veut dire que la contrainte est
incompatible avec la loi, et il vaut mieux le voir dans les statistiques que tourner en rond sur un
téléphone facturé à la minute.

### 2.5 Le plan de journée

Étage que le prototype n'avait pas. Le client raisonne en journées, pas en sessions isolées.

1. Tirer le budget de minutes du jour, sous contrainte de non-répétition.
2. Tirer le nombre de sessions.
3. Découper le budget en parts inégales, **avec un plancher par session**.
4. Placer chaque session dans un créneau de forte fréquentation, avec un écart minimal entre deux.

### 2.6 Les poids qui dérivent

Le poids d'une branche d'un `choix_pondere` peut être une constante **ou un modèle évalué dans le
contexte**. C'est ce qui permet à un mélange d'évoluer au fil des jours, et c'est utilisé pour la
composition du fil, voir la section 4.

---

## 3. Le modèle de visionnage d'un contenu

Corrigé le 2026-09-12 après relecture. La première rédaction confondait deux grandeurs, et c'est
l'erreur la plus instructive du projet jusqu'ici.

### Ce qui n'allait pas

Elle tirait une **durée de visionnage** dans le vide, sans rapport avec le contenu, puis ajoutait un
nombre de « boucles » qui ne coûtaient que 1,4 seconde chacune. On lisait donc un reel regardé 78
secondes puis bouclé deux fois en trois secondes. Et comme la durée était tirée une fois puis
multipliée par le nombre de tours, les passes étaient rigoureusement égales.

### Ce qui le remplace

La **longueur du contenu** est une propriété du contenu. Le **temps passé dessus** est un comportement,
et c'est une fraction de la longueur. Les deux ne sont plus la même chose.

Une action `charger_reel` pose la longueur dans le contexte sans consommer de temps, puis un
`choix_pondere` tire l'un des comportements suivants.

| Comportement | Ce qui se passe | Part mesurée |
|---|---|---|
| abandon précoce | on zappe avant le tiers | 38 |
| fin nette | on va au bout puis on scrolle | 26 |
| dépassement de boucle | le reel repart au début, on est surpris, on scrolle | 26 |
| revisionnage | on le laisse tourner une à trois fois de plus | 12 |
| revisionnage de niche | idem, deux à trois fois, sur du contenu de la niche | 20 |
| revisionnage long | rare, sur un reel de plus de 25 secondes | 3 |

Les trois dernières branches sont **gardées par la longueur du contenu**, ce qui traduit
structurellement « un reel long ne sera que peu revisionné » plutôt que par une probabilité basse.

Deux ajouts au format ont été nécessaires.

`duree_fraction_de` : la durée tirée est une fraction d'une variable de contexte, typiquement la
longueur du contenu. C'est ce qui lie le temps passé à ce qu'on regarde.

`variable_cumul` : la durée s'ajoute à une variable au lieu de la remplacer, ce qui permet de totaliser
le temps passé sur un contenu à travers plusieurs passes.

Et une correction du moteur : **une répétition émet un événement**. Trois passes sur un reel sont trois
périodes distinctes, chacune avec sa durée propre. Les agréger effacerait justement l'irrégularité qu'on
cherche à produire.

### Mesures après correction

| | p10 | médiane | p90 | p99 |
|---|---|---|---|---|
| Longueur du reel | 5,5 s | 9,9 s | 31,8 s | 69,3 s |
| Temps passé | 1,6 s | 8,5 s | 30,9 s | 63,6 s |
| Ratio vu | 0,16 | 0,88 | 1,85 | 3,54 |

Dépassement de boucle sur 23 % des reels, médiane 1,1 s. Revisionnage sur 16 % des reels courts contre
2 % des longs.

---

## 4. Les surfaces d'Instagram

Corrigé le 2026-09-12. Le modèle initial traitait le fil comme une suite de publications sans
rebouclage, ce qui était faux.

Un **reel** est vertical, il reboucle, et il se rencontre dans son onglet dédié **comme dans le fil**.
Une **publication** est carrée : photo, carrousel ou vidéo. Les deux peuvent être aimés, d'où l'action
`aimer_contenu` et non `aimer_publication`.

| Surface | Contenu | Activité |
|---|---|---|
| Onglet Reels | uniquement des reels | `parcourir_reels` puis `defiler_reels` |
| Résultats de recherche | uniquement des reels en pratique | `recherche_thematique` puis `defiler_reels` |
| Fil d'accueil | photos, carrousels, vidéos carrées et reels | `parcourir_fil` |

La façon de regarder un reel est une activité à part, `visionner_reel`, appelée depuis les deux
surfaces. Même format, même rebouclage, même dynamique : seul l'endroit où on le rencontre change.

Le point important n'est pas structurel. La recherche n'est pas mono-format par construction, **elle le
devient**, parce qu'Instagram classe par engagement observé et non par format. Le mélange qu'un compte
rencontre est donc un résultat de son comportement. La composition du fil dérive en conséquence, de
46 % de reels au jour 3 à 65 % au jour 11. Détail et sources en section 9 de `boucle_perception.md`.

---

## 5. Validation, en trois niveaux

**Structurel**, par pydantic. Unions discriminées sur le champ `type`, `extra="forbid"` partout, donc
une clé mal orthographiée est une erreur et non un champ ignoré en silence.

**Sémantique**, par `valider_semantique`. Références résolvables, sommes de poids égales à 1, créneaux
et quotas cités existants, capacités jamais débloquées, héritages sans cycle, expressions compilables,
et le contrôle des interdictions décrit plus haut. Les erreurs portent un **numéro de ligne YAML**,
grâce à ruamel.

**Conformité au protocole**, par simulation. C'est le niveau qui manque à la plupart des projets de ce
type : un fichier qui **charge** n'est pas un fichier qui **dit ce qu'on veut**. Les fichiers
`tests/test_conformite_protocole.py` et `tests/test_visionnage.py` transforment les phrases du client en
propriétés vérifiées sur des milliers de journées simulées.

---

## 6. Le mini-langage des gardes

Les champs `si:` acceptent des expressions en français : `et`, `ou`, `non`, `vrai`, `faux`, les
comparaisons, et quelques appels autorisés dont `quota_restant`, `quota_sature` et `capacite_active`.

Ce n'est pas du Python évalué. L'expression est traduite puis analysée par liste blanche de nœuds
syntaxiques. Les attributs sont interdits, le contexte est plat, et toute variable doit figurer dans le
registre de `expressions.py`. Une faute de frappe échoue au chargement du fichier, pas au premier geste
envoyé sur un téléphone payant.

---

## 7. Quatre réglages corrigés par la mesure

Aucune de ces valeurs n'a été choisie au jugement. Elles viennent toutes de simulations qui ont fait
apparaître un défaut.

### La fenêtre de non-répétition était infaisable

Le client demande 15 à 25 minutes par jour et jamais deux fois la même durée. Une fenêtre de quatre
jours avec deux minutes d'écart oblige à placer cinq valeurs deux à deux distantes de 2 dans une plage
qui n'en fait que 10.

| Fenêtre | Écart minimal | Relâchements sur 2 200 journées |
|---|---|---|
| 4 jours | 2,0 min | **25,0 %** |
| 3 jours | 2,0 min | 3,7 % |
| 4 jours | 1,5 min | 2,0 % |

Retenu : **3 jours, 2 minutes**. Plus fidèle au client, qui parle de jours consécutifs.

### Les sessions pouvaient durer vingt secondes

Sans plancher, une loi de Dirichlet produisait **14,7 % de sessions sous trois minutes**, la plus courte
faisant 21 secondes. Une session Instagram de 21 secondes n'est pas un comportement, c'est une
signature. Correction par réservation déterministe : on attribue le plancher à chaque session puis on
répartit le reste. La somme reste exactement 1 et l'inégalité des parts est préservée.

Retenu : **3 minutes minimum par session**.

### Les abonnements étaient trois fois trop rares

Le client veut 1 à 3 abonnements par jour. La première rédaction en produisait 0,59 avec 51 % de
journées à zéro, parce que la probabilité de suivre ignorait le quota restant.

| | Avant | Après | Cible |
|---|---|---|---|
| Abonnements par jour | 0,59 | 1,31 | 1 à 3 |
| Journées sans abonnement | 51 % | 14 % | occasionnel |
| Maximum observé | 2 | 3 | 3 |

Correction : la probabilité est conditionnée au quota restant. Plus il reste à faire, plus le compte
saisit l'occasion, et le plafond reste le quota tiré.

### Le temps de visionnage fuyait d'un contenu à l'autre

Dans le fil, `variable_cumul` accumulait sans remise à zéro, donc au cinquième élément le « temps
passé » était la somme de tous les précédents. Résultat : un carrousel était liké à 6,4 % contre 2,7 %
pour un reel. Chaque contenu pose désormais sa durée de référence et remet les compteurs à zéro.

| Format | Part | Taux de like |
|---|---|---|
| reel, onglet Reels | 82,3 % | 2,7 % |
| reel, dans le fil | 6,3 % | 2,5 % |
| photo | 4,9 % | 1,3 % |
| carrousel | 4,1 % | 1,6 % |
| vidéo carrée | 2,4 % | 1,6 % |

Un reel rencontré dans le fil est liké au même taux que dans son onglet, ce qui était le contrôle
recherché. Les reels sont plus aimés que les photos parce qu'ils rebouclent et se font revisionner,
signal d'intérêt qu'une photo n'a pas.

---

## 8. Ce qui reste à trancher

**Les nombres du visionnage sont des estimations.** Longueur des reels, composition du fil, parts des
quatre comportements. Aucune n'a été mesurée sur un vrai compte. Ce sont des distributions nommées, elles
se corrigent en quelques lignes.

**La longueur du contenu doit être observable.** En simulation elle est tirée, ce qui suffit pour le
démonstrateur client. En exécution réelle il faudra la mesurer, et la méthode retenue est décrite en
section 8 de `boucle_perception.md` : deux captures, la barre de progression, une règle de trois.

**La contradiction français contre américain n'est pas levée.** Le protocole du jour 1 demande une
audience française, la section 2 des réponses du client demande une audience américaine anglophone. Le
champ `orientation` porte le choix mais ne peut pas porter les deux.
