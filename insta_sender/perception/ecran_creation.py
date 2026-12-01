"""Lire les ecrans de creation d'une story, et ceux qui l'entourent.

Chantier B du 2026-11-30. Releve sur le 1953 (iPhone SE 750 x 1334, mode clair), avec
une image neutre deposee par ALI dans la galerie, `captures/releve_publication/`, hors
depot. Rien n'a ete publie : la story s'est arretee a son editeur, puis la croix.

- **Fenetre des cookies** : a l'ouverture d'Instagram, « Allow the use of cookies by
  Instagram? », fond blanc, « Decline optional cookies » (gris, y 1163) au-dessus de
  « Allow all cookies » (bleu, y 1258). On refuse toujours les cookies facultatifs :
  c'est le choix le plus protecteur, et la fenetre bloque tout le reste.
- **Camera** : le « + » en haut a gauche du fil (57, 92) l'ouvre, en mode STORY. Ecran
  noir, declencheur blanc (375, 1137), vignette de la galerie en bas a gauche (66, 1277),
  barre des modes POST, STORY, REEL, LIVE. Le declencheur et LIVE ne sont jamais touches :
  LIVE lancerait un direct public.
- **Selecteur « Add to story »** : bandeau noir, trois cartes (Add Yours, Music,
  Collage), puis la grille « Recents » : la premiere case ouvre l'appareil photo, la
  deuxieme (375, 708) est le media le plus recent, celui qu'ALI vient de deposer.
- **Editeur de story** : le media en plein ecran, une croix en haut a gauche (68, 108),
  une musique parfois suggeree en haut, des outils a droite, et en bas trois boutons qui
  PUBLIENT : « Your story » (170, 1270), « Close Friends » (480, 1270) et la fleche
  bleue (683, 1270). Ils ne sont touches que si la publication est permise.
- **Quitter** : la croix de l'editeur ramene au selecteur sans question (rien n'a ete
  modifie), celle du selecteur a la camera, celle de la camera (68, 68) au fil.
- **Profil** : la barre d'onglets claire, l'onglet du profil plein. Un post ouvert depuis
  son profil montre « View insights » et le nombre de vues en bas a gauche, et
  « Boost post » (bleu, en bas a droite) : une publicite payante, jamais touchee.
- **Le post** : « New post », puis « Next » en haut a droite, sous le bouton
  AssistiveTouch. Ses ecrans se lisent dans `perception/ecran_post.py`. Le « + » rouvre
  la creation dans le dernier mode employe : sur « New post », le libelle STORY de la
  pilule des modes (490, 1277) ramene a la camera story, et la croix (59, 45) au fil.

Une fonction pure : une capture et un catalogue en entree, aucun acces a l'appareil.
"""

from __future__ import annotations

import io
from dataclasses import dataclass

import numpy as np

from insta_sender.perception.ecran_reels import Zone
from insta_sender.transport.modeles import Capture


