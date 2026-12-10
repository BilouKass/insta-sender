# D7 : incidents de session et quarantaine des comptes

Note de conception du 2026-12-10, **validée par Baptiste le 2026-12-10**, avec ses décisions
(section 5). Roadmap V1, tâche D7.

## 1. Le problème, tel qu'il était dans le code

- Une session que l'exécutant arrête (`SessionInterrompue`) **finissait en `faite`**. La cause de
  l'arrêt n'existait qu'en texte libre, dans le résumé (`orchestration/journee.py`, `_resume`). Le
  rapport de flotte la comptait donc comme une session réussie.
- Les 25 levées de `SessionInterrompue` mélangeaient des causes sans rapport entre elles. Certaines
  viennent d'Instagram (écran inconnu, blocage), d'autres n'ont rien à voir avec le compte : quelqu'un
  a pris la main, le canal est perdu, le temps a sauté.
- Le seul garde-fou était `echecs_de_suite_max`, compté par téléphone et pour la journée, en
  mémoire. Rien n'empêchait de rejouer demain un compte qui avait mal tourné aujourd'hui.

## 2. La définition d'un incident

C'est la définition de référence. Le code la reprend dans `orchestration/incidents.py`.

**Un incident est une session qui s'arrête parce que le compte, ou l'écran d'Instagram, ne permet
plus de continuer.** Il y en a deux sortes :

1. **Un écran sans issue** (`interrompue_ecran`). L'exécutant ne reconnaît pas l'écran, ou reste
   bloqué dans un écran connu. C'est typiquement le cas après une mise à jour d'Instagram. Avant de
   conclure, il tente de s'échapper par le geste de retour : jusqu'à 3 balayages depuis le bord
   gauche de l'écran, chacun relu à l'image. S'il retrouve la barre d'onglets, ce n'est **pas** un
   incident : l'action est notée échouée, avec la raison « sorti par retour », et la session
   continue. Une session s'échappe au plus 3 fois ; au-delà, l'écran sans issue est un incident.
   Le retour ne sert qu'à quitter un écran **sans** barre d'onglets. Si les onglets sont déjà à
   l'écran, l'écran est connu et c'est Instagram qui ne réagit pas (un onglet tapé trois fois sans
   effet) : aucun retour n'est tenté, c'est un incident. Ce choix évite aussi le balayage depuis le
   bord sur le fil, qui ouvrirait la caméra.
2. **Un compte en difficulté** (`interrompue_compte`). Une fenêtre de vérification (« Confirm it's
   you »), une déconnexion ou « Try again later ». C'est un incident tout de suite, sans tentative
   d'échappement : on ne touche pas à une fenêtre de vérification.

**Ce qui n'est jamais un incident**, parce que ce n'est pas le compte :

- la main reprise par quelqu'un, le canal perdu, une capture illisible (`interrompue_canal`) ;
- le temps qui a sauté, une mise en veille (`interrompue_temps`) ;
- le plafond de l'appelant (`interrompue_limite`) ;
- une panne qui n'est pas un écran : une erreur de la plateforme ou un bogue (`panne`) ;
- le téléphone indisponible ou le plafond de crédits (session non jouée).

## 3. La règle de quarantaine

- Par compte, un compteur d'**incidents de suite**. Il augmente à chaque incident, revient à zéro
  après une session `normale`, et ne bouge pas pour les autres fins de session.
- **3 incidents de suite**, d'une journée sur l'autre, mettent le compte en quarantaine. Le seuil est
  `INSTA_INCIDENTS_AVANT_QUARANTAINE`, 3 par défaut, un réglage de l'organisateur.
- Un **compte en difficulté** met le compte en quarantaine dès le premier incident : une vérification
  demandée attend une personne.
- Un compte en quarantaine ne joue plus aucune session tant qu'une personne ne l'a pas levée. Ses
  sessions sont manquées, avec la fin `quarantaine` : aucun crédit dépensé, Instagram pas ouvert.
- Le garde-fou `echecs_de_suite_max`, par téléphone, reste tel quel : il protège le téléphone, la
  quarantaine protège le compte.

## 4. Ce qui change dans le code

