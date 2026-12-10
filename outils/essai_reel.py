"""Essai reel : une courte session de Reels sur un vrai telephone, captures et journal.

    uv run python outils/essai_reel.py --appareil ph_7868eba358664b45ba99
    uv run python outils/essai_reel.py --appareil ph_7868eba358664b45ba99 --reels 8 --aimer 2
    uv run python outils/essai_reel.py --rejeu
    uv run python outils/essai_reel.py --appareil ph_7868eba358664b45ba99 --moteur --minutes 4
    uv run python outils/essai_reel.py --rejeu --moteur

**Mode `--moteur`** : le vrai moteur de session decide, `ExecutantReel` joue. Les
regles sont celles du fichier, au jour `--jour` du protocole, sauf l'enchainement du
plan de journee, reduit a l'onglet Reels (`parcourir_reels`) : c'est tout ce que
l'executant sait jouer aujourd'hui. Ce qu'il ne joue pas encore (ouvrir le profil,
enregistrer...) rend `echouee` sans capture ni geste ; une entree ratee coupe son
activite. `--aimer` reste un plafond de l'essai, au-dessus des quotas du moteur.
Laisser Instagram ouvert sur un onglet, accueil ou Reels : sans barre d'onglets a
l'ecran, rien n'est joue. Le `journal.json` porte aussi le journal du moteur, avec
ce qu'il a decide de ne pas faire et pourquoi.

**Mode scripte**, par defaut. Laisser Instagram ouvert sur l'onglet Reels avant de
lancer : le script prend une capture et s'arrete sans aucun geste si l'ecran n'est
pas celui des Reels. Puis,
pour chaque reel, il le regarde de 4 a 10 s, l'aime s'il fait partie des reels
tires pour un like (au plus `--aimer`), et passe au suivant, sauf au dernier. Tout
passe par `ExecutantReel`, qui verifie chaque geste a l'image et ne touche jamais
un coeur deja rouge. La session s'arrete a la premiere interruption (quelqu'un a
pris la main, ecran inattendu) et quand le plafond de credits est atteint.

Chaque capture est enregistree en JPEG dans `--dossier`, sous `captures/`, hors
depot (elle montre des comptes tiers), avec un `journal.json` des etapes, de leurs
issues et des credits consommes. `--rejeu` joue la meme session a blanc, sur un
telephone de rejeu qui dessine ses ecrans, sans reseau et sans attendre.

Hors de la ligne de commande `insta` : c'est un essai, pas une operation du produit.
"""

from __future__ import annotations

import argparse
import io
import json
import random
import sys
import time
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from ruamel.yaml import YAML

from insta_sender.action.executant import (
    DemandeAction,
    IssueAction,
    NatureInterruption,
    ResultatAction,
    SessionInterrompue,
)
from insta_sender.action.reel import ExecutantReel, Permissions
from insta_sender.comportement.aleatoire import Aleatoire
from insta_sender.configuration.journalisation import configurer_journal
from insta_sender.configuration.parametres import charger_parametres
from insta_sender.geste.configuration_humaine import charger_config_gestes
from insta_sender.geste.humain import MainHumaine, StyleMoteur, tirer_style
from insta_sender.interface.appareils import plateforme_depuis
from insta_sender.perception.ecran_reels import CATALOGUE_REELS_750X1334, lire_ecran_reels
from insta_sender.scenario.chargeur import charger_regles, regles_depuis_donnees
from insta_sender.scenario.niches import RechercheNiche, charger_niches
from insta_sender.scenario.plan_journee import SessionPlanifiee
from insta_sender.scenario.programme import (
    JourEffectif,
    jour_effectif,
    resoudre_maintien,
    resoudre_programme,
)
from insta_sender.scenario.schema import ReglesWarmup
from insta_sender.session.fil import Evenement, Issue
from insta_sender.session.moteur import MoteurSession
from insta_sender.session.perception_simulee import PerceptionSimulee
from insta_sender.session.quotas import CompteurQuotas
from insta_sender.transport.appareil import Appareil, Plateforme, session_appareil
from insta_sender.transport.capacites import CapacitesAppareil
from insta_sender.transport.consommation import Consommation, ConsommationAgence
from insta_sender.transport.erreurs import ErreurPlateforme, ForfaitEpuise
from insta_sender.transport.modeles import (
    Accuse,
    Balayage,
    Capture,
    Controle,
    EtatAppareil,
    MediaEnvoye,
    MediaSurAppareil,
    Primitive,
    Tap,
)
from insta_sender.transport.profils import CAPACITES_ALIREMOTE, MODELE_COUT_ALIREMOTE
from insta_sender.transport.rejeu import AppareilRejeu

