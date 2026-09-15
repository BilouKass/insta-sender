# La source du contenu

Mis à jour le 2026-09-15 après retour du client. Le contenu est **fait main** par le client et sa
modèle, puis passe dans une **moulinette** : une librairie construite sur ffmpeg, fournie par Baptiste,
qui traite l'image pour que chaque exemplaire publié soit différent des autres.

La publication reste hors du périmètre V1. Ce document fixe ce qui se branchera le jour où elle sera
activée, pour que rien ne soit à reprendre.

---

## 1. Ce qui est tranché

| Point | État |
|---|---|
| Origine des médias | Contenu fait main par le client et sa modèle, exclusivement |
| Reprise de contenu d'autres comptes | **Exclue.** Aucune exposition au droit d'auteur |
| Un même média sur plusieurs comptes | **Oui**, c'est le mode de fonctionnement prévu |
| Fabrication des variantes | **La moulinette**, librairie ffmpeg fournie par Baptiste, appelée par notre pipeline. Tranché le 2026-09-15 |
| Outil de spoof du client évoqué le 2026-09-11 | N'est plus le point d'intégration. La transformation passe par la moulinette |

La question ouverte depuis le 2026-09-11 était de savoir si notre logiciel appellerait l'outil du client
ou consommerait des variantes déjà fabriquées. Elle disparaît : l'outil est une librairie à nous, donc
pilotable par programme par construction. Le questionnaire sur l'outil du client, section 9.6 bis de
`questions_associe.md`, n'a plus d'objet.

---

## 2. La chaîne, de bout en bout

```mermaid
flowchart LR
    A[Source faite main] --> B[Bibliothèque de sources]
    B --> C{Choix de la source<br/>pour ce compte, ce jour}
    R[(Registre de dérivation)] --> C
    C --> D[Tirage des paramètres<br/>Aleatoire dérivé du compte]
    D --> E[Moulinette ffmpeg]
    E --> F[Variante prête]
    F --> G[Publicateur]
    G --> R
```

1. Le client dépose ses sources faites main dans la bibliothèque.
2. Pour un compte et un jour donnés, on choisit une source que ce compte n'a jamais publiée et
   qu'aucun compte voisin ne publie le même jour. C'est le registre qui le sait.
3. On tire les paramètres de transformation **dans notre code**, avec un générateur dérivé de la graine
   du compte et de l'identifiant de la source. Deux comptes obtiennent donc deux jeux de paramètres
   différents, et le même compte retrouve toujours le même.
4. La moulinette applique ces paramètres et produit la variante.
5. Le publicateur la publie. En V1, ce rôle reviendra à `PublicateurInactif`, qui journalisera sans
   rien émettre. Il est spécifié, pas encore écrit.
6. Le registre enregistre la source, le compte, le jour, les paramètres et le résultat.

Le tirage des paramètres reste chez nous pour une raison de principe. Le projet n'a qu'une source
d'aléatoire, injectée et reproductible. Une librairie qui tirerait ses propres valeurs au hasard
créerait une seconde source, invisible des tests et impossible à rejouer.

---

## 3. Les interfaces

Le pipeline de publication ne demande jamais d'où vient un média ni comment il a été transformé. Il
demande un média prêt, pour un compte et un jour.

Ces interfaces sont spécifiées ici et dans `specifications.md`. Elles ne sont pas encore écrites dans le
code.

```python
class SourceContenu(Protocol):
    def proposer(
        self, compte: Compte, jour: int, type_attendu: TypeMedia
    ) -> MediaPret | None: ...
    def marquer_publie(
        self, media: MediaPret, compte: Compte, resultat: ResultatPublication
    ) -> None: ...


class Moulinette(Protocol):
    """Transforme une source en variante. Implementee par la librairie ffmpeg de Baptiste."""

    def transformer(
        self, source: Path, parametres: ParametresVariante, destination: Path
    ) -> VariantePreparee: ...
```

L'implémentation de `SourceContenu` composera les deux : elle lira la bibliothèque, consultera le
registre, tirera les paramètres, appellera la moulinette et renverra le média prêt. Ni le publicateur ni le
programme J0 à J11 ne savent qu'une moulinette existe.

---

## 4. Ce que notre pipeline attend de la moulinette

Un contrat court. Chaque ligne évite un problème précis le jour de l'intégration.

**Des paramètres imposés en entrée.** La moulinette ne tire rien au hasard. Si elle sait tirer ses
propres valeurs, elle doit aussi accepter qu'on les lui donne. C'est ce qui rend une variante
reproductible et testable.

**Le même résultat pour la même entrée.** Même source et mêmes paramètres donnent la même variante.
Une variante perdue se régénère alors au lieu d'être stockée. Si l'identité à l'octet près est voulue,
pour comparer des empreintes dans les tests, il faut le demander explicitement à ffmpeg, qui ne la
garantit pas par défaut.

