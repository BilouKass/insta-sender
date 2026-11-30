"""Schema pydantic du fichier de regles.

Porte depuis le prototype, debarrasse des lois qui font doublon avec
`insta_sender.comportement.distributions`, et etendu aux sections qu'exige le
protocole client :

    interdictions   liste noire absolue qu'aucune probabilite ne peut lever
    contraintes     non-repetition dans le temps, decorrelation entre comptes
    plans_journee   budget quotidien de minutes decoupe en 2 a 4 sessions
    programme       le calendrier J0 a J11, avec heritage entre jours
    maintien        le regime permanent apres la fin du warmup
    publication     types de publication, placement dans la journee, reutilisation
                    des sources, consultation des stats
    facturation     loyer mensuel de l'iPhone et credits ALI, pour l'estimation du cout

et, depuis le 2026-09-17, a ce qui distingue un compte d'un autre :

    personnalite    facteurs latents, traits et humeur, lois de population
    rupture         le jour de repos hebdomadaire, apres le warmup seulement

PRINCIPE : le fichier ne contient ni pixel, ni milliseconde de geste, ni code.
Uniquement des lois, des probabilites, des enchainements et un calendrier.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Annotated, Any, Literal

from pydantic import ConfigDict, Field, model_validator

from insta_sender.comportement.contraintes import (
    ContrainteDisjonction,
    ContrainteEcartMin,
    ContrainteEtendueMin,
    ContrainteProfilDifferent,
)
from insta_sender.comportement.distributions import Dirichlet, Loi
from insta_sender.scenario.modeles import (
    Base,
    CategorielleConditionnelle,
    ModeleBase,
    ModeleProbabilite,
    Probabilite,
    Reference,
    expression,
)

LoiOuRef = Reference | Loi
"""Une loi ecrite sur place, ou un renvoi vers `distributions`."""


class ErreurRegles(ValueError):
    """Fichier de regles invalide."""


# ---------------------------------------------------------------------------
# 1. Entete
# ---------------------------------------------------------------------------


class Meta(Base):
    """Identite du jeu de regles. La version sert au suivi des modifications."""

    nom: str
    version: str
    description: str | None = None
    langue_interface: str = "en"


# ---------------------------------------------------------------------------
# 2. Creneaux, personnalite et jour de repos
# ---------------------------------------------------------------------------


class Creneau(Base):
    """Fenetre horaire nommee, en heure LOCALE DU COMPTE."""

    nom: str
    debut: str = Field(pattern=r"^\d{2}:\d{2}$")
    fin: str = Field(pattern=r"^\d{2}:\d{2}$")
    poids: float = Field(gt=0, default=1.0)


class CibleLoi(Base):
    """Le trait deplace une loi de `distributions`, de `amplitude` par unite de trait.

    Dans l'unite de la loi : des minutes pour le budget, une inclinaison des
    poids pour une categorielle. Voir `ajuster_loi`.
    """

    type: Literal["loi"]
    distribution: str
    amplitude: float


class CibleModeles(Base):
    """Le trait deplace des modeles de probabilite sur l'echelle logit.

    Un `sinon: 0.0` reste a zero : un trait ne rend jamais possible une action
    que le modele interdit.
    """

    type: Literal["modeles"]
    modeles: list[str] = Field(min_length=1)
    amplitude: float


class CibleCreneaux(Base):
    """Le trait penche le choix des creneaux : poids multiplie par exp(trait x sensibilite).

    C'est le chronotype, continu : un trait negatif tire vers le matin, un trait
    positif vers le soir, et chaque compte a le sien. `etalement` fait aussi
    glisser l'heure de depart A L'INTERIEUR de chaque creneau : un compte du soir
    demarre tard dans sa fenetre, un compte du matin tot. A zero, l'heure est
    uniforme dans le creneau.
    """

    type: Literal["creneaux"]
    sensibilites: dict[str, float]
    etalement: float = Field(ge=0, default=0.0)


class CibleVitesse(Base):
    """Le trait penche les tables de `gestes.categorie_vitesse` vers les categories rapides."""

    type: Literal["vitesse"]
    amplitude: float


class CibleBranches(Base):
    """Le trait n'agit que la ou une branche ou un enchainement declare une `sensibilite`.

    Ce sont les branches de `choix_pondere` et les activites d'un enchainement
    markovien : leur poids est multiplie par exp(trait x sensibilite).
    """

    type: Literal["branches"]


CibleTrait = Annotated[
    CibleLoi | CibleModeles | CibleCreneaux | CibleVitesse | CibleBranches,
    Field(discriminator="type"),
]


class Trait(Base):
    """Un trait de personnalite : sa loi de population et ce qu'il module.

    Le trait vaut la somme de ses chargements sur les facteurs latents, plus un
    bruit propre au compte. Tous sont sans unite, autour de zero. `borne` limite
    la valeur absolue : un trait extreme ferait d'un compte une anomalie a lui seul.
    """

    description: str | None = None
    facteurs: dict[str, float] = Field(default_factory=dict)
    ecart_type_propre: float = Field(ge=0, default=0.0)
    borne: float = Field(gt=0, default=2.5)
    cible: CibleTrait


class Humeur(Base):
    """L'etat qui relie une journee a la veille, par facteur latent.

    Chaque jour, l'humeur garde `memoire` fois celle de la veille et recoit une
    innovation. `ecart_type` est son ecart-type stationnaire, en unites de
    facteur : une humeur a 0,4 pese moins que le facteur lui-meme, a 1.
    """

    memoire: float = Field(ge=0, lt=1)
    ecart_type: float = Field(ge=0)


class Personnalite(Base):
    """Ce qui distingue un compte d'un autre, et ses journees entre elles.

    Les facteurs sont tires une fois par compte, N(0, 1) chacun. Les traits en
    derivent, correles entre eux par construction : un compte engage aime plus
    ET ouvre plus de profils. Voir `scenario/personnalite.py` pour le tirage.
    """

    facteurs: list[str] = Field(min_length=1)
    humeur: Humeur
    traits: dict[str, Trait]

    @model_validator(mode="after")
    def _facteurs_uniques(self) -> Personnalite:
        if len(set(self.facteurs)) != len(self.facteurs):
            raise ValueError(f"facteurs declares plusieurs fois : {self.facteurs}")
        return self


class Rupture(Base):
    """Le jour de repos hebdomadaire d'un compte, apres le warmup seulement.

    Tranche avec Baptiste le 2026-09-17. Le jour est tire a la creation du
    compte et ne bouge plus : une part des comptes sur le week-end, les autres un
    jour de semaine. Ce qui varie, c'est l'intensite, parfois nulle. Ce jour-la,
    et lui seul, le budget peut depasser le maximum ordinaire, de peu : GeeLark
    facture a la minute.
    """

    part_week_end: float = Field(ge=0, le=1)
    ancrage_week_end: dict[Literal["samedi", "dimanche", "les_deux"], float]
    p_par_semaine: float = Field(ge=0, le=1)
    intensite: LoiOuRef
    distribution_minutes: str
    minutes_supplementaires: float = Field(ge=0)
    minutes_max: float = Field(gt=0)
    decalages_traits: dict[str, float] = Field(default_factory=dict)
    """Decalage de chaque trait a intensite 1, par exemple vers le soir et vers la patience."""


# ---------------------------------------------------------------------------
# 3. Contraintes de variabilite
# ---------------------------------------------------------------------------


# Les classes declarees sont celles de la couche comportement, qui appliquent la
# contrainte. Les redeclarer ici dupliquait chaque champ et chaque borne.
ContrainteDecl = Annotated[
    ContrainteEtendueMin
    | ContrainteEcartMin
    | ContrainteProfilDifferent
    | ContrainteDisjonction,
    Field(discriminator="mode"),
]


class Contraintes(Base):
    """Les deux familles : dans le temps pour un compte, entre comptes du parc.

    Seule la non-repetition du budget de minutes est appliquee, par `plan_journee`.
    Le reste est declare et valide, pas applique.
    """

    non_repetition: list[ContrainteDecl] = Field(default_factory=list)
    decorrelation_flotte: list[ContrainteDecl] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# 4. Gestes et quotas
# ---------------------------------------------------------------------------


class BruitGeste(Base):
    """Perturbation appliquee a chaque trajectoire, pour ne jamais rejouer a l'identique."""

    echelle_spatiale: LoiOuRef
    echelle_temporelle: LoiOuRef
    rotation_degres: LoiOuRef