RACINE = Path(__file__).resolve().parent.parent
REGLES = RACINE / "regles" / "warmup_client.yaml"
ACTIVITE_REELS = "parcourir_reels"
"""La seule activite que le mode `--moteur` laisse au plan de journee."""
PROVOCATIONS = {
    "profil": "p_visiter_profil",
    "retour": "p_retour_arriere",
    "stories": "p_regarder_stories_a_la_une",
    "posts": "p_regarder_posts_recents",
    "abonnements": "p_consulter_abonnements",
    # La note musicale (2026-11-16) : jouee jusqu'a « Share », puis abandonnee, car
    # l'essai ne permet jamais le partage.
    "note": "p_publier_note",
}
"""Ce que `--provoquer` peut forcer, et le modele de probabilite qu'il remplace."""
PROBABILITE_PROVOQUEE = 0.35
"""La probabilite d'un chemin provoque : assez pour le voir en quelques minutes."""
MINUTE_REJEU = 12 * 60.0
"""L'heure de la session a blanc, fixe pour qu'une graine rejoue la meme session."""
RESERVE_CREDITS = 80.0
"""Ce que le moteur laisse sous le plafond : de quoi fermer une story, quitter une liste
et un profil, et le verifier, quand la session s'arrete."""
COUT_CAPTURE, COUT_ACTION = 10.0, 2.0
"""Le bareme d'ALI : une capture, une action (documentation/plateforme_aliremote.md)."""

ETIQUETTE = "essai_reel"
"""Le nom sous lequel la session est declaree, lisible par l'equipe au tableau de bord."""
VISIONNAGE_S = (4.0, 10.0)
"""Bornes du temps passe sur un reel, tire uniformement."""


# ---------------------------------------------------------------------------
# Un appareil qui garde chaque capture
# ---------------------------------------------------------------------------


class AppareilEnregistre:
    """Un `Appareil` qui en enveloppe un autre et enregistre chaque capture en JPEG."""

    def __init__(self, appareil: Appareil, dossier: Path, budget: float | None = None) -> None:
        self._appareil = appareil
        self.dossier = dossier
        self.budget = budget
        """Credits que la session peut depenser, au bareme d'ALI ; None, sans limite."""
        self.depense = 0.0
        self.etape = "initiale"
        """Le nom de l'etape en cours, repris dans le nom des fichiers."""
        self.fichiers: list[str] = []

    @property
    def identifiant(self) -> str:
        """L'identifiant de l'appareil enveloppe."""
        return self._appareil.identifiant

    @property
    def capacites(self) -> CapacitesAppareil:
        """Les capacites de l'appareil enveloppe."""
        return self._appareil.capacites

    def etat(self) -> EtatAppareil:
        """L'etat de l'appareil enveloppe."""
        return self._appareil.etat()

    def ouvrir(self, etiquette: str) -> None:
        """Ouvre l'appareil enveloppe."""
        self._appareil.ouvrir(etiquette)

    def fermer(self) -> None:
        """Ferme l'appareil enveloppe."""
        self._appareil.fermer()

    def capture(self) -> Capture:
        """Une capture, enregistree en JPEG sous `<rang>_<etape>.jpg`."""
        self._garder(COUT_CAPTURE)
        capture = self._appareil.capture()
        nom = f"{len(self.fichiers) + 1:03d}_{self.etape}.jpg"
        self.dossier.mkdir(parents=True, exist_ok=True)
        (self.dossier / nom).write_bytes(_en_jpeg(capture.donnees))
        self.fichiers.append(nom)
        return capture

    def executer(self, primitive: Primitive) -> Accuse:
        """Joue la primitive sur l'appareil enveloppe."""
        self._garder(COUT_ACTION)
        return self._appareil.executer(primitive)

    def _garder(self, cout: float) -> None:
        """Refuse ce qui depasserait le budget : la reserve reste pour la remise en ordre."""
        if self.budget is not None and self.depense + cout > self.budget:
            raise ForfaitEpuise(
                f"budget du moteur de {self.budget:g} credits atteint ; la reserve est "
                "gardee pour ramener le telephone sur les Reels"
            )
        self.depense += cout

    def envoyer_media(self, chemin: Path) -> MediaEnvoye:
        """Refuse : un essai de Reels n'envoie aucun fichier au telephone."""
        raise NotImplementedError("l'essai des Reels n'envoie aucun media")

    def retirer_media(self, reference: str) -> None:
        """Refuse : l'essai n'a rien depose, il n'a rien a retirer."""
        raise NotImplementedError("l'essai des Reels ne retire aucun media")

    def lister_medias(self) -> list[MediaSurAppareil]:
        """Aucun : l'essai ne depose rien."""
        return []

    def flux(self) -> None:
        """Aucun flux : l'essai se contente de captures, 10 credits piece chez ALI."""

    def pointeur_temps_reel(self) -> None:
        """Aucun canal temps reel : les gestes passent par `executer`."""

    def consommation(self) -> Consommation:
        """La consommation de l'appareil enveloppe."""
        return self._appareil.consommation()

    def consommation_agence(self) -> ConsommationAgence | None:
        """Celle de l'agence, selon l'appareil enveloppe."""
        return self._appareil.consommation_agence()


