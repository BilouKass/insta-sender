"""Publier une story et consulter son profil, joues sur un faux telephone fait du releve.

Le faux telephone montre les vraies captures du 1953 (`captures/releve_publication/`,
2026-11-30, hors depot) et passe d'un ecran a l'autre selon ou tombe chaque tap, comme
Instagram l'a fait pendant le releve. Rien n'a ete publie pendant le releve : l'ecran
« publie » est ici le fil, ce que l'on attend apres « Your story » (a confirmer en reel).
"""

from __future__ import annotations

import io
from functools import cache
from pathlib import Path

import pytest
from PIL import Image

from insta_sender.action.executant import DemandeAction, IssueAction
from insta_sender.action.reel import (
    PUBLICATION_A_BLANC,
    PUBLICATION_DESACTIVEE,
    AssistiveBloque,
    ExecutantReel,
    Permissions,
)
from insta_sender.perception.ecran_creation import CATALOGUE_CREATION_750X1334 as CREATION
from insta_sender.perception.ecran_fil import CATALOGUE_FIL_750X1334 as FIL
from insta_sender.perception.ecran_post import CATALOGUE_POST_750X1334 as POST
from insta_sender.perception.ecran_post import decalee
from insta_sender.perception.ecrans import Ecran
from insta_sender.perception.geometrie import Zone
from insta_sender.transport.modeles import Accuse, Balayage, Capture, Primitive, Tap, Texte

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
    "camera": [
        (CREATION.cible_galerie, "selecteur"),
        (CREATION.cible_fermer_camera, "fil"),
        (POST.cible_mode_post, "p_selecteur"),
    ],
    "selecteur": [
        *((cible, "selecteur>editeur") for cible in CREATION.cibles_selecteur),
        (CREATION.cible_fermer_selecteur, "camera"),
    ],
    "editeur": [
        (CREATION.cible_publier_story, "publie"),
        (CREATION.cible_fermer_editeur, "selecteur"),
    ],
    "profil": [(FIL.cible_onglet_accueil, "fil")],
    # Le post, releve du 2026-11-30 (captures 32 a 43).
    "p_selecteur": [
        (POST.cible_suivant, "p_editeur"),
        (POST.cible_fermer_selecteur, "fil"),
        (CREATION.cible_mode_story, "camera"),
    ],
    "p_selecteur_bas": [
        (decalee(POST.cible_suivant, 40), "p_editeur"),
        (decalee(POST.cible_fermer_selecteur, 40), "fil"),
    ],
    "p_editeur": [
        (POST.cible_suivant_editeur, "p_legende"),
        (POST.cible_fermer_editeur, "p_abandon"),
    ],
    "p_legende": [
        (POST.cible_champ_legende, "p_saisie"),
        (POST.cible_audio_suggere, "p_musique"),
        (decalee(POST.cible_retour_legende, 40), "p_editeur"),
        (POST.cible_partager, "publie"),
    ],
    "p_saisie": [(decalee(POST.cible_ok, 40), "p_legende")],
    "p_musique": [
        (POST.cible_fini_musique, "p_legende_musique"),
        (POST.cible_annuler_musique, "p_legende"),
    ],
    "p_legende_musique": [
        (decalee(POST.cible_retour_legende, 40), "p_editeur"),
        (POST.cible_partager, "publie"),
    ],
    "p_abandon": [(POST.cible_abandonner, "p_transition")],
    "p_transition": [],
}
ECRANS_POST = {
    # ecran : (capture, bouton AssistiveTouch au milieu du bord droit sur la capture)
    "fil": ("43_retour_4.jpg", True),
    "camera": ("32_creation.jpg", True),
    "p_selecteur": ("33_new_post.jpg", True),
    "p_selecteur_bas": ("42_retour_3.jpg", True),
    "p_editeur": ("34_post_edition.jpg", True),
    "p_legende": ("35_post_legende.jpg", True),
    "p_saisie": ("36_post_legende_saisie.jpg", True),
    "p_musique": ("38_post_musique.jpg", True),
    "p_legende_musique": ("39_post_avec_musique.jpg", True),
    "p_abandon": ("41_retour_2.jpg", True),
}
BOUTON_MILIEU = Zone(628, 446, 745, 564)
BOUTON_COIN = Zone(628, 5, 745, 123)


