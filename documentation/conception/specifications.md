# Spécifications. V1 warmup

V1 désigne ici le périmètre warmup gelé, qui couvre V0 à V3 de la feuille de route.

Périmètre gelé au warmup. La publication sort du périmètre mais reste branchable, ce qui impose de
définir ses interfaces maintenant et de livrer une implémentation inerte.

---

## 1. Périmètre

### Dans le périmètre

- Le programme J0 à J11, avec héritage entre jours, actions uniques idempotentes, capacités débloquées
  et interdictions absolues.
- Le placement des sessions dans la journée et la non-répétition. Seule la contrainte sur les minutes
  par jour est appliquée aujourd'hui. Celles sur le nombre de sessions, les abonnements par jour et leur
  répartition par créneau sont déclarées et validées, pas encore appliquées.
- La navigation et la consommation : fil, reels, recherche, profil, boucle de vidéo, retour en arrière.
- L'engagement : suivre, aimer un contenu, l'enregistrer, regarder les stories à la une, parcourir les
  posts récents, consulter les abonnements, republier un contenu sur le fil comme sur les reels, réagir
  à une story, aimer un commentaire.
- La note musicale à partir de J4 : une musique prise dans les suggestions d'Instagram, sans texte. Elle
  ne demande ni média du client ni génération de texte, c'est donc une action de warmup et non une
  publication.
- Les actions uniques de profil réalisables sans publication : pseudo, nom d'utilisateur, passage en
  compte professionnel, bio.
- La perception : classification d'écran, catalogue de sélecteurs versionné, règles d'interruption.
- Les gestes : trajectoires générées, pilote evdev ou repli, corpus et modèle de donneur.
- L'orchestration : cycle de vie des téléphones, budget, incidents, file de travaux.
- Le simulateur et la validation du fichier de règles.
- La ligne de commande à sortie JSON.

### Hors périmètre, mais branché

- **Publication** de posts, stories, carrousels et reels. Interfaces spécifiées en section 2,
  implémentation inerte qui journalisera ce qu'elle aurait publié. Rien de cela n'est encore écrit dans
  le code.
- **Source de contenu** et **moulinette** de transformation, même traitement.
- **Décorrélation de flotte**. Ses contraintes sont déclarées dans le fichier de règles mais pas
  appliquées. Elles supposent un registre partagé entre comptes et relèvent de V5.
- **Génération de texte** pour les réponses aux commentaires et aux messages.
- **Lecture des Insights**. Le passage en compte professionnel est déclaré au jour 2 et sera exécuté.
  Rien ne sera lu en V1.
- **Création de comptes**. Un compte entre dans le système déjà créé et connecté.

### Conséquence à assumer

Sortir la publication ampute le protocole client de trois choses, et il faut le dire au client plutôt que
de le découvrir à la démonstration.

| Élément du protocole | État en V1 |
|---|---|
| J3 à J11, un post par jour | déclaré, sera journalisé, non exécuté |
| J3 à J11, stories quotidiennes | idem |
| **J8, création des stories à la une** | **impossible**, elle suppose des stories déjà publiées |
| J11, premier reel | déclaré, sera journalisé, non exécuté |

Tout le reste du protocole tournera réellement. J0, J1 et J2 seront complets.

---

## 2. Les contrats

Les signatures ci-dessous sont le contrat entre couches. Elles ne changent pas sans discussion, parce
que tout le reste s'y adosse.

Au 2026-09-15, seul l'aléatoire existe dans le code, et sa signature ci-dessous est celle du code. Les
autres contrats sont spécifiés, pas écrits.

### Transport

```python
class Appareil(Protocol):
    """Un telephone pilotable. Seule implementation prevue : AppareilGeelark."""

    def demarrer(self) -> None: ...
    def arreter(self) -> None: ...
    def shell(self, commande: str, delai_s: float = 30.0) -> str: ...
    def pousser(self, local: Path, distant: str) -> None: ...
    def tirer(self, distant: str, local: Path) -> None: ...
    def capture_ecran(self) -> bytes: ...
    def capacites(self) -> CapacitesAppareil: ...
    def minutes_facturees(self) -> float: ...
```

