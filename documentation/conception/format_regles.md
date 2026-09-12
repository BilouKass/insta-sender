# Le fichier de règles

C'est la pièce centrale. Tout ce que le client a décrit en prose doit y tenir, et rien de ce qu'il a
décrit ne doit vivre dans le code Python. Le test de validité du format est simple : si une phrase de
`reponde_client.md` ne peut pas s'exprimer dans le fichier, le format est incomplet.

Format YAML, validé par pydantic v2 avec `extra="forbid"`, schéma JSON généré pour l'autocomplétion
dans l'éditeur. Aucun pixel, aucune milliseconde de geste, aucun code dans ce fichier. Uniquement des
lois, des probabilités, des enchaînements et un calendrier.

---

## 1. Les douze sections

| Section | Rôle |
|---|---|
| `meta` | version du schéma, version du jeu de règles, graine par défaut |
| `interdictions` | liste noire absolue qu'aucune autre section ne peut lever |
| `creneaux` | découpage de la journée, heures de forte fréquentation |
| `distributions` | bibliothèque de lois nommées et réutilisables |
| `modeles_probabilite` | probabilités conditionnelles nommées, avec modulateurs et bornes |
| `contraintes` | non-répétition dans le temps, décorrélation entre comptes |
| `gestes` | politique de sélection dans la base, jamais de cinématique |
| `quotas` | garde-fous sur fenêtre glissante |
| `activites` | arbres de comportement |
| `plans_session` | combien de sessions, quand, comment répartir les minutes |
| `programme` | le calendrier J0 à J11, avec héritage et actions uniques |
| `maintien` | le régime permanent après la fin du warmup |

---

## 2. Les quatre mécanismes qui portent la demande du client

### 2.1 L'héritage entre jours

Le client écrit littéralement « exactement la même chose que le jour précédent, plus telle action ».
Le format le dit de la même façon. Un jour hérite du précédent et ne déclare que son delta.

```yaml
- jour: 7
  herite_de: 6
```

C'est tout. Sept lignes de protocole pour les jours 7, 9 et 10, au lieu de trois copies divergentes.

### 2.2 Les actions uniques idempotentes

Certaines actions n'arrivent qu'une fois dans la vie d'un compte : donner un pseudo, passer en compte
professionnel, écrire la bio, créer les stories à la une. Elles sont déclarées par jour, enregistrées
en base une fois réalisées, et jamais rejouées. Relancer la session du jour 2 ne repasse pas le compte
en professionnel une seconde fois.

### 2.3 Les capacités qui se débloquent

Une capacité absente du jour courant est **impossible**, pas improbable. Le moteur ne tire pas une
action non débloquée, même avec une probabilité non nulle ailleurs dans le fichier. C'est ce qui garantit
qu'aucun like ne partira au jour 1.

### 2.4 La non-répétition

C'est la demande la plus répétée du client et celle qu'aucune bibliothèque de distributions ne couvre :
jamais le même nombre de minutes, jamais la même chose que la veille, jamais similaire entre les comptes.

Ce n'est pas une loi, c'est une **contrainte de rejet sur le tirage**. On tire dans la loi, on regarde
l'historique, on retire si le résultat est trop proche. Trois modes suffisent.

| Mode | Effet |
|---|---|
| `ecart_min` | la valeur doit différer d'au moins N de chacune des K dernières |
| `profil_different` | la répartition ne doit pas reproduire celle des K derniers jours |
| `disjoint` | l'ensemble tiré ne doit croiser aucun ensemble tiré par les comptes frères |

Le troisième est le plus important et le plus coûteux : il impose un registre partagé des cibles déjà
suivies par les comptes voisins, consulté avant chaque abonnement.

---

## 3. Le fichier, écrit

