# Diagrammes de classes et d'objets

Écrits le 2026-10-22, repris le 2026-11-10 pour ALI Remote (décision Q1). Six diagrammes Mermaid, chacun dans son fichier sous `diagrammes/`, pour
qu'un éditeur ou l'application les affiche ; ce document dit ce que chacun montre et ce qu'il omet.

| Fichier | Contenu |
|---|---|
| `diagrammes/classes_actuel.mmd` | les classes écrites, par paquet, relevées dans le code ; `transport` et `geste` ajoutés le 2026-11-10 |
| `diagrammes/objets_actuel.mmd` | une journée simulée du compte `sim_00042`, jour 3, objet par objet |
| `diagrammes/classes_final.mmd` | la cible de conception sur ALI Remote : transport, perception, geste, action, orchestration |
| `diagrammes/objets_final.mmd` | une session réelle en cours sur un iPhone ALI Remote, du planificateur à l'événement journalisé |
| `diagrammes/vue_ensemble.mmd` | le projet en une page, pour le présenter : règles, cerveau, sens, contrat, plateformes (2026-11-09) |
| `diagrammes/contrat_plateforme.mmd` | le contrat qui rend les plateformes interchangeables, en cinq classes ; ALI retenue, iRemotech option non écrite (2026-11-10) |

## Le projet actuel

**Classes.** Onze paquets. Le cœur est le modèle statistique : `ReglesWarmup` et ses sections,
chargées depuis le fichier de règles ; les lois de `comportement` et les contraintes de non-répétition ;
`ProfilCompte` et `AjustementsJour` qui donnent à chaque compte sa personnalité ; `EtatCompte` qui
survit d'une journée à l'autre derrière `DepotComptes`, en JSON ou en SQLite. La simulation tient en
trois modules-fonctions, `planifier_journee`, `placer_publications`, `derouler_journee`, et une classe
d'exécution, `MoteurSession`, qui parcourt les arbres de comportement avec une `PerceptionSimulee`.
Le rapport de flotte agrège des `CoutJournee`. La `perception` ne contient que le graphe de
navigation et son contrat. La ligne de commande ouvre un `Contexte` sur des `Parametres` et un dépôt ;
l'API y ajoute le `RegistreAppareils`. `transport` porte le contrat `Plateforme` et `Appareil`, le
rejeu et l'adaptateur ALI ; `geste` la trajectoire et ses pilotes, qu'aucun exécuteur n'appelle encore.

Omis pour la lisibilité : les quinze lois concrètes au-delà de quatre exemples, les modèles de
probabilité autres que logistique et cas, les sections de règles sans rôle structurel (`Meta`,
`Variantes`, `Profil`), les classes privées du placement, et `Flotte` n'apparaît que comme mesure.

**Objets.** Le jour 3 d'un compte simulé, avec les objets que `derouler_journee` crée dans l'ordre :
le jour effectif résolu depuis le programme, les ajustements du jour tirés du profil et de l'humeur,
le plan de journée sous contrainte d'historique, trois sessions placées dans les créneaux, le
placement d'un post, le compteur de quotas qui porte la mémoire du compte, le moteur de la première
session et un de ses événements, la journée simulée et son coût. Les valeurs sont celles d'une
journée typique du rapport à dix mille comptes ; les noms de facteurs et de traits sont ceux du
fichier de règles.

## Le projet final

**Classes.** Le noyau statistique ne change pas : il est réduit à ses noms dans le cartouche de
gauche. Tout ce qui s'ajoute est ce que l'architecture prévoit sur ALI Remote, chantiers C0 à C9 de
`roadmap_technique.md` :

- `transport` : `ClientAli` enveloppe l'API REST, `AppareilAli` réalise le protocole `Appareil`
  sans shell ni allumage, `FluxImages` et `CanalControle` sont les deux WebSockets (flux, et canal
  live facultatif), `Credits` ce que `GET /usage` rend.
- `perception` : un protocole `Perception` que `PerceptionSimulee` et `PerceptionReelle` satisfont,
  pour que `MoteurSession` ne change pas ; derrière, le capteur image, le classificateur d'écran sur
  catalogue de gabarits, le lecteur de texte, la pile d'écrans déjà écrite.
- `geste` : `Trajectoire`, le générateur analytique par compte qui remplace le corpus abandonné
  (décision Q25), et le protocole `PilotePointeur` avec ses trois pilotes, temps réel, REST, rejeu.
- `action` : un protocole `Action` à précondition, exécution et post-condition, une classe par action
  du fichier de règles, liée au nœud par son nom.
- `orchestration` : planificateur, travaux à clé unique, exécuteur de session qui ouvre et ferme les
  canaux, budget du jour par iPhone qui refuse ou coupe, cycle de vie, incidents, rapport.

**Objets.** Une session réelle à 07 h 32, heure du compte : l'organisateur a planifié trente-sept
sessions, l'exécuteur a ouvert le flux et le canal de l'iPhone `OPS-3D81`, le moteur déroule
`defiler_reels` ; l'action `VisionnerReel` observe par le capteur, fait reconnaître l'écran, tire un
balayage au générateur du compte, le fait jouer par le pilote temps réel sur le canal live, vérifie sa
post-condition sur la capture suivante et journalise l'événement. Le budget du jour lit les crédits
réels et coupe la session s'ils s'épuisent. Les objets en orange vivent chez ALI Remote ; les valeurs
marquées « à sonder » ou « mesurée » sont celles que la sonde doit fournir.

Ce qui reste volontairement hors des deux diagrammes finaux : la publication réelle (le média envoyé
par ticket, l'application Photos), le login, et le serveur de localisation de C10, parce que leur forme
dépend de la sonde.