class AntiRejeu(Base):
    """Interdit de reutiliser le meme geste dans une fenetre glissante."""

    fenetre_gestes: int = Field(ge=0)
    bruit: BruitGeste


class PolitiqueGestes(Base):
    """Comment choisir un geste dans la base. Jamais quel geste, ni sa cinematique."""

    source: str
    cles_de_filtrage: list[str] = Field(min_length=1)
    nb_min_candidats: int = Field(ge=1)
    paliers_repli: list[int] = Field(default_factory=list)
    ponderation: Literal["uniforme", "recence_inverse", "frequence_observee"] = "uniforme"
    categorie_vitesse: CategorielleConditionnelle
    anti_rejeu: AntiRejeu


class Quota(Base):
    """Garde-fou sur fenetre glissante.

    Deux ajouts par rapport au prototype, tous deux exiges par le protocole client.

    La fenetre accepte les jours et les semaines, parce que "deux a trois likes de
    commentaire par semaine grand maximum" ne s'ecrit pas en heures. Elle accepte
    aussi les heures, qui se comptent a la minute pres : une note vit 24 heures,
    pas une journee calendaire.

    Le maximum peut etre tire dans une loi plutot que fixe. Un plafond toujours
    identique est un motif reconnaissable ; un plafond tire ne l'est pas.

    Une action dont le quota est atteint n'est pas emise, et le journal dit pourquoi.
    """

    fenetre: str = Field(pattern=r"^[1-9]\d*(m|h|d|w)$")
    maximum: int | LoiOuRef

    def duree_minutes(self) -> int:
        """Convertit la fenetre declaree en minutes."""
        nombre, unite = int(self.fenetre[:-1]), self.fenetre[-1]
        return nombre * {"m": 1, "h": 60, "d": 1440, "w": 10080}[unite]

    def en_jours(self) -> int | None:
        """Longueur en jours du protocole, ou None si la fenetre se compte en temps.

        "1d" et "1w" comptent des journees du compte. "24h" et "90m" comptent des
        minutes, meme a cheval sur deux jours.
        """
        nombre, unite = int(self.fenetre[:-1]), self.fenetre[-1]
        return {"d": nombre, "w": 7 * nombre}.get(unite)