def _en_jpeg(donnees: bytes) -> bytes:
    """Les octets tels quels s'ils sont deja du JPEG, sinon reconvertis par Pillow."""
    if donnees.startswith(b"\xff\xd8"):
        return donnees
    from PIL import Image

    sortie = io.BytesIO()
    Image.open(io.BytesIO(donnees)).convert("RGB").save(sortie, format="JPEG", quality=90)
    return sortie.getvalue()


# ---------------------------------------------------------------------------
# Le telephone de rejeu : des ecrans de Reels dessines
# ---------------------------------------------------------------------------


def peindre_reels(appareil: AppareilRejeu) -> bytes:
    """Un ecran des Reels dessine d'apres les gestes recus.

    Le reel courant est le nombre de balayages joues ; son coeur est rouge si un tap
    dans la cible du coeur a ete joue depuis le dernier balayage. Un tap sur l'onglet
    Reels ne change rien : on y est deja. L'auteur, des barres blanches, change d'un reel a
    l'autre, comme le pseudo et la legende sur un vrai telephone.
    """
    from PIL import Image, ImageDraw

    catalogue = CATALOGUE_REELS_750X1334
    reel, aimes = 0, set()
    for primitive in appareil.primitives:
        if isinstance(primitive, Balayage):
            # Vers le haut, le reel suivant ; vers le bas, celui d'avant, meme auteur.
            reel += 1 if primitive.y2 < primitive.y1 else -1
        elif isinstance(primitive, Tap) and catalogue.cible_coeur.contient(
            primitive.x, primitive.y
        ):
            aimes.add(reel)
    aime = reel in aimes
    image = Image.new("RGB", (catalogue.largeur, catalogue.hauteur), (120, 110, 100))
    dessin = ImageDraw.Draw(image)
    dessin.rectangle((0, 1240, catalogue.largeur, catalogue.hauteur), fill=(20, 20, 22))
    # Les cinq icones d'onglet : une barre sans icones n'est pas une barre.
    for x in catalogue.icones_barre:
        dessin.rectangle((x - 18, 1268, x + 18, 1304), fill=(250, 250, 250))
    # La colonne de droite, a sa place de reference : la perception y retrouve le coeur.
    colonne = catalogue.colonne
    milieu = (colonne.x0 + colonne.x1) // 2
    for rang, blancs in enumerate(colonne.profil):
        if blancs:
            gauche, y = milieu - blancs // 2, colonne.y0 + rang
            dessin.rectangle((gauche, y, gauche + blancs - 1, y), fill=(255, 255, 255))
    zone = catalogue.coeur
    if aime:
        dessin.rectangle((zone.x0, zone.y0, zone.x1, zone.y1), fill=(252, 54, 87))
    else:
        dessin.rectangle((zone.x0, zone.y0, zone.x1, zone.y1), outline=(255, 255, 255), width=3)
    hauteurs = random.Random(reel)
    for rang in range(16):
        x = 40 + rang * 24
        dessin.rectangle(
            (x, 1075, x + 14, 1075 + hauteurs.randint(10, 110)), fill=(255, 255, 255)
        )
    sortie = io.BytesIO()
    image.save(sortie, format="JPEG", quality=90)
    return sortie.getvalue()


@dataclass
class HorlogeVirtuelle:
    """Le temps du rejeu : il avance quand on attend, sans jamais dormir."""

    maintenant: float = 0.0

    def __call__(self) -> float:
        """L'instant courant, en secondes."""
        return self.maintenant

    def attendre(self, secondes: float) -> None:
        """Fait avancer le temps de `secondes`, aussitot."""
        self.maintenant += max(0.0, secondes)


# ---------------------------------------------------------------------------
# La session
# ---------------------------------------------------------------------------


@dataclass
class Etape:
    """Une action demandee et ce qu'il en est advenu."""

    rang: int
    reel: int
    action: str
    duree_prevue_s: float
    issue: str
    raison: str
    duree_s: float
    captures: list[str] = field(default_factory=list)
    geste: str = ""
    """La primitive envoyee au telephone, vide pour une attente ou un refus."""


@dataclass
class Session:
    """Ce que la session a fait, et pourquoi elle s'est arretee."""

    etapes: list[Etape] = field(default_factory=list)
    likes: int = 0
    arret: str | None = None


