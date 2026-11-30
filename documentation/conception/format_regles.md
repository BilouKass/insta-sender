# Le fichier de règles

**La source de vérité est `regles/warmup_client.yaml`**, pas ce document. Ce fichier explique les
mécanismes et le pourquoi des choix. L'exemple, lui, vit dans le dépôt, il est chargé par les tests, et
il ne peut donc pas diverger.

Le format est implémenté dans `insta_sender/scenario/`. Le schéma JSON généré,
`regles/schema_regles.json`, donne l'autocomplétion dans l'éditeur. Il se regénère avec
`uv run python outils/maj_schema.py` et ne s'édite jamais à la main : comme il porte
`additionalProperties: false`, une section ajoutée au schéma pydantic mais absente du JSON fait
apparaître une vraie section du YAML comme une faute.

Règle d'or : le fichier ne contient ni pixel, ni milliseconde de geste, ni code. Uniquement des lois,
des probabilités, des enchaînements et un calendrier. Le test de validité est simple. Si une phrase du
client ne peut pas s'y exprimer, le format est incomplet.

---

## 1. Les vingt sections

| Section | Rôle |
|---|---|
| `version_schema` | vaut `"2.0"`. La 1.0 était le prototype de conception, sans programme ni contraintes |
| `meta` | nom, version du jeu de règles, langue d'interface |
| `interdictions` | liste noire absolue qu'aucune autre section ne peut lever |
| `creneaux_horaires` | fenêtres horaires nommées, en heure locale du compte |
| `personnalite` | ce qui distingue un compte d'un autre et relie ses journées : facteurs, humeur, traits |
| `rupture` | le jour de repos hebdomadaire d'un compte, après le warmup seulement |
| `distributions` | bibliothèque de lois nommées et réutilisables |
| `modeles_probabilite` | probabilités conditionnelles, avec modulateurs et bornes |
| `contraintes` | non-répétition dans le temps, décorrélation entre comptes |
| `gestes` | politique de sélection dans la base, jamais de cinématique |
| `quotas` | garde-fous sur fenêtre glissante |
| `activites` | arbres de comportement |
| `plans_journee` | budget quotidien de minutes découpé en sessions |
| `programme` | le calendrier J0 à J11 |
| `maintien` | le régime permanent après le warmup |
| `publication` | placement des publications dans la journée, réutilisation des sources, durées |
| `actions_uniques` | les actions uniques du programme : faites hors de l'outil, durées, consommation avant et après |
| `facturation` | loyer mensuel de l'iPhone iRemotech, remises, connectivité, comptes par iPhone et forfait du jour, pour l'estimation du coût, sans effet sur le comportement |
| `profils` | surcharges nommées par chemins pointés |
| `variantes` | bras A/B pondérés |

Le compte a bougé deux fois. Le 2026-09-15, la section `plans_session` a été supprimée : les actions
`ouvrir_application` et `fermer_application` qu'elle déclarait n'étaient jamais exécutées. Il en
restait seize. Le 2026-09-17, la section `chronotypes` a été supprimée à son tour et deux sections
sont arrivées, `personnalite` et `rupture`. Les trois chronotypes discrets, `standard`, `couche_tard`
et `matinal`, faisaient trois grappes de comptes. Le chronotype est devenu continu : c'est le trait
`heure_de_pointe` du profil de chaque compte. Le 2026-09-21, la section `publication` est arrivée
avec la publication pendant le warmup, section 2.7, et le 2026-09-22 la section `facturation`.
Le 2026-11-30, la section `actions_uniques`, section 2.1.

### 1.1 La personnalité

Ajoutée le 2026-09-17. Sans elle, tous les comptes tiraient dans les mêmes lois : une seule personne
répétée avec du bruit. Mesuré le 2026-09-15 sur soixante comptes en maintien, la part de variance due
au compte était nulle sur tout le comportement, et aucune journée ne ressemblait à la veille.

La section a trois parties, implémentées dans `insta_sender/scenario/personnalite.py`.

**Les facteurs.** `facteurs: [energie, engagement]`, deux variables latentes N(0, 1) tirées une fois
par compte, à la création, et jamais retirées. Les traits en dérivent, donc sont corrélés : un compte
engagé aime plus **et** ouvre plus de profils. Tirés séparément, les traits feraient des personnes
incohérentes.

**L'humeur.** `humeur: {memoire: 0.6, ecart_type: 0.9}`, un état par facteur, avancé chaque jour :
l'humeur garde `memoire` fois celle de la veille et reçoit une innovation, dont l'écart-type est
réduit pour que l'écart-type stationnaire reste celui déclaré. C'est ce qui relie une journée à la
veille sans la rendre identique. L'innovation dérive de la date, donc un compte repris depuis le dépôt
retrouve exactement l'humeur qu'il aurait eue.

**Les traits.** Chaque trait vaut la somme de ses chargements sur (facteur + humeur), plus un bruit
propre au compte d'écart-type `ecart_type_propre`, le tout borné à ±2,5 (`borne`, par défaut). Un
trait est sans unité, autour de zéro, d'écart-type proche de un. Il déclare une **cible**, qui dit
sur quoi il agit et dans quelle unité.

| Type de cible | Ce que le trait déplace | Traits du fichier |
|---|---|---|
| `loi` | une loi de `distributions`, de `amplitude` par unité de trait, dans l'unité de la loi | `assiduite` sur `minutes_par_jour`, `fractionnement` sur `nb_sessions_jour` |
| `modeles` | des modèles de probabilité nommés, sur l'échelle logit | `curiosite` sur `p_visiter_profil`, `p_regarder_stories_a_la_une`, `p_consulter_abonnements` ; `enthousiasme` sur `p_aimer_contenu`, `p_sauvegarder_contenu`, `p_republier_contenu` |
| `creneaux` | le poids de chaque créneau, multiplié par exp(trait × sensibilité), et l'heure de départ dans le créneau par `etalement` | `heure_de_pointe` |
| `vitesse` | les tables de `gestes.categorie_vitesse`, penchées vers les catégories rapides | `vitesse` |
| `branches` | rien par lui-même : le trait n'agit que là où une branche ou un enchaînement déclare une sensibilité | `patience`, `gout_du_fil` |

