"""Essai reel : une courte session de Reels sur un vrai telephone, captures et journal.

    uv run python outils/essai_reel.py --appareil ph_7868eba358664b45ba99
    uv run python outils/essai_reel.py --appareil ph_7868eba358664b45ba99 --reels 8 --aimer 2
    uv run python outils/essai_reel.py --rejeu

Laisser Instagram ouvert sur l'onglet Reels avant de lancer : le script prend une
capture et s'arrete sans aucun geste si l'ecran n'est pas celui des Reels. Puis,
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
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from insta_sender.action.executant import (
    DemandeAction,
    IssueAction,
    ResultatAction,
    SessionInterrompue,
)
from insta_sender.action.reel import ExecutantReel
from insta_sender.configuration.journalisation import configurer_journal
from insta_sender.configuration.parametres import charger_parametres
from insta_sender.interface.appareils import plateforme_depuis
from insta_sender.perception.ecran_reels import CATALOGUE_REELS_750X1334, lire_ecran_reels
from insta_sender.transport.appareil import Appareil, Plateforme, session_appareil
from insta_sender.transport.capacites import CapacitesAppareil
from insta_sender.transport.consommation import Consommation
from insta_sender.transport.erreurs import ErreurPlateforme
from insta_sender.transport.modeles import (
    Accuse,
    Balayage,
    Capture,
    Controle,
    EtatAppareil,
    MediaEnvoye,
    Primitive,
    Tap,
)
from insta_sender.transport.profils import CAPACITES_ALIREMOTE, MODELE_COUT_ALIREMOTE
from insta_sender.transport.rejeu import AppareilRejeu

RACINE = Path(__file__).resolve().parent.parent
ETIQUETTE = "essai_reel"
"""Le nom sous lequel la session est declaree, lisible par l'equipe au tableau de bord."""
VISIONNAGE_S = (4.0, 10.0)
"""Bornes du temps passe sur un reel, tire uniformement."""


# ---------------------------------------------------------------------------
# Un appareil qui garde chaque capture
# ---------------------------------------------------------------------------


class AppareilEnregistre:
    """Un `Appareil` qui en enveloppe un autre et enregistre chaque capture en JPEG."""

    def __init__(self, appareil: Appareil, dossier: Path) -> None:
        self._appareil = appareil
        self.dossier = dossier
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
        capture = self._appareil.capture()
        nom = f"{len(self.fichiers) + 1:03d}_{self.etape}.jpg"
        self.dossier.mkdir(parents=True, exist_ok=True)
        (self.dossier / nom).write_bytes(_en_jpeg(capture.donnees))
        self.fichiers.append(nom)
        return capture

    def executer(self, primitive: Primitive) -> Accuse:
        """Joue la primitive sur l'appareil enveloppe."""
        return self._appareil.executer(primitive)

    def envoyer_media(self, chemin: Path) -> MediaEnvoye:
        """Refuse : un essai de Reels n'envoie aucun fichier au telephone."""
        raise NotImplementedError("l'essai des Reels n'envoie aucun media")

    def flux(self) -> None:
        """Aucun flux : l'essai se contente de captures, 10 credits piece chez ALI."""

    def pointeur_temps_reel(self) -> None:
        """Aucun canal temps reel : les gestes passent par `executer`."""

    def consommation(self) -> Consommation:
        """La consommation de l'appareil enveloppe."""
        return self._appareil.consommation()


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
    a ete joue depuis le dernier balayage. L'auteur, des barres blanches, change
    d'un reel a l'autre, comme le pseudo et la legende sur un vrai telephone.
    """
    from PIL import Image, ImageDraw

    catalogue = CATALOGUE_REELS_750X1334
    reel, aime = 0, False
    for primitive in appareil.primitives:
        if isinstance(primitive, Balayage):
            reel, aime = reel + 1, False
        elif isinstance(primitive, Tap):
            aime = True
    image = Image.new("RGB", (catalogue.largeur, catalogue.hauteur), (120, 110, 100))
    dessin = ImageDraw.Draw(image)
    dessin.rectangle((0, 1240, catalogue.largeur, catalogue.hauteur), fill=(20, 20, 22))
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
                    _etape(rang, reel, demande, None, str(interruption), appareil, deja)
                )
                session.arret = f"session interrompue : {interruption}"
                return session
            session.etapes.append(_etape(rang, reel, demande, resultat, "", appareil, deja))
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
    )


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
    arguments = analyseur.parse_args(argv)
    if not arguments.rejeu and not arguments.appareil:
        analyseur.error("--appareil est obligatoire, sauf avec --rejeu")
    if arguments.reels < 1 or arguments.aimer < 0:
        analyseur.error("--reels vaut au moins 1 et --aimer au moins 0")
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
            enregistre = AppareilEnregistre(appareil, dossier)
            executant = ExecutantReel(enregistre, attendre=attendre, horloge=horloge)
            with session_appareil(enregistre, ETIQUETTE):
                session = derouler(
                    enregistre,
                    executant,
                    arguments.reels,
                    arguments.aimer,
                    random.Random(graine),
                )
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
            f"  {etape['rang']:>3}. reel {etape['reel']:>2}  {etape['action']:<15}"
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