def derouler(
    appareil: AppareilEnregistre,
    executant: ExecutantReel,
    reels: int,
    aimer: int,
    hasard: random.Random,
) -> Session:
    """Regarde `reels` reels, en aime au plus `aimer`, et s'arrete a la premiere interruption.

    L'appareil doit etre ouvert ; rien n'est joue si l'ecran initial n'est pas les Reels.
    """
    session = Session()
    appareil.etape = "initiale"
    try:
        ecran = lire_ecran_reels(appareil.capture(), CATALOGUE_REELS_750X1334)
    except (ErreurPlateforme, ValueError) as erreur:
        session.arret = f"capture initiale impossible : {erreur}"
        return session
    if not ecran.est_reels:
        session.arret = (
            "l'ecran n'est pas celui des Reels : aucun geste joue. Laisser Instagram "
            "ouvert sur l'onglet Reels, puis relancer."
        )
        return session

    a_aimer = set(hasard.sample(range(reels), min(aimer, reels)))
    for reel in range(reels):
        demandes = [DemandeAction("regarder_reel", round(hasard.uniform(*VISIONNAGE_S), 2))]
        if reel in a_aimer:
            demandes.append(DemandeAction("aimer_contenu", 0.0, "tap"))
        if reel < reels - 1:
            demandes.append(DemandeAction("scroller_reel_suivant", 0.0, "swipe_vertical_haut"))
        for demande in demandes:
            if demande.nom == "aimer_contenu" and session.likes >= aimer:
                continue
            rang = len(session.etapes) + 1
            appareil.etape = f"r{reel + 1:02d}_{demande.nom}"
            deja = len(appareil.fichiers)
            try:
                resultat = executant.executer(demande)
            except SessionInterrompue as interruption:
                session.etapes.append(
                    _etape(
                        rang,
                        reel,
                        demande,
                        None,
                        str(interruption),
                        appareil,
                        deja,
                        executant.dernier_geste,
                    )
                )
                session.arret = f"session interrompue : {interruption}"
                return session
            session.etapes.append(
                _etape(
                    rang, reel, demande, resultat, "", appareil, deja, executant.dernier_geste
                )
            )
            if demande.nom == "aimer_contenu" and resultat.issue is not IssueAction.ECHOUEE:
                session.likes += 1
            if resultat.raison == "plateforme.forfait_epuise":
                session.arret = "plafond de credits de la session atteint"
                return session
    return session


def _etape(
    rang: int,
    reel: int,
    demande: DemandeAction,
    resultat: ResultatAction | None,
    interruption: str,
    appareil: AppareilEnregistre,
    deja: int,
    geste: Primitive | None = None,
) -> Etape:
    return Etape(
        rang=rang,
        reel=reel + 1,
        action=demande.nom,
        duree_prevue_s=demande.duree_prevue_s,
        issue="interrompue" if resultat is None else resultat.issue.value,
        raison=interruption if resultat is None else resultat.raison,
        duree_s=0.0 if resultat is None else round(resultat.duree_s, 3),
        captures=appareil.fichiers[deja:],
        geste="" if geste is None else repr(geste),
    )


def main_du_compte(graine: int) -> MainHumaine:
    """La main humaine d'un compte : son style tire depuis la graine, une session ouverte."""
    config = charger_config_gestes()
    alea = Aleatoire(graine).derive("geste")
    catalogue = CATALOGUE_REELS_750X1334
    main = MainHumaine(
        config,
        tirer_style(config, alea),
        alea,
        catalogue.largeur,
        catalogue.hauteur,
        catalogue.px_par_mm,
    )
    main.nouvelle_session()
    return main


def _style_lisible(style: StyleMoteur) -> dict[str, Any]:
    """Le style du compte pour le journal, arrondi a ce qui se lit."""

    def arrondi(valeur: Any) -> Any:
        if isinstance(valeur, float):
            return round(valeur, 3)
        if isinstance(valeur, tuple):
            return [arrondi(v) for v in valeur]
        return valeur

    return {cle: arrondi(valeur) for cle, valeur in asdict(style).items()}


# ---------------------------------------------------------------------------
# Le vrai moteur aux commandes
# ---------------------------------------------------------------------------


