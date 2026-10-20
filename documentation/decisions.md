# Décisions arrêtées

Dernière mise à jour : 2026-10-20, **corpus de gestes abandonné** (C8, ex-V4) : gestes générés analytiquement, voir Q25 ; le jalon C disparaît. Le 2026-10-15, estimation du coût réécrite pour iRemotech : part de loyer par compte et par jour, due même au repos, occupation en minutes par origine, actions et trames contre le forfait du jour (section `facturation`, `simulation/cout.py`) ; un compte par iPhone consomme déjà les trois quarts du forfait d'actions, à sonder. Le 2026-10-13, plateforme : **iRemotech imposé, GeeLark abandonné** ; la phase GeeLark du 3 et 4 octobre est archivée sur la branche `archive/geelark` et `main` est revenu à l'arbre du 2026-09-27, le modèle statistique n'ayant pas changé entre-temps ; faits iRemotech dans `plateforme_iremotech.md`. Le 2026-09-27, graphe de navigation et pile d'écrans, deux surfaces de reels, le retour est un dépilement, `quitter_messages` supprimé. Le 2026-09-22, scroll de 2 à 4 min avant et 1 à 3 après chaque publication, sessions allongées si besoin et facturées à part, consultation des stats dans la session suivante, types de publication fermés et décrits dans le fichier de règles, surcharges par jour. Le 2026-09-21, publication réintégrée dans le warmup, calendrier et règles de publication, placement tiré, notre exécuteur publie tout, story à la une = story épinglée, publication simulée écrite. Le 2026-09-17 : personnalité statistique par compte, état de compte persistant derrière un dépôt, jour de rupture hebdomadaire, non-répétition des minutes en mode étendue, chronotypes retirés. Le 2026-09-15 : mesure de la variabilité des comptes, retrait du partage en message et refactor du moteur, puis, plus tôt le même jour, révision du like, ajout de l'enregistrement, du repost et des notes, et retour du client sur la source du contenu.
Met à jour ce fichier plutôt que de rediscuter un point déjà tranché.

---

## 1. Côté technique (Baptiste)

| # | Sujet | Décision |
|---|---|---|
| Q1 | Plateforme | **iRemotech**, imposé le 2026-10-13 : iPhones physiques dédiés, pilotés au pointeur, perception par image seule, voir `plateforme_iremotech.md`. GeeLark abandonné ; le compte plan Base ouvert le 2026-10-01 et les sondes des 3 et 4 octobre sont archivés sur `archive/geelark`. Tout ce qui, dans la conception, suppose Android, ADB, root ou dump XML est à reprendre. |
| Q7 | Login Instagram | Délégué à la RPA GeeLark. |
| Q13 | Secrets | Dans l'environnement, hors dépôt. |
| Q13 | Persistance | Derrière une interface dépôt : `DepotComptes` dans `insta_sender/persistance/depot.py`, avec `charger`, `enregistrer` et `identifiants`. Première implémentation le 2026-09-17 : `DepotFichiers`, un fichier JSON par compte, écriture atomique par fichier temporaire puis remplacement. SQLite avec WAL viendra ensuite derrière la même interface, avec l'organisateur. Corrigé : pas besoin de Parquet, le corpus de gestes tient en quelques mégaoctets. |
| Q16 | Volume | Conception scalable dès le départ, démarrage petit. |
| Q23 | Équipe | Mainteneur unique, niveau M1 informatique. |
| Q25 | Origine des gestes | **Générateur analytique, sans corpus.** Tranché par Baptiste le 2026-10-20 : le corpus réel, le modèle génératif par donneur et la campagne d'enregistrement (C8, ex-V4) sont abandonnés. Les trajectoires sont calculées : profil de vitesse en cloche asymétrique paramétré par `gestes.categorie_vitesse` que le trait `vitesse` déplace déjà, courbure, tremblement et dépassement terminal tirés par compte, bruit de rejeu et fenêtre anti-répétition (`conception/gestes.md`, section 7). Toujours pas de rejeu brut. Pourquoi : le pointeur iRemotech n'a ni pression, ni surface de contact, ni second doigt, et iOS type le contact `indirectPointer`, visible par toute application qui déclare `UIApplicationSupportsIndirectInputEvents`, tandis que l'état d'AssistiveTouch est lisible par toutes ; une cinématique fidèle ne masque pas ce signal, et le corpus coûtait 3 à 4 semaines, dix donneurs et un consentement sur une donnée biométrique. Ancienne décision : corpus réel enregistré, puis modèle génératif. |
| Q4, Q12 | Hébergement | Windows pour les tests. Raspberry Pi ou serveur distant ensuite, sachant que le Pi n'améliore pas la latence. |