# ---------------------------------------------------------------------------
# 5. Arbre de comportement
# ---------------------------------------------------------------------------


class Geste(Base):
    """Quel type de geste, et dans quelle categorie de vitesse le choisir."""

    type_geste: str
    categorie_vitesse: str | Reference | None = None


class Noeud(Base):
    """Noeud de l'arbre de comportement.

    Exactement un des champs de forme est renseigne : `action`, `sous_activite`,
    `boucle`, `choix_pondere` ou `sequence`. Les autres champs sont des
    decorateurs applicables a n'importe quelle forme.
    """

    # --- forme, exclusives ---
    action: str | None = None
    sous_activite: str | None = None
    boucle: Boucle | None = None
    choix_pondere: ChoixPondere | None = None
    sequence: list[Noeud] | None = None

    # --- decorateurs ---
    si: str | None = None
    probabilite: Probabilite | None = None
    quotas: list[str] = Field(default_factory=list)
    requiert_capacite: str | None = None
    repetitions: LoiOuRef | None = None
    duree: LoiOuRef | None = None
    duree_fraction_de: str | None = None
    variable_cumul: str | None = None
    pause_apres: LoiOuRef | None = None
    delai_depuis_precedent_min: LoiOuRef | None = None
    geste: Geste | None = None
    variable_sortie: str | None = None
    effets: dict[str, Any] = Field(default_factory=dict)
    memoriser: str | None = None
    enchainer: list[Noeud] = Field(default_factory=list)
    consomme_du_temps: bool = True
    terme_de_niche: bool = False
    """L'action tape un terme tire du vocabulaire de la niche du compte (2026-11-14) ;
    sans niche, elle part sans terme."""

    @model_validator(mode="after")
    def _une_seule_forme(self) -> Noeud:
        formes = [
            self.action,
            self.sous_activite,
            self.boucle,
            self.choix_pondere,
            self.sequence,
        ]
        if len([f for f in formes if f is not None]) != 1:
            raise ValueError(
                "un noeud doit avoir exactement une forme parmi "
                "action / sous_activite / boucle / choix_pondere / sequence"
            )
        if self.si is not None:
            expression(self.si)
        return self


