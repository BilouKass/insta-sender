"""Essai d'une story, d'un post ou d'un carrousel sur un vrai telephone ; a blanc par defaut.

    uv run python outils/essai_publication.py --appareil ph_7868eba358664b45ba99 \\
        --media captures/releve_publication/medias/neutre_a.jpg [--genre post]

Le media est depose dans la galerie (50 credits), Instagram s'ouvre par son icone,
l'executant reel joue en mode a blanc :

- `publier_story_modele` : le « + », la galerie, la case la plus recente si c'est bien
  ce media, l'editeur, puis les croix jusqu'au fil ;
- `publier_carrousel` (`--genre carrousel`, plusieurs `--media`) : comme le post, les
  medias choisis dans l'ordre en selection multiple ;
- `publier_post` (`--genre post`) : le « + », POST, la case du media verifiee,
  AssistiveTouch ecarte, « Next », l'editeur, « Next », la legende (`--legende`), une
  musique suggeree (`--musique`), AssistiveTouch range, puis retour, croix, « Discard »
  et croix jusqu'au fil.

Instagram se ferme, et le media est retire de la galerie, quoi qu'il arrive.

Sans `--publier`, rien n'est publie : `publication_a_blanc` est force, et l'executant ne
touche ni « Your story » ni « Share ». Chaque capture est gardee dans `--dossier` (sous
`captures/`, hors depot), avec un `journal.json`. Le telephone doit etre libre : on ne
prend jamais la main a quelqu'un.

**`--publier` publie pour de vrai** (roadmap V1, B8), sur accord explicite de Baptiste
seulement. Il exige `--compte`, le compte connecte sur le telephone, et ce nom tape a
nouveau au clavier avant tout depot : dans un vrai terminal, jamais par un tube, pour
qu'aucun script ni agent ne puisse publier seul. Apres « Your story » ou « Share »,
l'outil garde une capture toutes les `PAS_RELEVE_S` secondes pendant
`--attente-apres-partage` (l'envoi en cours, puis le succes) : fermer Instagram tout de
suite risquerait de couper l'envoi. A verifier ensuite dans `insta stats publications`.

Hors de la ligne de commande `insta` : c'est un essai, pas une operation du produit.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
import time
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from insta_sender.action.executant import DemandeAction, IssueAction
from insta_sender.action.reel import ExecutantReel, Permissions
from insta_sender.action.reel.constantes import PUBLICATION_A_BLANC
from insta_sender.configuration.parametres import charger_parametres
from insta_sender.transport.aliremote import depuis_options
from insta_sender.transport.appareil import Appareil, session_appareil
from insta_sender.transport.modeles import Capture, Controle

ETIQUETTE = "insta-sender essai publication (Claude)"
PAS_RELEVE_S = 3.0
"""L'ecart entre deux captures du releve d'apres la publication."""
RACINE = Path(__file__).resolve().parent.parent


class CapturesGardees:
    """Enveloppe un appareil : chaque capture est aussi ecrite sur le disque."""

    def __init__(self, appareil: Appareil, dossier: Path) -> None:
        self._appareil = appareil
        self._dossier = dossier
        self.rang = 0

    def __getattr__(self, nom: str) -> Any:
        return getattr(self._appareil, nom)

    def capture(self) -> Capture:
        capture = self._appareil.capture()
        self.rang += 1
        (self._dossier / f"{self.rang:03d}.jpg").write_bytes(capture.donnees)
        return capture


def analyser(argv: list[str] | None) -> argparse.Namespace:
    """Les options de l'essai."""
    analyseur = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    analyseur.add_argument("--appareil", required=True, help="public_id du telephone")
    analyseur.add_argument(
        "--media",
        type=Path,
        nargs="+",
        required=True,
        help="image(s) a deposer, dans l'ordre du carrousel ; une seule pour story et post",
    )
    analyseur.add_argument(
        "--dossier",
        type=Path,
        default=None,
        help="captures et journal ; par defaut captures/essai_publication/<horodatage>",
    )
    analyseur.add_argument(
        "--reference",
        default=None,
        help="un media deja livre de ce fichier : pas de nouvel envoi (un fichier identique "
        "renvoye apres un retrait ne se livre plus, 2026-11-30) ; retire a la fin",
    )
    analyseur.add_argument("--genre", choices=("story", "post", "carrousel"), default="story")
    analyseur.add_argument("--legende", default=None, help="legende du post, saisie puis OK")
    analyseur.add_argument(
        "--musique", action="store_true", help="ajouter au post la premiere musique suggeree"
    )
    analyseur.add_argument(
        "--plafond-credits", type=float, default=400.0, help="depense maximale de l'essai"
    )
    analyseur.add_argument(
        "--publier",
        action="store_true",
        help="PUBLIE pour de vrai, apres confirmation tapee du nom du compte",
    )
    analyseur.add_argument(
        "--compte", default=None, help="avec --publier : le compte connecte sur le telephone"
    )
    analyseur.add_argument(
        "--attente-apres-partage",
        type=float,
        default=30.0,
        help="avec --publier : secondes de releve apres le partage, avant de fermer",
    )
    return analyseur.parse_args(argv)


def confirmer_publication(
    compte: str | None,
    genre: str,
    entree: Callable[[str], str] = input,
    terminal: Callable[[], bool] = sys.stdin.isatty,
) -> str | None:
    """Fait taper le nom du compte avant une vraie publication ; None si c'est confirme.

    Rend la raison du refus : pas de compte, pas de terminal (un tube ou un agent ne
    confirme rien), ou un nom qui ne correspond pas.
    """
    if not compte:
        return "--publier demande --compte, le compte connecte sur le telephone"
    if not terminal():
        return "--publier se confirme au clavier, dans un terminal : refuse sans terminal"
    try:
        tape = entree(
            f"Publication REELLE ({genre}) sur {compte}. Tapez le nom du compte pour publier : "
        )
    except EOFError:
        return "confirmation interrompue"
    if tape.strip() != compte:
        return f"confirmation refusee : {tape.strip()!r} n'est pas {compte!r}"
    return None