def regles_reels_seuls(
    chemin: Path,
    numero: int,
    provoquer: Sequence[str] = (),
    probabilite: float = PROBABILITE_PROVOQUEE,
    activite: str = ACTIVITE_REELS,
) -> tuple[ReglesWarmup, JourEffectif]:
    """Les regles du fichier au jour `numero`, l'enchainement du plan reduit a `activite`.

    `activite` vaut `parcourir_reels` par defaut, ou `parcourir_fil` pour exercer le
    fil d'accueil seul (chantier F, 2026-11-13).

    Seul l'enchainement change : les arbres, les quotas, les capacites et les lois
    sont ceux du fichier. Une session y enchaine `parcourir_reels`, qui retape
    l'onglet a chaque tour, comme le fait un humain. `provoquer` remplace, pour
    l'essai seulement, la probabilite de visiter un profil (`profil`) ou de remonter
    au reel precedent (`retour`) par la constante `probabilite`, pour que quelques
    minutes suffisent a exercer ces chemins ; 1,0 les force a chaque occasion. Leurs
    gardes et capacites restent celles du fichier.

    Raises:
        ValueError: si le jour demande est un jour de repos.
    """
    regles = charger_regles(chemin)
    plan = _jour(regles, numero).plan_journee
    if plan is None:
        raise ValueError(f"jour {numero} : jour de repos, aucune session a derouler")
    donnees = YAML(typ="rt").load(chemin.read_text(encoding="utf-8"))
    enchainement = donnees["plans_journee"][plan]["enchainement"]
    enchainement["etat_initial"] = {activite: 1.0}
    enchainement["transitions"] = {activite: {activite: 1.0}}
    sensibilites = enchainement.get("sensibilites") or {}
    for nom in [nom for nom in sensibilites if nom != activite]:
        del sensibilites[nom]
    for chemin_provoque in provoquer:
        modele = PROVOCATIONS[chemin_provoque]
        donnees["modeles_probabilite"][modele] = {
            "type": "constante",
            "valeur": probabilite,
        }
    reduites = regles_depuis_donnees(donnees)
    return reduites, _jour(reduites, numero)


def _jour(regles: ReglesWarmup, numero: int) -> JourEffectif:
    resolus = resoudre_programme(regles)
    maintien = resoudre_maintien(resolus, regles.maintien) if regles.maintien else None
    return jour_effectif(resolus, maintien, numero)


def _creneau(regles: ReglesWarmup, plan: str, minute: float) -> str:
    """Le creneau autorise qui contient `minute`, sinon le premier autorise."""
    autorises = regles.plans_journee[plan].creneaux_autorises
    for creneau in regles.creneaux_horaires:
        debut = int(creneau.debut[:2]) * 60 + int(creneau.debut[3:])
        fin = int(creneau.fin[:2]) * 60 + int(creneau.fin[3:])
        if creneau.nom in autorises and debut <= minute < fin:
            return creneau.nom
    return autorises[0]


class ExecutantEssai:
    """Enveloppe `ExecutantReel` : nomme les captures, plafonne les likes, note les etapes.

    Le plafond de likes est celui de l'essai, pas celui du moteur : un like refuse
    rend `echouee` sans capture ni geste, comme une action non supportee. Le plafond
    de credits de la plateforme atteint, la session s'arrete.
    """

    def __init__(
        self,
        executant: ExecutantReel,
        appareil: AppareilEnregistre,
        aimer: int,
        session: Session,
    ) -> None:
        self._executant = executant
        self._appareil = appareil
        self._aimer = aimer
        self._session = session
        self._reel = 0

    def executer(self, demande: DemandeAction) -> ResultatAction:
        """Joue l'action par l'executant reel, et la note comme une etape de l'essai."""
        rang = len(self._session.etapes) + 1
        deja = len(self._appareil.fichiers)
        if demande.nom == "aimer_contenu" and self._session.likes >= self._aimer:
            refus = ResultatAction(IssueAction.ECHOUEE, 0.0, "plafond de l'essai")
            self._noter(rang, demande, refus, "", deja, joue=False)
            return refus
        self._appareil.etape = f"r{self._reel + 1:02d}_{demande.nom}"
        try:
            resultat = self._executant.executer(demande)
        except SessionInterrompue as interruption:
            self._noter(rang, demande, None, str(interruption), deja)
            raise
        self._noter(rang, demande, resultat, "", deja)
        if demande.nom == "aimer_contenu" and resultat.issue is not IssueAction.ECHOUEE:
            self._session.likes += 1
        if demande.nom == "scroller_reel_suivant" and resultat.issue is IssueAction.FAITE:
            self._reel += 1
        if resultat.raison == "plateforme.forfait_epuise":
            raise SessionInterrompue(
                "plafond de credits de la session atteint", nature=NatureInterruption.LIMITE
            )
        return resultat

    def attendre(self, secondes: float) -> float:
        """Laisse passer ce temps, par l'executant reel."""
        return self._executant.attendre(secondes)

    def _noter(
        self,
        rang: int,
        demande: DemandeAction,
        resultat: ResultatAction | None,
        interruption: str,
        deja: int,
        joue: bool = True,
    ) -> None:
        # Un like refuse par l'essai n'a pas atteint l'executant : aucun geste.
        geste = self._executant.dernier_geste if joue else None
        etape = _etape(
            rang, self._reel, demande, resultat, interruption, self._appareil, deja, geste
        )
        self._session.etapes.append(etape)