## 2. Côté produit (client)

| Sujet | Décision |
|---|---|
| Protocole de warmup | Prescriptif, J0 à J11, détaillé dans `reponde_client.md` et encodé dans `conception/format_regles.md`. |
| Découpage journalier | 15 à 25 min par jour, jamais la même durée, réparties en 2 à 4 sessions aux heures de forte fréquentation. Ces bornes valent pour chaque compte, et le temps est un minimum. Précisé le 2026-09-17. « Jamais la même durée » se lit depuis le 2026-09-17 comme : trois budgets consécutifs ne tiennent jamais tous dans une minute. Deux jours proches restent possibles, c'est la série qu'on refuse. Seule exception, depuis le 2026-09-17 : le jour de rupture, après le warmup, peut dépasser 25 min, jusqu'à 30, voir « Jour de rupture » en 3 bis. |
| Source des médias | Fait main, puis moulinette ffmpeg fournie par Baptiste qui rend chaque exemplaire différent. Tranché le 2026-09-15. |
| Publication | **Entièrement automatisée, et pendant le warmup.** Chaque jour de J3 à J11 : un post photo avec musique et petite légende, une story modèle et une story lifestyle, soit 9 posts et 18 stories. Les deux stories du jour 8 épinglées à la une. Premier reel à J11. **Corrigé le 2026-09-21** : un malentendu avait fait croire que le compte ne publiait pas pendant le warmup. Calendrier et règles en section 1 bis de `conception/specifications.md`. |
| Régime permanent | 1 carrousel et 1 reel par jour au départ, « par jour » à confirmer. Au-delà de mille abonnés, reels d'essai plus 2 reels par jour si le compte performe. Aucune story mentionnée après J11. |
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
  carrousels et reels, et l'épinglage de stories à la une.
- **Configuration de profil** : pseudo, nom d'utilisateur, passage en compte professionnel, bio.
  Quatre actions uniques datées, plus l'épinglage des stories du jour 8.
- **Texte généré** : réponses aux commentaires reçus, réponses aux messages, réactions aux stories,
  légendes des publications. Avec des interdictions dures.

## 3 bis. Décisions prises pendant l'implémentation