`CapacitesAppareil` portera le verdict de la sonde : root effectif, digitiseur inscriptible, bornes ABS,
résolution, densité, version d'Android. C'est lui qui décidera quel pilote sera instancié.

### Geste

```python
@dataclass(frozen=True)
class Trajectoire:
    """Suite de points tactiles. Coordonnees normalisees dans [0, 1], temps relatif au poser.

    points : tableau de forme (N, 5) -> t_ms, x, y, pression, taille
    """

    points: np.ndarray
    type_geste: TypeGeste

    def duree_ms(self) -> float: ...
    def distance_normalisee(self) -> float: ...


class PiloteTactile(Protocol):
    """Traduit une trajectoire en evenements tactiles. Ne decide jamais rien."""

    def jouer(self, trajectoire: Trajectoire) -> None: ...

    @property
    def fidelite(self) -> Fidelite: ...  # EVDEV | MINITOUCH | DEGRADE | REJEU
```

Règle dure : aucun appel à `d.click()` ou `d.swipe()` en dehors de `PiloteUiautomator2`.

### Perception

```python
@dataclass(frozen=True)
class Observation:
    """Instantane d'ecran. Immuable et serialisable, donc rejouable hors ligne."""

    horodatage: datetime
    xml: str | None
    image: bytes | None
    paquet_premier_plan: str | None


class Capteur(Protocol):
    def observer(self, besoin: BesoinPerception) -> Observation: ...


def reconnaitre(observation: Observation, catalogue: Catalogue) -> EtatEcran:
    """FONCTION PURE. Aucun acces appareil, aucune entree-sortie.

    C'est la contrainte non negociable qui rend possible le rejeu de dumps enregistres.
    Toute exception a cette regle detruit la strategie de test.
    """
```

`BesoinPerception` sera une énumération ordonnée par coût : `SYSTEME` (environ 100 ms), `IMAGE`
(quelques millisecondes une fois le flux ouvert), `XML` (0,5 à 2 secondes). Chaque action déclarera le
besoin minimal qui lui suffit, et une action qui demandera le XML devra le justifier.

`EtatEcran` exposera l'écran reconnu, un score, les preuves qui ont conduit à la décision, et les
éléments localisés. Il comportera toujours une valeur `INCONNU` explicite, qui sera le point d'entrée de
la récupération d'erreur.

### Action

```python
class Action(Protocol):
    """Operation atomique et verifiable."""

    nom: str
    capacite_requise: Capacite | None
    quotas: tuple[str, ...]
    besoin_perception: BesoinPerception

    def precondition(self, ctx: ContexteSession) -> bool: ...
    def executer(self, ctx: ContexteSession) -> ResultatAction: ...
    def post_condition(self, ctx: ContexteSession) -> bool: ...
```