```yaml
version_schema: 1

meta:
  nom: protocole_modele_mass
  version: 2026.09.11
  langue_interface: en

# --------------------------------------------------------------------------
# Interdictions absolues. Aucune probabilite, aucun profil, aucune variante
# ne peut les lever. Le chargeur echoue si une activite les viole.
# --------------------------------------------------------------------------
interdictions:
  - commenter_publication_autrui
  - publier_lien_externe
  - mentionner_plateforme_externe
  - demarcher_en_message
  - conversation_longue_en_message

# --------------------------------------------------------------------------
# Creneaux : heures de forte frequentation, en heure LOCALE DU COMPTE.
# --------------------------------------------------------------------------
creneaux:
  - nom: matin
    fenetre: ["07:15", "09:45"]
    poids: 1.0
  - nom: midi
    fenetre: ["11:30", "13:30"]
    poids: 1.3
  - nom: apres_midi
    fenetre: ["16:00", "18:00"]
    poids: 0.8
  - nom: soir
    fenetre: ["19:30", "22:45"]
    poids: 1.8

# --------------------------------------------------------------------------
# Distributions nommees
# --------------------------------------------------------------------------
distributions:

  minutes_par_jour:
    type: normale_tronquee
    moyenne: 19.5
    ecart_type: 3.2
    min: 15
    max: 25

  nb_sessions_jour:
    type: categorielle
    valeurs: {2: 0.15, 3: 0.60, 4: 0.25}

  repartition_minutes:
    type: dirichlet          # decoupe le budget du jour de facon inegale
    concentration: 2.4       # plus c'est bas, plus les sessions sont desequilibrees

  duree_visionnage_reel:
    type: melange
    composantes:
      - poids: 0.34          # zapping immediat
        loi: {type: lognormale, mu: 0.35, sigma: 0.55}
      - poids: 0.52          # visionnage normal
        loi: {type: lognormale, mu: 2.45, sigma: 0.48}
      - poids: 0.14          # visionnage long, contenu qui accroche
        loi: {type: lognormale, mu: 3.40, sigma: 0.40}

  nb_boucles_video:
    type: categorielle
    valeurs: {1: 0.72, 2: 0.20, 3: 0.08}

  nb_boucles_video_niche:        # client : laisser tourner 2 a 3 fois pour nicher
    type: categorielle
    valeurs: {2: 0.58, 3: 0.42}

  follows_par_jour:
    type: categorielle
    valeurs: {1: 0.35, 2: 0.40, 3: 0.25}

  delai_entre_follows_min:
    type: lognormale
    mu: 3.6                  # mediane environ 36 minutes
    sigma: 0.7
    min: 12

  profondeur_scroll_commentaires:
    type: negative_binomiale
    r: 2.0
    p: 0.45

# --------------------------------------------------------------------------
# Probabilites conditionnelles nommees
# --------------------------------------------------------------------------
modeles_probabilite:

  p_aimer_publication:
    type: logistique
    ordonnee: -4.6           # base tres basse : le client veut que ce soit rare
    coefficients:
      temps_visionnage_s: 0.055
      video_bouclee: 0.9
    modulateurs:
      age_compte_jours:
        type: paliers
        paliers: [[3, 0.0], [5, 0.4], [8, 0.7], [99, 1.0]]
    borne: {min: 0.0, max: 0.11}

  p_visiter_profil:
    type: cas
    cas:
      - si: "video_bouclee et engagement_visible_eleve"
        valeur: 0.34
      - si: "engagement_visible_eleve"
        valeur: 0.22
      - si: "temps_visionnage_s >= 12"
        valeur: 0.09
      - sinon: 0.02

  p_regarder_stories_a_la_une:
    type: constante
    valeur: 0.46
    requiert: profil_ouvert

  p_regarder_posts_recents:
    type: constante
    valeur: 0.58
    requiert: profil_ouvert

  p_consulter_abonnements:
    type: constante
    valeur: 0.21
    requiert: profil_ouvert

  p_suivre_apres_profil:
    type: cas
    cas:
      - si: "stories_a_la_une_vues et posts_recents_vus et quota_restant('follows_jour') > 0"
        valeur: 0.28
      - si: "quota_restant('follows_jour') > 0"
        valeur: 0.11
      - sinon: 0.0

  p_partager_reel:
    type: constante
    valeur: 0.035            # client : rare, pas tous les jours
    borne: {min: 0.0, max: 0.05}

  p_reagir_story:
    type: constante
    valeur: 0.06             # client : rare et occasionnel
    requiert: story_de_femme

  p_aimer_commentaire:
    type: constante
    valeur: 0.004            # client : 2 a 3 fois par semaine grand maximum

  p_retour_arriere:
    type: cas
    cas:
      - si: "precedent_temps_visionnage_s < 1.2"
        valeur: 0.13
      - si: "precedent_temps_visionnage_s < 2.5"
        valeur: 0.05
      - sinon: 0.004

# --------------------------------------------------------------------------
# Contraintes de variabilite. C'est ici que vivent les "jamais la meme chose".
# --------------------------------------------------------------------------
contraintes:

  non_repetition:
    - cle: minutes_par_jour
      fenetre_jours: 3        # 4 rendait la contrainte infaisable, voir section 7
      mode: ecart_min
      ecart_min: 2

    - cle: nb_sessions_jour
      fenetre_jours: 3
      mode: ecart_min
      ecart_min: 1

    - cle: follows_par_jour
      fenetre_jours: 3
      mode: ecart_min
      ecart_min: 1

    - cle: repartition_follows_par_creneau
      fenetre_jours: 2
      mode: profil_different

    - cle: heure_debut_session
      fenetre_jours: 5
      mode: ecart_min
      ecart_min: 22          # en minutes

  decorrelation_flotte:
    - cle: heure_debut_session
      mode: ecart_min
      ecart_min: 25

    - cle: cibles_abonnement
      mode: disjoint
      fenetre_jours: 7       # aucun compte frere n'a suivi cette cible depuis 7 jours

    - cle: media_publie
      mode: disjoint
      fenetre_jours: 30

# --------------------------------------------------------------------------
# Selection des gestes. Aucune cinematique ici, uniquement la politique.
# --------------------------------------------------------------------------
gestes:
  cle_selection: [type_geste, heure_locale, activite]
  categorie_vitesse:
    loi:
      type: categorielle_conditionnelle
      index: creneau
      tables:
        matin:       {tres_lent: 0.05, lent: 0.18, moyen: 0.42, rapide: 0.27, frenetique: 0.08}
        midi:        {tres_lent: 0.04, lent: 0.15, moyen: 0.40, rapide: 0.30, frenetique: 0.11}
        apres_midi:  {tres_lent: 0.06, lent: 0.20, moyen: 0.41, rapide: 0.26, frenetique: 0.07}
        soir:        {tres_lent: 0.16, lent: 0.31, moyen: 0.35, rapide: 0.15, frenetique: 0.03}
    persistance: {p_conserver: 0.72}     # un humain ne change pas de rythme a chaque swipe
  repli_si_moins_de: 25
  paliers_repli: [90, 180, 0]            # elargir de +/- 90 min, +/- 180 min, puis ignorer l'heure
  anti_rejeu_fenetre: 40

# --------------------------------------------------------------------------
# Quotas
# --------------------------------------------------------------------------
quotas:
  follows_jour:
    fenetre: jour
    maximum: {ref: distributions.follows_par_jour}
    a_saturation: ignorer_action

  likes_jour:
    fenetre: jour
    maximum: {type: categorielle, valeurs: {3: 0.25, 4: 0.30, 5: 0.28, 6: 0.17}}
    a_saturation: ignorer_action

  likes_commentaire_semaine:
    fenetre: semaine
    maximum: {type: categorielle, valeurs: {0: 0.35, 1: 0.25, 2: 0.25, 3: 0.15}}
    a_saturation: ignorer_action

  partages_jour:
    fenetre: jour
    maximum: {type: categorielle, valeurs: {0: 0.55, 1: 0.32, 2: 0.13}}
    a_saturation: ignorer_action

  reactions_story_jour:
    fenetre: jour
    maximum: {type: categorielle, valeurs: {0: 0.45, 1: 0.35, 2: 0.20}}
    a_saturation: ignorer_action

# --------------------------------------------------------------------------
# Activites : les arbres de comportement
# --------------------------------------------------------------------------
activites:

  parcourir_reels:
    entree: {action: aller_a, cible: onglet_reels}
    corps:
      boucle:
        nombre: {type: negative_binomiale, r: 3.5, p: 0.22}
        iteration:
          sequence:
            - action: regarder_reel
              duree: {ref: distributions.duree_visionnage_reel}
              memoriser: reel
            - choix_pondere:
                - poids: 1.0
                  si: "orientation == 'niche_modele' et contenu_dans_niche"
                  noeud: {action: boucler_video, nombre: {ref: distributions.nb_boucles_video_niche}}
                - poids: 1.0
                  noeud: {action: boucler_video, nombre: {ref: distributions.nb_boucles_video}}
            - action: aimer_publication
              probabilite: {ref: modeles_probabilite.p_aimer_publication}
              quotas: [likes_jour]
              requiert_capacite: aimer_publication
            - sous_activite: explorer_profil
              probabilite: {ref: modeles_probabilite.p_visiter_profil}
              requiert_capacite: visiter_profil
            - action: partager_reel
              probabilite: {ref: modeles_probabilite.p_partager_reel}
              quotas: [partages_jour]
              requiert_capacite: partager_reel
            - sous_activite: retour_arriere
              probabilite: {ref: modeles_probabilite.p_retour_arriere}
              si: "memoire_taille >= 1"
            - action: scroller_suivant
              geste: swipe_vertical_haut

  explorer_profil:
    entree: {action: ouvrir_profil_auteur}
    corps:
      sequence:
        - action: regarder_stories_a_la_une
          probabilite: {ref: modeles_probabilite.p_regarder_stories_a_la_une}
          requiert_capacite: regarder_stories_a_la_une
        - action: parcourir_posts_recents
          probabilite: {ref: modeles_probabilite.p_regarder_posts_recents}
          requiert_capacite: regarder_posts_recents
        - action: consulter_abonnements
          probabilite: {ref: modeles_probabilite.p_consulter_abonnements}
          requiert_capacite: consulter_abonnements
        - action: suivre_compte
          probabilite: {ref: modeles_probabilite.p_suivre_apres_profil}
          quotas: [follows_jour]
          requiert_capacite: suivre_compte
          delai_depuis_precedent_min: {ref: distributions.delai_entre_follows_min}
    sortie: {action: revenir_en_arriere}

  retour_arriere:
    corps:
      sequence:
        - action: scroller_precedent
          geste: swipe_vertical_bas
          categorie_vitesse: rapide
          nombre: {type: categorielle, valeurs: {1: 0.86, 2: 0.11, 3: 0.03}}
        - action: regarder_reel
          duree: {ref: distributions.duree_visionnage_reel}
        - action: aimer_publication
          probabilite: {ref: modeles_probabilite.p_aimer_publication}
          quotas: [likes_jour]
          requiert_capacite: aimer_publication
    reprendre_ou_on_en_etait: true

  recherche_thematique:
    entree: {action: aller_a, cible: onglet_recherche}
    corps:
      sequence:
        - action: saisir_recherche
          source: {ref: sources.termes_du_jour}
        - action: parcourir_resultats
          duree: {type: lognormale, mu: 3.1, sigma: 0.5}
        - sous_activite: parcourir_reels
          probabilite: 0.62

  parcourir_suggestions:
    entree: {action: aller_a, cible: fil_principal}
    corps:
      boucle:
        nombre: {type: negative_binomiale, r: 2.2, p: 0.3}
        iteration:
          sequence:
            - action: regarder_publication
              duree: {type: lognormale, mu: 1.6, sigma: 0.6}
            - action: scroller_suivant
              geste: swipe_vertical_haut

# --------------------------------------------------------------------------
# Plans de session
# --------------------------------------------------------------------------
plans_session:
  journee_standard:
    minutes_totales: {ref: distributions.minutes_par_jour}
    nb_sessions: {ref: distributions.nb_sessions_jour}
    repartition: {ref: distributions.repartition_minutes}
    duree_minimale_session_min: 3    # sans plancher, 15 % des sessions font moins
                                     # de 3 minutes, voir section 7
    ecart_min_entre_sessions_min: 95
    creneaux_autorises: [matin, midi, apres_midi, soir]
    enchainement_activites:
      etat_initial: {parcourir_reels: 0.55, parcourir_suggestions: 0.30, recherche_thematique: 0.15}
      transitions:
        parcourir_reels:        {parcourir_reels: 0.45, parcourir_suggestions: 0.30, recherche_thematique: 0.25}
        parcourir_suggestions:  {parcourir_reels: 0.52, parcourir_suggestions: 0.28, recherche_thematique: 0.20}
        recherche_thematique:   {parcourir_reels: 0.66, parcourir_suggestions: 0.24, recherche_thematique: 0.10}

# --------------------------------------------------------------------------
# LE PROGRAMME. Traduction directe du protocole client J0 a J11.
# --------------------------------------------------------------------------
programme:

  - jour: 0
    repos: true
    actions_uniques: [enregistrer_compte]
    contrainte_telephone: {delai_min_depuis_derniere_creation_h: 48}
    interdits_explicites: [definir_photo_profil, suivre_compte]

  - jour: 1
    plan: journee_standard
    orientation: audience_generaliste
    capacites: [naviguer_feed, naviguer_reels, rechercher_theme_general, boucler_video]
    actions_uniques: [definir_pseudo, definir_username]

  - jour: 2
    herite_de: 1
    actions_uniques: [passer_en_compte_professionnel]

  - jour: 3
    herite_de: 2
    orientation: niche_modele
    capacites_ajoutees:
      - rechercher_hashtag_niche
      - rechercher_profil_connu
      - visiter_profil
      - regarder_stories_a_la_une
      - regarder_posts_recents
      - consulter_abonnements
      - suivre_compte
      - aimer_publication
    quotas_actifs: [follows_jour, likes_jour]
    publications: [post_du_jour, story_modele, story_lifestyle]

  - jour: 4
    herite_de: 3
    capacites_ajoutees: [partager_reel]
    quotas_actifs_ajoutes: [partages_jour]

  - jour: 5
    herite_de: 4
    capacites_ajoutees: [reagir_story, aimer_commentaire]
    quotas_actifs_ajoutes: [reactions_story_jour, likes_commentaire_semaine]

  - jour: 6
    herite_de: 5
    actions_uniques: [definir_bio]

  - jour: 7
    herite_de: 6

  - jour: 8
    herite_de: 7
    actions_uniques: [creer_stories_a_la_une]

  - jour: 9
    herite_de: 8

  - jour: 10
    herite_de: 9

  - jour: 11
    herite_de: 10
    publications: [post_du_jour, story_modele, story_lifestyle, premier_reel]
    marque_fin_warmup: true

# --------------------------------------------------------------------------
# Regime permanent
# --------------------------------------------------------------------------
maintien:
  herite_de: 11
  capacites_retirees: [partager_reel, reagir_story]
  publications_par_jour:
    avant_1000_abonnes: [carrousel, reel]
    apres_1000_abonnes: [reel_test, reel, reel]
  capacites_ajoutees: [repondre_commentaire_recu, repondre_message_recu]
  quotas_actifs_ajoutes: [reponses_commentaire_jour, reponses_message_jour]
```