- **`SessionInterrompue` porte une nature obligatoire** (`NatureInterruption`, `action/executant.py`) :
  `ecran`, `compte`, `canal`, `temps`, `limite`. Chaque levée choisit la sienne, et rien ne relit le
  texte : un message reformulé ne change pas le classement. Le moteur rend la nature dans son résultat.
  Aujourd'hui, rien ne lève `compte` : les écrans de vérification sont à relever quand ils
  apparaîtront.
- **L'échappement par retour** est dans `ExecutantReel.executer`. Une interruption `ecran` passe
  d'abord par `Application.echapper_par_retour` (constantes dans `action/reel/constantes.py` :
  `ECHAPPEMENTS_MAX`, `RETOURS_PAR_ECHAPPEMENT`, `RETOUR_DEPART`, `RETOUR_ARRIVEE`). La capture
  illisible et AssistiveTouch bloqué sont classés `canal` : ce n'est pas l'écran d'Instagram.
- **La fin de chaque session est notée au journal** : `SessionDuJour.fin` (`FinSession`). Les anciens
  journaux se chargent avec `""`. Le statut ne change pas de sens : une session interrompue reste
  `faite`, parce que ses actions ont eu lieu et ont consommé leurs quotas.
- **Le registre des incidents** : un fichier par compte, `donnees/incidents/<compte>.json`, écrit de
  façon atomique et servi par `RegistreIncidents` (`persistance/incidents.py`). Il contient le
  compteur, la quarantaine (`depuis`, `raison`, `par`) et les 50 derniers incidents. Un fichier par
  compte parce qu'un compte n'est écrit que par l'organisateur de son téléphone : aucune écriture
  croisée. Et la quarantaine relève de l'exploitation, pas de la « personnalité » du compte rangée
  dans le dépôt.
- **L'organisateur** lit la quarantaine avant chaque session, et note la fin de session après.
- **Pour lever ou geler** :
  - CLI : `insta compte quarantaine lister`, `insta compte quarantaine mettre <compte> --raison …`,
    `insta compte quarantaine lever <compte> --raison …` ;
  - API : `GET /flotte/quarantaines`, `PUT /comptes/{compte}/quarantaine` pour geler,
    `DELETE /comptes/{compte}/quarantaine` pour lever, avec la permission d'écriture des autres
    actions sur la flotte ;
  - rapport de flotte : `quarantaine` et `incidents_de_suite` sur chaque compte ; un compte en
    quarantaine est une alerte, un compte à un incident du seuil est signalé.

## 5. Les décisions de Baptiste (2026-12-10)

1. Le seuil : 3 incidents de suite, comptés d'une journée sur l'autre.
2. La définition d'un incident est écrite, ici et dans le code (section 2).
3. Une panne ne compte que si elle vient d'un écran inconnu, par exemple après une mise à jour
   d'Instagram. On tente d'abord d'en sortir par le retour, et l'incident n'est levé que s'il n'y a
   pas d'échappatoire. Une fenêtre de vérification est classée incident tout de suite.
4. Le gel manuel : oui, accessible depuis l'API.
5. Le stockage : un fichier JSON par compte.

## 6. Ce qui prouve que c'est fini (en simulation)

1. Trois sessions qui finissent sur un écran sans issue, sur une ou deux journées, mettent le compte
   en quarantaine. Les sessions suivantes sont manquées `quarantaine`, sans crédit, et le rapport le
   dit en alerte.
2. Trois interruptions `canal` ne le mettent pas en quarantaine ; trois pannes de la plateforme non
   plus.
3. Une session normale entre deux incidents remet le compteur à zéro.
4. `lever` remet le compteur à zéro, et la session suivante se joue ; `mettre` gèle tout de suite.
5. Un incident `compte` met le compte en quarantaine du premier coup.
6. Un écran inconnu dont le retour fait sortir n'arrête pas la session.
7. Un journal d'avant D7, sans `fin`, se charge et se rapporte comme avant.
8. Le rejeu à graine fixe reste identique.

**À vérifier en réel (A5)** : le balayage depuis le bord gauche n'a jamais été joué sur le 1953. Il
faut confirmer qu'Instagram le prend bien pour un retour.