class Boucle(Base):
    """Repetition dont le nombre d'iterations est tire dans une loi."""

    nb_iterations: LoiOuRef
    iteration: Noeud


class Branche(Base):
    """Une branche d'un choix pondere.

    Le poids peut etre une constante, ou un modele evalue dans le contexte. Cette
    seconde forme sert a faire DERIVER un melange au fil des jours : la part de
    reels dans le fil augmente a mesure que le compte montre qu'il en consomme.

    `sensibilites` donne prise a la personnalite : le poids est multiplie par
    exp(trait x sensibilite) pour chaque trait cite. C'est ainsi qu'un compte
    patient abandonne moins souvent un reel.
    """

    nom: str
    poids: float | Reference | ModeleProbabilite = Field(default=1.0)
    si: str | None = None
    sensibilites: dict[str, float] = Field(default_factory=dict)
    sequence: list[Noeud] = Field(default_factory=list)

    @model_validator(mode="after")
    def _garde_compilable(self) -> Branche:
        if self.si is not None:
            expression(self.si)
        return self


class ChoixPondere(Base):
    """Tirage pondere entre branches mutuellement exclusives."""

    branches: list[Branche] = Field(min_length=1)


class Activite(Base):
    """Un arbre de comportement nomme, rattache a un ecran."""

    description: str | None = None
    ecran: str
    entree: list[Noeud] = Field(default_factory=list)
    corps: Noeud | None = None
    sortie: list[Noeud] = Field(default_factory=list)


Noeud.model_rebuild()


# ---------------------------------------------------------------------------
# 6. Plan de journee
# ---------------------------------------------------------------------------


class EnchainementMarkov(Base):
    """Graphe pondere d'activites : la part markovienne du format.

    `sensibilites` donne prise a la personnalite, par activite d'arrivee : son
    poids, dans l'etat initial comme dans chaque transition, est multiplie par
    exp(trait x sensibilite). C'est ainsi qu'un compte prefere le fil aux reels.
    """

    type: Literal["markov"]
    max_activites: int = Field(ge=1)
    etat_initial: dict[str, float]
    transitions: dict[str, dict[str, float]]
    sensibilites: dict[str, dict[str, float]] = Field(default_factory=dict)


class PlanJournee(Base):
    """Etage manquant du prototype : la JOURNEE, au-dessus de la session.

    Le client demande entre quinze et vingt-cinq minutes par jour, jamais la meme
    duree, reparties en plusieurs sessions aux heures de forte frequentation.
    Le prototype ne decrivait qu'une session isolee.
    """

    description: str | None = None
    minutes_totales: LoiOuRef
    nb_sessions: LoiOuRef
    repartition: Dirichlet = Dirichlet()
    duree_minimale_session_min: float = Field(gt=0, default=3.0)
    ecart_min_entre_sessions_min: int = Field(ge=0, default=90)
    creneaux_autorises: list[str] = Field(min_length=1)
    enchainement: EnchainementMarkov


# ---------------------------------------------------------------------------
# 7. Le programme, calendrier J0 a J11
# ---------------------------------------------------------------------------