Une branche d'un `choix_pondere` accepte `sensibilites: {trait: coefficient}` : son poids est
multiplié par exp(trait × coefficient). C'est ainsi qu'un compte patient abandonne moins souvent un
reel, par les sensibilités déclarées sur les six branches de `visionner_reel`. Un enchaînement markov
accepte `sensibilites: {activite: {trait: coefficient}}`, appliqué à l'activité d'arrivée dans l'état
initial comme dans chaque transition. C'est ainsi qu'un compte préfère le fil aux reels.

```yaml
personnalite:
  facteurs: [energie, engagement]
  humeur: {memoire: 0.6, ecart_type: 0.9}
  traits:
    heure_de_pointe:
      ecart_type_propre: 1.0
      cible:
        type: creneaux
        sensibilites: {matin: -2.0, midi: -0.7, apres_midi: 0.7, soir: 2.0}
        etalement: 1.5
    assiduite:
      facteurs: {energie: 0.8}
      ecart_type_propre: 0.6
      cible: {type: loi, distribution: minutes_par_jour, amplitude: 2.6}
    patience:
      facteurs: {energie: -0.35, engagement: 0.6}
      ecart_type_propre: 0.7
      cible: {type: branches}
```

Le point qui fait tenir les bornes du client : un trait agit sur **l'échelle naturelle** de sa cible.
En minutes sur une normale tronquée, dont la moyenne glisse mais dont `min` et `max` ne bougent pas.
En logit sur une probabilité, où 0 et 1 restent 0 et 1 : un `sinon: 0.0` reste à zéro, un trait ne
rend jamais possible une action que le modèle interdit. En facteur multiplicatif sur un poids. Et un
trait ne lève jamais un quota, une capacité ni une interdiction. Le déplacement d'une loi est fait
par `ajuster_loi` dans `comportement/distributions.py` : normale tronquée, uniforme, log-normale,
constante et catégorielle, dont les poids penchent vers les grandes valeurs si le décalage est positif.

Le chargeur vérifie que chaque trait cite des facteurs déclarés, que chaque cible vise une
distribution, un modèle ou un créneau existant, et que chaque sensibilité de branche ou
d'enchaînement cite un trait déclaré.

Ce que la personnalité doit produire a été arbitré avec Baptiste le 2026-09-17. Ce sont des cibles, à
lire dans `tests/test_variabilite.py` et à mesurer par `uv run python outils/mesure_variabilite.py`.
Une part de variance due au compte entre 0,4 et 0,8 sur ce que le client ne borne pas : horaires,
patience, part fil/reels, curiosité, vitesse des gestes. Sur ce que le client borne, le maximum permis
par les bornes : 0,3 à 0,6 sur le budget de minutes, 0,2 à 0,5 sur le nombre de sessions, puisque
« plutôt en 3 fois » impose une majorité de journées à trois sessions. Une corrélation d'une journée
avec la veille entre 0,1 et 0,3 sur ce que l'humeur porte, et aucune alternance. Une synchronie
résiduelle sous 0,15, et aucune métrique à 0,8 ou plus.

### 1.2 Le jour de rupture

Tranché avec Baptiste le 2026-09-17. Une personne a un jour de la semaine où elle a plus de temps pour
Instagram. Le jour est tiré **une fois à la création du compte** et ne bouge jamais : 65 % des
comptes sur le week-end, samedi, dimanche ou les deux selon `ancrage_week_end`, les autres sur un
jour de semaine. Ce qui varie d'une semaine à l'autre est l'intensité, tirée dans une Beta(2, 2), et
nulle avec une probabilité de 0,25 : certaines semaines le jour ne se manifeste pas.

```yaml
rupture:
  part_week_end: 0.65
  ancrage_week_end: {samedi: 0.40, dimanche: 0.35, les_deux: 0.25}
  p_par_semaine: 0.75
  intensite: {type: beta, alpha: 2.0, beta: 2.0}
  distribution_minutes: minutes_par_jour
  minutes_supplementaires: 8
  minutes_max: 30
  decalages_traits: {heure_de_pointe: 1.0, fractionnement: -1.2, patience: 0.6}
```

Le jour de rupture n'existe qu'**après le warmup**, en maintien : pendant le programme, du jour 0 au
jour 11, l'intensité vaut zéro. À ne pas confondre avec `repos: true` du jour 0, qui est un jour du protocole
sans aucune activité.

Ce jour-là, et lui seul, le budget peut dépasser les 25 minutes du client : la moyenne de
`minutes_par_jour` glisse de `minutes_supplementaires` × intensité, et sa borne haute devient
`minutes_max`, 30. Les trois traits cités dans `decalages_traits` sont décalés à proportion de
l'intensité : plus tard dans la journée, en moins de sessions, plus de temps sur chaque contenu.
Aucune de ces trois choses n'ajoute une minute. Le coût GeeLark de ce dépassement est consigné dans
`decisions.md`.

---

## 2. Les sept mécanismes qui portent la demande du client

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

**Leur émission, depuis le 2026-11-30.** Le programme les datait, mais rien ne les émettait. La
section `actions_uniques` dit comment, décidé avec Baptiste :

```yaml
actions_uniques:
  hors_outil: [enregistrer_compte]     # le compte arrive déjà créé et connecté
  duree_s:
    definir_pseudo: {type: lognormale, mu: 3.8, sigma: 0.3, min: 20, max: 120}
    # ... une loi par action émise
  consommation_avant_min: {type: uniforme, bas: 2.0, haut: 4.0}
  consommation_apres_min: {type: uniforme, bas: 1.0, haut: 3.0}
```

