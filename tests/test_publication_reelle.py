"""Publier une story et consulter son profil, joues sur un faux telephone fait du releve.

Le faux telephone montre les vraies captures du 1953 (`captures/releve_publication/`,
2026-11-30, hors depot) et passe d'un ecran a l'autre selon ou tombe chaque tap, comme
Instagram l'a fait pendant le releve. Rien n'a ete publie pendant le releve : l'ecran
« publie » est ici le fil, ce que l'on attend apres « Your story » (a confirmer en reel).
"""

from __future__ import annotations

from pathlib import Path

import pytest

from insta_sender.action.executant import DemandeAction, IssueAction
from insta_sender.action.publication import PUBLICATION_A_BLANC, PUBLICATION_DESACTIVEE
from insta_sender.action.reel import ExecutantReel
from insta_sender.perception.ecran_creation import CATALOGUE_CREATION_750X1334 as CREATION
from insta_sender.perception.ecran_fil import CATALOGUE_FIL_750X1334 as FIL
from insta_sender.perception.ecran_reels import Zone
from insta_sender.perception.ecrans import Ecran
from insta_sender.transport.modeles import Accuse, Capture, Primitive, Tap

RELEVE = Path(__file__).resolve().parent.parent / "captures" / "releve_publication"
pytestmark = pytest.mark.skipif(not RELEVE.is_dir(), reason="releve du 2026-11-30 absent")

ECRANS = {
    "fil": "02_apres_cookies.jpg",
    "new_post": "08_post_galerie.jpg",
    "camera": "03_creation_ouverte.jpg",
    "selecteur": "04_story_galerie.jpg",
    "editeur": "05_story_editeur.jpg",
    "profil": "12_profil.jpg",
}
TRANSITIONS: dict[str, list[tuple[Zone, str]]] = {
    "fil": [(CREATION.cible_creer, "camera"), (CREATION.cible_onglet_profil, "profil")],
    "new_post": [(CREATION.cible_mode_story, "camera"), (CREATION.cible_fermer_post, "fil")],
    "camera": [(CREATION.cible_galerie, "selecteur"), (CREATION.cible_fermer_camera, "fil")],
    "selecteur": [
        (CREATION.cible_recente, "selecteur>editeur"),
        (CREATION.cible_fermer_selecteur, "camera"),
    ],
    "editeur": [
        (CREATION.cible_publier_story, "publie"),
        (CREATION.cible_fermer_editeur, "selecteur"),
    ],
    "profil": [(FIL.cible_onglet_accueil, "fil")],
}


class TelephoneDuReleve:
    """Un ecran courant, et des taps qui le changent comme pendant le releve."""

    def __init__(self, ecran: str = "fil", mode_post: bool = False) -> None:
        self.ecran = ecran
        self.mode_post = mode_post
        """Le « + » rouvre la creation en mode POST, comme apres le releve du 2026-11-30."""
        self.primitives: list[Primitive] = []
        self.sur_l_editeur: list[Primitive] = []
        """Les gestes partis pendant que l'editeur de la story etait affiche."""
        self.publie = False
        self.captures = 0

    def capture(self) -> Capture:
        self.captures += 1
        return Capture((RELEVE / ECRANS[self.ecran]).read_bytes(), 750, 1334, 0.0)

    def executer(self, primitive: Primitive) -> Accuse:
        self.primitives.append(primitive)
        if self.ecran == "editeur":
            self.sur_l_editeur.append(primitive)
        if isinstance(primitive, Tap):
            for zone, vers in TRANSITIONS[self.ecran]:
                if zone.x0 <= primitive.x < zone.x1 and zone.y0 <= primitive.y < zone.y1:
                    if vers == "publie":
                        self.publie, vers = True, "fil"
                    if vers == "camera" and self.ecran == "fil" and self.mode_post:
                        vers = "new_post"
                    self.ecran = vers.split(">")[-1]
                    break
        return Accuse(primitive, confirme=True)


class Horloge:
    def __init__(self) -> None:
        self.maintenant = 0.0

    def __call__(self) -> float:
        return self.maintenant

    def attendre(self, secondes: float) -> None:
        self.maintenant += secondes