---

## 4. Le mini-langage des gardes

Les champs `si:` acceptent des expressions en français : `et`, `ou`, `non`, `vrai`, `faux`, les
comparaisons, et un petit nombre d'appels autorisés dont `quota_restant`, `quota_sature` et `heure`.

Ce n'est pas du Python évalué. L'expression est traduite puis analysée par liste blanche de nœuds
syntaxiques. Les attributs sont interdits, le contexte est plat, et toute variable doit figurer dans la
liste des variables connues. Une faute de frappe échoue **au chargement du fichier**, pas au premier
geste envoyé sur un téléphone payant.

---

## 5. La validation, en trois niveaux

**Structurel**, par pydantic : unions discriminées sur le champ `type`, `extra="forbid"` partout pour
qu'une clé mal orthographiée soit une erreur et non un champ ignoré en silence.

**Sémantique** : toutes les références résolvables, toutes les sommes de poids égales à 1, tous les
créneaux couverts, tous les quotas cités existants, tous les héritages sans cycle, toutes les expressions
compilables, et surtout **aucune activité ne déclenche une action figurant dans `interdictions`**.

**Conformité au protocole client** : c'est le niveau qui manque à tous les projets de ce type. Le
simulateur échantillonne dix mille comptes sur douze jours et vérifie des propriétés tirées mot à mot de
la demande.