def derouler_moteur(
    appareil: AppareilEnregistre,
    executant: ExecutantReel,
    regles: ReglesWarmup,
    jour: JourEffectif,
    minutes: float,
    aimer: int,
    graine: int,
    debut_minute: float,
    recherche: RechercheNiche | None = None,
) -> tuple[Session, list[Evenement]]:
    """Une session du moteur, de `minutes` minutes, jouee par l'executant reel.

    `recherche` : le vocabulaire d'une niche, pour que la recherche tape ses termes.

    L'appareil doit etre ouvert ; rien n'est joue si la barre d'onglets n'est pas a
    l'ecran, car la session entre par l'onglet Reels.
    """
    session = Session()
    appareil.etape = "initiale"
    try:
        ecran = lire_ecran_reels(appareil.capture(), CATALOGUE_REELS_750X1334)
    except (ErreurPlateforme, ValueError) as erreur:
        session.arret = f"capture initiale impossible : {erreur}"
        return session, []
    if not ecran.barre_presente:
        session.arret = (
            "pas de barre d'onglets a l'ecran : aucun geste joue. Laisser Instagram "
            "ouvert sur un onglet, accueil ou Reels, puis relancer."
        )
        return session, []

    assert jour.plan_journee is not None
    alea = Aleatoire(graine)
    moteur = MoteurSession(
        regles,
        jour,
        alea,
        CompteurQuotas(regles, alea.derive("quotas"), jour=jour.jour),
        executant=ExecutantEssai(executant, appareil, aimer, session),
        perception=PerceptionSimulee(alea.derive("perception")),
        recherche=recherche,
    )
    planifiee = SessionPlanifiee(
        index=0,
        creneau=_creneau(regles, jour.plan_journee, debut_minute),
        debut_minutes=debut_minute,
        duree_minutes=minutes,
    )
    journal = list(moteur.derouler(planifiee).journal)
    for evenement in journal:
        if evenement.issue is Issue.INTERROMPUE:
            session.arret = f"session interrompue : {evenement.detail}"
    return session, journal


def _evenement(evenement: Evenement) -> dict[str, Any]:
    """Une ligne du journal du moteur, pour le `journal.json`."""
    ligne = asdict(evenement)
    ligne["issue"] = evenement.issue.value
    ligne["minute"] = round(evenement.minute, 3)
    ligne["duree_s"] = round(evenement.duree_s, 3)
    return ligne


# ---------------------------------------------------------------------------
# Point d'entree
# ---------------------------------------------------------------------------


def analyser(argv: list[str] | None) -> argparse.Namespace:
    """Lit les options ; `--appareil` est obligatoire hors `--rejeu`."""
    analyseur = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    analyseur.add_argument(
        "--appareil", default=None, help="public_id du telephone ALI ; obligatoire hors --rejeu"
    )
    analyseur.add_argument("--reels", type=int, default=5, help="nombre de reels a regarder")
    analyseur.add_argument("--aimer", type=int, default=1, help="nombre maximal de likes")
    analyseur.add_argument(
        "--plafond-credits",
        type=float,
        default=400.0,
        help="credits ALI que la session peut depenser au plus",
    )
    analyseur.add_argument(
        "--dossier",
        type=Path,
        default=None,
        help="ou ecrire captures et journal ; par defaut captures/essai_reel/<horodatage>",
    )
    analyseur.add_argument(
        "--rejeu",
        action="store_true",
        help="essai a blanc sur un telephone de rejeu, sans reseau et sans attendre",
    )
    analyseur.add_argument(
        "--graine", type=int, default=None, help="graine des durees et des likes tires"
    )
    analyseur.add_argument(
        "--moteur",
        action="store_true",
        help="le vrai moteur de session decide, sur l'onglet Reels seulement",
    )
    analyseur.add_argument(
        "--minutes", type=float, default=4.0, help="duree de la session du moteur (1 a 15)"
    )
    analyseur.add_argument(
        "--jour", type=int, default=7, help="jour du protocole joue par le moteur"
    )
    analyseur.add_argument(
        "--regles", type=Path, default=REGLES, help="fichier de regles du moteur"
    )
    analyseur.add_argument(
        "--provoquer",
        nargs="*",
        default=[],
        choices=sorted(PROVOCATIONS),
        help="chemins a provoquer a l'essai : profil (visite), retour (reel precedent)",
    )
    analyseur.add_argument(
        "--activite",
        default=ACTIVITE_REELS,
        choices=[ACTIVITE_REELS, "parcourir_fil", "recherche_thematique", "consulter_messages"],
        help="la seule activite que le moteur enchaine : Reels, fil, recherche ou messages",
    )
    analyseur.add_argument(
        "--niche",
        default=None,
        help="niche de regles/niches.yaml : la recherche tape ses termes",
    )
    analyseur.add_argument(
        "--probabilite-provoquee",
        type=float,
        default=PROBABILITE_PROVOQUEE,
        help="probabilite des chemins provoques, de 0 a 1 ; 1 les force a chaque occasion",
    )
    arguments = analyseur.parse_args(argv)
    if not 0.0 <= arguments.probabilite_provoquee <= 1.0:
        analyseur.error("--probabilite-provoquee va de 0 a 1")
    if not arguments.rejeu and not arguments.appareil:
        analyseur.error("--appareil est obligatoire, sauf avec --rejeu")
    if arguments.reels < 1 or arguments.aimer < 0:
        analyseur.error("--reels vaut au moins 1 et --aimer au moins 0")
    if not 1.0 <= arguments.minutes <= 15.0:
        analyseur.error("--minutes va de 1 a 15 : c'est un essai")
    return arguments


