# Décisions arrêtées

Dernière mise à jour : 2026-09-15, après le retrait du partage en message et le refactor du moteur. Plus tôt le même jour : révision du like, ajout de l'enregistrement, du repost et des notes, et retour du client sur la source du contenu.
Met à jour ce fichier plutôt que de rediscuter un point déjà tranché.

---

## 1. Côté technique (Baptiste)

| # | Sujet | Décision |
|---|---|---|
| Q1 | Compte GeeLark | Pas encore souscrit. Sonde lancée à l'ouverture. |
| Q7 | Login Instagram | Délégué à la RPA GeeLark. |
| Q13 | Secrets | Dans l'environnement, hors dépôt. |
| Q13 | Persistance | SQLite avec WAL, derrière une interface dépôt. Corrigé : pas besoin de Parquet, le corpus de gestes tient en quelques mégaoctets. |
| Q16 | Volume | Conception scalable dès le départ, démarrage petit. |
| Q23 | Équipe | Mainteneur unique, niveau M1 informatique. |
| Q25 | Origine des gestes | Corpus réel enregistré, puis modèle génératif. Pas de rejeu brut. |
| Q4, Q12 | Hébergement | Windows pour les tests. Raspberry Pi ou serveur distant ensuite, sachant que le Pi n'améliore pas la latence. |

## 2. Côté produit (client)

| Sujet | Décision |
|---|---|
| Protocole de warmup | Prescriptif, J0 à J11, détaillé dans `reponde_client.md` et encodé dans `conception/format_regles.md`. |
| Découpage journalier | 15 à 25 min par jour, jamais la même durée, réparties en 2 à 4 sessions aux heures de forte fréquentation. |
| Source des médias | Fait main, puis moulinette ffmpeg fournie par Baptiste qui rend chaque exemplaire différent. Tranché le 2026-09-15. |
| Publication | **Entièrement automatisée.** 1 post par jour de J3 à J11, soit 9 posts, plus stories quotidiennes. Premier reel à J11. |
| Régime permanent | 1 carrousel et 1 reel au départ. Au-delà de mille abonnés, reels de test plus 2 reels par jour si le compte performe. |
| Commentaires | **Jamais de commentaire sur une publication tierce.** Réponses aux commentaires reçus, seulement les plus pertinents. |
| Messages privés | Réponses rares, uniquement pour remercier, jamais de conversation longue. |
| Réactions aux stories | À partir de J5, rares, uniquement des stories de femmes, messages courts et positifs. |
| Likes de commentaires | 2 à 3 par semaine grand maximum. |
| Likes de contenus | **Revu le 2026-09-15.** 20 à 30 % des reels regardés une fois le warmup installé. Plus probable si le profil de l'auteur a été ouvert ou si le reel a été regardé longtemps, jamais sur un reel passé très vite. |
| Enregistrements | Occasionnels, surtout sur un contenu aimé ou dont le profil a été ouvert. Demandé après discussion avec le client, ajouté le 2026-09-15. |
| Notes | À partir de J4, rarement, avec une musique prise dans les suggestions d'Instagram. Ajouté le 2026-09-15. |
| Partages de reels | 1 à 2 par jour maximum à partir de J4, et pas tous les jours. Le repost seul porte cette consigne. Comme l'enregistrement, il suit le like et le profil ouvert. Contrairement à lui, il ne vise jamais un contenu neutre. Le partage en message est retiré le 2026-09-15 à la demande de Baptiste. |
| Liens et démarchage | **Jamais.** Aucune sortie de la plateforme, aucune tentative de vente. |
| Audience visée | États-Unis et anglophone. Interface en anglais. |
| Reprise humaine | Aucune. Le but est l'automatisation complète, pour faire de la masse. |
| Comptes | Jetables. Banni ou non performant, on jette. Environ 2 $ à créer. Stock permanent visé. |
| Opérateur | Un agent, ou le client. Commandes précises, sortie structurée. |
| Suivi quotidien | Vues, taux de partage, taux de like, statut du compte au vert. D'où le passage en compte professionnel à J2. |
| Nature de l'outil | Interne pour l'agence. Revente envisagée plus tard, pas un objectif actuel. |
| Budget | Environ 100 $, extensible selon les besoins. |

## 3. Ce que la réponse du client ajoute au périmètre

Quatre chantiers qui n'étaient pas prévus et qui pèsent lourd.

- **Création de comptes** en flux continu, avec 48 heures minimum entre deux créations sur le même
  téléphone.
- **Publication automatisée** : bibliothèque de médias, planification, publication de posts, stories,
  carrousels et reels, plus les stories à la une.
- **Configuration de profil** : pseudo, nom d'utilisateur, passage en compte professionnel, bio,
  stories à la une. Cinq actions uniques datées.
