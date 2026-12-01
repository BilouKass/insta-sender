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


CONTRASTE_MIN = 5.0
"""L'ecart-type de gris sous lequel une case n'est pas candidate : les images neutres
grises de la galerie (4 environ) correlent a 0,86 avec n'importe quel degrade ; une
photo voilee par la selection en garde encore 12 (releve du 2026-12-01)."""


def decalee(zone: Zone, dy: int) -> Zone:
    """La zone descendue de `dy` pixels."""
    return Zone(zone.x0, zone.y0 + dy, zone.x1, zone.y1 + dy)


@dataclass(frozen=True)
class CaseGrille:
    """Une case de la grille « Recents » de « New post »."""

    complete: Zone
    """La case entiere : le media y est rogne au centre, au carre."""
    visible: Zone
    """Ce qui s'en voit : la deuxieme rangee est coupee par la pilule des modes."""
    pastille: Zone
    """Le rond de selection multiple, en haut a droite : plein et numerote si choisie."""
    cible: Zone
    """Le coin bas-gauche, ou part le tap."""


def _case(x0: int, y0: int, bas_visible: int | None = None) -> CaseGrille:
    complete = Zone(x0, y0, x0 + 180, y0 + 178)
    visible = Zone(x0, y0, x0 + 180, bas_visible or y0 + 178)
    cx, cy = x0 + 146, y0 + 31
    # Le tap part dans le coin bas-gauche : le point gris qu'ALI laisse a l'endroit du
    # tap y tombe, hors de ce qui est compare (`mailles_hors_marques`).
    return CaseGrille(
        complete,
        visible,
        Zone(cx - 14, cy - 12, cx + 14, cy + 13),
        Zone(x0 + 15, visible.y1 - 50, x0 + 55, visible.y1 - 15),
    )