- Une action `hors_outil` est notée faite à la création de l'état du compte, jamais émise.
- Une action due tombe au hasard parmi les sessions du jour où elle tient, jamais au tout début ni
  à la toute fin : au moins `consommation_avant_min` de consommation avant elle, au moins
  `consommation_apres_min` après (`scenario/actions_uniques.py`).
- Ratée, elle reste due : retentée le lendemain, et le ratage journalisé
  (`moteur.action_unique_ratee`).
- L'état du compte retient les actions faites (`actions_uniques_faites`). Un état enregistré avant,
  ou un compte qui commence dans l'outil au jour N, répute faites celles des jours avant N : un
  compte déjà en maintien ne se voit jamais redonner un pseudo.
- Le chargeur refuse une action unique du programme sans loi de durée ni place dans `hors_outil`.
  Sans la section, aucune action unique n'est émise.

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
| `etendue_min` | les K dernières valeurs et la nouvelle ne tiennent pas toutes dans un écart de N | « jamais 15min, re 15min, re 15min » |
| `ecart_min` | la valeur diffère d'au moins N de chacune des K dernières | la même, jusqu'au 2026-09-17 |
| `profil_different` | la répartition ne reproduit pas celle des K derniers jours | « jamais 3 abonnements juste sur la session du matin » |
| `disjoint` | l'ensemble tiré ne croise aucun ensemble des comptes frères | « jamais similaire entre les comptes » |

`etendue_min` refuse la **série**, pas la valeur. Avec `fenetre_jours: 2` et `ecart_min: 1.0`, les
deux derniers budgets et celui du jour ne tiennent jamais tous dans une minute. Deux jours proches
restent possibles, ce qui est humain. `ecart_min` obligeait chaque jour à fuir chacun des trois
précédents, et sur une plage étroite cela force une alternance : voir la section 7. Il reste déclaré
pour `nb_sessions_jour` et `follows_par_jour`, où il n'est pas appliqué. Les classes sont
`ContrainteEtendueMin` et `ContrainteEcartMin` dans `comportement/contraintes.py`, toutes deux
conformes au protocole `ContrainteScalaire` qu'attend `tirer_sous_contrainte`.

Le rejet est **borné**. Après un nombre fini de tentatives, on garde le candidat le plus éloigné et on
signale que la contrainte a été relâchée. Un relâchement fréquent veut dire que la contrainte est
incompatible avec la loi, et il vaut mieux le voir dans les statistiques que tourner en rond sur un
téléphone facturé à la minute.

Aujourd'hui, le moteur n'applique que la contrainte sur les minutes par jour, en mode `etendue_min`.
Les autres sont déclarées et validées, pas appliquées : voir la section 8.

### 2.5 Le plan de journée

Étage que le prototype n'avait pas. Le client raisonne en journées, pas en sessions isolées.

1. Tirer le budget de minutes du jour, sous contrainte de non-répétition. La loi est d'abord
   déplacée par le profil et l'humeur du compte : le trait `assiduite` fait glisser la moyenne de
   `minutes_par_jour`, dans ses bornes. Un jour de rupture y ajoute `minutes_supplementaires` ×
   intensité et remplace la borne haute par `minutes_max` : c'est le seul cas où le budget dépasse
   25 minutes.
2. Tirer le nombre de sessions, dans la loi `nb_sessions_jour` penchée par le trait `fractionnement`.
3. Découper le budget en parts inégales, **avec un plancher par session**.
4. Placer chaque session dans un créneau de forte fréquentation, avec un écart minimal entre deux.
   Le poids de chaque créneau est celui des règles, multiplié par l'heure de pointe du compte, un
   chronotype continu. Le même trait penche l'heure de départ **dans** le créneau, par `etalement` :
   le tirage uniforme est élevé à la puissance exp(-inclinaison), donc plus tard pour un compte du
   soir, plus tôt pour un compte du matin. Trois sessions sur quatre créneaux laissent peu de choix au
   trait : c'est l'étalement qui distingue les comptes.

Depuis le 2026-09-17, `planifier_journee(regles, plan, ajustements, alea, historique_minutes)` reçoit
les `AjustementsJour` du compte, calculés une fois par jour à partir du profil, de l'humeur et de la
rupture. `AjustementsJour.neutre()` planifie pour la population telle quelle.

### 2.6 Les poids qui dérivent

Le poids d'une branche d'un `choix_pondere` peut être une constante **ou un modèle évalué dans le
contexte**. C'est ce qui permet à un mélange d'évoluer au fil des jours, et c'est utilisé pour la
composition du fil, voir la section 4.

### 2.7 Les publications

Révisé le 2026-09-22. Le calendrier, les règles de placement et la consultation des stats sont fixés en
section 1 bis de `specifications.md`. Ce format est écrit et appliqué : le chargeur le valide,
`placement_publications.py` place, le moteur émet, `simulation/cout.py` facture.

**Ce qui se change dans ce fichier, sans une ligne de Python.** Tout ce qui distingue un type de
publication, tout ce qui règle le placement et la consultation des stats, et le calendrier de chaque
jour, y compris pour un seul profil. **Ce qui demande du Python** : un type nouveau, parce que la liste
des types est fermée (`TypePublication`, tranché le 2026-09-22) ; un nouveau type demandera de toute
façon un nouveau parcours sur le téléphone. Une fois la valeur ajoutée à l'énumération, il suffit de
son bloc dans `publication.types`.

Chaque jour déclare ce qu'il publie, en nombre par type, et en hérite comme du reste : `publications`
remplace, `publications_ajoutees` s'ajoute, suivant la règle des deltas de la section 2.1. Un ajout est
donc hérité par les jours suivants, comme une capacité. `stories_a_la_une` dit combien de stories du
jour épingler, par type ; il n'est jamais hérité, comme une action unique. Le maintien doit déclarer ses
publications : une clé oubliée est refusée, `{}` dit explicitement qu'il ne publie rien.

