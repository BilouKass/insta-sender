"""Lire les ecrans de creation d'un post : selecteur, editeur, legende, musique, abandon.

Releve du 2026-11-30 sur le 1953 (iPhone SE 750 x 1334, mode clair), captures 32 a 43
de `captures/releve_publication/` (hors depot), avec une capture d'ecran deposee par ALI
dans la galerie. Rien n'a ete publie : le parcours s'est arrete devant « Share », puis
le chevron, la croix et « Discard » l'ont defait.

- **« New post »** (le selecteur) : bandeau noir, « New post » au centre, « Next » bleu
  en haut a droite, l'apercu du media choisi, puis la grille « Recents » : la premiere
  case ouvre l'appareil photo, la deuxieme (190-374 x 974-1156) est le media le plus
  recent, choisi d'office et voile de blanc : il se reconnait par correlation.
  L'en-tete est en haut (y 45) sans barre d'etat, 40 pixels plus bas (y 85) avec
  elle ; la grille, elle, ne bouge pas. **« Next » est sous le
  bouton AssistiveTouch** quand celui-ci est dans son coin : il faut l'ecarter avant,
  et `suivant_visible` dit si « Next » se voit.
- **Editeur du post** : le media, une croix (68, 68), une musique suggeree en haut, la
  rangee d'outils (Audio, Text, Overlay, Filter, Edit), et la pilule bleue « Next »
  en bas a droite (647, 1262). La croix ouvre l'abandon.
- **Legende** (« New post », fond blanc) : le chevron (59, 85), l'apercu, « Add a
  caption... » (y 690), « Add audio » et deux musiques suggerees (y 1080), puis
  **« Share »**, le grand bouton bleu du bas, qui PUBLIE.
- **Saisie de la legende** (« Caption ») : feuille blanche en haut, le texte, « OK »
  bleu en haut a droite (675, 85), lui aussi sous le coin d'AssistiveTouch.
- **Feuille de musique** : feuille sombre, « Cancel » et « Done » bleus (y 610), la
  forme d'onde, « Change Audio ». « Done » garde la musique et ramene a la legende.
- **Abandon** : « If you go back now, your image edits will be discarded. »,
  « Discard » rouge (375, 1014), « Save draft » (y 1122), « Cancel ». On ne garde
  jamais de brouillon : « Save draft » est interdit.

Une fonction pure : une capture et un catalogue en entree, aucun acces a l'appareil.
"""

from __future__ import annotations

import io
from dataclasses import dataclass

import numpy as np

from insta_sender.perception.ecran_reels import Zone
from insta_sender.transport.modeles import Capture

DECALAGES_EN_TETE = (0, 40)
"""L'en-tete de « New post » sans barre d'etat, puis avec elle."""

COTE_GRILLE = 8
"""Les moyennes de gris d'une case, en huit par huit, pour reconnaitre un media."""

RESSEMBLANCE_MIN = 0.9
"""La correlation au-dela de laquelle la case est notre media : 0,95 et 0,99 relevees
sous le voile blanc de la selection, 0,36 au plus pour un autre media."""


def decalee(zone: Zone, dy: int) -> Zone:
    """La zone descendue de `dy` pixels."""
    return Zone(zone.x0, zone.y0 + dy, zone.x1, zone.y1 + dy)


@dataclass(frozen=True, kw_only=True)
class CataloguePost:
    """Ou regarder et ou toucher pour creer un post, pour une taille de capture."""

    largeur: int = 750
    hauteur: int = 1334

    # La camera, quand la creation s'ouvre en mode STORY.
    cible_mode_post: Zone
    """Le libelle POST de la pilule des modes (257, 1277), releve du 2026-11-30."""
    interdits_camera: tuple[Zone, ...]
    """Le declencheur et LIVE : jamais touches."""

    # « New post », en-tete sans barre d'etat (decale de 40 avec elle).
    bandeau: Zone
    titre: Zone
    suivant: Zone
    part_suivant_bleu: float = 0.15
    """« Next » bleu : 0,25 et 0,27 releves ; 0,03 au plus sous AssistiveTouch."""
    cible_suivant: Zone
    cible_fermer_selecteur: Zone
    case_camera: Zone
    icone_camera: Zone
    case_recente: Zone
    """Le media le plus recent, choisi d'office, dans la grille qui ne bouge pas."""
    bouton_select: Zone
    cible_select: Zone
    interdits_selecteur: tuple[Zone, ...]
    """LIVE dans la pilule des modes : un direct public."""

    # L'editeur du post.
    pilule_suivant: Zone
    bas_noir: Zone
    cible_suivant_editeur: Zone
    cible_fermer_editeur: Zone

    # La legende.
    haut_blanc: Zone
    bouton_partager: Zone
    part_partager_bleu: float = 0.8
    """« Share » : 0,98 releve ; 0,93 sur la fenetre des cookies, ecartee par le haut."""
    cible_partager: Zone
    """« Share » : la seule cible qui publie, touchee seulement si c'est permis."""
    cible_retour_legende: Zone
    cible_champ_legende: Zone
    vignette_audio: Zone
    cible_audio_suggere: Zone
    interdits_legende: tuple[Zone, ...]
    """La rangee de « Share », sauf quand on publie expres."""

    # La saisie de la legende.
    feuille_blanche: Zone
    voile: Zone
    ok: Zone
    cible_ok: Zone

    # La feuille de musique.
    annuler_musique: Zone
    fini_musique: Zone
    bandeau_musique: Zone
    cible_fini_musique: Zone
    cible_annuler_musique: Zone

    # L'abandon.
    abandonner: Zone
    fond_abandon: Zone
    cible_abandonner: Zone
    interdits_abandon: tuple[Zone, ...]
    """« Save draft » : on ne garde jamais de brouillon."""