- **Texte généré** : réponses aux commentaires reçus, réponses aux messages, réactions aux stories,
  légendes des publications. Avec des interdictions dures.

## 3 bis. Décisions prises pendant l'implémentation

| Sujet | Décision | Pourquoi |
|---|---|---|
| Accès GeeLark | **Toujours aucun.** La longueur des contenus est tirée dans une loi. | Le livrable actuel est un démonstrateur client. Assumé, pas subi. |
| Prototype de conception | Porté dans `insta_sender/scenario/`, `conception/` supprimé | Deux tiers réutilisables, voir `conception/portage_prototype.md` |
| Périmètre V1 | Warmup seul. La publication se réduit à `PublicateurInactif`, interface spécifiée, pas encore écrite dans le code | Décidé le 2026-09-12. Conséquence : le jour 8 devient impossible |
| Vocabulaire | `aimer_contenu` et non `aimer_publication` | Un reel et une publication sont tous deux aimables |
| Surfaces Instagram | Onglet Reels et recherche sont mono-format. Le fil est mixte. | Vérifié en ligne, sources en section 9 de `conception/boucle_perception.md` |
| Composition du fil | **Dérive avec les jours**, de 46 % de reels au J3 à 64 % au J11 | Instagram classe par engagement observé, pas par format. Le mélange est un résultat du warmup, pas un paramètre. |
| Mesure de la longueur d'un contenu | Deux captures, barre de progression, règle de trois | Méthode proposée par Baptiste. Aucun modèle de vision nécessaire, et le déplacement négatif détecte le rebouclage. À valider sur téléphone. |
| Modèle de visionnage | Longueur du contenu et temps passé sont deux grandeurs distinctes | Corrigé après relecture. Détail en section 3 de `conception/format_regles.md` |
| Like | Piloté par l'intérêt : profil ouvert, ratio vu, puis temps passé | Un reel court vu en entier en dit plus qu'un long abandonné. À ratio égal, le plus long engage davantage |
| Cible de like | **20 à 30 % des reels** au plein régime, montée de J3 à J7 | Revu avec le client le 2026-09-15. L'ancienne consigne « rare » donnait 2 à 3 % |
| Contenu survolé | Jamais aimé, enregistré ni republié | Demande de Baptiste. Garde structurelle et non probabilité basse : 3 s minimum, seuil qu'Instagram documente comme signal négatif, et la moitié du contenu ou 10 s |
| Prises de parole sur le contenu d'autrui | `commenter_note_autrui` et `republier_avec_texte` ajoutés aux interdictions | Formes de commentaire apparues depuis la consigne du client. Vérifié en ligne le 2026-09-15 |
| Localisation | `partager_localisation` interdit | Le GPS du téléphone contredirait le proxy américain |
| Enregistrement | `sauvegarder_contenu` dès J3, biaisé par le like et le profil ouvert | Nom choisi pour ne heurter ni `enregistrer_compte` ni l'enregistrement des gestes |
| Repost seul | `republier_contenu` dès J4, retiré au maintien. 0, 1 ou 2 par jour, jamais plus. Sur l'onglet Reels, la recherche et le fil. Le partage en message est retiré le 2026-09-15 | Demande de Baptiste : le repost public porte seul la consigne du client, 1 à 2 reels par jour et pas tous les jours |
| Note | Musicale, sans texte, musique suggérée, dès J4. Au plus une par 24 heures et trois par semaine | Action de warmup et non publication : ni média du client, ni texte à générer |
| Quotas sur plusieurs jours | Historique par compte, comptage sur fenêtre glissante | Un compteur recréé chaque matin remettait les quotas hebdomadaires à zéro |
| Retour arrière | Seulement après un vrai zapping, d'un seul reel, jamais sur le premier reel d'une surface. Un retour ne s'enchaîne jamais sur un autre. Corrigé le 2026-09-15 | Remonter plus loin retombait sur des reels déjà aimés, que le moteur aimait une seconde fois. Désormais le reel revu a toujours été zappé, donc ni aimé ni enregistré |
| Durée des sessions | La session enchaîne les activités tant qu'il reste du temps. `max_activites` n'est qu'un garde-fou | L'arrêt après 4 activités laissait jusqu'à 14 % des journées de J5 à J7 sous les 15 minutes du client |
| Délai entre abonnements | Appliqué : un délai tiré après chaque abonnement, 12 min minimum, valable d'une session à l'autre | Le délai était déclaré dans les règles mais ignoré par le moteur |
| Compte déjà suivi | Jamais suivi une seconde fois : garde `non deja_abonne` | Sur le téléphone, le même bouton désabonnerait |
| Fenêtre des notes | Quota `notes_24h` compté en heures et non en jours | Une note du soir suivie d'une note le lendemain matin passait avec une fenêtre d'un jour |
| Plafond hebdomadaire | Tiré avec l'aléatoire du compte, une fois par tranche de fenêtre. Vaut pour toute fenêtre autre qu'un jour | Tiré avec l'aléatoire du jour, il changeait selon le jour qui le demandait, et un simple affichage modifiait la simulation |
| Code en reliquat | Supprimé le 2026-09-15 : section `plans_session`, champs du schéma jamais lus, variables de garde que rien n'alimentait, `outils/demonstration_comportement.py`. Le fichier de règles passe de dix-sept à seize sections. Restent déclarés sans être appliqués, volontairement : trois des quatre contraintes de non-répétition, la décorrélation de flotte, les gestes sauf la catégorie de vitesse, les variantes, la contrainte de téléphone et les publications | Un réglage déclaré mais ignoré laisse croire qu'il agit |
| Moulinette | Librairie ffmpeg fournie par Baptiste, paramètres tirés par notre aléatoire | Retour du client du 2026-09-15. Détail dans `conception/source_contenu.md` |