def _credits(appareil: Appareil) -> float | None:
    """Les credits du jour selon la plateforme, ou None si elle ne les donne pas."""
    try:
        return appareil.consommation().compteurs.get("credits", 0.0)
    except Exception:
        return None


def _ouvrir(
    arguments: argparse.Namespace,
) -> tuple[Appareil, Plateforme | None, Callable[[float], None], Callable[[], float]]:
    """L'appareil a piloter, la plateforme a fermer, et le temps qui va avec."""
    if arguments.rejeu:
        horloge = HorlogeVirtuelle()
        rejeu = AppareilRejeu(
            "rejeu-essai",
            CAPACITES_ALIREMOTE,
            MODELE_COUT_ALIREMOTE,
            horloge=horloge,
            peintre=peindre_reels,
        )
        return rejeu, None, horloge.attendre, horloge
    parametres = charger_parametres().model_copy(
        update={
            "plateforme": "aliremote",
            "aliremote_plafond_credits": arguments.plafond_credits,
        }
    )
    plateforme = plateforme_depuis(parametres)
    try:
        return plateforme.appareil(arguments.appareil), plateforme, time.sleep, time.monotonic
    except BaseException:
        _fermer_plateforme(plateforme)
        raise


def _fermer_plateforme(plateforme: Plateforme | None) -> None:
    fermer = getattr(plateforme, "fermer", None)
    if callable(fermer):
        fermer()


def _verifier_libre(appareil: Appareil) -> str | None:
    """Pourquoi on ne peut pas prendre le telephone, ou None s'il est libre."""
    etat = appareil.etat()
    if not etat.en_ligne:
        return "le telephone est hors ligne"
    if not etat.diffuse:
        return "le telephone ne recopie pas son ecran (cast coupe)"
    if etat.controle in (Controle.PERSONNE, Controle.AUTOMATE):
        return f"le telephone est tenu ({etat.controle.value}) : on ne prend pas la main"
    return None