**Le retour des paramètres réellement appliqués.** Une valeur peut être bornée ou arrondie par la
librairie. Le registre doit enregistrer ce qui a été fait, pas ce qui a été demandé.

**Aucun fichier à moitié écrit.** Écriture dans un fichier temporaire, puis renommage. Une erreur lève
une exception typée et ne laisse rien dans la bibliothèque.

**Pas d'état global, pas de réseau.** La moulinette tourne sur la machine d'orchestration, jamais sur le
téléphone. Son temps de traitement fixe l'avance avec laquelle les variantes doivent être préparées.

**Les formats de sortie d'Instagram.** Vertical 9:16 pour les reels et les stories, 4:5 ou carré pour
les publications du fil.

---

## 5. Le registre de dérivation reste à nous

Point contre-intuitif du 2026-09-11, toujours vrai : même avec une librairie fournie, le registre est un
module de notre logiciel, parce qu'il dépend de l'état du parc et qu'aucune librairie ne le connaît.

Il enregistrera **le routage et les paramètres**. Pour chaque variante : de quelle source elle
vient, sur quel compte elle est partie, quel jour, avec quels paramètres, et ce qu'elle a fait comme
chiffres. Les paramètres ne coûtaient rien à ajouter puisque nous les tirons nous-mêmes.

Il sert trois choses.

Garantir qu'un compte ne reçoit jamais deux variantes de la même source.

Garantir que deux comptes voisins ne publient pas deux variantes de la même source le même jour. C'est
la protection la plus utile, et elle est invisible côté moulinette, qui ne connaît pas le calendrier.

Mesurer si l'intensité de la transformation influence la portée, en comparant des comptes traités
différemment. Sans les paramètres enregistrés, le réglage reste une opinion.

---

## 6. Ce que la transformation ne règle pas

À nommer une fois pour que personne ne soit surpris plus tard.

Une transformation de l'image agit **au niveau du fichier**. Elle ne défait pas le rapprochement **au
niveau de l'entité**. Si vingt comptes publient le visage de la même personne, ce visage est
l'invariant, et aucun traitement d'image ne le change. C'est inhérent à la stratégie, pas un défaut de
la librairie : le modèle économique du client est précisément une modèle déclinée sur beaucoup de
comptes.

Le seul levier disponible est l'espacement, dans le temps et entre les comptes : ne pas publier deux
variantes de la même source le même jour, ne pas faire démarrer les comptes en même temps, varier quel
compte reçoit quelle source. C'est exactement le travail du registre.

Un indicateur à surveiller dès la première publication. Depuis le 2026-04-30, Instagram retire
l'éligibilité aux recommandations aux comptes dont la plupart des publications des trente derniers jours
ne sont pas considérées comme originales, et l'affiche dans l'écran **Account Status** du compte
(billet officiel « Rewarding original creators on Instagram », creators.instagram.com). C'est un état
lisible par la perception, compte par compte, et il a sa place dans le rapport du matin à côté du
« statut au vert » que demande déjà le client.

---

## 7. Le choix du contenu, si le logiciel décide seul

Inchangé, et toujours ouvert.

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

## 8. Progression retenue

V1 : les interfaces `SourceContenu` et `Moulinette` sont spécifiées dans ce document et dans
`specifications.md`. `Publicateur` et `PublicateurInactif` le sont dans `specifications.md`. Aucune
n'est encore écrite dans le code. `PublicateurInactif` est l'implémentation prévue pour V1 : il
journalisera ce qui aurait été publié, sans rien émettre. Les écrire fait partie du travail restant de
V1.

Quand la publication sera activée, en V6 dans la feuille de route : bibliothèque de sources lue dans un
dossier, moulinette appelée à la demande, registre avec paramètres. La sélection pilotée par les
performances arrive en dernier, quand le parc est assez grand pour qu'elle apprenne quelque chose.

---

## 9. À préciser au moment de brancher la librairie

Ces points relèvent de la librairie fournie par Baptiste. Ils ne bloquent rien avant l'activation de la
publication.

- Sa forme : module Python, commande en ligne, ou suite de filtres ffmpeg à composer.
- Les paramètres qu'elle expose, et leurs plages au-delà desquelles la qualité se dégrade visiblement.
- Si elle tire ses valeurs elle-même, et si elle accepte des valeurs imposées.
- Si elle traite aussi les photos et les carrousels, ou seulement la vidéo.
- Si elle touche la piste audio. Le client ajoute la musique des publications dans Instagram, au moment
  de publier.
- Son temps de traitement par minute de vidéo, sur la machine visée.

Et une question qui reste au client : est-ce que les statistiques pilotent le choix du contenu. Voir la
section 7.