## 4. Encore ouvert, et bloquant

**Le fuseau horaire de référence.** Audience américaine, interface anglaise, heures de forte
fréquentation, et une hésitation sur l'utilité d'un proxy américain. Ces quatre éléments doivent désigner
le même pays. Recommandation : tout aux États-Unis, proxy compris. Le proxy ne sert pas à toucher plus de
monde, il sert à ne pas se contredire.

**La note musicale sans texte.** Plausible, pas garantie : aucune source officielle ne dit que le champ
texte est facultatif pour une musique de la bibliothèque Instagram. À vérifier sur téléphone. Et une
note ne se montre qu'aux abonnés réciproques ou aux amis proches : pour un compte neuf, elle n'a
presque aucun public. Elle vaut comme usage normal de l'application, pas comme visibilité.

**La cible de 20 à 30 % de reels aimés n'a pas de référence mesurée.** Les seules données par
utilisateur trouvées portent sur TikTok : 347 personnes suivies en 2022 aimaient 6 à 18 % des vidéos
vues, en hausse sur quatre mois. Les moyennes par publication d'Instagram tournent autour de 3 à 5 %
d'interactions par spectateur. La cible retenue est donc haute, et c'est un choix assumé avec le client.
Le fichier de règles la règle en une ligne si les premiers comptes montrent le contraire.

**Un compte par téléphone, ou plusieurs.** Le client évoque une seconde création sur le même téléphone.
Partager divise le coût et lie les comptes par l'appareil.

**Qui crée les comptes.** Le client parle de 2 $ par compte et d'emails âgés, ce qui ressemble à un achat.
Mais il veut aussi une création continue. Si notre outil doit créer les comptes, il lui faut une source
d'emails et un parcours d'inscription complet, ce qui est un chantier entier.

**Les proxies.** Toujours aucun fournisseur ni type choisi. GeeLark exige un proxy dès la création d'un
profil, donc rien ne peut être créé tant que ce point n'est pas tranché.

**La source du contenu.** Tranché le 2026-09-15 pour la fabrication, ouvert pour la sélection. Détail
dans `conception/source_contenu.md`.

Acquis : contenu fait main par le client et sa modèle, **aucune reprise de contenu tiers**, donc aucune
exposition au droit d'auteur. Un même média part sur plusieurs comptes. Chaque exemplaire passe dans une
moulinette, librairie ffmpeg fournie par Baptiste et appelée par notre pipeline, qui traite l'image pour
le rendre différent. Les paramètres sont tirés dans notre code par l'aléatoire injecté, jamais dans la
librairie. La question 9.6 bis sur l'outil de spoof du client n'a plus d'objet.

Reste ouvert : est-ce que les statistiques pilotent le choix du contenu. Cette réponse entre dans
le schéma de données, puisqu'elle impose de relier chaque média publié à ses performances et de remonter
la lecture fiable des Insights de V6 à V3.

Quoi qu'il arrive, le registre de dérivation est un module à nous. Il enregistrera le routage et les
paramètres : quelle variante, de quelle source, sur quel compte, quel jour, avec quels réglages. C'est ce
qui empêche deux comptes voisins de publier des jumelles le même jour, ce qu'aucune librairie ne peut
savoir puisqu'elle ignore le calendrier du parc.

## 5. Contradiction à arbitrer

Le protocole du jour 1 demande de viser une **audience française** avec du contenu français. La section 2
demande de maximiser l'**audience américaine anglophone**, interface en anglais.

Les deux consignes s'annulent. Le warmup sert à apprendre à l'algorithme à qui montrer le compte. Le
nourrir en français puis publier en anglais pour un public américain revient à lui donner une consigne
puis son contraire. Recommandation : orientation américaine dès le premier jour.