def _executant(telephone: TelephoneDuReleve, **options: bool) -> ExecutantReel:
    horloge = Horloge()
    executant = ExecutantReel(
        telephone,  # type: ignore[arg-type]
        attendre=horloge.attendre,
        horloge=horloge,
        **options,
    )
    executant._surface = Ecran.FIL  # le releve n'a pas d'ecran des Reels
    executant.medias_publication = {0: (RELEVE / "medias" / "neutre_a.jpg").read_bytes()}
    return executant


STORY = DemandeAction("publier_story_modele", 25.0, "rang 0")


def _qui_publient(telephone: TelephoneDuReleve) -> list[Primitive]:
    """Les taps partis dans la rangee du bas de l'editeur, celle qui publie."""
    return [p for p in telephone.sur_l_editeur if isinstance(p, Tap) and p.y >= 1225]


def test_sans_permission_rien_ne_s_ouvre() -> None:
    telephone = TelephoneDuReleve()
    resultat = _executant(telephone).executer(STORY)
    assert (resultat.issue, resultat.raison) == (IssueAction.ECHOUEE, PUBLICATION_DESACTIVEE)
    assert telephone.primitives == [] and telephone.captures == 0


def test_a_blanc_la_story_va_jusqu_a_l_editeur_puis_revient_au_fil_sans_publier() -> None:
    telephone = TelephoneDuReleve()
    resultat = _executant(telephone, publication_a_blanc=True).executer(STORY)
    assert (resultat.issue, resultat.raison) == (IssueAction.ECHOUEE, PUBLICATION_A_BLANC)
    assert not telephone.publie and telephone.ecran == "fil"
    assert _qui_publient(telephone) == []
    assert len(telephone.primitives) == 6  # +, galerie, recente, puis trois croix


def test_l_essai_a_blanc_l_emporte_sur_la_permission_de_publier() -> None:
    telephone = TelephoneDuReleve()
    _executant(telephone, publier=True, publication_a_blanc=True).executer(STORY)
    assert not telephone.publie


def test_permis_la_story_est_publiee_par_your_story_seulement() -> None:
    telephone = TelephoneDuReleve()
    resultat = _executant(telephone, publier=True).executer(STORY)
    assert resultat.issue is IssueAction.FAITE
    assert telephone.publie and telephone.ecran == "fil"
    (tap,) = _qui_publient(telephone)
    zone = CREATION.cible_publier_story
    assert isinstance(tap, Tap) and zone.x0 <= tap.x < zone.x1


def test_un_autre_media_en_tete_de_galerie_n_est_jamais_choisi() -> None:
    telephone = TelephoneDuReleve()
    executant = _executant(telephone, publier=True)
    executant.medias_publication = {0: (RELEVE / "13_profil_post_ouvert.jpg").read_bytes()}
    resultat = executant.executer(STORY)
    assert resultat.issue is IssueAction.ECHOUEE
    assert resultat.raison == "le media le plus recent n'est pas celui depose"
    assert not telephone.publie and telephone.ecran == "fil"


def test_sans_media_depose_pour_ce_rang_aucun_geste() -> None:
    telephone = TelephoneDuReleve()
    executant = _executant(telephone, publier=True)
    resultat = executant.executer(DemandeAction("publier_story_lifestyle", 25.0, "rang 4"))
    assert resultat.issue is IssueAction.ECHOUEE
    assert telephone.primitives == []


def test_les_stats_ouvrent_le_profil_puis_reviennent_au_fil() -> None:
    telephone = TelephoneDuReleve()
    resultat = _executant(telephone).executer(DemandeAction("consulter_stats", 20.0, ""))
    assert resultat.issue is IssueAction.FAITE
    assert telephone.ecran == "fil"
    assert resultat.duree_s >= 20.0  # la duree prevue est passee sur le profil


def test_une_creation_rouverte_en_mode_post_repasse_en_story() -> None:
    # Le premier essai reel du 2026-11-30 est tombe sur « New post » : le « + » rouvre
    # le dernier mode employe. Le libelle STORY ramene a la camera story.
    telephone = TelephoneDuReleve(mode_post=True)
    resultat = _executant(telephone, publication_a_blanc=True).executer(STORY)
    assert (resultat.issue, resultat.raison) == (IssueAction.ECHOUEE, PUBLICATION_A_BLANC)
    assert telephone.ecran == "fil" and not telephone.publie
    zone = CREATION.cible_mode_story
    assert any(
        isinstance(p, Tap) and zone.x0 <= p.x < zone.x1 and zone.y0 <= p.y < zone.y1
        for p in telephone.primitives
    )