```yaml
programme:
  - jour: 3
    publications: {post: 1, story_modele: 1, story_lifestyle: 1}
  - jour: 8
    herite_de: 7
    stories_a_la_une: {story_modele: 1, story_lifestyle: 1}
  - jour: 11
    herite_de: 10
    publications_ajoutees: {reel: 1}

maintien:
  publications: {carrousel: 1, reel: 1}
```

La section `publication` porte ce qui ne dépend pas du jour :

```yaml
publication:
  types:
    post:
      fichiers: [1, 1]                         # une source porte un fichier
      legende: requise                         # requise | interdite | facultative
      precede: [story_modele, story_lifestyle] # le post avant les stories du jour
      lettre: P                                # dans les tableaux du demonstrateur
      duree_s: {type: lognormale, mu: 4.1, sigma: 0.3, min: 30, max: 180}
    story_modele: {fichiers: [1, 1], legende: interdite, epinglable: true, lettre: M, duree_s: ...}
    carrousel: {fichiers: [2, 10], legende: requise, lettre: C, duree_s: ...}
    # story_lifestyle, reel : meme forme
  placement:
    penalite_meme_session: 0.35
    consommation_avant_min: {type: uniforme, bas: 2.0, haut: 4.0}   # scroll avant
    consommation_apres_min: {type: uniforme, bas: 1.0, haut: 3.0}   # scroll apres
    repartition_differente_de_la_veille: true
    allongement_max_min: 8.0                  # publier passe avant la duree, dans cette limite
  sources:
    ecart_min_jours_entre_comptes_du_modele: 1
  duree_epinglage_s: {type: lognormale, mu: 3.0, sigma: 0.3, min: 10, max: 60}
  consultation_stats:
    types: [post, story_modele, story_lifestyle, reel, carrousel]
    ouverture_profil_s: {type: lognormale, mu: 1.6, sigma: 0.3, min: 2, max: 12}
    par_publication_s: {type: lognormale, mu: 2.7, sigma: 0.35, min: 5, max: 45}
    consommation_avant_min: {type: uniforme, bas: 1.0, haut: 2.0}
    consommation_apres_min: {type: uniforme, bas: 0.5, haut: 1.5}
    delai_max_story_h: 24

facturation:
  prix_iphone_mois_usd: 50.0                 # un iPhone dedie, allume en permanence
  remises_volume: {10: 0.05, 25: 0.10, 50: 0.15, 100: 0.20}
  remise_annuelle: 0.0                       # 0.20 avec engagement annuel, cumulable
  taille_flotte: 1
  connectivite_iphone_mois_usd: 0.0          # 0 Wi-Fi heberge, 15 SIM 50 Go, 20 SIM 150 Go
  sortie_wifi_mois_usd: 0.0                  # 40 par forfait de sortie dediee, partage
  iphones_par_sortie_wifi: 5
  comptes_par_iphone: 1
  jours_par_mois: 30
  actions_incluses_par_jour: 500             # forfait du jour, remis a zero a minuit UTC
  trames_incluses_par_jour: 72000
  trames_par_seconde: 2.0                    # cadence du flux supposee, a sonder
  prix_mille_actions_usd: 0.10               # au-dela du forfait, d'apres Baptiste le 2026-10-21
```

`facturation` est la dix-neuvième section. Elle ne change aucun comportement : elle sert à
l'estimation du coût. Révisée le 2026-10-15 pour iRemotech : plus de prix à la minute. Le loyer d'un
iPhone est son prix remisé (remise de volume du palier atteint par `taille_flotte`, puis remise
annuelle, l'une sur l'autre), plus la connectivité, jamais remisée, plus la part d'une sortie Wi-Fi
dédiée ; divisé par `comptes_par_iphone` et `jours_par_mois`, il donne la part de loyer d'un compte
pour une journée, due même un jour de repos. Le forfait du jour sert à compter les actions et les
trames d'une journée simulée et à signaler un dépassement, dont iRemotech ne publie pas le tarif.

**Changer un jour pour un seul profil.** Un chemin de surcharge peut viser un jour du programme par son
numéro, pas par sa position : `programme.8.stories_a_la_une` désigne le jour dont `jour: 8`. Une clé
facultative d'un jour peut y être créée, comme `programme.9.publications_ajoutees`. Un chemin faux
lève une erreur qui nomme le profil et le chemin.

```yaml
profils:
  une_seule_story_a_la_une:
    surcharges:
      programme.8.stories_a_la_une: {story_modele: 1}
      publication.placement.consommation_avant_min: {type: uniforme, bas: 1.5, haut: 3.0}
```

**Ce que le chargeur refuse** : un type publié, précédé ou consulté sans bloc dans `publication.types` ;
un cycle dans `precede` ; l'épinglage d'un type qui n'est pas `epinglable`, ou de plus de stories que le
jour n'en publie ; un maintien sans `publications` ; un nombre de fichiers hors de 1 à 10 ; un renvoi
de loi vers une distribution inconnue ; la clé `media_publie`, disparue le 2026-09-21.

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

| Comportement | Ce qui se passe | Poids |
|---|---|---|
| abandon précoce | on zappe avant le tiers | 38 |
| fin nette | on va au bout puis on scrolle | 26 |
| dépassement de boucle | le reel repart au début, on est surpris, on scrolle | 26 |
| revisionnage | on le laisse tourner une à trois fois de plus | 12 |
| revisionnage de niche | idem, deux à trois fois, sur du contenu de la niche | 20 |
| revisionnage long | rare, sur un reel de plus de 25 secondes | 3 |

Les trois dernières branches sont **gardées par la longueur du contenu**, ce qui traduit
structurellement « un reel long ne sera que peu revisionné » plutôt que par une probabilité basse.
Un poids ne compte que si sa branche est éligible. La part de chaque comportement dépend donc de la
longueur du reel.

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

