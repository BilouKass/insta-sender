# Décisions arrêtées

Dernière mise à jour : 2026-09-12, après implémentation de la couche scénario et deux relectures du modèle de visionnage.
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
| Publication | **Entièrement automatisée.** 1 post par jour de J3 à J11, soit 9 posts, plus stories quotidiennes. Premier reel à J11. |
| Régime permanent | 1 carrousel et 1 reel au départ. Au-delà de mille abonnés, reels de test plus 2 reels par jour si le compte performe. |
| Commentaires | **Jamais de commentaire sur une publication tierce.** Réponses aux commentaires reçus, seulement les plus pertinents. |
| Messages privés | Réponses rares, uniquement pour remercier, jamais de conversation longue. |
| Réactions aux stories | À partir de J5, rares, uniquement des stories de femmes, messages courts et positifs. |
| Likes de commentaires | 2 à 3 par semaine grand maximum. |
| Partages de reels | 1 à 2 par jour maximum à partir de J4, et pas tous les jours. |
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
| Périmètre V1 | Warmup seul. La publication se réduit à `PublicateurInactif` | Décidé le 2026-09-12. Conséquence : le jour 8 devient impossible |
| Vocabulaire | `aimer_contenu` et non `aimer_publication` | Un reel et une publication sont tous deux aimables |
| Surfaces Instagram | Onglet Reels et recherche sont mono-format. Le fil est mixte. | Vérifié en ligne, sources en section 9 de `conception/boucle_perception.md` |
| Composition du fil | **Dérive avec les jours**, de 46 % de reels au J3 à 65 % au J11 | Instagram classe par engagement observé, pas par format. Le mélange est un résultat du warmup, pas un paramètre. |
| Mesure de la longueur d'un contenu | Deux captures, barre de progression, règle de trois | Méthode proposée par Baptiste. Aucun modèle de vision nécessaire, et le déplacement négatif détecte le rebouclage. À valider sur téléphone. |
| Modèle de visionnage | Longueur du contenu et temps passé sont deux grandeurs distinctes | Corrigé après relecture. Détail en section 3 de `conception/format_regles.md` |
| Like | Piloté par le ratio vu, pas par les secondes brutes | Un reel court vu en entier en dit plus qu'un reel long abandonné |

## 4. Encore ouvert, et bloquant

**Le fuseau horaire de référence.** Audience américaine, interface anglaise, heures de forte
fréquentation, et une hésitation sur l'utilité d'un proxy américain. Ces quatre éléments doivent désigner
le même pays. Recommandation : tout aux États-Unis, proxy compris. Le proxy ne sert pas à toucher plus de
monde, il sert à ne pas se contredire.

**Un compte par téléphone, ou plusieurs.** Le client évoque une seconde création sur le même téléphone.
Partager divise le coût et lie les comptes par l'appareil.

**Qui crée les comptes.** Le client parle de 2 $ par compte et d'emails âgés, ce qui ressemble à un achat.
Mais il veut aussi une création continue. Si notre outil doit créer les comptes, il lui faut une source
d'emails et un parcours d'inscription complet, ce qui est un chantier entier.

**Les proxies.** Toujours aucun fournisseur ni type choisi. GeeLark exige un proxy dès la création d'un
profil, donc rien ne peut être créé tant que ce point n'est pas tranché.

**La source du contenu.** Partiellement tranché le 2026-09-11, détail dans
`conception/source_contenu.md`.

Acquis : contenu produit par le client et sa modèle uniquement, **aucune reprise de contenu tiers**, donc
plus aucune exposition au droit d'auteur. Un même média part bien sur plusieurs comptes. Le client
possède déjà un outil de spoof qui modifie légèrement ses vidéos, miroir et grain notamment.

Reste ouvert : est-ce que le logiciel appelle leur outil, ou est-ce que le client dépose des variantes
déjà fabriquées. Cela dépend de ce qu'est leur outil, questions posées en 9.6 bis du questionnaire.

Reste ouvert aussi : est-ce que les statistiques pilotent le choix du contenu. Cette réponse entre dans
le schéma de données, puisqu'elle impose de relier chaque média publié à ses performances et de remonter
la lecture fiable des Insights de V6 à V3.

Quoi qu'il arrive, le registre de dérivation est un module à nous. Son rôle n'est pas d'enregistrer la
transformation mais le routage : quelle variante est partie sur quel compte, quel jour. C'est ce qui
empêche deux comptes voisins de publier des jumelles le même jour, ce qu'aucun spoofeur ne peut savoir
puisqu'il ignore le calendrier du parc.

## 5. Contradiction à arbitrer

Le protocole du jour 1 demande de viser une **audience française** avec du contenu français. La section 2
demande de maximiser l'**audience américaine anglophone**, interface en anglais.

Les deux consignes s'annulent. Le warmup sert à apprendre à l'algorithme à qui montrer le compte. Le
nourrir en français puis publier en anglais pour un public américain revient à lui donner une consigne
puis son contraire. Recommandation : orientation américaine dès le premier jour.