CASES_750X1334 = (
    _case(192, 976),
    _case(380, 976),
    _case(568, 976),
    _case(4, 1162, 1235),
    _case(192, 1162, 1235),
    _case(380, 1162, 1235),
    _case(568, 1162, 1235),
)
"""Les sept medias les plus recents, du plus recent au plus ancien (releve du
2026-12-01, captures 62 a 74) : trois sur la premiere rangee apres l'appareil photo,
quatre sur la deuxieme, vus jusqu'a la pilule des modes."""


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
    cases: tuple[CaseGrille, ...]
    """Les medias les plus recents, dans l'ordre de la galerie."""
    part_icone_grise: float = 0.6
    """L'icone de l'appareil photo, blanche (0,91) ou grisee en selection multiple
    (0,78) : part de pixels non sombres."""
    bouton_select: Zone
    part_select_clair: float = 0.5
    """« Select » sombre (0,10) ; « Cancel », blanc, en selection multiple (0,67 a 0,76)."""
    cible_select: Zone
    part_pastille_pleine: float = 0.5
    """Pastille choisie, blanche et numerotee : 0,72 a 0,83 ; rond vide : 0,24 a 0,29."""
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
    titre_legende: Zone
    """« New post » sur la legende, en haut (y 45) ou 40 plus bas avec la barre d'etat."""
    cible_retour_legende: Zone
    cible_champ_legende: Zone
    pilule_audio: Zone
    """La pilule grise de la premiere musique suggeree : 0,56 a 0,69 de gris clair
    releves, 0 une fois une musique choisie (sa ligne est blanche)."""
    cible_audio_suggere: Zone
    interdits_legende: tuple[Zone, ...]
    """La rangee de « Share », sauf quand on publie expres."""

    # La saisie de la legende.
    haut_saisie: Zone
    """L'en-tete clair de « Caption », au-dessus du titre (le selecteur l'a noir)."""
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

    # Les fenetres de premiere fois : « Share more », « Find your vibe ».
    carte_gauche: Zone
    carte_droite: Zone
    ok_dialogue: Zone
    cible_ok_dialogue: Zone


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
    cases=CASES_750X1334,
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
    titre_legende=Zone(320, 30, 430, 60),
    cible_retour_legende=Zone(39, 25, 79, 65),
    cible_champ_legende=Zone(60, 675, 400, 705),
    pilule_audio=Zone(140, 1060, 380, 1100),
    cible_audio_suggere=Zone(80, 1065, 250, 1095),
    interdits_legende=(Zone(0, 1215, 750, 1334),),
    haut_saisie=Zone(100, 5, 280, 25),
    ok=Zone(645, 30, 705, 60),
    cible_ok=Zone(650, 32, 700, 58),
    annuler_musique=Zone(30, 595, 140, 625),
    fini_musique=Zone(630, 595, 720, 625),
    bandeau_musique=Zone(0, 660, 750, 700),
    cible_fini_musique=Zone(645, 598, 705, 622),
    cible_annuler_musique=Zone(40, 598, 125, 622),
    abandonner=Zone(330, 1000, 420, 1030),
    fond_abandon=Zone(20, 960, 730, 980),
    cible_abandonner=Zone(300, 1000, 450, 1030),
    interdits_abandon=(Zone(0, 1080, 750, 1170),),
    carte_gauche=Zone(110, 885, 300, 935),
    carte_droite=Zone(450, 885, 640, 935),
    ok_dialogue=Zone(340, 885, 410, 935),
    cible_ok_dialogue=Zone(335, 898, 415, 922),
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
    multiple: bool = False
    """« New post » en selection multiple (« Select » touche : le bouton dit « Cancel »)."""
    grilles: tuple[tuple[float, ...], ...] = ()
    """La partie visible de chaque case de `cases`, en 8 x 8 moyennes de gris."""
    grilles_rvb: tuple[tuple[tuple[float, ...], ...], ...] = ()
    """Les memes, canal par canal (rouge, vert, bleu), pour reconnaitre un media."""
    pastilles: tuple[bool, ...] = ()
    """En selection multiple, les cases choisies (pastille pleine et numerotee)."""
    est_dialogue_ok: bool = False
    """Une fenetre de premiere fois (« Share more », « Find your vibe »), fermee par OK."""
    decalage_legende: int | None = None
    """L'en-tete de la legende : 0 en haut, 40 avec la barre d'etat ; None ailleurs."""
    decalage_saisie: int | None = None
    """L'en-tete de « Caption », ou est « OK » : 0 (carrousel) ou 40 (post) ; None ailleurs."""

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
            or self.est_dialogue_ok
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
        and float((tranche(catalogue.icone_camera) > 80).mean()) >= catalogue.part_icone_grise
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
    # « Caption » : le titre sombre sur un en-tete clair, « OK » bleu a droite ; en haut
    # pour un carrousel (page blanche), 40 plus bas pour un post (feuille sur un voile).
    decalage_saisie: int | None = None
    for dy in DECALAGES_EN_TETE:
        if (
            part_bleue(decalee(catalogue.ok, dy)) >= 0.15
            and moyenne(decalee(catalogue.haut_saisie, dy)) > 200
            and part_sombre(decalee(catalogue.titre_legende, dy)) >= 0.1
        ):
            decalage_saisie = dy
            break
    est_saisie = decalage_saisie is not None and not est_legende
    est_feuille_musique = (
        part_bleue(catalogue.fini_musique, 40) >= 0.25
        and part_bleue(catalogue.annuler_musique, 40) >= 0.25
        and moyenne(catalogue.bandeau_musique) < 50
    )
    est_abandon = (
        part_rouge(catalogue.abandonner) >= 0.1 and moyenne(catalogue.fond_abandon) < 60
    )
    est_dialogue_ok = (
        all(
            moyenne(carte) > 150 and float(tranche(carte).std()) < 30
            for carte in (catalogue.carte_gauche, catalogue.carte_droite)
        )
        and part_bleue(catalogue.ok_dialogue, 60) >= 0.1
    )
    decalage_legende: int | None = None
    if est_legende:
        for dy in DECALAGES_EN_TETE:
            if part_sombre(decalee(catalogue.titre_legende, dy)) >= 0.1:
                decalage_legende = dy
                break
    est_abandon = est_abandon and not est_selecteur
    multiple = (
        est_selecteur and part_claire(catalogue.bouton_select) >= catalogue.part_select_clair
    )
    return EcranPost(
        est_selecteur=est_selecteur,
        decalage=decalage,
        suivant_visible=suivant_visible,
        est_editeur=est_editeur,
        est_legende=est_legende,
        audio_propose=est_legende
        and float(
            (
                (tranche(catalogue.pilule_audio) > 225)
                & (tranche(catalogue.pilule_audio) < 250)
            ).mean()
        )
        >= 0.3,
        est_saisie=est_saisie,
        est_feuille_musique=est_feuille_musique,
        est_abandon=est_abandon,
        grille_recente=grille_de(gris, catalogue.case_recente) if est_selecteur else None,
        multiple=multiple,
        grilles=tuple(grille_de(gris, c.visible) for c in catalogue.cases)
        if est_selecteur
        else (),
        grilles_rvb=tuple(
            tuple(grille_de(rvb[..., canal], c.visible) for canal in range(3))
            for c in catalogue.cases
        )
        if est_selecteur
        else (),
        pastilles=tuple(
            part_claire(c.pastille) >= catalogue.part_pastille_pleine for c in catalogue.cases
        )
        if multiple
        else (),
        est_dialogue_ok=est_dialogue_ok and not est_selecteur,
        decalage_legende=decalage_legende,
        decalage_saisie=decalage_saisie if est_saisie else None,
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
    return grille_de(gris, Zone(0, 0, zone.x1 - zone.x0, zone.y1 - zone.y0))


def _image_dans_case(donnees: bytes, case: CaseGrille, mode: str) -> np.ndarray:
    """Le media rogne au centre et mis a la taille de la case, comme la galerie le montre."""
    from PIL import Image

    complete = case.complete
    image = Image.open(io.BytesIO(donnees)).convert(mode)
    largeur, hauteur = image.size
    cible = (complete.x1 - complete.x0) / (complete.y1 - complete.y0)
    if largeur / hauteur > cible:
        garde = round(hauteur * cible)
        image = image.crop(((largeur - garde) // 2, 0, (largeur + garde) // 2, hauteur))
    else:
        garde = round(largeur / cible)
        image = image.crop((0, (hauteur - garde) // 2, largeur, (hauteur + garde) // 2))
    image = image.resize((complete.x1 - complete.x0, complete.y1 - complete.y0))
    return np.asarray(image).astype(float)


def _visible_relative(case: CaseGrille) -> Zone:
    complete, visible = case.complete, case.visible
    return Zone(
        visible.x0 - complete.x0,
        visible.y0 - complete.y0,
        visible.x1 - complete.x0,
        visible.y1 - complete.y0,
    )


def grille_du_fichier_dans(donnees: bytes, case: CaseGrille) -> tuple[float, ...]:
    """La grille de gris qu'aurait un media dans la partie visible d'une case.

    Le gris est la moyenne des trois canaux, comme pour la capture : la luminance de
    PIL (surtout le vert) faussait la comparaison des medias aux couleurs saturees
    (essai du 2026-12-01 : une case nette lue voilee).
    """
    rvb = _image_dans_case(donnees, case, "RGB")
    return grille_de(rvb.mean(axis=2), _visible_relative(case))


def grilles_rvb_du_fichier_dans(
    donnees: bytes, case: CaseGrille
) -> tuple[tuple[float, ...], ...]:
    """Les grilles rouge, verte et bleue qu'aurait un media dans une case."""
    rvb = _image_dans_case(donnees, case, "RGB")
    zone = _visible_relative(case)
    return tuple(grille_de(rvb[..., canal], zone) for canal in range(3))


def case_du_media(
    ecran: EcranPost,
    donnees: bytes,
    catalogue: CataloguePost = CATALOGUE_POST_750X1334,
    exclues: frozenset[int] = frozenset(),
) -> int | None:
    """La case de la grille ou se trouve ce media, la plus ressemblante ; None si aucune.

    Les cases `exclues`, deja prises pour un autre fichier, ne sont pas candidates.
    """
    meilleure: tuple[float, int] | None = None
    for rang, (case, grilles) in enumerate(
        zip(catalogue.cases, ecran.grilles_rvb, strict=False)
    ):
        if rang in exclues:
            continue
        valeur = ressemblance_rvb(grilles_rvb_du_fichier_dans(donnees, case), grilles, case)
        if valeur >= RESSEMBLANCE_MIN and (meilleure is None or valeur > meilleure[0]):
            meilleure = (valeur, rang)
    return None if meilleure is None else meilleure[1]


def ressemblance_rvb(
    attendues: tuple[tuple[float, ...], ...],
    vues: tuple[tuple[float, ...], ...],
    case: CaseGrille,
) -> float:
    """La plus faible correlation des canaux assez contrastes ; 0 si aucun ne l'est.

    Canal par canal, et non en gris : deux images de meme dessin en d'autres couleurs
    ont la meme structure de gris (0,99 et 0,98, essai du 2026-12-01) ; le rouge les
    separe (0,999 contre 0,50). Le voile de la selection et l'assombrissement de la
    selection multiple restent affines sur chaque canal. Un canal presque uni ne dit
    rien : il correle avec n'importe quel degrade.
    """
    gardees = list(mailles_hors_marques(case))
    valeurs = []
    for attendue, vue in zip(attendues, vues, strict=True):
        a = np.asarray(attendue)[gardees]
        b = np.asarray(vue)[gardees]
        if a.std() < CONTRASTE_MIN or b.std() < CONTRASTE_MIN:
            continue
        valeurs.append(ressemblance(tuple(a.tolist()), tuple(b.tolist())))
    return min(valeurs) if valeurs else 0.0


def mailles_hors_marques(case: CaseGrille, marge: int = 8) -> tuple[int, ...]:
    """Les mailles de la grille d'une case que ni sa pastille ni son point de tap ne
    recouvrent.

    En selection multiple, la pastille blanche et numerotee d'une case choisie, et le
    point gris qu'ALI laisse ou l'on a touche, dominent la correlation d'une case
    voilee, peu contrastee (0,98 tombait a 0,20, releve du 2026-12-01) : on compare
    sans eux.
    """
    n = COTE_GRILLE
    visible = case.visible
    largeur = (visible.x1 - visible.x0) / n
    hauteur = (visible.y1 - visible.y0) / n
    gardees = []
    for j in range(n):
        for i in range(n):
            x0 = visible.x0 + i * largeur
            y0 = visible.y0 + j * hauteur
            recouvre = any(
                x0 < marque.x1 + marge
                and x0 + largeur > marque.x0 - marge
                and y0 < marque.y1 + marge
                and y0 + hauteur > marque.y0 - marge
                for marque in (case.pastille, case.cible)
            )
            if not recouvre:
                gardees.append(j * n + i)
    return tuple(gardees)


def _comparables(
    donnees: bytes, case: CaseGrille, grille: tuple[float, ...]
) -> tuple[np.ndarray, np.ndarray]:
    gardees = list(mailles_hors_marques(case))
    attendue = np.asarray(grille_du_fichier_dans(donnees, case))[gardees]
    return attendue, np.asarray(grille)[gardees]


def est_voilee(
    ecran: EcranPost,
    rang: int,
    donnees: bytes,
    catalogue: CataloguePost = CATALOGUE_POST_750X1334,
) -> bool:
    """La case `rang` porte le voile blanc de la selection, par rapport a son media.

    Le voile eclaircit et ecrase le contraste : vue ~ 0,4 x attendue + 150. Une case
    seulement assombrie (non courante, en selection multiple) garde une ordonnee
    proche de zero. Une pente sous 0,75 et une ordonnee au-dessus de 50 : voilee.
    """
    if rang >= len(ecran.grilles):
        return False
    attendue, vue = _comparables(donnees, catalogue.cases[rang], ecran.grilles[rang])
    if attendue.std() < 1.0:
        return False
    pente, ordonnee = np.polyfit(attendue, vue, 1)
    return bool(pente < 0.75 and ordonnee > 50)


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