La façon de regarder un reel est une activité à part, `visionner_reel`, appelée depuis les trois
surfaces. Même format, même rebouclage, même dynamique : seul l'endroit où on le rencontre change.

Le point important n'est pas structurel. La recherche n'est pas mono-format par construction, **elle le
devient**, parce qu'Instagram classe par engagement observé et non par format. Le mélange qu'un compte
rencontre est donc un résultat de son comportement. La composition du fil dérive en conséquence, de
46 % de reels au jour 3 à 64 % au jour 11. Détail et sources en section 9 de `boucle_perception.md`.

---

## 4 bis. Ce que le compte fait d'un contenu

Revu le 2026-09-15 avec le client. La première rédaction aimait 2 à 3 % des reels, conformément à la
consigne « liker peu de vidéos ». La nouvelle cible est **20 à 30 % des reels regardés** une fois le
warmup installé, avec trois règles de forme données par Baptiste : plus probable si on va voir le
profil, plus probable si on regarde longtemps, jamais sur un reel passé très vite.

### L'ordre porte le biais d'intérêt

Après chaque contenu, les actions se déroulent dans cet ordre, et chacune voit les précédentes.

1. Ouvrir le profil de l'auteur, qui pose `profil_ouvert`.
2. Aimer, qui pose `contenu_aime`.
3. Enregistrer.
4. Republier.

Ouvrir le profil avant d'aimer n'est pas un détail de rédaction. C'est ce qui permet d'écrire « un like
est plus probable sur un contenu dont on va vérifier le profil » sans lire l'avenir : on ouvre le profil
de ce qui intrigue, on revient sur le reel, et c'est là qu'on aime.

Ces variables décrivent ce que le compte **a fait** du contenu. Le moteur les remet à zéro à chaque
nouveau contenu affiché, séparément de la perception, qui décrit ce que le contenu **est**.

### Aucune action d'intérêt sur un contenu survolé

Garde écrite sur chaque nœud d'engagement :

```yaml
si: "temps_visionnage_s >= 3 et (ratio_visionnage >= 0.5 ou temps_visionnage_s >= 10)"
```

Au moins 3 secondes, et soit la moitié du contenu, soit 10 secondes. C'est une garde et non une
probabilité basse : un contenu survolé n'est **jamais** aimé, enregistré ni republié. Les 3
secondes ne sont pas arbitraires : c'est le seuil sous lequel Instagram compte un visionnage comme
signal négatif, d'après sa fiche de classement Reels Chaining. Le seuil de 10 secondes laisse aimer un
reel long quitté avant sa moitié, ce qu'un humain fait.

### Le modèle du like

Logistique à cinq variables, dans l'ordre des poids : profil ouvert, ratio vu, temps passé en absolu,
rebouclage, appartenance à la niche. Montée en charge par paliers : rien avant J3, facteur 0,45 à J3 et
J4, 0,75 de J5 à J7, puis plein régime. Borne à 0,85, parce qu'un compte qui aime systématiquement ce
qu'il revisionne est aussi reconnaissable qu'un compte qui n'aime rien.

Le temps absolu a gagné du poids. Le ratio reste le premier signal : un reel de 6 secondes vu trois
fois vaut mieux qu'un reel de 60 secondes abandonné au tiers. Mais à ratio égal, aller au bout d'un
reel de 40 secondes engage davantage qu'aller au bout d'un reel de 8.

### Mesures sur 80 comptes

| Jours | Reels aimés |
|---|---|
| J3 et J4 | 12 % |
| J5 à J7 | 20 % |
| J8 à J11 | 26 % |

Le profil `prudent` en aime 13 % de J8 à J11, soit la moitié.

| J8 à J11 | Taux de like |
|---|---|
| moins de 3 s passées dessus | 0 % |
| 3 à 6 s | 14 % |
| 6 à 12 s | 27 % |
| 12 à 25 s | 40 % |
| 25 à 60 s | 51 % |
| plus de 60 s | 64 % |
| profil de l'auteur ouvert | 52 % |
| profil non ouvert | 24 % |
| reel de plus de 25 s vu en entier | 43 % |
| reel de 12 s ou moins vu en entier | 30 % |

Au plein régime, 17 likes par jour en médiane, 22 au neuvième décile, 29 au plus. Le plafond quotidien,
tiré entre 21 et 34, n'a mordu que 2 % des journées de J3 à J11. C'est un filet, pas un régulateur : un
plafond qui mordrait chaque jour transformerait « un quart des reels » en « N likes puis plus rien », ce
qui est un motif.

### Enregistrer et republier

Les deux suivent l'intérêt déjà manifesté, avec un modèle `cas` en quatre niveaux : aimé et profil
ouvert, aimé seul, profil seul, rien.

| J8 à J11, part des contenus | Enregistrés | Republiés |
|---|---|---|
| aimé et profil ouvert | 17 % | 2 % |
| aimé seul | 7 % | 0,3 % |
| profil seul | 3 % | 0,5 % |
| ni l'un ni l'autre | 0,2 % | 0 % |

**Republier**, c'est le bouton Repost : le contenu rejoint l'onglet des reposts du profil et peut
apparaître chez les abonnés. C'est public, donc rare. C'est aussi le seul partage retenu. L'envoi d'un
reel en message a été retiré le 2026-09-15, à la demande de Baptiste.

Le repost reprend, par choix de Baptiste, la consigne que le client donnait pour l'envoi en message :
partager 1 à 2 reels grand max, de temps en temps et pas chaque jour. Le quota `reposts_jour` tient la rareté. Son plafond est tiré dans
`{0: 0.62, 1: 0.30, 2: 0.08}` : jamais plus de 2 par jour, et un plafond nul avec une probabilité de
0,62. La probabilité
porte le biais d'intérêt. Mesuré : un repost sur 9 à 21 % des journées.

Le repost existe sur les trois surfaces : l'onglet Reels, les reels ouverts depuis la recherche, et le
fil, où Instagram permet de republier les reels comme les publications. Il arrive à J4. Il est retiré
au maintien, où le client demande de « grandement baisser voire arrêter » le partage.