class TypePublication(StrEnum):
    """Ce que le compte publie lui-meme. Le contenu d'autrui, lui, s'appelle `contenu`.

    Liste FERMEE, tranche avec Baptiste le 2026-09-22 : c'est ce que l'executeur sait
    publier, et un nouveau type demandera de toute facon un nouveau parcours sur le
    telephone. Tout le reste d'un type, fichiers, legende, epinglage, ordre dans la
    journee, duree, se declare dans `publication.types` du fichier de regles.

    L'ordre de declaration est celui dans lequel un jour enumere ses publications.
    Une story a la une n'est pas un type : c'est une story, epinglee en plus.
    """

    POST = "post"
    STORY_MODELE = "story_modele"
    STORY_LIFESTYLE = "story_lifestyle"
    REEL = "reel"
    CARROUSEL = "carrousel"


NombrePublications = Annotated[int, Field(ge=0)]


class ContrainteTelephone(Base):
    """Regle du client : 48 h minimum entre deux creations sur le meme telephone."""

    delai_min_depuis_derniere_creation_h: int = Field(ge=0)


class JourProgramme(Base):
    """Un jour du protocole.

    `herite_de` reprend l'etat effectif d'un jour precedent, ce qui traduit
    litteralement le "exactement la meme chose que le jour precedent" du client.

    Les `actions_uniques` ne sont JAMAIS heritees : elles n'arrivent qu'une fois
    dans la vie d'un compte. Tout le reste l'est.
    """

    jour: int = Field(ge=0)
    description: str | None = None
    herite_de: int | None = None
    repos: bool = False
    plan_journee: str | None = None
    orientation: str | None = None

    capacites: list[str] | None = None
    capacites_ajoutees: list[str] = Field(default_factory=list)
    capacites_retirees: list[str] = Field(default_factory=list)

    actions_uniques: list[str] = Field(default_factory=list)
    interdits_explicites: list[str] = Field(default_factory=list)
    """Actions a ne pas faire ce jour-la. Le chargeur refuse qu'elles y soient debloquees."""

    quotas_actifs: list[str] | None = None
    quotas_actifs_ajoutes: list[str] = Field(default_factory=list)
    quotas_actifs_retires: list[str] = Field(default_factory=list)

    publications: dict[TypePublication, NombrePublications] | None = None
    """Ce que le jour publie, par type. Absolu : remplace l'heritage."""
    publications_ajoutees: dict[TypePublication, NombrePublications] = Field(
        default_factory=dict
    )
    """Delta : s'ajoute a ce que le jour herite, comme le premier reel du jour 11."""
    stories_a_la_une: dict[TypePublication, NombrePublications] = Field(default_factory=dict)
    """Combien de stories du jour epingler en plus sur le profil, par type. Jamais
    heritees, comme une action unique : une story a la une est une story publiee
    puis epinglee."""
    contrainte_telephone: ContrainteTelephone | None = None
    marque_fin_warmup: bool = False


class Maintien(Base):
    """Regime permanent, une fois le warmup termine.

    Le regime au-dela de mille abonnes, reels d'essai puis deux reels par jour,
    suppose de lire les Insights. Il est hors V1 et n'est pas declare ici.
    """

    herite_de: int
    capacites_ajoutees: list[str] = Field(default_factory=list)
    capacites_retirees: list[str] = Field(default_factory=list)
    quotas_actifs_ajoutes: list[str] = Field(default_factory=list)
    publications: dict[TypePublication, NombrePublications] | None = None
    """Ce que le compte publie chaque jour de maintien, par type. Obligatoire : le
    chargeur refuse un maintien qui ne le dit pas, `{}` declare qu'il ne publie rien."""


# ---------------------------------------------------------------------------
# 7 bis. La publication, independante du jour
# ---------------------------------------------------------------------------


