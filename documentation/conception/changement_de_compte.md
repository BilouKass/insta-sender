# Changement de compte sur un iPhone

*État au 2026-11-12. Rien n'est codé : ce document dit ce qu'on sait et ce qu'il faudra faire.
À relire avant d'écrire la moindre ligne sur le sujet.*

## Pourquoi

Plusieurs comptes par iPhone partagent le forfait de crédits et le téléphone. Avant chaque session,
le téléphone doit être sur le compte de la session, et Instagram ouvert sur un onglet. Aujourd'hui,
une session suppose que le compte connecté est le bon.

## Ce qu'ALI fait déjà (vérifié le 2026-11-12, en lecture seule)

- **Brique `warmup_switch_account`** (« Warm-up: switch account », catégorie intelligence) : « met
  Instagram sur le compte demandé ». Un seul champ obligatoire, `account`, le pseudo sans @. À chaque
  passage elle regarde l'écran et fait **un** geste (ouvrir le profil, ouvrir la liste des comptes,
  choisir le compte, fermer une fenêtre gênante) ; il faut la reboucler par une courte attente.
  Sorties : `there` (le profil montre le pseudo, ou la liste le marque en cours), `working` (un geste
  fait, reboucler), `not_signed_in` (le compte n'est pas sur ce téléphone), `logged_out`,
  `unreadable`, `no_screen`. Sa variable de sortie garde le compte de départ et les comptes listés.
- **Brique `open_app`** : ouvre une des applications prises en charge. **À vérifier** : `open_url`
  révélait l'application d'aide d'ALI ; `open_app` pourrait ne pas le faire.
- **Automatisations du catalogue ALI** (changer la bio, le lien, la photo, publier, vérifier le
  statut) : toutes prennent un compte « quand le téléphone en a plusieurs ». ALI change donc de compte
  pour elles. Aucune n'est « changer de compte » seule : **il faut créer notre propre
  automatisation**, ce que l'API permet (`create_automation`, puis `publish`, puis la lancer et
  suivre son run). Elle sera visible de toute l'agence.
- **Limites** : le warmup maison d'ALI accepte 5 comptes par téléphone ; le suivi d'audience
  (`add_instagram_account`) 3 par téléphone ; Instagram lui-même garde 5 comptes connectés par
  application. Au-delà de 5 comptes par iPhone, il faudrait une seconde application.

## Ce qu'il faudra faire

1. **Sonde** : créer l'automatisation « préparer le compte » (`open_app` Instagram, puis
   `warmup_switch_account` rebouclé jusqu'à `there`, puis `return`), la lancer sur un téléphone à deux
   comptes, mesurer son coût en crédits, sa durée, l'écran d'arrivée. Accord de Baptiste avant de la
   créer (visible de l'agence).
2. **Transport** : une opération `preparer_compte(pseudo)` qui lance l'automatisation par l'API et
   rend « sur le compte », « pas sur ce téléphone », « déconnecté » ou « illisible ».
3. **Organisateur** : l'appeler dans le pas « préparer le compte » de chaque session (voir plus bas).
   « Pas sur ce téléphone » et « déconnecté » arrêtent la session et alertent ; ils ne se rattrapent
   pas seuls (une connexion demande un mot de passe, que seul un humain saisit).
4. **Repli si ALI ne convient pas** : notre propre changement par le profil, le nom en haut, la liste
   des comptes. Il faut lire des pseudos : de l'OCR, que nous n'avons pas. Seulement si ALI échoue.

## Les briques déjà posées pour l'accueillir

Écrites le 2026-11-12 (phase B), à relire avant de commencer :

- **Affectations** (`persistance/affectations.py`, `insta affectation ...`, `/affectations`) : chaque
  compte porte son téléphone, son **pseudo Instagram** (distinct de l'identifiant interne, dont dérive
  la graine), son fuseau et son jour 0. Cinq comptes au plus par téléphone, un pseudo par compte.
- **Partage du téléphone** (`scenario/partage_telephone.py`) : les sessions de plusieurs comptes ne se
  chevauchent pas, l'écart qui les sépare est tiré par compte, pour ne pas les synchroniser.
- **Organisateur** (`orchestration/organisateur.py`) : avant chaque session, il appelle
  `Poste.preparer_compte(affectation)`. C'est là que viendra le changement de compte : l'implémenter
  dans `PosteAppareil` (`interface/operations/organisation.py`), qui aujourd'hui ne fait rien. Lever
  `CompteIndisponible` (« pas sur ce téléphone », « déconnecté ») marque la session manquée avec sa
  raison, sans arrêter le téléphone ; toute autre exception compte comme un échec du téléphone (trois
  de suite l'arrêtent pour la journée). Le coût du changement n'est pas encore dans l'estimation de
  crédits d'une session (`ReglagesOrganisateur.credits_par_minute`) : l'y ajouter une fois mesuré.
- **Le verrou à lever** : `insta organiser` en réel refuse un téléphone qui porte plusieurs comptes
  (code `non_ecrit`), puisqu'on ne saurait pas quel compte est à l'écran. À retirer quand
  `preparer_compte` sera écrit et sondé.
- La session réelle vérifie déjà, à l'ouverture, qu'Instagram montre sa barre d'onglets
  (`PosteAppareil.seance`) : le changement de compte doit laisser le téléphone sur un onglet.

## Où tournera l'organisateur

Sur le PC de Baptiste pour les tests, ordinateur tenu éveillé. À terme sur une machine distante,
pilotée par l'API (`conception/api.md`) : il faudra alors la migration JWT et HTTPS, que le mode
distant exige déjà pour démarrer (`decisions.md`, ligne API).