Deux faits vérifiés en ligne encadrent la mise en œuvre, détail en section 10 de
`boucle_perception.md`. Un repost accepte un texte, qui se lit sur le contenu d'autrui : il est interdit
par `republier_avec_texte`, au même titre que `commenter_note_autrui`. Et le bouton manque sur un
contenu privé, sur un repost, ou quand l'auteur a désactivé les reposts : l'exécuteur doit tolérer
cette absence sans erreur.

L'enregistrement arrive à J3 avec le like. Il est privé, et Meta écrit qu'il aide le système à montrer
des contenus similaires au compte qui enregistre : il niche. L'action s'appelle `sauvegarder_contenu`
pour ne heurter ni `enregistrer_compte` ni l'enregistrement des gestes. Côté écran, une publication
s'enregistre par le signet sous le contenu, un reel par le menu Options : même action pour les règles,
deux parcours pour le pilote.

### La note musicale

À partir de J4, depuis la boîte de messages, où vivent les notes. La boîte devient une activité du plan
de journée, un détour bref qu'on ne visite jamais deux fois de suite.

Une note **sans texte**, avec une musique prise dans les suggestions d'Instagram : on écoute un à cinq
extraits proposés avant d'en retenir un, jamais le premier systématiquement. Sans texte parce qu'un
texte suppose de la génération, hors périmètre V1.

Deux points ne sont garantis par aucune source et se vérifient sur téléphone : qu'Instagram accepte une
note musicale au champ texte vide, et le nom de la liste de musiques suggérées. Et une note ne se montre
qu'aux abonnés réciproques ou aux amis proches. Pour un compte neuf, elle n'a presque aucun public :
elle vaut comme usage ordinaire de l'application, pas comme visibilité.

Rareté tenue par deux quotas. Le premier, `notes_24h`, en autorise une seule sur une fenêtre de 24
heures, comptée à la minute. Une note vit 24 heures, et une seconde effacerait la première. Deux notes
sont donc toujours espacées d'au moins 24 heures. L'ancien quota, `notes_jour`, comptait la journée du
compte : une note du soir suivie d'une note le lendemain matin passait. Le second, `notes_semaine`, en
autorise une à trois sur sept jours glissants. Mesuré : une note sur 8 à 18 % des journées. Jamais plus
de trois sur sept jours : `notes_semaine` le garantit, et `test_la_note_reste_rare` le vérifie.

### Les quotas qui vivent plusieurs jours

« Trois notes par semaine » ne peut pas vivre dans un compteur recréé chaque matin : il repartirait de
zéro tous les jours. Le défaut existait déjà pour les likes de commentaire, sans se voir, parce que leur
probabilité était trop basse pour atteindre le plafond.

`HistoriqueQuotas` appartient au compte et se passe au compteur de chaque journée. Depuis le
2026-09-17, il vit dans `insta_sender/compte/etat.py` comme champ de `EtatCompte` et se sérialise
avec lui : consommations, plafonds déjà tirés et échéances de délai survivent à un arrêt du
programme, un fichier JSON par compte derrière le dépôt. Le comptage se fait sur une fenêtre
**glissante**, et l'unité de la fenêtre fixe ce qu'on compte.

| Unité | Ce qui est compté | Exemple |
|---|---|---|
| `d`, `w` | des jours du protocole | « 1d » est la journée du compte, « 1w » les sept derniers jours |
| `h`, `m` | des minutes, même à cheval sur deux jours | « 24h » bloque jusqu'à 24 heures après la dernière note |

Le schéma refuse une fenêtre nulle.

Le plafond est tiré, pas fixe. Une fenêtre « 1d » le tire une fois par journée. Toute autre fenêtre le
tire une fois par tranche de sa longueur : retiré chaque jour, il finirait par tomber sur sa valeur la
plus haute. Ce tirage utilise l'aléatoire du **compte**, porté par `HistoriqueQuotas`. Avant, il
utilisait l'aléatoire du premier jour qui demandait le plafond : le simple affichage des plafonds par le
démonstrateur changeait la simulation.

Une action dont le quota est atteint n'a pas lieu, et le journal dit pourquoi. C'est le seul
comportement : les champs `compteur` et `a_saturation`, que rien ne lisait, sont supprimés.

### Le retour arrière, seulement après un vrai zapping

Le retour arrière remonte sur un reel passé trop vite. Corrigé le 2026-09-15. La revue contradictoire a
confirmé trois défauts.

Il se déclenchait sur le premier reel d'une surface, vers un reel qui n'existait pas : 13 % des premiers
reels de session, contre 1,6 % des autres. Il remontait de 2 ou 3 reels déjà regardés, voire déjà
aimés, et le moteur les aimait une seconde fois : 19 à 23 doubles likes sur 200 comptes. Et il pouvait
se déclencher sans zapping, avec une probabilité résiduelle de 0,004.

Le retour arrière tel qu'il est maintenant :

| Règle | Mise en œuvre |
|---|---|
| seulement après un vrai zapping | `p_retour_arriere` vaut 0,13 si le reel précédent a été vu moins de 1,2 s, 0,05 sous 2,5 s, 0 sinon |
| un seul reel | on ne remonte que sur le reel qu'on vient de zapper. La loi `profondeur_retour_arriere` est supprimée |
| un reel avant le courant | garde `memoire_taille >= 2`, le reel courant comptant pour un |
| mémoire de la surface | `memoire_taille` et `precedent_temps_visionnage_s` sont remis à zéro à chaque changement de surface, c'est-à-dire à chaque activité de la chaîne de Markov |
| repartir | sortie `repasser_reel_deja_vu`, un balayage rapide vers le haut qui repasse sur le reel quitté et remet `memoire_taille` à zéro |