CATALOGUE_POST_750X1334 = CataloguePost(
    cible_mode_post=Zone(235, 1265, 280, 1290),
    interdits_camera=(Zone(290, 1050, 460, 1225), Zone(540, 1240, 640, 1315)),
    bandeau=Zone(100, 10, 280, 40),
    titre=Zone(290, 25, 460, 65),
    suivant=Zone(645, 30, 705, 60),
    cible_suivant=Zone(650, 32, 700, 58),
    cible_fermer_selecteur=Zone(39, 25, 79, 65),
    case_camera=Zone(5, 980, 180, 1150),
    icone_camera=Zone(70, 1045, 115, 1085),
    case_recente=Zone(192, 976, 372, 1154),
    bouton_select=Zone(545, 890, 715, 945),
    cible_select=Zone(580, 900, 690, 935),
    interdits_selecteur=(Zone(640, 1250, 750, 1310),),
    pilule_suivant=Zone(590, 1240, 625, 1280),
    bas_noir=Zone(20, 1240, 560, 1320),
    cible_suivant_editeur=Zone(610, 1245, 690, 1280),
    cible_fermer_editeur=Zone(48, 48, 88, 88),
    haut_blanc=Zone(100, 10, 650, 60),
    bouton_partager=Zone(60, 1235, 690, 1290),
    cible_partager=Zone(150, 1245, 600, 1285),
    cible_retour_legende=Zone(39, 65, 79, 105),
    cible_champ_legende=Zone(60, 675, 400, 705),
    vignette_audio=Zone(25, 1062, 60, 1098),
    cible_audio_suggere=Zone(80, 1065, 250, 1095),
    interdits_legende=(Zone(0, 1215, 750, 1334),),
    feuille_blanche=Zone(0, 120, 750, 440),
    voile=Zone(0, 470, 300, 640),
    ok=Zone(645, 70, 705, 100),
    cible_ok=Zone(650, 72, 700, 98),
    annuler_musique=Zone(30, 595, 140, 625),
    fini_musique=Zone(630, 595, 720, 625),
    bandeau_musique=Zone(0, 660, 750, 700),
    cible_fini_musique=Zone(645, 598, 705, 622),
    cible_annuler_musique=Zone(40, 598, 125, 622),
    abandonner=Zone(330, 1000, 420, 1030),
    fond_abandon=Zone(20, 960, 730, 980),
    cible_abandonner=Zone(300, 1000, 450, 1030),
    interdits_abandon=(Zone(0, 1080, 750, 1170),),
)
"""Releve sur le telephone 1953 le 2026-11-30 : iPhone SE, Instagram sous iOS 26.1."""


@dataclass(frozen=True)
class EcranPost:
    """Ce que la capture dit de la creation d'un post."""

    est_selecteur: bool
    """« New post » : le choix du media."""
    decalage: int | None
    """L'en-tete de « New post » : 0 sans barre d'etat, 40 avec ; None ailleurs."""
    suivant_visible: bool
    """« Next » se voit : AssistiveTouch n'est pas dessus."""
    est_editeur: bool
    est_legende: bool
    audio_propose: bool
    """Des musiques suggerees sous « Add audio », sur la legende."""
    est_saisie: bool
    """« Caption » : la legende en cours de saisie."""
    est_feuille_musique: bool
    est_abandon: bool
    grille_recente: tuple[float, ...] | None
    """Le media le plus recent, en 8 x 8 moyennes de gris, sous le voile de la selection."""

    @property
    def dans_la_creation(self) -> bool:
        """Un ecran du post, d'ou les retours ramenent au fil."""
        return (
            self.est_selecteur
            or self.est_editeur
            or self.est_legende
            or self.est_saisie
            or self.est_feuille_musique
            or self.est_abandon
        )