@dataclass(frozen=True, kw_only=True)
class CatalogueCreation:
    """Ou regarder et ou toucher pour creer une story, pour une taille de capture."""

    largeur: int = 750
    hauteur: int = 1334

    # La fenetre des cookies.
    fond_cookies: Zone
    bouton_refuser: Zone
    bouton_accepter: Zone
    part_bleu_accepter: float = 0.8
    """Le bouton « Allow all cookies » : 0,95 de pixels bleus releves."""
    cible_refuser: Zone

    # Le fil : le « + » de creation.
    cible_creer: Zone

    # « New post », quand la creation se rouvre en mode POST.
    bandeau_post: Zone
    titre_post: Zone
    icone_camera_post: Zone
    case_camera_post: Zone
    cible_mode_story: Zone
    cible_fermer_post: Zone
    interdits_post: tuple[Zone, ...]
    """LIVE dans la pilule des modes, et « Next » (sous AssistiveTouch de toute facon)."""

    # La camera.
    haut_camera: Zone
    declencheur: Zone
    part_declencheur_blanc: float = 0.9
    """L'anneau du declencheur : 1,00 de pixels clairs sur la camera."""
    cible_galerie: Zone
    cible_fermer_camera: Zone
    interdits_camera: tuple[Zone, ...]
    """Le declencheur et la barre des modes (LIVE) : jamais touches."""

    # Le selecteur « Add to story ».
    bandeau_selecteur: Zone
    case_camera: Zone
    icone_camera: Zone
    part_icone_blanche: float = 0.6
    """L'icone blanche de l'appareil photo : 0,77 relevee, 0,02 sur la camera."""
    case_recente: Zone
    cible_recente: Zone
    cases_selecteur: tuple[Zone, ...]
    """Les cinq medias les plus recents de « Add to story », du plus recent au plus
    ancien : deux sur la premiere rangee apres l'appareil photo, trois sur la seconde
    (releve du 2026-11-30, capture 04). Le premier est `case_recente`."""
    cibles_selecteur: tuple[Zone, ...]
    cible_fermer_selecteur: Zone

    # L'editeur de story.
    fleche_publier: Zone
    part_fleche_bleue: float = 0.6
    """La fleche bleue : 0,83 relevee ; 0,56 au plus sur la fenetre des cookies."""
    pilule_story: Zone
    pilule_sombre_max: float = 140.0
    """La pilule « Your story », translucide et sombre (76 sur l'image neutre)."""
    cible_publier_story: Zone
    """« Your story » : la seule cible qui publie, touchee seulement si c'est permis."""
    cible_fermer_editeur: Zone
    interdits_editeur: tuple[Zone, ...]
    """La rangee du bas tout entiere, sauf quand on publie expres."""

    # Le profil et un post ouvert depuis lui.
    barre_claire: Zone
    part_barre_claire: float = 0.7
    onglet_profil: Zone
    cible_onglet_profil: Zone
    part_onglet_profil_sombre: float = 0.5
    """L'icone pleine de l'onglet actif : 0,65 relevee, 0,28 au plus ailleurs."""
    bouton_boost: Zone
    part_bleu_boost: float = 0.7
    haut_blanc: Zone
    interdits_post_propre: tuple[Zone, ...]
    """« Boost post » : une publicite payante."""


CATALOGUE_CREATION_750X1334 = CatalogueCreation(
    fond_cookies=Zone(60, 130, 690, 200),
    bouton_refuser=Zone(80, 1128, 670, 1195),
    bouton_accepter=Zone(80, 1225, 670, 1290),
    cible_refuser=Zone(150, 1140, 600, 1186),
    cible_creer=Zone(37, 72, 77, 112),
    bandeau_post=Zone(100, 10, 280, 95),
    titre_post=Zone(290, 25, 460, 65),
    icone_camera_post=Zone(70, 1045, 115, 1085),
    case_camera_post=Zone(5, 980, 180, 1150),
    cible_mode_story=Zone(462, 1265, 520, 1290),
    cible_fermer_post=Zone(39, 25, 79, 65),
    interdits_post=(Zone(640, 1250, 750, 1310), Zone(600, 0, 750, 100)),
    haut_camera=Zone(100, 150, 600, 450),
    declencheur=Zone(330, 1095, 420, 1180),
    cible_galerie=Zone(45, 1255, 88, 1298),
    cible_fermer_camera=Zone(48, 48, 88, 88),
    interdits_camera=(Zone(290, 1050, 460, 1225), Zone(180, 1240, 640, 1315)),
    bandeau_selecteur=Zone(60, 130, 690, 200),
    case_camera=Zone(20, 520, 230, 900),
    icone_camera=Zone(100, 690, 148, 730),
    case_recente=Zone(262, 500, 488, 918),
    cible_recente=Zone(310, 600, 440, 820),
    cases_selecteur=(
        Zone(262, 500, 488, 918),
        Zone(512, 500, 740, 918),
        Zone(10, 942, 236, 1324),
        Zone(262, 942, 488, 1324),
        Zone(512, 942, 740, 1324),
    ),
    cibles_selecteur=(
        Zone(310, 600, 440, 820),
        Zone(560, 600, 690, 820),
        Zone(58, 1040, 188, 1220),
        Zone(310, 1040, 440, 1220),
        Zone(560, 1040, 690, 1220),
    ),
    cible_fermer_selecteur=Zone(48, 88, 88, 128),
    fleche_publier=Zone(655, 1245, 710, 1295),
    pilule_story=Zone(30, 1235, 310, 1305),
    cible_publier_story=Zone(110, 1250, 260, 1290),
    cible_fermer_editeur=Zone(48, 88, 88, 128),
    interdits_editeur=(Zone(0, 1225, 750, 1334),),
    barre_claire=Zone(320, 1262, 430, 1292),
    onglet_profil=Zone(655, 1265, 695, 1305),
    cible_onglet_profil=Zone(655, 1265, 695, 1305),
    bouton_boost=Zone(530, 1280, 715, 1325),
    haut_blanc=Zone(60, 130, 690, 200),
    interdits_post_propre=(Zone(500, 1260, 750, 1334),),
)
"""Releve sur le telephone 1953 le 2026-11-30 : iPhone SE, Instagram sous iOS 26.1."""