| Propriété vérifiée | Origine dans le texte du client |
|---|---|
| aucun commentaire émis sur une publication tierce, jamais | « ne jamais mettre de commentaire » |
| aucun like, follow ou réaction avant le jour 3 | protocole J1 et J2 |
| minutes quotidiennes toujours dans 15 à 25 | « entre 15 à 25 minutes » |
| jamais deux jours consécutifs à la même durée | « jamais 15min, re 15min, re 15min » |
| au moins deux sessions par jour, jamais une seule | « pas en une seule fois le soir » |
| follows quotidiens dans 1 à 3 à partir du jour 3 | « follow entre 1 à 3 personnes » |
| follows jamais tous groupés dans le même créneau deux jours de suite | « jamais 3 abonnements juste sur la session du matin » |
| likes de commentaires au plus 3 par semaine | « 2 à 3 fois par semaine grand maximum » |
| partages au plus 2 par jour et absents la majorité des jours | « 1 à 2 reels grand max, pas chaque jour » |
| exactement 9 posts entre J3 et J11 | récapitulatif du client |
| aucune cible d'abonnement partagée entre deux comptes frères | « jamais similaire entre les comptes » |

Si une propriété échoue, le fichier de règles est faux et on le sait avant d'avoir dépensé une minute de
téléphone. C'est cette table qui transforme la prose du client en contrat exécutable.