class ProprietesType(Base):
    """Ce qu'est un type de publication. Section 1 bis.2 des specifications.

    Tout ce qui distingue un type vit ici, et nulle part dans le code : la
    bibliotheque y lit le nombre de fichiers et la regle de legende, le placement
    l'ordre dans la journee, le chargeur ce qu'on peut epingler.
    """

    fichiers: tuple[int, int]
    """Nombre de fichiers d'une source, minimum et maximum."""
    legende: Literal["requise", "interdite", "facultative"]
    epinglable: bool = False
    """Vrai pour ce qu'on peut epingler a la une : les stories."""
    precede: list[TypePublication] = Field(default_factory=list)
    """Types qui, le meme jour, passent toujours apres celui-ci."""
    lettre: str = Field(min_length=1, max_length=1)
    """Lettre du type dans les tableaux du demonstrateur."""
    duree_s: LoiOuRef
    """Duree d'un parcours de publication. Comptee dans le budget du jour."""

    @model_validator(mode="after")
    def _fichiers_ordonnes(self) -> ProprietesType:
        minimum, maximum = self.fichiers
        if not 1 <= minimum <= maximum <= 10:
            raise ValueError(
                f"fichiers : attendu 1 <= minimum <= maximum <= 10, lu {self.fichiers}"
            )
        return self


class PlacementPublications(Base):
    """Ou tombent les publications dans la journee. Section 1 bis.3 des specifications.

    Chaque publication tire sa session, poids proportionnel a la duree de la
    session, multiplie par `penalite_meme_session` pour chaque publication que la
    session porte deja. Elle part apres `consommation_avant_min` de consommation,
    depuis le debut de la session ou l'element precedent, et en laisse au moins
    `consommation_apres_min` avant la fin de la session. Client, 2026-09-22 :
    scroller deux a quatre minutes avant, une a trois apres.

    Publier passe avant la duree de la session, tranche le 2026-09-22 : si aucun
    tirage ne tient, la session est allongee, de `allongement_max_min` au plus, et
    les minutes ajoutees sont comptees a part dans l'estimation du cout.
    """

    penalite_meme_session: float = Field(ge=0, le=1)
    consommation_avant_min: LoiOuRef
    consommation_apres_min: LoiOuRef
    repartition_differente_de_la_veille: bool = True
    allongement_max_min: float = Field(ge=0)
    tentatives: int = Field(ge=1, default=40)


class ConsultationStats(Base):
    """Aller voir, dans la session suivante, les chiffres de ce qu'on a publie.

    Client, 2026-09-22 : verifier les stats du precedent post, pour la remontee
    d'information. Une seule visite du profil par session, qui passe sur chaque
    publication en attente.
    """

    types: list[TypePublication]
    ouverture_profil_s: LoiOuRef
    par_publication_s: LoiOuRef
    consommation_avant_min: LoiOuRef
    consommation_apres_min: LoiOuRef
    delai_max_story_h: float = Field(gt=0)
    """Au-dela, les vues d'une story ne se lisent plus : la consultation la saute."""


class SourcesPublication(Base):
    """Reutilisation des sources entre comptes. Section 1 bis.4 des specifications."""

    ecart_min_jours_entre_comptes_du_modele: int = Field(ge=1)
    """1 : jamais la meme source le meme jour sur deux comptes du meme modele."""


class Publication(Base):
    """Ce qui, dans la publication, ne depend pas du jour."""

    types: dict[TypePublication, ProprietesType]
    placement: PlacementPublications
    sources: SourcesPublication
    duree_epinglage_s: LoiOuRef
    """Temps ajoute a une story pour l'epingler a la une."""
    consultation_stats: ConsultationStats | None = None


class ActionsUniques(Base):
    """Les actions uniques du programme : quand et combien de temps. Decide le 2026-11-30.

    Une action unique (pseudo, nom d'utilisateur, passage en compte professionnel, bio)
    arrive une fois dans la vie d'un compte. Baptiste, le 2026-11-30 : tiree au hasard
    parmi les sessions du jour, jamais au tout debut ni a la toute fin d'une session ;
    ratee, elle est retentee le lendemain, et journalisee.
    """

    hors_outil: list[str] = Field(default_factory=list)
    """Faites hors de l'outil : `enregistrer_compte`, un compte du depot existant deja.
    Notees faites a la creation de son etat, jamais emises."""
    duree_s: dict[str, LoiOuRef] = Field(default_factory=dict)
    """Duree du parcours de chaque action emise. Comptee dans le temps de la session."""
    consommation_avant_min: LoiOuRef
    """Consommation au moins, depuis le debut de la session ou l'element precedent."""
    consommation_apres_min: LoiOuRef
    """Consommation au moins, apres elle, avant la fin de la session."""