def principal(argv: list[str] | None = None) -> int:
    """Depose, joue a blanc, ferme, retire ; ecrit le journal. 0 si tout est rendu propre."""
    arguments = analyser(argv)
    if arguments.publier:
        # Avant tout : ni depot, ni credit, ni telephone pris sans confirmation.
        refus = confirmer_publication(arguments.compte, arguments.genre)
        if refus is not None:
            print(refus, file=sys.stderr)
            return 4
    parametres = charger_parametres()
    if parametres.aliremote_cle is None:
        print("aucune cle ALI dans .env", file=sys.stderr)
        return 2
    horodatage = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    dossier = arguments.dossier or RACINE / "captures" / "essai_publication" / horodatage
    dossier.mkdir(parents=True, exist_ok=True)
    journal: dict[str, Any] = {
        "debut": horodatage,
        "media": [str(m) for m in arguments.media],
        "genre": arguments.genre,
        "publier": arguments.publier,
        "compte": arguments.compte,
    }
    plateforme = depuis_options(
        cle=parametres.aliremote_cle.get_secret_value(),
        url=parametres.aliremote_url,
        plafond_credits=arguments.plafond_credits,
    )
    references: list[str] = []
    avant: set[str] | None = None
    """Nos medias deja presents avant l'essai : tout autre present apres est le sien."""
    code = 1
    try:
        appareil = plateforme.appareil(arguments.appareil)
        etat = appareil.etat()
        if not (etat.en_ligne and etat.diffuse) or etat.controle in (
            Controle.PERSONNE,
            Controle.AUTOMATE,
        ):
            journal["refus"] = f"telephone pas libre : {etat}"
            return 3
        avant = {m.reference for m in appareil.lister_medias() if m.present}
        if arguments.reference:
            references = [arguments.reference]
            avant.discard(arguments.reference)
        else:
            for media in arguments.media:
                references.append(appareil.envoyer_media(media).reference)
        journal["medias_deposes"] = references
        gardees = CapturesGardees(appareil, dossier)
        executant = ExecutantReel(
            gardees,
            permissions=Permissions(
                publier=arguments.publier,
                publication_a_blanc=not arguments.publier,
                musique_post=arguments.musique,
            ),
        )
        executant.publication.medias_publication = {
            0: tuple(m.read_bytes() for m in arguments.media)
        }
        if arguments.legende:
            executant.publication.legendes_publication = {0: arguments.legende}
        libelle = {
            "story": "publier_story_modele",
            "post": "publier_post",
            "carrousel": "publier_carrousel",
        }[arguments.genre]
        with session_appareil(appareil, ETIQUETTE):
            journal["ouverture"] = executant.ouvrir_instagram()
            try:
                if journal["ouverture"]:
                    debut = time.monotonic()
                    resultat = executant.executer(
                        DemandeAction(libelle, 20.0, "rang 0", rang=0)
                    )
                    journal[arguments.genre] = {
                        "issue": resultat.issue.value,
                        "raison": resultat.raison,
                        "duree_s": round(time.monotonic() - debut, 1),
                    }
                    if arguments.publier and resultat.issue is not IssueAction.ECHOUEE:
                        journal["releve_apres_partage"] = relever(
                            gardees, arguments.attente_apres_partage
                        )
            finally:
                # Meme bloque dans la creation, Instagram est au premier plan : le
                # selecteur d'apps le ferme, et le telephone revient a l'ecran d'accueil.
                journal["fermeture"] = executant.fermer_instagram()
        resultat_essai = journal.get(arguments.genre, {})
        if arguments.publier:
            code = 0 if resultat_essai.get("issue") == IssueAction.FAITE.value else 1
        else:
            code = 0 if resultat_essai.get("raison") == PUBLICATION_A_BLANC else 1
    except Exception as erreur:
        journal["erreur"] = f"{type(erreur).__name__} : {erreur}"
    finally:
        if avant is not None:
            # Tout media present qui ne l'etait pas avant : celui de l'essai, meme si
            # l'envoi a echoue sans rendre de reference (2026-11-30 : livraison non
            # confirmee, le fichier pouvait etre arrive quand meme).
            try:
                telephone = plateforme.appareil(arguments.appareil)
                nouveaux = {m.reference for m in telephone.lister_medias() if m.present}
                for ref in sorted((nouveaux - avant) | set(references)):
                    telephone.retirer_media(ref)
                journal["medias_retires"] = sorted(nouveaux - avant)
            except Exception as erreur:
                journal["medias_retires"] = f"{type(erreur).__name__} : {erreur}"
                code = code or 1
        try:
            journal["credits_du_jour"] = (
                plateforme.appareil(arguments.appareil).consommation().compteurs
            )
        except Exception:
            journal["credits_du_jour"] = None
        plateforme.fermer()
        (dossier / "journal.json").write_text(
            json.dumps(journal, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        print(json.dumps(journal, ensure_ascii=False))
    return code


def relever(
    gardees: CapturesGardees,
    secondes: float,
    dormir: Callable[[float], None] = time.sleep,
) -> list[int]:
    """Une capture toutes les `PAS_RELEVE_S` secondes ; rend leurs rangs dans le dossier."""
    rangs = []
    for _ in range(math.ceil(max(0.0, secondes) / PAS_RELEVE_S)):
        dormir(PAS_RELEVE_S)
        gardees.capture()
        rangs.append(gardees.rang)
    return rangs


if __name__ == "__main__":
    sys.exit(principal())