Pourquoi un seul reel : c'est le seul dont on sait qu'il a été passé trop vite. Plus haut, on tombe sur
des reels déjà regardés, voire déjà aimés, que le moteur ne sait pas reconnaître. Pourquoi une mémoire
par surface : en arrivant sur l'onglet Reels, le contenu précédent n'est pas un reel du dessus. C'est
une photo du fil, ou rien du tout.

Pourquoi remettre la mémoire à zéro en repartant : le reel suivant ne peut pas déclencher un nouveau
retour. Un retour ne s'enchaîne donc jamais sur un autre.

La conséquence est une garantie. Le reel revu a toujours été zappé, donc la garde « pas passé trop
vite » l'a protégé : il n'a pu être ni aimé ni enregistré. S'il est aimé au retour, c'est son premier
like. Plus de double like possible.

Le rechargement du reel porte toujours `memoriser`, qui remet le temps de visionnage à zéro. Sans lui,
le temps passé sur le reel qu'on quitte s'ajoutait à celui du reel retrouvé, et le ratio vu était gonflé
d'autant. Le champ `reprendre_ou_on_en_etait`, qui n'était lu nulle part, est supprimé.

### La durée réelle des sessions

Corrigé le 2026-09-15, défaut confirmé par la revue. Le moteur arrêtait une session après
`max_activites` activités, 4, ou 3 les jours de découverte, même s'il restait du temps. Des journées
réellement passées tombaient sous les 15 minutes du client : jusqu'à 14 % des journées de J5 à J7.

La session enchaîne maintenant les activités tant qu'il reste du temps planifié. `max_activites` passe
à 60. Ce n'est plus qu'un garde-fou contre une chaîne d'activités qui ne consommerait rien.

Mesuré : 100 % du budget réellement passé, 0,1 % de journées réelles sous 15 minutes. Effet attendu :
davantage de contenus par jour, 59 à 66 reels. La médiane mesurée est de 17 likes par jour de J8 à J11.
Les taux ne bougent pas.

### Les abonnements

Le client demande d'« espacer aussi le moment où le bot s'abonne aux gens ». Le champ
`delai_depuis_precedent_min` était déclaré sur `suivre_compte`, mais le moteur l'ignorait. Il est
appliqué depuis le 2026-09-15.

Après chaque abonnement, un délai est tiré dans `delai_entre_follows_min`, une log-normale de plancher 12
minutes et de médiane 36 minutes. Il est tiré de nouveau à chaque abonnement, donc l'écart n'est pas
fixe. L'action reste bloquée jusqu'à son terme, même d'une session à l'autre : l'échéance vit dans
`HistoriqueQuotas`, qui appartient au compte.

Le journal distingue désormais cinq raisons de ne pas agir : capacité non débloquée, garde fausse, quota
saturé, délai non écoulé, tirage défavorable. « Délai non écoulé » est la cinquième, ajoutée avec le
délai.

On ne suit jamais un compte déjà suivi : garde `non deja_abonne` sur `suivre_compte`. Ce n'est pas un
détail. Sur le téléphone, le même bouton désabonnerait.

Mesuré de J3 à J11 : 1,29 abonnement par jour en moyenne, 3 au plus, 9 % de journées sans.

---

## 5. Validation, en trois niveaux

**Structurel**, par pydantic. Unions discriminées sur le champ `type`, `extra="forbid"` partout, donc
une clé mal orthographiée est une erreur et non un champ ignoré en silence.

**Sémantique**, par `valider_semantique`. Références résolvables, sommes de poids égales à 1, créneaux
et quotas cités existants, capacités jamais débloquées, héritages sans cycle, expressions compilables,
et le contrôle des interdictions décrit plus haut. Depuis le 2026-09-17, la personnalité et la
rupture aussi : facteurs, distributions, modèles et créneaux visés par les traits, traits cités par
les sensibilités des branches et des enchaînements, somme de `ancrage_week_end` égale à 1,
distribution et traits cités par la rupture. Le chargeur refuse aussi qu'une action citée dans
`interdits_explicites` d'un jour soit débloquée ce même jour : la liste est une garantie, pas un
commentaire. Les erreurs portent un **numéro de ligne YAML**, grâce à ruamel.

**Conformité au protocole**, par simulation. C'est le niveau qui manque à la plupart des projets de ce
type : un fichier qui **charge** n'est pas un fichier qui **dit ce qu'on veut**. Les fichiers
`tests/test_conformite_protocole.py` et `tests/test_visionnage.py` transforment les phrases du client en
propriétés vérifiées par simulation : 40 comptes du jour 1 au jour 11 pour la conformité, 25 comptes
pour le visionnage.

---

## 6. Le mini-langage des gardes

Les champs `si:` acceptent des expressions en français : `et`, `ou`, `non`, `vrai`, `faux`, les
comparaisons, et quelques appels autorisés dont `quota_restant`, `quota_sature` et `capacite_active`.

Ce n'est pas du Python évalué. L'expression est traduite puis analysée par liste blanche de nœuds
syntaxiques. Les attributs sont interdits, le contexte est plat, et toute variable doit figurer dans le
registre de `expressions.py`. Une faute de frappe échoue au chargement du fichier, pas au premier geste
envoyé sur un téléphone payant.

Le registre ne contient que les variables que le moteur alimente vraiment : 17 depuis le 2026-09-15.
D'autres y figuraient sans que rien ne les alimente, `heure_locale` ou `duree_session_s` par exemple.
Une garde qui les citait passait le chargement, puis valait faux à jamais, sans erreur. Elles sont
retirées. Pour ajouter une variable, il faut d'abord l'alimenter.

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

Retenu à l'époque : **3 jours, 2 minutes**. Plus fidèle au client, qui parle de jours consécutifs.