class Facturation(Base):
    """Ce que coute un iPhone loue au mois. Sert a l'estimation, pas au comportement.

    Revise le 2026-11-10 pour ALI Remote (decision Q1). L'iPhone est loue au mois,
    a un prix qui depend de la taille de la flotte ; tout ce qu'on lui demande se
    paie en credits, une seule monnaie : une action 2, une capture 10, une minute
    de flux 20, un fichier envoye 50, une requete 1. Chaque iPhone inclut 6 000
    credits par jour, l'agence 2 500 de plus, partages ; au-dela, 0,45 $ les mille.
    Chiffres dans `documentation/plateforme_aliremote.md`. Les poids doivent rester
    ceux de `transport/profils.py` (`MODELE_COUT_ALIREMOTE`) : un test y veille.
    """

    prix_iphone_mois_par_palier: dict[int, float] = Field(min_length=1)
    """Prix d'un iPhone par mois selon la flotte : {1: 49, 10: 45, 30: 40, 100: 35}."""
    remise_annuelle: float = Field(ge=0, le=1, default=0.0)
    """Remise avec engagement annuel, sur le prix du palier ; a confirmer chez ALI."""
    taille_flotte: int = Field(ge=1, default=1)
    """Nombre d'iPhones loues : choisit le palier et partage les credits de l'agence."""
    connectivite_iphone_mois_usd: float = Field(ge=0, default=0.0)
    """Par iPhone : 0 avec ALI Wi-Fi inclus, environ 11 $ une SIM par periode."""
    sortie_wifi_mois_usd: float = Field(ge=0, default=0.0)
    """Un routeur Proxy Wi-Fi par pays, 90 $ par periode, partage entre plusieurs iPhones."""
    iphones_par_sortie_wifi: int = Field(ge=1, default=20)
    comptes_par_iphone: int = Field(ge=1, default=1)
    """Un compte par identite materielle, sauf decision contraire."""
    jours_par_mois: float = Field(gt=0, default=30.0)
    """30 pour un mois ; 28 si la periode de facturation ALI est bien de 28 jours."""
    credits_inclus_par_iphone: int = Field(ge=0, default=6_000)
    """Par jour et par iPhone, remis a zero a minuit UTC."""
    credits_inclus_par_agence: int = Field(ge=0, default=2_500)
    """Par jour pour toute l'agence, partages entre les iPhones de la flotte."""
    credits_par_requete: int = Field(ge=0, default=1)
    credits_par_action: int = Field(ge=0, default=2)
    credits_par_capture: int = Field(ge=0, default=10)
    credits_par_minute_flux: int = Field(ge=0, default=20)
    credits_par_envoi: int = Field(ge=0, default=50)
    """Un fichier envoye au telephone : une photo, une video, chaque piece d'un carrousel."""
    prix_mille_credits_usd: float = Field(ge=0, default=0.45)
    """Au-dela des credits inclus : 27 $ les 60 000."""
    perception: Literal["flux", "capture"] = "flux"
    """Comment le logiciel voit l'ecran : un flux ouvert pendant chaque session, paye a la
    minute entamee, ou une capture apres chaque action, sans flux."""

    @model_validator(mode="after")
    def _palier_de_depart(self) -> Facturation:
        if 1 not in self.prix_iphone_mois_par_palier:
            raise ValueError(
                "prix_iphone_mois_par_palier doit donner le prix a partir de 1 iPhone"
            )
        return self

    @property
    def prix_iphone_mois_usd(self) -> float:
        """Le prix du palier le plus haut que la flotte atteint."""
        seuil = max(s for s in self.prix_iphone_mois_par_palier if s <= self.taille_flotte)
        return self.prix_iphone_mois_par_palier[seuil]

    @property
    def prix_iphone_mois_remise_usd(self) -> float:
        """Le prix d'un iPhone, remise annuelle appliquee."""
        return self.prix_iphone_mois_usd * (1 - self.remise_annuelle)

    @property
    def loyer_iphone_mois_usd(self) -> float:
        """Par mois et par iPhone : prix remise, connectivite, part de sortie Wi-Fi."""
        return (
            self.prix_iphone_mois_remise_usd
            + self.connectivite_iphone_mois_usd
            + self.sortie_wifi_mois_usd / self.iphones_par_sortie_wifi
        )

    @property
    def prix_jour_par_compte_usd(self) -> float:
        """La part de loyer d'un compte pour une journee, qu'il ait tourne ou non."""
        return self.loyer_iphone_mois_usd / self.comptes_par_iphone / self.jours_par_mois

    @property
    def credits_inclus_par_compte(self) -> float:
        """La part d'un compte dans les credits inclus du jour : son iPhone et l'agence."""
        par_iphone = self.credits_inclus_par_iphone + (
            self.credits_inclus_par_agence / self.taille_flotte
        )
        return par_iphone / self.comptes_par_iphone


