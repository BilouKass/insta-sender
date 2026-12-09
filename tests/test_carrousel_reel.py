"""Publier un carrousel, joue sur un faux telephone fait du releve du 2026-12-01.

Le releve (`captures/releve_publication/` 61 a 75, hors depot) : deux images neutres
deposees par ALI, B la plus recente puis A. « New post » s'ouvre sur B choisie ;
« Select », la fenetre « Share more » de la premiere fois, A touchee (pastille 2),
AssistiveTouch ecarte, « Next », l'editeur et sa fenetre « Find your vibe », « Next »,
la legende ; puis retour, croix, « Discard », le bouton range, « Cancel », la croix.
Rien n'a ete publie.

Le faux telephone montre, pour chaque ecran, la capture prise avec le bouton la ou il
etait ; la legende avec le bouton range (avant « Share ») est recomposee.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from insta_sender.action.executant import DemandeAction, IssueAction
from insta_sender.action.reel import PUBLICATION_A_BLANC, ExecutantReel, Permissions
from insta_sender.perception.ecran_creation import CATALOGUE_CREATION_750X1334 as CREATION
from insta_sender.perception.ecran_post import CATALOGUE_POST_750X1334 as POST
from insta_sender.perception.ecran_post import decalee
from insta_sender.perception.ecrans import Ecran
from insta_sender.perception.geometrie import Zone
from insta_sender.transport.modeles import Accuse, Balayage, Capture, Primitive, Tap
from tests.test_publication_reelle import BOUTON_COIN, BOUTON_MILIEU, Horloge, _bouton_au_coin

RELEVE = Path(__file__).resolve().parent.parent / "captures" / "releve_publication"
pytestmark = pytest.mark.skipif(
    not (RELEVE / "73_bouton_range.jpg").is_file(), reason="releve du 2026-12-01 absent"
)

# (ecran, bouton dans son coin) : la capture du releve
CAPTURES: dict[tuple[str, bool], str] = {
    ("fil", True): "61_instagram.jpg",
    ("simple_b", True): "62_creation.jpg",
    ("share_more", True): "63_select.jpg",
    ("multiple_1", True): "64_select_ok.jpg",
    ("multiple_2", True): "65_deux_choisies.jpg",
    ("multiple_2", False): "66_bouton_ecarte.jpg",
    ("editeur_vibe", False): "67_carrousel_editeur.jpg",
    ("editeur", False): "68_editeur_ok.jpg",
    ("legende", False): "69_carrousel_legende.jpg",
    ("abandon", False): "71_abandon.jpg",
    ("multiple_apres", False): "72_apres_discard.jpg",
    ("multiple_apres", True): "73_bouton_range.jpg",
    ("simple_a", True): "74_select_annule.jpg",
}
TRANSITIONS: dict[str, list[tuple[Zone, str]]] = {
    "fil": [(CREATION.cible_creer, "simple_b")],
    "simple_b": [
        (POST.cible_select, "share_more"),
        (POST.cible_fermer_selecteur, "fil"),
    ],
    "share_more": [(POST.cible_ok_dialogue, "multiple_1")],
    "multiple_1": [
        (POST.cases[1].cible, "multiple_2"),
        # Pas releve : « Cancel » ramene en selection simple, comme depuis deux medias.
        (POST.cible_select, "simple_b"),
    ],
    "multiple_2": [(POST.cible_suivant, "editeur_vibe")],
    "editeur_vibe": [(POST.cible_ok_dialogue, "editeur")],
    "editeur": [
        (POST.cible_suivant_editeur, "legende"),
        (POST.cible_fermer_editeur, "abandon"),
    ],
    "legende": [
        (POST.cible_retour_legende, "editeur"),
        (POST.cible_partager, "publie"),
    ],
    "abandon": [(POST.cible_abandonner, "multiple_apres")],
    "multiple_apres": [(POST.cible_select, "simple_a")],
    "simple_a": [(POST.cible_fermer_selecteur, "fil")],
}


class TelephoneCarrousel:
    """Un ecran, le bouton AssistiveTouch, et des gestes qui les changent comme au releve."""

    def __init__(self) -> None:
        self.ecran = "fil"
        self.bouton_au_coin = True
        self.primitives: list[Primitive] = []
        self.taps_sur_le_bouton: list[Tap] = []
        self.taps_sans_effet: list[tuple[str, Tap]] = []
        self.sur_la_legende: list[Primitive] = []
        self.publie = False

    def capture(self) -> Capture:
        if self.ecran == "legende" and self.bouton_au_coin:
            donnees = _bouton_au_coin("69_carrousel_legende.jpg")
        else:
            donnees = (RELEVE / CAPTURES[(self.ecran, self.bouton_au_coin)]).read_bytes()
        return Capture(donnees, 750, 1334, 0.0)

    def _bouton(self) -> Zone:
        return BOUTON_COIN if self.bouton_au_coin else BOUTON_MILIEU

    def executer(self, primitive: Primitive) -> Accuse:
        self.primitives.append(primitive)
        if self.ecran == "legende":
            self.sur_la_legende.append(primitive)
        if isinstance(primitive, Balayage) and self._bouton().contient(
            primitive.x1, primitive.y1
        ):
            if self.bouton_au_coin and primitive.y2 > 700:
                self.bouton_au_coin = False
            elif not self.bouton_au_coin and primitive.y2 < 60:
                self.bouton_au_coin = True
        if isinstance(primitive, Tap):
            if self._bouton().contient(primitive.x, primitive.y):
                self.taps_sur_le_bouton.append(primitive)
                return Accuse(primitive, confirme=True)
            for zone, vers in TRANSITIONS[self.ecran]:
                if zone.contient(primitive.x, primitive.y):
                    if vers == "publie":
                        self.publie, vers = True, "fil"
                    self.ecran = vers
                    break
            else:
                self.taps_sans_effet.append((self.ecran, primitive))
        return Accuse(primitive, confirme=True)


def _executant(telephone: TelephoneCarrousel, **options: bool) -> ExecutantReel:
    horloge = Horloge()
    executant = ExecutantReel(
        telephone,  # type: ignore[arg-type]
        attendre=horloge.attendre,
        horloge=horloge,
        permissions=Permissions(**options),
    )
    executant._n.surface = Ecran.FIL
    executant.publication.medias_publication = {
        0: (
            (RELEVE / "medias" / "carrousel_b.jpg").read_bytes(),
            (RELEVE / "medias" / "carrousel_a.jpg").read_bytes(),
        )
    }
    return executant


CARROUSEL = DemandeAction("publier_carrousel", 30.0, "rang 0", rang=0)


def test_a_blanc_le_carrousel_choisit_ses_medias_dans_l_ordre_puis_revient() -> None:
    telephone = TelephoneCarrousel()
    resultat = _executant(telephone, publication_a_blanc=True).executer(CARROUSEL)
    assert (resultat.issue, resultat.raison) == (IssueAction.ECHOUEE, PUBLICATION_A_BLANC)
    assert telephone.ecran == "fil" and not telephone.publie
    assert telephone.bouton_au_coin and telephone.taps_sur_le_bouton == []
    assert telephone.taps_sans_effet == []
    assert not any(isinstance(p, Tap) and p.y >= 1215 for p in telephone.sur_la_legende)
    # A, deuxieme media, touchee dans le coin de sa case, loin de sa pastille.
    assert any(
        isinstance(p, Tap) and POST.cases[1].cible.contient(p.x, p.y)
        for p in telephone.primitives
    )


def test_permis_le_carrousel_part_par_share_bouton_range() -> None:
    telephone = TelephoneCarrousel()
    resultat = _executant(telephone, publier=True).executer(CARROUSEL)
    assert resultat.issue is IssueAction.FAITE
    assert telephone.publie and telephone.bouton_au_coin
    assert telephone.taps_sur_le_bouton == []


def test_un_seul_media_ne_fait_pas_un_carrousel() -> None:
    telephone = TelephoneCarrousel()
    executant = _executant(telephone, publier=True)
    executant.publication.medias_publication = {
        0: executant.publication.medias_publication[0][:1]
    }
    resultat = executant.executer(CARROUSEL)
    assert resultat.raison == "un carrousel demande au moins deux medias"
    assert telephone.primitives == []


def test_un_media_absent_de_la_galerie_arrete_tout_sans_rien_publier() -> None:
    telephone = TelephoneCarrousel()
    executant = _executant(telephone, publier=True)
    b, _ = executant.publication.medias_publication[0]
    # Une capture du profil, absente de la galerie (des copies de neutre_a, elles, y sont).
    absente = (RELEVE / "13_profil_post_ouvert.jpg").read_bytes()
    executant.publication.medias_publication = {0: (b, absente)}
    resultat = executant.executer(CARROUSEL)
    assert resultat.raison == "un media depose n'est pas dans la galerie"
    assert not telephone.publie and telephone.ecran == "fil"
    assert telephone.bouton_au_coin


def test_la_legende_se_quitte_par_son_chevron_en_haut() -> None:
    # La legende du carrousel a son en-tete en haut (y 45), celle du post 40 plus bas.
    telephone = TelephoneCarrousel()
    _executant(telephone, publication_a_blanc=True).executer(CARROUSEL)
    chevron = decalee(POST.cible_retour_legende, 0)
    assert any(
        isinstance(p, Tap) and chevron.contient(p.x, p.y) for p in telephone.sur_la_legende
    )