@cache
def _bouton_au_coin(nom: str) -> bytes:
    """La capture, le bouton AssistiveTouch remis dans son coin (sur « Next » ou « OK »).

    Le releve du post a ete fait bouton ecarte : on le recolle dans le coin, et sa place
    au bord droit prend la couleur de la colonne voisine, ligne par ligne.
    """
    image = Image.open(RELEVE / nom).convert("RGB")
    milieu = (BOUTON_MILIEU.x0, BOUTON_MILIEU.y0, BOUTON_MILIEU.x1, BOUTON_MILIEU.y1)
    image.paste(image.crop(milieu), (BOUTON_COIN.x0, BOUTON_COIN.y0))
    for y in range(BOUTON_MILIEU.y0, BOUTON_MILIEU.y1):
        couleur = image.getpixel((BOUTON_MILIEU.x0 - 1, y))
        for x in range(BOUTON_MILIEU.x0, BOUTON_MILIEU.x1):
            image.putpixel((x, y), couleur)
    tampon = io.BytesIO()
    image.save(tampon, format="JPEG", quality=92)
    return tampon.getvalue()


@cache
def _fondu(bouton_au_coin: bool) -> bytes:
    """L'editeur et « New post » a moitie l'un dans l'autre, comme apres « Discard »."""
    images = []
    for nom in ("34_post_edition.jpg", "42_retour_3.jpg"):
        donnees = _bouton_au_coin(nom) if bouton_au_coin else (RELEVE / nom).read_bytes()
        images.append(Image.open(io.BytesIO(donnees)).convert("RGB"))
    tampon = io.BytesIO()
    Image.blend(images[0], images[1], 0.5).save(tampon, format="JPEG", quality=92)
    return tampon.getvalue()


class TelephoneDuReleve:
    """Un ecran courant, et des taps qui le changent comme pendant le releve.

    Pour le post, le telephone suit aussi le bouton AssistiveTouch : dans son coin, il
    cache « Next » et « OK » ; un tap sur lui est note (il ouvrirait son menu), et un
    glissement qui part de lui le deplace, comme sur le 1953.
    """

    def __init__(
        self, ecran: str = "fil", mode_post: bool = False, releve_post: bool = False
    ) -> None:
        self.ecran = ecran
        self.mode_post = mode_post
        """Le « + » rouvre la creation en mode POST, comme apres le releve du 2026-11-30."""
        self.releve_post = releve_post
        """Les captures du releve du post (bouton ecarte possible) plutot que de la story."""
        self.bouton_au_coin = True
        self.primitives: list[Primitive] = []
        self.sur_l_editeur: list[Primitive] = []
        """Les gestes partis pendant que l'editeur de la story etait affiche."""
        self.sur_la_legende: list[Primitive] = []
        """Les gestes partis pendant que la legende du post etait affichee."""
        self.taps_sur_le_bouton: list[Tap] = []
        self.textes: list[str] = []
        self.publie = False
        self.captures = 0
        self.fondu = 2
        """Les captures du fondu apres « Discard », avant « New post » (essai reel)."""

    def capture(self) -> Capture:
        self.captures += 1
        if self.ecran == "p_transition":
            self.fondu -= 1
            if self.fondu <= 0:
                self.ecran = "p_selecteur_bas"
            return Capture(_fondu(self.bouton_au_coin), 750, 1334, 0.0)
        if self.releve_post and self.ecran in ECRANS_POST:
            nom, _ = ECRANS_POST[self.ecran]
            if self.bouton_au_coin:
                donnees = _bouton_au_coin(nom)
            else:
                donnees = (RELEVE / nom).read_bytes()
            return Capture(donnees, 750, 1334, 0.0)
        return Capture((RELEVE / ECRANS[self.ecran]).read_bytes(), 750, 1334, 0.0)

    def _bouton(self) -> Zone:
        return BOUTON_COIN if self.bouton_au_coin else BOUTON_MILIEU

    def executer(self, primitive: Primitive) -> Accuse:
        self.primitives.append(primitive)
        if self.ecran == "editeur":
            self.sur_l_editeur.append(primitive)
        if self.ecran.startswith("p_legende"):
            self.sur_la_legende.append(primitive)
        if isinstance(primitive, Texte) and self.ecran == "p_saisie":
            self.textes.append(primitive.texte)
        if isinstance(primitive, Balayage) and self._bouton().contient(
            primitive.x1, primitive.y1
        ):
            if self.bouton_au_coin and primitive.y2 > 700:
                self.bouton_au_coin = False
            elif not self.bouton_au_coin and primitive.y2 < 60:
                self.bouton_au_coin = True
        if isinstance(primitive, Tap):
            if self.releve_post and self._bouton().contient(primitive.x, primitive.y):
                self.taps_sur_le_bouton.append(primitive)
                return Accuse(primitive, confirme=True)
            for zone, vers in TRANSITIONS[self.ecran]:
                if zone.x0 <= primitive.x < zone.x1 and zone.y0 <= primitive.y < zone.y1:
                    if vers == "publie":
                        self.publie, vers = True, "fil"
                    if vers == "camera" and self.ecran == "fil" and self.mode_post:
                        vers = "p_selecteur" if self.releve_post else "new_post"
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
        permissions=Permissions(**options),
    )
    executant._n.surface = Ecran.FIL  # le releve n'a pas d'ecran des Reels
    executant.publication.medias_publication = {
        0: ((RELEVE / "medias" / "neutre_a.jpg").read_bytes(),)
    }
    return executant