# ---------------------------------------------------------------------------
# 8. Profils et variantes
# ---------------------------------------------------------------------------


class Profil(Base):
    """Surcharge nommee du jeu de regles, par chemins pointes."""

    description: str | None = None
    herite_de: str | None = None
    surcharges: dict[str, Any] = Field(default_factory=dict)


class BrasVariante(Base):
    """Un bras d'un test A/B.

    Declare pour les versions suivantes : rien ne le tire encore a l'ouverture de
    session. `charger_regles(variante=...)` applique un bras nomme.
    """

    nom: str
    poids: float = Field(ge=0)
    surcharges: dict[str, Any] = Field(default_factory=dict)


class Variantes(Base):
    """Declaration des bras A/B. Desactivee par defaut."""

    actives: bool = False
    bras: list[BrasVariante] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# 9. La racine
# ---------------------------------------------------------------------------


class ReglesWarmup(Base):
    """Le fichier de regles complet."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    version_schema: Literal["2.0"]
    meta: Meta
    interdictions: list[str] = Field(default_factory=list)
    creneaux_horaires: list[Creneau] = Field(min_length=1)
    personnalite: Personnalite
    rupture: Rupture | None = None
    distributions: dict[str, Loi]
    modeles_probabilite: dict[str, ModeleProbabilite]
    contraintes: Contraintes = Contraintes()
    gestes: PolitiqueGestes
    quotas: dict[str, Quota]
    activites: dict[str, Activite]
    plans_journee: dict[str, PlanJournee]
    programme: list[JourProgramme] = Field(min_length=1)
    maintien: Maintien | None = None
    publication: Publication | None = None
    actions_uniques: ActionsUniques | None = None
    """Sans cette section, les actions uniques du programme ne sont jamais emises."""
    facturation: Facturation | None = None
    profils: dict[str, Profil] = Field(default_factory=dict)
    variantes: Variantes = Variantes()


# ---------------------------------------------------------------------------
# 10. Resolution des renvois
# ---------------------------------------------------------------------------


def resoudre_loi(regles: ReglesWarmup, valeur: LoiOuRef) -> Loi:
    """Resout une loi ecrite sur place, ou un renvoi vers `distributions`."""
    if isinstance(valeur, Reference):
        return regles.distributions[valeur.ref.partition(".")[2]]
    return valeur


def resoudre_modele(regles: ReglesWarmup, renvoi: Reference) -> ModeleBase:
    """Resout un renvoi vers `modeles_probabilite`."""
    return regles.modeles_probabilite[renvoi.ref.partition(".")[2]]


def types_epinglables(regles: ReglesWarmup) -> frozenset[TypePublication]:
    """Les types qu'on peut epingler a la une, selon le fichier de regles."""
    if regles.publication is None:
        return frozenset()
    return frozenset(t for t, p in regles.publication.types.items() if p.epinglable)