| Sujet | Décision | Pourquoi |
|---|---|---|
| Accès GeeLark | **Toujours aucun.** La longueur des contenus est tirée dans une loi. | Le livrable actuel est un démonstrateur client. Assumé, pas subi. |
| Prototype de conception | Porté dans `insta_sender/scenario/`, `conception/` supprimé | Deux tiers réutilisables, voir `conception/portage_prototype.md` |
| Périmètre V1 | Warmup, **publication comprise**. Décidé le 2026-09-12 sans la publication, révisé le 2026-09-21. `PublicateurInactif`, jamais écrit, est abandonné au profit d'un `PublicateurSimule` pour le simulateur | Le client publie dès le jour 3 de son protocole : le gel reposait sur un malentendu. Le jour 8, qu'il rendait impossible, redevient possible : une story à la une est une story publiée, puis épinglée sur le profil |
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
| Variabilité des comptes | Mesurée le 2026-09-15 : part de variance due au compte, corrélation d'un jour au suivant et à sept jours, synchronie entre comptes, identification d'un compte par ses journées. Module `simulation/variabilite.py`, outil `outils/mesure_variabilite.py`, cibles dans `tests/test_variabilite.py` | Les tests de conformité ne vérifient que des moyennes de flotte, qu'une flotte de clones passe toutes. Mesuré : les comptes sont interchangeables et le budget de minutes alterne d'un jour à l'autre |
| Jour de rupture | **Seulement après le warmup.** Un jour par semaine, stable, tiré dans le profil à la création du compte (`ProfilCompte.jour_rupture`) et jamais déplacé : une grosse part des comptes le week-end (`part_week_end` 0,65, ancré samedi, dimanche ou les deux), les autres un jour de semaine, leur jour de repos. Certaines semaines il ne se manifeste pas (`p_par_semaine` 0,75) ; son intensité est tirée par date dans une Beta(2, 2). Les journées normales restent entre 15 et 25 min ; seul ce jour peut dépasser, jusqu'au plafond paramétré `minutes_max` de 30 min, avec `minutes_supplementaires` 8 à intensité pleine. Ce jour-là, à proportion de l'intensité, l'heure de pointe glisse vers le soir, le fractionnement baisse et la patience monte (`decalages_traits`). Section `rupture` du fichier de règles, implémenté le 2026-09-17. Tranché avec Baptiste le 2026-09-17 | GeeLark facture 0,007 $ la minute, allumage compris. Un jour de repos à +8 min par semaine coûte 5,8 % de plus par compte, soit environ 12 $ par mois pour cinquante comptes. Le gros du surcoût vient des minutes ajoutées, pas du nombre de sessions : un allumage vaut environ une minute facturée, reste à le mesurer |
| Personnalité par compte | Ajoutée le 2026-09-17 : section `personnalite` du fichier de règles, module `scenario/personnalite.py`. Deux facteurs latents N(0, 1), `energie` et `engagement`, tirés une fois par compte. Une humeur par facteur, processus AR(1) (`memoire` 0,6, `ecart_type` 0,9), avancée chaque jour avec une innovation dérivée de la date. Huit traits, chacun somme de ses chargements sur (facteur + humeur) plus un bruit propre au compte, bornés à ±2,5 : `heure_de_pointe` (poids des créneaux et étalement dans le créneau), `assiduite` (loi `minutes_par_jour`), `fractionnement` (loi `nb_sessions_jour`), `patience` et `gout_du_fil` (sensibilités des branches et de l'enchaînement markov), `curiosite` et `enthousiasme` (probabilités nommées, décalées en logit), `vitesse` (tables de `gestes.categorie_vitesse`). Un trait agit sur l'échelle naturelle de sa cible : une normale tronquée garde ses bornes, un `sinon: 0.0` reste à zéro, aucun quota, aucune capacité ni interdiction n'est touché. Cibles arbitrées avec Baptiste : part de variance due au compte entre 0,4 et 0,8 sur ce que le client ne borne pas (horaires, patience, part fil/reels, curiosité, vitesse des gestes) ; sur ce qu'il borne, le maximum permis par les bornes (budget de minutes 0,3 à 0,6, nombre de sessions 0,2 à 0,5) ; corrélation d'une journée avec la veille entre 0,1 et 0,3 sur ce que l'humeur porte, aucune alternance ; synchronie résiduelle sous 0,15 ; aucune métrique à 0,8 ou plus. Cibles dans `tests/test_variabilite.py`, mesure par `uv run python outils/mesure_variabilite.py` | Sans elle, tous les comptes tiraient dans les mêmes lois : une seule personne répétée avec du bruit. Mesuré le 2026-09-15 : part de variance due au compte nulle partout, identification d'un compte par ses journées au niveau du hasard. Les facteurs latents rendent les traits corrélés, donc des personnes cohérentes ; l'humeur relie les journées entre elles sans les rendre identiques |
| État de compte et dépôt | `EtatCompte` dans `insta_sender/compte/etat.py` : identifiant, graine, profil, humeur, les quatorze derniers budgets, `HistoriqueQuotas` (déplacé depuis le moteur), dernier jour et dernière date vécus. Se convertit en JSON et se relit tel quel. `derouler_journee` le met à jour en place ; l'aléatoire du jour dérive de la graine du compte et de la date, en heure locale du compte. Dépôt derrière `DepotComptes`, première implémentation `DepotFichiers`, un fichier JSON par compte, écriture atomique, voir Q13. Ajouté le 2026-09-17 | Un compte repris depuis le dépôt déroule exactement la même suite qu'un compte simulé d'une traite, testé dans `tests/test_persistance.py`. Le profil est enregistré et non recalculé depuis la graine : changer les lois de population dans le fichier de règles changerait la personnalité de toute la flotte le même jour, `version_regles` dit seulement avec quelles règles il a été tiré |
| Non-répétition du budget | Mode `etendue_min` (`ContrainteEtendueMin`), `fenetre_jours: 2`, `ecart_min: 1.0` : les deux derniers budgets et celui du jour ne tiennent jamais tous dans une minute. Changé le 2026-09-17. L'ancien mode `ecart_min` reste déclaré et non appliqué pour `nb_sessions_jour` et `follows_par_jour` | L'ancienne règle, 2 min d'écart avec chacun des 3 derniers jours, forçait une alternance jour haut, jour bas (corrélation -0,30 d'un jour au suivant, mesurée le 2026-09-15) et plafonnait à 0,3 la part de variance due au compte sur le budget. Deux jours proches sont humains, c'est la série qu'on refuse |
| Chronotypes retirés | Section `chronotypes` et classe `Chronotype` supprimées le 2026-09-17. Le chronotype devient continu : le trait `heure_de_pointe`, recalculé chaque jour depuis le profil, l'humeur et la rupture éventuelle, multiplie le poids des créneaux et penche l'heure de départ dans le créneau. `simuler_compte`, `mesurer_flotte` et les outils n'ont plus de paramètre chronotype. Le fichier de règles repasse à dix-sept sections : seize moins `chronotypes`, plus `personnalite` et `rupture` | Trois types discrets faisaient trois grappes de comptes. Tranche Q30 : l'heure est une variable continue |
| Nombre de sessions | `nb_sessions_jour` à {2: 0,13, 3: 0,64, 4: 0,23}, déplacé par le trait `fractionnement` à amplitude tenue. Cible de part de variance due au compte : 0,2 à 0,5 | « Plutôt en 3 fois » impose une majorité de journées à trois sessions : sur trois valeurs possibles dont une dominante, la part de variance due au compte plafonne vers 0,3 |
| Like lié à la patience | Le trait `enthousiasme` a une amplitude presque nulle sur `p_aimer_contenu`, `p_sauvegarder_contenu` et `p_republier_contenu`. La variation du like entre comptes vient de la patience et de la curiosité par ricochet : le temps passé nourrit le modèle de like et sa garde « pas passé trop vite », et un profil ouvert en est le premier signal. **Tranché avec Baptiste le 2026-09-17 : on garde la patience et la curiosité à leur cible, et on accepte que le like les suive**, part de variance due au compte vers 0,4, soit des moyennes par compte d'environ 18 à 36 % de reels aimés pour une flotte à 27 %. `tests/test_variabilite.py` borne le like entre 0,2 et 0,5 | Réduire la patience ramenait le like vers 0,3 mais faisait tomber le temps par reel et les profils ouverts à 0,31 et 0,35, sous le plancher de 0,4 : les deux cibles sont incompatibles par construction, le modèle de like validé avec le client suit l'intérêt |
| Calendrier de publication | J3 à J11 : un post, une story modèle et une story lifestyle par jour. J8 : les deux stories du jour épinglées à la une. J11 : premier reel en plus du post. Rien de J0 à J2. 28 publications par compte. Tranché le 2026-09-21 sur le protocole du client | Chaque ligne cite le client. Deux lectures restent à confirmer : les stories à J11, et le post plus le reel à J11 |
| Placement des publications | Règles dures : pendant une session, jamais comme première ni dernière action ; jamais deux publications d'affilée ; le post avant les stories ; jamais la répartition de la veille. Le reste est tiré : chaque publication tire sa session parmi celles qui ne précèdent pas la précédente, poids = durée × 0,35 par publication déjà portée × sessions restantes, puis une minute entre 20 et 75 % de la session. Temps compté dans le budget du jour. **Révisé le 2026-09-21** : la première rédaction imposait « des sessions différentes tant que possible », ce qui mettait le post en première session presque chaque jour à trois sessions. Aujourd'hui, environ deux fois sur trois | Client : « à des moments différents et pas de manière robotique à la suite », et « premier post [...] ensuite mettre une storie modèle, et une storie lifestyle ». Mesuré dans `tests/test_publication.py` |
| Réutilisation d'une source | Jamais deux fois sur un compte. Jamais le même jour sur deux comptes du même modèle, écart minimal paramétrable. La déclaration `media_publie`, disjointe sur trente jours, a été retirée du fichier de règles le 2026-09-21 et le chargeur la refuse. Choix de la source : un départ tiré au hasard, puis la source suivante dans la bibliothèque tant qu'elle est éligible, sinon un nouveau tirage | `conception/source_contenu.md`, section 5. Trente jours de disjonction interdiraient de décliner une source sur plusieurs comptes, ce qui est le modèle même du client. Un tirage glouton au hasard laissait des comptes sans source : neuf comptes lancés le même jour sur neuf sources par type en exigeaient treize. La rotation en fait un carré latin, neuf suffisent. Contrepartie : deux comptes lancés ensemble parcourent les sources dans le même ordre, décalé |
| Qui publie | **Notre exécuteur publie tout** : posts, stories et leur épinglage à la une, reels, carrousels. Aucune tâche de publication GeeLark. Tranché avec Baptiste le 2026-09-21 | L'API GeeLark publie des reels, pas de story ni de story à la une, ne choisit pas la musique dans les suggestions, et sa tâche tournerait hors de nos sessions, hors des règles de placement et du budget. La délégation de toute la publication à GeeLark, prévue le 2026-09-11, ne tient plus |
| Story à la une | Une story que le compte publie, puis épingle en plus sur son profil. Pas une publication de plus : `stories_a_la_une` du jour 8 marque les stories du jour à épingler, jamais héritées | Précisé par Baptiste le 2026-09-21. La première rédaction y voyait un regroupement des stories archivées depuis J3 |
| Persistance de la publication | En JSON pour l'instant : un registre pour le parc, une bibliothèque rangée en dossiers. Le schéma SQL de la section 3 des spécifications est la cible, derrière les mêmes interfaces | Tranché avec Baptiste le 2026-09-21 |
| Scroll autour d'une publication | Toute publication, photo, carrousel, reel ou story, a lieu dans une session existante, après 2 à 4 minutes de consommation depuis le début de la session ou l'élément précédent, et en laisse 1 à 3 après elle. Tiré par publication, `placement.consommation_avant_min` et `consommation_apres_min`. Tranché avec Baptiste le 2026-09-22 | Client : « jamais la 1er chose à faire, jamais la dernière (scroller qq minutes avant) » |
| Publier passe avant la durée | Si rien ne tient dans les sessions du plan, on déplace d'abord des minutes à budget constant depuis les sessions qui ne portent rien, puis on allonge les sessions qui publient, de 8 minutes au plus chacune. Les minutes ajoutées sont facturées et comptées à part dans `simulation/cout.py`. Une publication qui ne tient toujours pas est « non placée », journalisée, sans source réservée. Tranché avec Baptiste le 2026-09-22 | Mesure du même jour sur 120 comptes, J3 à J14 : aucune publication non placée, deux jours sur trois allongés de 2,4 min en moyenne, environ 12 % de minutes facturées en plus. Le déplacement à budget constant n'en évite qu'une petite part : presque toutes les sessions portent une publication ou une consultation |
| Consultation des stats | Dans la session qui suit une publication, une visite du profil lit les chiffres de chaque publication de la session précédente ; celles de la dernière session le lendemain, en première session. Toutes les publications, stories comprises, tant que leurs vues se lisent, 24 h. Chaque consultation écrit un relevé au registre, vide en simulation. Tranché avec Baptiste le 2026-09-22 | Client : « aller vérifier dans la session d'après les stats du précédent post (cela servira à faire une remontée d'info) » |
| Types de publication | Liste fermée dans le code, `TypePublication`. Tout le reste d'un type se déclare dans `publication.types` : fichiers, légende, épinglable, ordre `precede`, lettre, durée. Tranché avec Baptiste le 2026-09-22 | Un type nouveau demande un nouveau parcours sur le téléphone, donc du code. Changer la règle d'un type existant ne doit en demander aucun : c'est la réponse à la revue du 2026-09-22 |
| Surcharges par jour | Un profil ou une variante peut viser un jour du programme par son numéro, `programme.8.stories_a_la_une`. Un chemin faux nomme le profil. Le maintien doit déclarer ses publications, `{}` compris. On épingle un nombre de stories par type, plus un type | Revue du 2026-09-22 : changer un jour pour un profil demandait de recopier tout le programme, et retirer la clé du maintien le faisait ne rien publier en silence |
| Légendes | Défaut : fournies par le client avec chaque source. Jamais de lien, de plateforme externe ni de démarchage. Jamais deux fois la même sur un compte, jamais le même jour sur deux comptes du même modèle. Aucun hashtag par défaut | Question 9.8 toujours sans réponse. Écrire les légendes supposerait la génération de texte, hors V1 |
| Écran, nœud ou champ | **Un état est un nœud s'il change ce qu'on peut toucher, un champ s'il change seulement l'intérêt d'agir.** Abonné ou non, aimé ou non, enregistré ou non sont des champs du contexte, `deja_abonne` et `contenu_aime` par exemple, jamais des nœuds. Tranché le 2026-09-27 | Croiser les deux donnait quatorze écrans fois huit booléens, soit plus de trois mille états. Séparés : quatorze nœuds et huit champs |
| Deux surfaces de reels | Un reel ouvert depuis la recherche ou depuis la grille d'un profil est en **plein écran, sans la barre de navigation du bas**, et on n'en sort que par un retour. Le même reel dans l'onglet Reels garde la barre et donne accès aux cinq onglets. Deux nœuds, `reels_plein_ecran` et `reels_onglet`, pour un seul corps d'activité. Les activités `visionner_reel`, `defiler_reels` et `retour_arriere` passent donc à `ecran: herite`. Observé par Baptiste le 2026-09-27, à revalider sur la version GeeLark | Affine la ligne « Surfaces Instagram » : même dynamique de visionnage, pas la même surface. La barre absente change ce qu'on peut toucher, donc c'est un nœud |
| Le retour est un dépilement | Le graphe seul ne suffit pas : `explorer_profil` est appelée depuis trois surfaces et son retour ramène à chaque fois ailleurs. D'où `PileEcrans` dans `insta_sender/perception/ecrans.py`, avec sa règle : **la pile est une croyance, la perception est la vérité**. Un écran observé qui contredit la pile jette la pile. Taper un onglet du bas repart de cet onglet et vide la pile. Au-delà de quatre retours, on relance l'application | Vérifié par les observations de Baptiste du 2026-09-27 : un retour depuis un reel plein écran ramène à la recherche, et un retour depuis un profil ouvert depuis ce reel y ramène. Un graphe d'arêtes ne sait pas exprimer « retourne d'où je viens » |
| Retaper l'onglet actif | Autorisé et émis, y compris quand le compte y est déjà. Tranché avec Baptiste le 2026-09-27 | Un humain le fait. Conséquence assumée : la file remonte en haut et du contenu déjà vu repasse, ce que la remise à zéro de `memoire_taille` à chaque activité couvre déjà |
| `quitter_messages` supprimé | La sortie de `consulter_messages` est retirée : l'activité suivante tape son onglet, et taper un onglet repart de cet onglet. Tranché avec Baptiste le 2026-09-27 | C'était une double navigation, revenir à l'accueil pour repartir ailleurs |
| Rattrapage avant une publication | Quand une publication arrive, l'activité en cours est coupée sans sa sortie : l'exécuteur se rattrape par **la procédure d'échappement**, qui dépile jusqu'à un écran portant la barre du bas. Proposé par Baptiste le 2026-09-27 | Un seul mécanisme pour le rattrapage et pour la sortie d'interruption. L'autre option, attendre la fin propre de l'activité, rendait la minute visée approximative |

## 4. Encore ouvert, et bloquant

**La publication pendant le warmup : dix points à confirmer avec le client.** Les défauts retenus
permettent d'avancer, chacun se change en une ligne du fichier de règles. Liste en section 1 bis.6 de
`conception/specifications.md`, posée au client en section 10 de `questions_associe.md`. Le plus
visible : **la photo de profil**, interdite à J0 et programmée nulle part ensuite, alors que le compte
publie neuf posts. Le plus lourd : **en maintien, au moins un reel et un carrousel neufs par modèle et
par jour**, que le client doit pouvoir fournir. Et le coût du scroll autour de chaque publication :
environ 12 % de minutes GeeLark en plus, question 10.10.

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