`ResultatAction` distinguera quatre issues, et la distinction compte :
`REUSSIE`, `ECHEC_SILENCIEUX` (l'action est partie mais la post-condition est fausse, signature typique
d'une limitation), `BLOQUEE` (refus visible), `INTERROMPUE` (un écran inattendu est apparu).

Une action sans post-condition vérifiable ne doit pas exister. Si l'effet n'est pas observable, on ne
sait pas ce qui s'est passé, et le journal devient un tissu d'hypothèses.

### Aléatoire

```python
class Aleatoire:
    """Generateur injectable. Une instance par session, des sous-flux par sous-systeme."""

    def __init__(self, graine: int) -> None: ...

    @property
    def generateur(self) -> np.random.Generator: ...

    def derive(self, etiquette: str) -> Aleatoire:
        """Renvoie le sous-flux nomme, en le creant au premier appel."""

    def uniforme(self, bas: float = 0.0, haut: float = 1.0) -> float: ...
    def entier(self, bas: int, haut: int) -> int: ...
    def bernoulli(self, probabilite: float) -> bool: ...
    def choisir(self, options: Sequence[T], poids: Sequence[float] | None = None) -> T: ...
    def melanger(self, sequence: Sequence[T]) -> list[T]: ...


# distributions.py : chaque loi se tire elle-meme.
class LoiBase(BaseModel):
    def tirer(self, alea: Aleatoire) -> float: ...


# contraintes.py : le tirage contraint est une fonction, pas une methode.
def tirer_sous_contrainte(
    loi: Loi,
    alea: Aleatoire,
    contrainte: ContrainteEcartMin,
    historique: Sequence[float],
    tentatives: int = _TENTATIVES_PAR_DEFAUT,
) -> ResultatTirage: ...
```

Le `derive` est ce qui rend la reproductibilité utilisable en pratique. Sans lui, ajouter un tirage dans
le placement des sessions change tous les gestes de la session, et comparer deux exécutions devient
impossible.

`ResultatTirage` porte la valeur, le nombre de tentatives et un indicateur `contrainte_relachee`. Le
rejet est borné : au-delà des tentatives, on garde le candidat le plus éloigné de l'historique et on le
signale.

Règle dure : aucun appel à `random` ni à `np.random` hors de cette classe. Vérifié par
`tests/test_architecture.py`.

### Points de branchement de la publication

Ces interfaces sont spécifiées ici et ne sont pas encore écrites dans le code. Aucun des types
`SourceContenu`, `Moulinette`, `Publicateur` et `PublicateurInactif` n'existe aujourd'hui. Les écrire
fait partie du travail restant de V1.

```python
class SourceContenu(Protocol):
    def proposer(
        self, compte: Compte, jour: int, type_attendu: TypeMedia
    ) -> MediaPret | None: ...
    def marquer_publie(
        self, media: MediaPret, compte: Compte, resultat: ResultatPublication
    ) -> None: ...


class Moulinette(Protocol):
    """Librairie ffmpeg fournie par Baptiste. Parametres imposes, jamais tires en interne."""

    def transformer(
        self, source: Path, parametres: ParametresVariante, destination: Path
    ) -> VariantePreparee: ...


class Publicateur(Protocol):
    def publier(self, media: MediaPret, compte: Compte) -> ResultatPublication: ...


class PublicateurInactif:
    """Implementation V1. Journalise ce qui aurait ete publie et renvoie un resultat neutre.

    Le programme continue de declarer ses publications jour par jour, les tests du scenario
    continuent de verifier la propriete des 9 posts, et activer la publication reelle plus tard
    consiste a substituer cette classe. Rien d'autre ne bouge.
    """
```

C'est exactement ce que demande la mise hors périmètre : la structure du protocole reste intacte, seule
l'exécution sera inerte.

La moulinette ne tirera pas ses paramètres. Ils viendront de l'aléatoire injecté, dérivé de la graine du
compte et de l'identifiant de la source. Le registre de dérivation les enregistrera avec le routage.
Contrat complet en section 4 de `source_contenu.md`.

---

## 3. Schéma de données

SQLite en mode WAL. Migrations en fichiers SQL numérotés, avec une table de version. Ce schéma n'est
pas encore écrit dans le code.

```sql
CREATE TABLE version_schema (version INTEGER NOT NULL, applique_le TEXT NOT NULL);

CREATE TABLE modele (
    id            INTEGER PRIMARY KEY,
    nom           TEXT NOT NULL UNIQUE,
    niche         TEXT NOT NULL,
    langue        TEXT NOT NULL,          -- 'en'
    pays          TEXT NOT NULL,          -- 'US'
    fuseau        TEXT NOT NULL           -- 'America/New_York'
);

CREATE TABLE proxy (
    id            INTEGER PRIMARY KEY,
    fournisseur   TEXT NOT NULL,
    type          TEXT NOT NULL,          -- residentiel | mobile | datacenter
    pays          TEXT NOT NULL,
    reference     TEXT NOT NULL,          -- identifiant cote fournisseur
    actif         INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE telephone (
    id                     INTEGER PRIMARY KEY,
    identifiant_geelark    TEXT NOT NULL UNIQUE,
    region                 TEXT NOT NULL,
    version_android        TEXT NOT NULL,
    proxy_id               INTEGER REFERENCES proxy(id),
    capacites              TEXT,          -- JSON, sortie de la sonde
    derniere_creation_le   TEXT,          -- porte la regle des 48 h
    minutes_cumulees       REAL NOT NULL DEFAULT 0
);

CREATE TABLE compte (
    id                INTEGER PRIMARY KEY,
    modele_id         INTEGER NOT NULL REFERENCES modele(id),
    telephone_id      INTEGER REFERENCES telephone(id),
    identifiant       TEXT NOT NULL UNIQUE,
    graine            INTEGER NOT NULL,   -- fixe la personnalite, ne change JAMAIS
    profil_regles     TEXT NOT NULL,
    cree_le           TEXT NOT NULL,
    jour_protocole    INTEGER NOT NULL DEFAULT 0,
    etat              TEXT NOT NULL,      -- en_warmup | actif | suspendu | perdu
    donneur_id        INTEGER REFERENCES donneur(id)
);

CREATE TABLE session (
    id                INTEGER PRIMARY KEY,
    compte_id         INTEGER NOT NULL REFERENCES compte(id),
    telephone_id      INTEGER NOT NULL REFERENCES telephone(id),
    jour_protocole    INTEGER NOT NULL,
    creneau           TEXT NOT NULL,
    prevue_a          TEXT NOT NULL,
    debut             TEXT,
    fin               TEXT,
    minutes_cibles    REAL NOT NULL,
    minutes_reelles   REAL,
    minutes_facturees REAL,
    graine            INTEGER NOT NULL,   -- rend l'incident rejouable a l'identique
    fidelite_pilote   TEXT,
    issue             TEXT                -- reussie | interrompue | echouee | annulee
);

CREATE TABLE action_journal (
    id            INTEGER PRIMARY KEY,
    session_id    INTEGER NOT NULL REFERENCES session(id),
    horodatage    TEXT NOT NULL,
    action        TEXT NOT NULL,
    cible         TEXT,
    resultat      TEXT NOT NULL,          -- reussie | echec_silencieux | bloquee | interrompue
    duree_ms      INTEGER,
    details       TEXT                    -- JSON
);
CREATE INDEX idx_action_session ON action_journal(session_id);
CREATE INDEX idx_action_type ON action_journal(action, horodatage);

CREATE TABLE action_unique (
    compte_id   INTEGER NOT NULL REFERENCES compte(id),
    action      TEXT NOT NULL,
    realisee_le TEXT NOT NULL,
    PRIMARY KEY (compte_id, action)       -- l'idempotence est garantie par le schema
);

CREATE TABLE quota_consomme (
    compte_id   INTEGER NOT NULL REFERENCES compte(id),
    cle         TEXT NOT NULL,
    fenetre     TEXT NOT NULL,            -- telle que declaree : 1d | 1w | 24h ...
    debut       TEXT NOT NULL,            -- debut de la tranche ou le plafond a ete tire
    valeur      INTEGER NOT NULL DEFAULT 0, -- bilan seulement : la decision compte sur fenetre glissante
    plafond     INTEGER NOT NULL,         -- tire, donc stocke
    PRIMARY KEY (compte_id, cle, fenetre, debut)
);

CREATE TABLE tirage_historique (
    compte_id   INTEGER NOT NULL REFERENCES compte(id),
    cle         TEXT NOT NULL,            -- minutes_par_jour, nb_sessions_jour, ...
    jour        TEXT NOT NULL,
    valeur      REAL NOT NULL,
    PRIMARY KEY (compte_id, cle, jour)
);

CREATE TABLE cible_suivie (
    id          INTEGER PRIMARY KEY,
    compte_id   INTEGER NOT NULL REFERENCES compte(id),
    modele_id   INTEGER NOT NULL REFERENCES modele(id),
    cible       TEXT NOT NULL,
    suivie_le   TEXT NOT NULL
);
CREATE INDEX idx_cible_modele ON cible_suivie(modele_id, cible, suivie_le);
-- Cet index porte la contrainte "jamais similaire entre les comptes" :
-- avant chaque abonnement, on interroge les cibles suivies par les comptes freres.
-- Decorrelation de flotte : prevue pour V5, non appliquee en V1.

CREATE TABLE donneur (
    id            INTEGER PRIMARY KEY,
    origine       TEXT NOT NULL,          -- reel | synthetique
    reference     TEXT,
    parametres    TEXT NOT NULL           -- JSON, parametres ajustes
);

CREATE TABLE geste (
    id                    INTEGER PRIMARY KEY,
    donneur_id            INTEGER NOT NULL REFERENCES donneur(id),
    activite              TEXT NOT NULL,
    type_geste            TEXT NOT NULL,
    heure_locale          INTEGER NOT NULL,
    posture               TEXT,
    largeur               INTEGER NOT NULL,
    hauteur               INTEGER NOT NULL,
    densite               REAL NOT NULL,
    duree_ms              REAL NOT NULL,
    distance_normalisee   REAL NOT NULL,
    categorie_vitesse     TEXT NOT NULL,  -- CALCULEE, jamais declaree
    trace                 BLOB NOT NULL,
    parametres            TEXT
);
CREATE INDEX idx_geste_selection ON geste(type_geste, activite, heure_locale, categorie_vitesse);

CREATE TABLE incident (
    id            INTEGER PRIMARY KEY,
    compte_id     INTEGER REFERENCES compte(id),
    session_id    INTEGER REFERENCES session(id),
    horodatage    TEXT NOT NULL,
    classe        TEXT NOT NULL,          -- benin | technique | compte
    type          TEXT NOT NULL,
    capture       BLOB,
    dump          TEXT,
    traite        INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE travail (
    id            INTEGER PRIMARY KEY,
    type          TEXT NOT NULL,          -- session | sonde | releve
    cle           TEXT NOT NULL UNIQUE,   -- porte l'idempotence de la commande
    charge        TEXT NOT NULL,          -- JSON
    prevu_a       TEXT NOT NULL,
    etat          TEXT NOT NULL,          -- en_attente | en_cours | fini | echoue
    tentatives    INTEGER NOT NULL DEFAULT 0,
    processus     INTEGER,
    pris_le       TEXT
);
CREATE INDEX idx_travail_pret ON travail(etat, prevu_a);
```

Deux tables restent à spécifier pour que la publication se branche sans migration : `media` et
`publication_journal`. Leur schéma n'est pas encore écrit.

Toutes les dates seront en UTC, au format ISO 8601. La conversion en heure locale du compte se fera au
moment du calcul circadien, jamais au stockage.

---

## 4. Ligne de commande

Aucune de ces commandes n'est encore écrite dans le code.

Sortie JSON sur la sortie standard, journaux structurés sur l'erreur standard. Enveloppe unique :

```json
{"ok": true, "donnees": {}, "erreurs": []}
```

```
insta regles valider <fichier>          valide structure, semantique et expressions
insta regles schema [--sortie F]        emet le schema JSON pour l'editeur
insta simuler --regles F --comptes N --jours D [--rapport F]
insta compte ajouter --modele M --identifiant X [--telephone T]
insta compte lister [--etat E] [--modele M]
insta compte etat <id>
insta telephone sonder --id T           execute et depouille la sonde
insta session planifier --date D        remplit la file de travaux pour la journee
insta session executer --compte C [--a-blanc]
insta flotte etat                       le rapport du matin, une seule structure
insta corpus importer --dossier D
insta corpus ajuster                    ajuste les parametres par donneur
```

Trois règles qui découlent du pilotage par un agent.

Toute commande sera **idempotente**. `session planifier` deux fois pour la même date ne créera pas deux
jeux de travaux, grâce à la clé unique de la table `travail`.

Toute erreur sortira dans `erreurs` avec un code stable, jamais en texte libre.

`--a-blanc` existera sur toute commande qui coûte de l'argent, et décrira ce qui serait fait.

---

## 5. Politique d'incident

| Classe | Exemples | Politique |
|---|---|---|
| Bénin | fenêtre « pas maintenant », demande de notification, bandeau de mise à jour | consommer et continuer, journaliser |
| Technique | perte ADB, téléphone qui ne démarre pas, dump vide, écran noir | reprise avec temporisation croissante, trois tentatives, puis abandon de session |
| Compte | écran de vérification, action bloquée, échec silencieux répété | **arrêt immédiat**, capture, quarantaine du compte, aucune tentative de résolution |
| Budget | plafond de session ou plafond global atteint | fin propre de session, extinction, refus de nouvelle session |

Le client considère les comptes comme jetables, donc la quarantaine n'ouvrira pas d'alerte bloquante :
elle sortira le compte de la file et le marquera perdu. Le coupe-circuit global reste utile pour éviter
de brûler toute une fournée sur un problème systémique. Son seuil devra figurer dans le fichier de
règles. Il n'y est pas encore.

---

## 6. Critères d'acceptation

Ce qui permet de dire que la V1 est finie.

**Sur les règles.** Le fichier d'exemple valide. Cinq fautes injectées volontairement sont toutes
attrapées au chargement, avec le numéro de ligne YAML. Aucune activité ne peut déclencher une action
figurant dans les interdictions.

**Sur le simulateur.** Dix mille comptes simulés sur douze jours vérifient les propriétés tirées du
protocole client, écrites dans `tests/test_conformite_protocole.py` et `tests/test_visionnage.py`.
L'absence de cible d'abonnement partagée entre deux comptes du même modèle sur sept jours relève de la
décorrélation de flotte. Elle attend V5.

**Sur la reproductibilité.** Deux exécutions à graine identique produisent des journaux d'action
identiques. Un test vérifie qu'aucun appel à `random` ou `np.random` n'existe hors de la classe
`Aleatoire`.

**Sur le rejeu hors ligne.** Toute la logique de session tourne contre un corpus de dumps enregistrés,
sans téléphone et sans compte. La couverture de cette voie est ce qui rend le projet maintenable.

**Sur le réel.** Un compte déroule J0, J1 et J2 de bout en bout sur un téléphone GeeLark, avec pseudo,
nom d'utilisateur et passage en compte professionnel effectivement réalisés et vérifiés par
post-condition. Le téléphone est éteint à la fin, y compris si la session échoue en cours de route.

**Sur le coût.** Les minutes facturées sont comptées par session et par compte. Une session qui dépasse
son plafond est coupée. Aucun téléphone ne reste allumé après la fin d'un processus, même tué.

---

## 7. Ordre d'écriture suggéré

1. `comportement/aleatoire.py` et `comportement/distributions.py`, avec leurs tests de propriété. Tout
   en dépend.
2. `scenario/schema.py` et `scenario/chargeur.py`, jusqu'à ce que le fichier d'exemple valide.
3. `scenario/expressions.py`, le mini-langage des gardes.
4. `scenario/programme.py`, le calendrier et les déblocages de capacités.
5. `comportement/contraintes.py` : non-répétition. Seule la contrainte sur les minutes par jour est
   appliquée, par `scenario/plan_journee.py`. La décorrélation de flotte attend V5.
6. `scenario/plan_journee.py`, le placement des sessions.
7. `simulation/moteur.py`, avec des actions factices.
8. `simulation/parcours.py` et la table de conformité, `tests/test_conformite_protocole.py`. **Fin de la première moitié, et rien n'a coûté un centime.**
9. `depot.py` et le schéma SQL.
10. `client_geelark.py` et `appareil_geelark.py`.
11. `trajectoire.py`, `pilote_uiautomator2.py`, `pilote_rejeu.py`.
12. `capteur_*`, `catalogue`, `classificateur_ecran.py`.
13. Les actions réelles, en commençant par la navigation.
14. `executeur_session.py`, puis la ligne de commande.
