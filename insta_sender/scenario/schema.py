"""Schema pydantic du fichier de regles.

Porte depuis le prototype, debarrasse des lois qui font doublon avec
`insta_sender.comportement.distributions`, et etendu aux cinq sections
qu'exige le protocole client :

    interdictions   liste noire absolue qu'aucune probabilite ne peut lever
    contraintes     non-repetition dans le temps, decorrelation entre comptes
    plans_journee   budget quotidien de minutes decoupe en 2 a 4 sessions
    programme       le calendrier J0 a J11, avec heritage entre jours
    maintien        le regime permanent apres la fin du warmup

PRINCIPE : le fichier ne contient ni pixel, ni milliseconde de geste, ni code.
Uniquement des lois, des probabilites, des enchainements et un calendrier.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import ConfigDict, Field, model_validator

from insta_sender.comportement.contraintes import (
    ContrainteDisjonction,
    ContrainteEcartMin,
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
# 2. Creneaux et chronotypes
# ---------------------------------------------------------------------------


class Creneau(Base):
    """Fenetre horaire nommee, en heure LOCALE DU COMPTE."""

    nom: str
    debut: str = Field(pattern=r"^\d{2}:\d{2}$")
    fin: str = Field(pattern=r"^\d{2}:\d{2}$")
    poids: float = Field(gt=0, default=1.0)


class Chronotype(Base):
    """Personnalite horaire d'un compte : a quels moments de la journee il est actif."""

    description: str | None = None
    poids_creneaux: dict[str, float]


# ---------------------------------------------------------------------------
# 3. Contraintes de variabilite
# ---------------------------------------------------------------------------


# Les classes declarees sont celles de la couche comportement, qui appliquent la
# contrainte. Les redeclarer ici dupliquait chaque champ et chaque borne.
ContrainteDecl = Annotated[
    ContrainteEcartMin | ContrainteProfilDifferent | ContrainteDisjonction,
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
    """

    nom: str
    poids: float | Reference | ModeleProbabilite = Field(default=1.0)
    si: str | None = None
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
    """Graphe pondere d'activites : la part markovienne du format."""

    type: Literal["markov"]
    max_activites: int = Field(ge=1)
    etat_initial: dict[str, float]
    transitions: dict[str, dict[str, float]]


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

    publications: list[str] = Field(default_factory=list)
    contrainte_telephone: ContrainteTelephone | None = None
    marque_fin_warmup: bool = False


class Maintien(Base):
    """Regime permanent, une fois le warmup termine."""

    herite_de: int
    capacites_ajoutees: list[str] = Field(default_factory=list)
    capacites_retirees: list[str] = Field(default_factory=list)
    quotas_actifs_ajoutes: list[str] = Field(default_factory=list)
    publications_par_jour: dict[str, list[str]] = Field(default_factory=dict)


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
    chronotypes: dict[str, Chronotype]
    distributions: dict[str, Loi]
    modeles_probabilite: dict[str, ModeleProbabilite]
    contraintes: Contraintes = Contraintes()
    gestes: PolitiqueGestes
    quotas: dict[str, Quota]
    activites: dict[str, Activite]
    plans_journee: dict[str, PlanJournee]
    programme: list[JourProgramme] = Field(min_length=1)
    maintien: Maintien | None = None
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