---

## 6. Une contradiction à trancher avant d'écrire ce fichier

Le protocole du jour 1 demande de chercher **une audience française, du contenu français**, influenceurs
et infos français. Les réponses de la section 2 demandent de **maximiser l'audience américaine et
anglophone**, avec une interface en anglais.

Ces deux consignes s'annulent. Le warmup n'a qu'un seul but, apprendre à l'algorithme à qui montrer le
compte. Le nourrir de contenu français pendant deux jours puis publier en anglais pour un public
américain revient à lui donner une consigne, puis son contraire.

Le champ `orientation` existe pour porter ce choix, mais il ne peut pas porter les deux. Il faut
trancher, et je recommande l'orientation américaine dès le jour 1, cohérente avec la langue d'interface,
le fuseau horaire et le proxy.


---

## 7. Deux reglages corriges par la mesure

Ces deux valeurs n'ont pas ete choisies au jugement. Elles viennent de la
demonstration executable `outils/demonstration_comportement.py`, qui a fait
apparaitre deux defauts dans ma premiere redaction du format.

### La fenetre de non-repetition etait infaisable

Le client demande entre 15 et 25 minutes par jour, et jamais deux fois la meme
duree. J'avais ecrit une fenetre de quatre jours avec deux minutes d'ecart
minimal. Cela oblige a placer cinq valeurs deux a deux distantes de 2 dans une
plage qui n'en fait que 10, donc a couvrir au moins 8 des 10 minutes disponibles.
C'est possible mais rare.