@dataclass(frozen=True)
class EcranCreation:
    """Ce que la capture dit de la creation d'une story et de ses abords."""

    est_cookies: bool
    est_selecteur_post: bool
    """« New post » : la creation rouverte en mode POST."""
    est_camera: bool
    est_selecteur_story: bool
    est_editeur_story: bool
    est_profil: bool
    est_post_propre: bool
    """Un de ses propres posts, ouvert depuis son profil (« View insights »)."""
    vignette_recente: tuple[float, ...] | None
    """Le media le plus recent du selecteur en seize moyennes de gris, pour le reconnaitre."""
    vignettes_cases: tuple[tuple[float, ...], ...] = ()
    """Les cinq medias les plus recents du selecteur (`cases_selecteur`), de meme."""

    @property
    def dans_la_creation(self) -> bool:
        """Un ecran de la creation, d'ou les croix ramenent au fil."""
        return (
            self.est_selecteur_post
            or self.est_camera
            or self.est_selecteur_story
            or self.est_editeur_story
        )


def vignette_de(gris: np.ndarray, zone: Zone) -> tuple[float, ...]:
    """Seize moyennes de gris d'une zone, en quatre par quatre."""
    pas_x = (zone.x1 - zone.x0) // 4
    pas_y = (zone.y1 - zone.y0) // 4
    return tuple(
        float(
            gris[
                zone.y0 + j * pas_y : zone.y0 + (j + 1) * pas_y,
                zone.x0 + i * pas_x : zone.x0 + (i + 1) * pas_x,
            ].mean()
        )
        for j in range(4)
        for i in range(4)
    )