def principal(argv: list[str] | None = None) -> int:
    """Joue l'essai ; rend 0 si la session est allee au bout, 1 sinon."""
    arguments = analyser(argv)
    configurer_journal()
    graine = arguments.graine if arguments.graine is not None else time.time_ns() % 2**32
    horodatage = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    dossier: Path = arguments.dossier or RACINE / "captures" / "essai_reel" / horodatage
    dossier.mkdir(parents=True, exist_ok=True)

    journal: dict[str, Any] = {
        "mode": "rejeu" if arguments.rejeu else "reel",
        "appareil": arguments.appareil,
        "debut": datetime.now(UTC).isoformat(timespec="seconds"),
        "reels": arguments.reels,
        "aimer_max": arguments.aimer,
        "plafond_credits": arguments.plafond_credits,
        "graine": graine,
    }
    session = Session()
    evenements: list[Evenement] = []
    regles: ReglesWarmup | None = None
    jour: JourEffectif | None = None
    if arguments.moteur:
        # Lues avant toute prise de main : des regles fautives ne coutent aucun credit.
        regles, jour = regles_reels_seuls(
            arguments.regles,
            arguments.jour,
            arguments.provoquer,
            arguments.probabilite_provoquee,
            arguments.activite,
        )
        journal["provoquer"] = list(arguments.provoquer)
        journal["probabilite_provoquee"] = arguments.probabilite_provoquee
        journal["moteur"] = {
            "jour": jour.jour,
            "plan": jour.plan_journee,
            "minutes": arguments.minutes,
            "activite": arguments.activite,
            "niche": arguments.niche,
        }
    recherche: RechercheNiche | None = None
    if arguments.niche:
        lexique = charger_niches(arguments.regles.parent / "niches.yaml")
        if arguments.niche not in lexique.niches:
            raise SystemExit(f"--niche : {arguments.niche!r} absente de niches.yaml")
        recherche = RechercheNiche(lexique, arguments.niche)
    credits_avant = credits_apres = None
    enregistre: AppareilEnregistre | None = None
    plateforme: Plateforme | None = None
    try:
        appareil, plateforme, attendre, horloge = _ouvrir(arguments)
        journal["appareil"] = appareil.identifiant
        refus = _verifier_libre(appareil)
        if refus is not None:
            session.arret = refus
        else:
            credits_avant = _credits(appareil)
            budget = max(0.0, arguments.plafond_credits - RESERVE_CREDITS)
            enregistre = AppareilEnregistre(appareil, dossier, budget)
            main = main_du_compte(graine)
            journal["geste"] = {"style": _style_lisible(main.style)}
            # La note se joue a blanc : jusqu'a « Share », puis abandonnee (2026-11-16).
            executant = ExecutantReel(
                enregistre,
                attendre=attendre,
                horloge=horloge,
                main=main,
                permissions=Permissions(note_a_blanc=True),
            )
            with session_appareil(enregistre, ETIQUETTE):
                if regles is not None and jour is not None and not arguments.rejeu:
                    # Instagram se ferme a la fin de chaque session : on l'ouvre ici,
                    # par son icone, comme une personne.
                    enregistre.etape = "ouverture"
                    journal["ouverture"] = executant.ouvrir_instagram()
                if regles is not None and jour is not None:
                    maintenant = datetime.now()
                    debut = (
                        MINUTE_REJEU
                        if arguments.rejeu
                        else maintenant.hour * 60.0 + maintenant.minute
                    )
                    session, evenements = derouler_moteur(
                        enregistre,
                        executant,
                        regles,
                        jour,
                        arguments.minutes,
                        arguments.aimer,
                        graine,
                        debut,
                        recherche,
                    )
                else:
                    session = derouler(
                        enregistre,
                        executant,
                        arguments.reels,
                        arguments.aimer,
                        random.Random(graine),
                    )
                # La reserve sert ici : Instagram se ferme, sinon le telephone retourne
                # sur les Reels. Le telephone de rejeu ne dessine pas l'ecran d'accueil :
                # il ne fait que la remise en ordre.
                enregistre.budget = None
                journal["fermeture"] = False
                if not arguments.rejeu:
                    enregistre.etape = "fermeture"
                    journal["fermeture"] = executant.fermer_instagram()
                if not journal["fermeture"]:
                    enregistre.etape = "remise_en_ordre"
                    journal["remise_en_ordre"] = executant.ramener_aux_reels()
            credits_apres = _credits(appareil)
    except ErreurPlateforme as erreur:
        session.arret = f"{erreur.code} : {erreur.message}"
    finally:
        _fermer_plateforme(plateforme)

    consommes = None
    if credits_avant is not None and credits_apres is not None:
        consommes = round(credits_apres - credits_avant, 2)
    journal.update(
        fin=datetime.now(UTC).isoformat(timespec="seconds"),
        arret=session.arret,
        likes=session.likes,
        etapes=[asdict(etape) for etape in session.etapes],
        captures=enregistre.fichiers if enregistre is not None else [],
        credits={"avant": credits_avant, "apres": credits_apres, "consommes": consommes},
    )
    if "moteur" in journal:
        journal["moteur"]["evenements"] = [_evenement(e) for e in evenements]
    (dossier / "journal.json").write_text(
        json.dumps(journal, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    _resumer(journal, dossier)
    return 0 if session.arret is None else 1


def _resumer(journal: dict[str, Any], dossier: Path) -> None:
    """Le resume lisible, sur la sortie standard."""
    print(f"Essai {journal['mode']} sur {journal['appareil']}, graine {journal['graine']}")
    for etape in journal["etapes"]:
        raison = f" ({etape['raison']})" if etape["raison"] else ""
        print(
            f"  {etape['rang']:>3}. reel {etape['reel']:>2}  {etape['action']:<24}"
            f" {etape['issue']:<16}{etape['duree_s']:>7.2f} s{raison}"
        )
    issues: dict[str, int] = {}
    for etape in journal["etapes"]:
        issues[etape["issue"]] = issues.get(etape["issue"], 0) + 1
    detail = ", ".join(f"{nombre} {issue}" for issue, nombre in sorted(issues.items()))
    print(
        f"Etapes : {len(journal['etapes'])} ({detail or 'aucune'}), likes : {journal['likes']}"
    )
    consommes = journal["credits"]["consommes"]
    print(f"Credits consommes : {'inconnus' if consommes is None else f'{consommes:g}'}")
    print(f"Captures : {len(journal['captures'])}, journal : {dossier / 'journal.json'}")
    print("Arret : " + (journal["arret"] or "aucun, session allee au bout"))


if __name__ == "__main__":
    sys.exit(principal())