STORY = DemandeAction("publier_story_modele", 25.0, "rang 0", rang=0)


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
    executant.publication.medias_publication = {
        0: ((RELEVE / "13_profil_post_ouvert.jpg").read_bytes(),)
    }
    resultat = executant.executer(STORY)
    assert resultat.issue is IssueAction.ECHOUEE
    assert resultat.raison == "un media depose n'est pas dans la galerie"
    assert not telephone.publie and telephone.ecran == "fil"


def test_sans_media_depose_pour_ce_rang_aucun_geste() -> None:
    telephone = TelephoneDuReleve()
    executant = _executant(telephone, publier=True)
    resultat = executant.executer(
        DemandeAction("publier_story_lifestyle", 25.0, "rang 4", rang=4)
    )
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


# -- le post -----------------------------------------------------------------------

POST_DEMANDE = DemandeAction("publier_post", 25.0, "rang 0", rang=0)
CAPTURE_POST = RELEVE / "medias" / "capture_post_1.jpg"


def _executant_post(telephone: TelephoneDuReleve, **options: bool) -> ExecutantReel:
    executant = _executant(telephone, **options)
    executant.publication.medias_publication = {0: (CAPTURE_POST.read_bytes(),)}
    executant.publication.legendes_publication = {0: "Bonjour"}
    return executant


def _rang(telephone: TelephoneDuReleve, cherche: type) -> list[int]:
    return [i for i, p in enumerate(telephone.primitives) if isinstance(p, cherche)]


def _partages(telephone: TelephoneDuReleve) -> list[Primitive]:
    """Les taps partis dans la rangee de « Share », sur la legende."""
    return [p for p in telephone.sur_la_legende if isinstance(p, Tap) and p.y >= 1215]


def test_sans_permission_le_post_ne_s_ouvre_pas() -> None:
    telephone = TelephoneDuReleve(releve_post=True)
    resultat = _executant_post(telephone).executer(POST_DEMANDE)
    assert (resultat.issue, resultat.raison) == (IssueAction.ECHOUEE, PUBLICATION_DESACTIVEE)
    assert telephone.primitives == []


def test_a_blanc_le_post_va_jusqu_a_share_puis_revient_bouton_range() -> None:
    telephone = TelephoneDuReleve(releve_post=True)
    resultat = _executant_post(telephone, publication_a_blanc=True).executer(POST_DEMANDE)
    assert (resultat.issue, resultat.raison) == (IssueAction.ECHOUEE, PUBLICATION_A_BLANC)
    assert telephone.ecran == "fil" and not telephone.publie
    assert telephone.bouton_au_coin and telephone.taps_sur_le_bouton == []
    assert telephone.textes == ["Bonjour"]
    assert _partages(telephone) == []
    assert len(_rang(telephone, Balayage)) == 2  # ecarte, puis range


def test_permis_le_post_est_publie_par_share_bouton_deja_range() -> None:
    telephone = TelephoneDuReleve(releve_post=True)
    resultat = _executant_post(telephone, publier=True).executer(POST_DEMANDE)
    assert resultat.issue is IssueAction.FAITE
    assert telephone.publie and telephone.ecran == "fil"
    assert telephone.bouton_au_coin and telephone.taps_sur_le_bouton == []
    (share,) = _partages(telephone)
    assert isinstance(share, Tap) and POST.cible_partager.contient(share.x, share.y)
    # Le bouton est range sur la legende, avant « Share ».
    assert _rang(telephone, Balayage)[-1] < telephone.primitives.index(share)