def lire_ecran_post(
    capture: Capture, catalogue: CataloguePost = CATALOGUE_POST_750X1334
) -> EcranPost:
    """Lit la capture ; leve `ValueError` si sa taille n'est pas celle du catalogue."""
    from PIL import Image

    image = Image.open(io.BytesIO(capture.donnees)).convert("RGB")
    if image.size != (catalogue.largeur, catalogue.hauteur):
        raise ValueError(
            f"capture de {image.size[0]} x {image.size[1]}, le catalogue attend "
            f"{catalogue.largeur} x {catalogue.hauteur}"
        )
    rvb = np.asarray(image).astype(float)
    gris = rvb.mean(axis=2)

    def tranche(zone: Zone) -> np.ndarray:
        return gris[zone.y0 : zone.y1, zone.x0 : zone.x1]

    def moyenne(zone: Zone) -> float:
        return float(tranche(zone).mean())

    def part_claire(zone: Zone) -> float:
        return float((tranche(zone) > 200).mean())

    def part_sombre(zone: Zone) -> float:
        return float((tranche(zone) < 60).mean())

    def part_bleue(zone: Zone, ecart: float = 80) -> float:
        couleurs = rvb[zone.y0 : zone.y1, zone.x0 : zone.x1]
        return float(((couleurs[..., 2] - couleurs[..., 0]) > ecart).mean())

    def part_rouge(zone: Zone) -> float:
        couleurs = rvb[zone.y0 : zone.y1, zone.x0 : zone.x1]
        return float(((couleurs[..., 0] - couleurs[..., 1]) > 70).mean())

    grille = (
        part_sombre(catalogue.case_camera) >= 0.85
        and part_claire(catalogue.icone_camera) >= 0.6
    )
    decalage: int | None = None
    if grille:
        for dy in DECALAGES_EN_TETE:
            if moyenne(decalee(catalogue.bandeau, dy)) < 25 and (
                0.05 <= part_claire(decalee(catalogue.titre, dy)) <= 0.3
            ):
                decalage = dy
                break
    est_selecteur = decalage is not None
    suivant_visible = est_selecteur and (
        part_bleue(decalee(catalogue.suivant, decalage or 0)) >= catalogue.part_suivant_bleu
    )
    est_editeur = (
        part_bleue(catalogue.pilule_suivant) >= 0.6 and moyenne(catalogue.bas_noir) < 30
    )
    est_legende = (
        part_bleue(catalogue.bouton_partager) >= catalogue.part_partager_bleu
        and part_claire(catalogue.haut_blanc) >= 0.9
    )
    est_saisie = (
        part_bleue(catalogue.ok) >= 0.15
        and part_claire(catalogue.feuille_blanche) >= 0.95
        and moyenne(catalogue.voile) < 120
    )
    est_feuille_musique = (
        part_bleue(catalogue.fini_musique, 40) >= 0.25
        and part_bleue(catalogue.annuler_musique, 40) >= 0.25
        and moyenne(catalogue.bandeau_musique) < 50
    )
    est_abandon = (
        part_rouge(catalogue.abandonner) >= 0.1 and moyenne(catalogue.fond_abandon) < 60
    )
    return EcranPost(
        est_selecteur=est_selecteur,
        decalage=decalage,
        suivant_visible=suivant_visible,
        est_editeur=est_editeur,
        est_legende=est_legende,
        audio_propose=est_legende and part_claire(catalogue.vignette_audio) < 0.5,
        est_saisie=est_saisie,
        est_feuille_musique=est_feuille_musique,
        est_abandon=est_abandon,
        grille_recente=grille_de(gris, catalogue.case_recente) if est_selecteur else None,
    )


def grille_de(gris: np.ndarray, zone: Zone) -> tuple[float, ...]:
    """Les moyennes de gris d'une zone, en `COTE_GRILLE` par `COTE_GRILLE`."""
    n = COTE_GRILLE
    tranche = gris[zone.y0 : zone.y1, zone.x0 : zone.x1]
    hauteur, largeur = tranche.shape
    return tuple(
        float(
            tranche[
                j * hauteur // n : (j + 1) * hauteur // n,
                i * largeur // n : (i + 1) * largeur // n,
            ].mean()
        )
        for j in range(n)
        for i in range(n)
    )


def grille_du_fichier(donnees: bytes, zone: Zone) -> tuple[float, ...]:
    """La grille qu'aurait un media dans `zone`, rogne au centre comme la galerie le fait."""
    from PIL import Image

    image = Image.open(io.BytesIO(donnees)).convert("L")
    largeur, hauteur = image.size
    cible = (zone.x1 - zone.x0) / (zone.y1 - zone.y0)
    if largeur / hauteur > cible:
        garde = round(hauteur * cible)
        image = image.crop(((largeur - garde) // 2, 0, (largeur + garde) // 2, hauteur))
    else:
        garde = round(largeur / cible)
        image = image.crop((0, (hauteur - garde) // 2, largeur, (hauteur + garde) // 2))
    image = image.resize((zone.x1 - zone.x0, zone.y1 - zone.y0))
    gris = np.asarray(image).astype(float)
    return grille_de(gris, Zone(0, 0, zone.x1 - zone.x0, zone.y1 - zone.y0))


def ressemblance(attendue: tuple[float, ...], observee: tuple[float, ...]) -> float:
    """La correlation des deux grilles, insensible au voile blanc de la selection.

    La case choisie est eclaircie (observee ~ 0,4 x attendue + 150) : un ecart absolu ne
    la reconnait pas, une correlation si. Un media uniforme ne se reconnait pas (0).
    """
    a = np.asarray(attendue)
    b = np.asarray(observee)
    if a.std() < 1.0 or b.std() < 1.0:
        return 0.0
    return float(np.corrcoef(a, b)[0, 1])