Taux de relachement mesure sur 200 comptes et 11 jours :

| Fenetre | Ecart minimal | Relachements |
|---|---|---|
| 4 jours | 2,0 min | **25,0 %** |
| 3 jours | 2,0 min | 3,7 % |
| 2 jours | 2,0 min | 0,0 % |
| 4 jours | 1,5 min | 2,0 % |
| 3 jours | 1,5 min | 0,0 % |

Retenu : **fenetre de 3 jours, ecart de 2 minutes**. C'est aussi plus fidele a la
phrase du client, qui parle de jours consecutifs et non d'une semaine entiere.

### Les sessions pouvaient durer vingt secondes

La repartition du budget quotidien entre les sessions se fait par une loi de
Dirichlet, qui produit volontairement des parts inegales. Mais rien n'empechait
une part de tomber quasiment a zero.

Mesure sur 2000 decoupages en trois sessions : **14,7 % des sessions tombaient
sous trois minutes**, et la plus courte faisait 21 secondes. Une session Instagram
de 21 secondes n'est pas un comportement humain, c'est une signature.

Correction : un plancher par session, applique par reservation deterministe. On
attribue le plancher a chaque session, puis on repartit le reste selon la
Dirichlet. La somme reste exactement 1, aucun rejet n'est necessaire, et
l'inegalite des parts est preservee.

Retenu : **3 minutes minimum par session**, exprime dans `plans_session`.