def test_la_musique_suggeree_s_ajoute_si_on_la_veut() -> None:
    telephone = TelephoneDuReleve(releve_post=True)
    executant = _executant_post(telephone, publication_a_blanc=True)
    executant.publication._musique_post = True
    resultat = executant.executer(POST_DEMANDE)
    assert resultat.raison == PUBLICATION_A_BLANC
    assert any(
        isinstance(p, Tap) and POST.cible_fini_musique.contient(p.x, p.y)
        for p in telephone.primitives
    )
    assert telephone.ecran == "fil" and telephone.bouton_au_coin


def test_un_autre_media_en_tete_de_new_post_n_est_jamais_choisi() -> None:
    telephone = TelephoneDuReleve(releve_post=True)
    executant = _executant_post(telephone, publier=True)
    # Une image absente de la galerie releve (les copies de neutre_a, elles, y sont).
    executant.publication.medias_publication = {
        0: ((RELEVE / "medias" / "carrousel_b.jpg").read_bytes(),)
    }
    resultat = executant.executer(POST_DEMANDE)
    assert resultat.raison == "un media depose n'est pas dans la galerie"
    assert telephone.ecran == "fil" and not telephone.publie
    assert _rang(telephone, Balayage) == []  # le bouton n'a pas bouge


def test_une_creation_rouverte_en_mode_post_va_droit_a_new_post() -> None:
    telephone = TelephoneDuReleve(mode_post=True, releve_post=True)
    resultat = _executant_post(telephone, publication_a_blanc=True).executer(POST_DEMANDE)
    assert resultat.raison == PUBLICATION_A_BLANC
    assert not any(
        isinstance(p, Tap) and POST.cible_mode_post.contient(p.x, p.y)
        for p in telephone.primitives
    )


class BoutonColle(TelephoneDuReleve):
    """Un AssistiveTouch qui ne se laisse pas glisser."""

    def executer(self, primitive: Primitive) -> Accuse:
        if isinstance(primitive, Balayage):
            self.primitives.append(primitive)
            return Accuse(primitive, confirme=True)
        return super().executer(primitive)


def test_un_bouton_qui_ne_s_ecarte_pas_arrete_le_post_sans_toucher_next() -> None:
    telephone = BoutonColle(releve_post=True)
    resultat = _executant_post(telephone, publier=True).executer(POST_DEMANDE)
    assert (resultat.issue, resultat.raison) == (
        IssueAction.ECHOUEE,
        "AssistiveTouch ne s'ecarte pas",
    )
    assert telephone.taps_sur_le_bouton == [] and telephone.ecran == "fil"


class BoutonQuiResteAuMilieu(TelephoneDuReleve):
    """Un AssistiveTouch qui s'ecarte, puis ne revient plus dans son coin."""

    def executer(self, primitive: Primitive) -> Accuse:
        if isinstance(primitive, Balayage) and not self.bouton_au_coin:
            self.primitives.append(primitive)
            return Accuse(primitive, confirme=True)
        return super().executer(primitive)


def test_un_bouton_qui_ne_se_range_pas_arrete_la_session() -> None:
    telephone = BoutonQuiResteAuMilieu(releve_post=True)
    with pytest.raises(AssistiveBloque, match="pas range"):
        _executant_post(telephone, publier=True).executer(POST_DEMANDE)
    assert not telephone.publie


def test_le_media_de_la_story_se_trouve_aussi_plus_loin_dans_la_galerie() -> None:
    # 2026-12-01 : les medias du jour sont deposes ensemble le matin ; celui d'une
    # story n'est pas forcement le plus recent. Ici, la photo de la quatrieme case.
    zone = CREATION.cases_selecteur[3]
    cadre = (zone.x0, zone.y0, zone.x1, zone.y1)
    image = Image.open(RELEVE / "04_story_galerie.jpg").crop(cadre)
    tampon = io.BytesIO()
    image.save(tampon, format="JPEG", quality=95)
    telephone = TelephoneDuReleve()
    executant = _executant(telephone, publication_a_blanc=True)
    executant.publication.medias_publication = {0: (tampon.getvalue(),)}
    resultat = executant.executer(STORY)
    assert resultat.raison == PUBLICATION_A_BLANC
    cible = CREATION.cibles_selecteur[3]
    assert any(isinstance(p, Tap) and cible.contient(p.x, p.y) for p in telephone.primitives)
