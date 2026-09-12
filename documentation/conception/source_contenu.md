# La source du contenu

Mis à jour le 2026-09-11 après précision de Baptiste : **aucune reprise de contenu tiers**, et le client
dispose déjà d'outils de spoof qui modifient légèrement ses vidéos (miroir, grain, et d'autres
transformations dont le détail nous est inconnu).

---

## 1. Ce qui est tranché

| Point | État |
|---|---|
| Origine des médias | Contenu produit par le client et sa modèle, exclusivement |
| Reprise de contenu d'autres comptes | **Exclue.** Plus aucune exposition au droit d'auteur |
| Un même média sur plusieurs comptes | **Oui**, c'est le mode de fonctionnement prévu |
| Fabrication des variantes | Le client possède déjà un outil de spoof |

La branche la plus risquée du projet disparaît. Ce qui reste est une question d'intégration, plus une
question de conception.

---

## 2. L'interface, qui ne bouge pas

Le pipeline de publication ne demande jamais d'où vient un média. Il demande un média prêt à publier,
pour un compte donné, à un jour donné.

```
interface SourceContenu
    proposer(compte, jour, type_attendu) -> MediaPret | None
    marquer_publie(media, compte, resultat)
```

Conséquence inchangée : cette décision ne bloque ni V1, ni V2, ni la structure de V3. On écrit
l'interface, une implémentation qui lit un dossier, et on branche le reste ensuite.

---

## 3. Le spoofeur du client : trois façons de s'en servir

C'est la seule vraie question qui reste, et la réponse dépend de ce qu'est réellement leur outil.

**En amont, à la main.** Le client lance son spoofeur, produit N variantes d'une vidéo source, les dépose
dans la bibliothèque en indiquant de quel source elles viennent. Notre logiciel ne fait que consommer.
Coût d'intégration nul, disponible immédiatement. Mais le problème de volume revient : quelqu'un doit
fabriquer 450 variantes à l'avance pour warmer cinquante comptes, et anticiper la demande.

**Appelé par notre pipeline.** Nous invoquons leur outil au moment où une variante est nécessaire.
On produit exactement ce qu'il faut, quand il le faut, et on enregistre les paramètres utilisés.
C'est la bonne cible, à condition que l'outil soit pilotable autrement qu'à la souris.

**Notre propre chaîne ffmpeg.** Contrôle total, mais cela refait un outil qu'ils possèdent déjà et en
qui ils ont confiance, avec des réglages qu'ils ont validés à l'usage. À ne faire que si leur outil est
inutilisable par programme.

**Recommandation** : démarrer sur la première, qui coûte zéro et débloque tout, en écrivant l'interface
de façon que la deuxième se substitue sans rien casser. La troisième reste un plan de secours.

### Ce qu'il faut apprendre sur leur outil

Court questionnaire, à poser au client ou à constater en le regardant s'en servir dix minutes.

- Comment s'appelle-t-il, ou est-il fait maison ?
- S'utilise-t-il uniquement à la souris, ou existe-t-il une ligne de commande ?
- Peut-il produire plusieurs variantes d'une même vidéo en une seule fois, et combien ?
- Deux passages sur la même vidéo donnent-ils deux résultats différents, ou toujours le même ?
- Produit-il un fichier récapitulatif indiquant quelle variante vient de quelle source ?
- Traite-t-il aussi les images, ou seulement les vidéos ?
- Touche-t-il à la piste audio ?
- Réécrit-il les métadonnées du fichier, et avec quel modèle de téléphone ?
- Tourne-t-il sur la machine du client, et y a-t-il un coût par fichier ?

Les trois premières décident à elles seules entre les options une et deux.

---

## 4. Le registre de dérivation reste à nous, quoi qu'il arrive

Point important, et contre-intuitif : même si le client fabrique toutes les variantes lui-même, le
registre de dérivation est un module de notre logiciel.

Son rôle n'est pas d'enregistrer la transformation, c'est d'enregistrer **le routage**. Pour chaque
variante : de quelle source elle vient, sur quel compte elle est partie, quel jour, et ce qu'elle a fait
comme chiffres.

Il sert trois choses qu'aucun spoofeur ne peut faire, parce qu'elles dépendent de l'état du parc.

Garantir qu'un compte ne reçoit jamais deux variantes de la même source.

Garantir que deux comptes voisins ne publient pas deux variantes de la même source le même jour. C'est
la protection la plus utile et elle est invisible côté spoofeur, qui ne connaît pas le calendrier.

Mesurer si l'intensité du spoof influence la portée, en comparant des comptes traités différemment. Sans
ce registre, le réglage du curseur reste une opinion.

---

## 5. Ce que le spoof ne règle pas

À nommer une fois pour que personne ne soit surpris plus tard.

Un spoofeur défait la détection de doublon **au niveau du fichier** : empreinte visuelle, empreinte
audio, métadonnées. C'est ce pour quoi il est fait et il le fait bien.

Il ne défait pas le rapprochement **au niveau de l'entité**. Si vingt comptes publient le visage de la
même personne, ce visage est l'invariant, et aucun miroir ni grain ne le change. C'est inhérent à la
stratégie, pas un défaut de l'outil : le modèle économique du client est précisément une modèle déclinée
sur beaucoup de comptes.

Il n'y a donc rien à corriger, mais il y a quelque chose à piloter. Le seul levier disponible est
l'espacement, dans le temps et entre les comptes : ne pas publier deux variantes de la même source le
même jour, ne pas faire démarrer les comptes en même temps, varier quel compte reçoit quelle source.
C'est exactement le travail du registre de dérivation, et cela renforce l'argument de la section
précédente.

---

## 6. Le choix du contenu, si le logiciel décide seul

Inchangé par rapport à la version précédente, et toujours ouvert.

Le client a déjà décrit la logique sans la nommer : des reels d'essai, puis davantage de reels si le
compte performe, et on ne garde que les comptes gagnants. C'est un problème d'exploration et
d'exploitation.

1. Regrouper les médias en familles selon des caractéristiques observables : format, durée, thème,
   présence de visage, rythme de montage, type d'accroche.
2. Réserver une part fixe des publications aux familles peu testées.
3. Mesurer via les Insights, ce qui est la raison d'être du passage en compte professionnel au jour 2.
4. Augmenter la part de ce qui marche, sans jamais tomber à zéro ailleurs, parce que l'algorithme change.
5. Modèle hiérarchique, comme pour les gestes : une tendance globale et une déviation par compte, parce
   qu'une famille peut marcher sur un compte et pas sur un autre.

Deux contraintes réelles. Il faut vingt-quatre à quarante-huit heures avant de juger une publication.
Et sous une dizaine de comptes, le mécanisme apprend trop lentement pour battre une règle simple.

---

## 7. Progression retenue

La bibliothèque lit un dossier dès V3, alimentée par les variantes que le client produit avec son outil.
L'appel automatique du spoofeur se substitue ensuite, si l'outil est pilotable. La sélection pilotée par
les performances arrive en dernier, quand le parc est assez grand pour qu'elle apprenne quelque chose.

Ce qu'il reste à décider maintenant, et seulement cela : est-ce que les statistiques pilotent le choix du
contenu. La réponse entre dans le schéma de données, puisqu'elle impose de relier chaque média publié à
ses performances et de remonter la lecture fiable des Insights de V6 à V3.