def vignette_du_fichier(donnees: bytes, zone: Zone) -> tuple[float, ...]:
    """La vignette qu'aurait un media dans `zone` du selecteur, recadre au centre.

    Le selecteur montre chaque media rogne au centre a la forme de sa case ; on fait de
    meme avant de comparer, pour reconnaitre le media qu'ALI vient de deposer.
    """
    from PIL import Image

    # Le gris est la moyenne des canaux, comme pour la capture (2026-12-01).
    image = Image.open(io.BytesIO(donnees)).convert("RGB")
    largeur, hauteur = image.size
    cible = (zone.x1 - zone.x0) / (zone.y1 - zone.y0)
    if largeur / hauteur > cible:
        garde = round(hauteur * cible)
        image = image.crop(((largeur - garde) // 2, 0, (largeur + garde) // 2, hauteur))
    else:
        garde = round(largeur / cible)
        image = image.crop((0, (hauteur - garde) // 2, largeur, (hauteur + garde) // 2))
    image = image.resize((zone.x1 - zone.x0, zone.y1 - zone.y0))
    gris = np.asarray(image).astype(float).mean(axis=2)
    return vignette_de(gris, Zone(0, 0, zone.x1 - zone.x0, zone.y1 - zone.y0))


def ecart_vignettes(avant: tuple[float, ...], apres: tuple[float, ...]) -> float:
    """L'ecart moyen, en niveaux de gris, entre deux vignettes."""
    return float(np.mean(np.abs(np.asarray(avant) - np.asarray(apres))))


def lire_ecran_creation(
    capture: Capture, catalogue: CatalogueCreation = CATALOGUE_CREATION_750X1334
) -> EcranCreation:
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

    def part_bleue(zone: Zone) -> float:
        couleurs = rvb[zone.y0 : zone.y1, zone.x0 : zone.x1]
        return float(((couleurs[..., 2] - couleurs[..., 0]) > 80).mean())

    est_cookies = (
        part_claire(catalogue.fond_cookies) >= 0.95
        and part_claire(catalogue.bouton_refuser) >= 0.8
        and part_bleue(catalogue.bouton_accepter) >= catalogue.part_bleu_accepter
    )
    titre = part_claire(catalogue.titre_post)
    est_selecteur_post = (
        moyenne(catalogue.bandeau_post) < 25
        and 0.05 <= titre <= 0.3
        and part_sombre(catalogue.case_camera_post) >= 0.85
        and part_claire(catalogue.icone_camera_post) >= 0.6
    )
    est_camera = (
        moyenne(catalogue.haut_camera) < 10
        and part_claire(catalogue.declencheur) >= catalogue.part_declencheur_blanc
    )
    est_selecteur = (
        moyenne(catalogue.bandeau_selecteur) < 20
        and part_sombre(catalogue.case_camera) >= 0.85
        and part_claire(catalogue.icone_camera) >= catalogue.part_icone_blanche
    )
    est_editeur = (
        part_bleue(catalogue.fleche_publier) >= catalogue.part_fleche_bleue
        and moyenne(catalogue.pilule_story) < catalogue.pilule_sombre_max
        and part_bleue(catalogue.bouton_accepter) < 0.2
    )
    barre_claire = part_claire(catalogue.barre_claire) >= catalogue.part_barre_claire
    est_profil = (
        barre_claire
        and part_sombre(catalogue.onglet_profil) >= catalogue.part_onglet_profil_sombre
    )
    est_post_propre = (
        part_bleue(catalogue.bouton_boost) >= catalogue.part_bleu_boost
        and part_claire(catalogue.haut_blanc) >= 0.9
    )
    return EcranCreation(
        est_cookies=est_cookies,
        est_selecteur_post=est_selecteur_post,
        est_camera=est_camera and not est_cookies,
        est_selecteur_story=est_selecteur,
        est_editeur_story=est_editeur and not est_cookies,
        est_profil=est_profil and not est_cookies,
        est_post_propre=est_post_propre,
        vignette_recente=vignette_de(gris, catalogue.case_recente) if est_selecteur else None,
        vignettes_cases=tuple(vignette_de(gris, z) for z in catalogue.cases_selecteur)
        if est_selecteur
        else (),
    )


def case_du_media_story(
    ecran: EcranCreation,
    donnees: bytes,
    ecart_max: float,
    catalogue: CatalogueCreation = CATALOGUE_CREATION_750X1334,
) -> int | None:
    """La case du selecteur de story ou se trouve ce media ; None si aucune n'est assez
    proche. Les cases n'y sont jamais voilees : l'ecart absolu des gris suffit."""
    meilleure: tuple[float, int] | None = None
    for rang, (zone, vue) in enumerate(
        zip(catalogue.cases_selecteur, ecran.vignettes_cases, strict=False)
    ):
        ecart = ecart_vignettes(vignette_du_fichier(donnees, zone), vue)
        if ecart <= ecart_max and (meilleure is None or ecart < meilleure[0]):
            meilleure = (ecart, rang)
    return None if meilleure is None else meilleure[1]