Ce réglage a tenu jusqu'au 2026-09-17, et la mesure du 2026-09-15 a montré ce qu'il coûtait. En
obligeant chaque jour à s'écarter de 2 minutes de **chacun** des trois précédents, sur une plage qui
n'en fait que 10, la contrainte forçait une alternance jour haut, jour bas : corrélation de -0,30
d'un jour au suivant sur le budget. Elle plafonnait aussi à 0,3 la part de variance due au compte,
quels que soient ses traits. Un compte qui alterne 17 et 23 minutes est aussi reconnaissable qu'un
compte qui fait 19 tous les jours.

Retenu depuis : **mode `etendue_min`, fenêtre de 2 jours, 1 minute**. La phrase du client est lue
comme « trois budgets consécutifs ne tiennent jamais tous dans une minute », et c'est ce que vérifie
`test_conformite_protocole`. Deux jours proches restent possibles. Dans le même mouvement,
l'écart-type de `minutes_par_jour` est passé de 3,2 à 1,8 : c'est désormais le bruit d'**un** compte
d'un jour à l'autre, hors humeur, et la personnalité déplace la moyenne de chaque compte dans la
plage. Les 15 à 25 minutes du client valent pour les journées ordinaires : le jour de rupture, en
maintien seulement, peut monter à 30. Les cibles de part de variance et de corrélation d'un jour au
suivant sont dans `tests/test_variabilite.py`, la mesure dans `uv run python
outils/mesure_variabilite.py`.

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

Mesuré de nouveau le 2026-09-15, avec le délai entre abonnements appliqué et les sessions qui durent le
temps planifié : 1,29 par jour, 9 % de journées sans, 3 au plus. Voir la section 4 bis.

### Le temps de visionnage fuyait d'un contenu à l'autre

Dans le fil, `variable_cumul` accumulait sans remise à zéro, donc au cinquième élément le « temps
passé » était la somme de tous les précédents. Résultat : un carrousel était liké à 6,4 % contre 2,7 %
pour un reel. Chaque contenu pose désormais sa durée de référence et remet les compteurs à zéro. Les taux ci-dessous
ont été mesurés avant la révision du like du 2026-09-15, voir la section 4 bis.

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
six comportements. Aucune n'a été mesurée sur un vrai compte. Ce sont des distributions nommées, elles
se corrigent en quelques lignes.

**La cible de 20 à 30 % de reels aimés est haute.** Aucune donnée par utilisateur n'est publiée pour
Instagram. La seule trouvée porte sur TikTok : 347 personnes suivies en 2022 aimaient 6 à 18 % des
vidéos vues, en hausse sur quatre mois. C'est un choix assumé avec le client, et il se règle en une
ligne si les premiers comptes montrent le contraire.

**La longueur du contenu doit être observable.** En simulation elle est tirée, ce qui suffit pour le
démonstrateur client. En exécution réelle il faudra la mesurer, et la méthode retenue est décrite en
section 8 de `boucle_perception.md` : deux captures, la barre de progression, une règle de trois.

**La contradiction français contre américain n'est pas levée.** Le protocole du jour 1 demande une
audience française, la section 2 des réponses du client demande une audience américaine anglophone. Le
champ `orientation` porte le choix mais ne peut pas porter les deux.

**Les valeurs des traits sont des choix, pas des mesures.** Chargements sur les facteurs,
écarts-types propres, amplitudes, sensibilités des branches, mémoire et écart-type de l'humeur :
aucune de ces valeurs n'a été observée sur de vrais comptes. Elles ont été réglées pour atteindre les
cibles arbitrées le 2026-09-17, et rien de plus. Elles vivent dans `personnalite`, elles se corrigent
en une ligne, et un profil déjà tiré garde sa `version_regles` pour dire avec quelles lois il l'a été.

**Le lien entre le like et la patience est arbitré, pas résolu.** Le taux de like est borné par le
client à 20 à 30 % par compte, mais la garde « pas passé trop vite » le lie mécaniquement au temps
passé sur chaque reel : un compte patient aime plus, sans qu'aucun trait ne le vise. L'amplitude de
`enthousiasme` a été rendue presque nulle pour ne rien y ajouter. Tranché avec Baptiste le
2026-09-17 : la patience et la curiosité gardent leur cible, et le like les suit, vers 0,4 de part
de variance due au compte, soit des moyennes par compte d'environ 18 à 36 % pour une flotte à 27 %.
Réduire la patience ramenait le like vers 0,3 mais faisait tomber le temps par reel et les profils
ouverts sous leur plancher. Si le client exige 20 à 30 % pour chaque compte, c'est la patience qu'il
faudra resserrer, en acceptant des comptes moins distincts.

**Le plafond du jour de rupture est un premier réglage.** 30 minutes au plus, 8 de plus à intensité
pleine, un jour par semaine, ou les deux jours du week-end pour une part des comptes, et chaque jour
trois semaines sur quatre. C'est le seul cas où le budget sort des 15 à
25 minutes du client. Le coût GeeLark est consigné dans `decisions.md`. Si le client refuse tout dépassement, `minutes_max: 25` le supprime sans toucher au
reste de la rupture, qui continue de déplacer l'horaire, le nombre de sessions et la patience.

**Trois contraintes de non-répétition sont déclarées mais pas appliquées.** Seule celle sur
`minutes_par_jour` agit, en mode `etendue_min`. Celles sur `nb_sessions_jour`, `follows_par_jour` et
`repartition_follows_par_creneau` sont déclarées et validées, puis ignorées par le moteur. La dernière
porte pourtant une phrase du client : « jamais 3 abonnements juste sur la session du matin ». C'est du
travail restant de V1.

**La décorrélation de flotte attend V5.** Les contraintes de `decorrelation_flotte` portent sur
plusieurs comptes à la fois. Elles supposent un registre partagé entre comptes, qui n'existe pas encore.
Elles sont déclarées, pas appliquées.

**La publication pendant le warmup laisse dix points au client.** Les défauts de la section 1 bis de
`specifications.md` permettent d'avancer ; chacun se change en une ligne du fichier de règles, au format
de la section 2.7. Liste en section 1 bis.6 de `specifications.md`.
