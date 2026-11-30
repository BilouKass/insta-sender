"""Lire l'ecran des Reels d'Instagram sur une capture : y sommes-nous, le reel est-il aime.

Perception minimale de la premiere tranche reelle (2026-11-11), sans gabarit ni lecture
de texte : des zones et des couleurs relevees sur l'iPhone SE du telephone 1953
(750 x 1334, iOS 26.1), dans `captures/releve_1953/`, hors depot.

- **Sur les Reels** : la barre d'onglets du bas est sombre (luminosite d'environ 50),
  elle est claire ailleurs (environ 226 sur le fil d'accueil).
- **Barre d'onglets presente** : elle occupe le bas de l'ecran (y 1236 a 1334) ; au-dessus
  et au-dessous des icones, son fond est uni (ecart-type sous 2, a 254 sur le fil et
  16 sur les Reels) et de meme teinte. Une grille de profil ou une video n'a pas ces
  deux bandes unies et egales : sans barre, on ne tape pas d'onglet.
- **Aime** : le coeur, plein, est rouge vif, rose-magenta ou orange-rouge en degrade (les
  trois vus sur le 1953) ; vide, c'est un contour blanc sur la video. On compte les
  pixels vifs de teinte magenta a orange (300 a 40 degres, saturation et valeur
  fortes) : 97 % de la
  zone une fois aime, 0 % sinon, releve. L'erreur va du cote sur : une video rose vif
  derriere un coeur vide le fait prendre pour aime et l'on saute un like, alors qu'un
  coeur aime pris pour vide ferait taper, donc retirer le like.
- **Reel suivant** : le pseudo et la legende de l'auteur, du texte blanc, ne bougent pas
  tant qu'on reste sur le meme reel (0,6 % de pixels changes) alors que la video bouge ;
  ils changent au reel suivant (5,1 %). Recale le 2026-11-11 sur l'essai du moteur, avec
  banniere : meme reel 0,62 % au plus, reel suivant 2,16 % au moins (la banniere, fixe,
  dilue la zone). Seuil a 1,2 %. Se tromper vers « change » est sans danger : le moteur
  croit voir un nouveau reel et regarde encore le meme.
- **La colonne de droite bouge** (essai du 2026-11-11) : une banniere « Not interested /
  Interested » remonte la colonne, le coeur et l'auteur de 96 px. Les coordonnees du
  catalogue sont celles de la mise en page de reference, sans banniere ; on retrouve le
  decalage sur chaque capture en correlant le profil des pixels blancs de la colonne
  (icones commentaire, repartage, envoi, enregistrement, menu et leurs compteurs) avec
  un profil de reference, `catalogue/colonne_reels_750x1334.json`. Sur les 41 captures
  reelles : 0,83 a 0,98 sur les Reels, 0,20 au plus pour le second pic, 0,16 au plus
  sans colonne (feuille ouverte, encart « Boost reel »). La recherche se limite a
  [-130, +40] px : les icones se repetent tous les 146 px, un decalage d'une icone
  ferait taper le commentaire au lieu du coeur. Sans colonne, le coeur est introuvable.
- **Un compteur peut manquer** (vraie journee du 2026-11-16) : sans repartage ou sans
  commentaire, Instagram n'affiche pas de compteur sous l'icone. La colonne reste
  ancree en bas, sur le menu, et tout ce qui est au-dessus du compteur absent descend
  de 51 px : le coeur de kandycars_uae etait 102 px plus bas que la reference, la
  correlation tombait a 0,40 et la session s'est arretee sur « pas en plein ecran ». Le
  profil va donc jusqu'au menu, et l'on correle aussi ses variantes sans un ou
  plusieurs des quatre compteurs du bas. Toutes se jugent sur les memes lignes : le
  haut de la fenetre se remplit de ce qui etait au-dessus (du vide, le contour du
  coeur), car masquer ces lignes faisait gagner a tort une variante devant un ciel
  clair. Chacune se juge aussi sans le menu, que la vignette de la musique remplace
  parfois. Le compteur du coeur, lui, se juge a part : sa bande ne
  contient que des lignes masquees, la correlation ne peut pas trancher. Par defaut le
  coeur a son compteur ; on ne le descend de 51 px que si sa place habituelle est vide
  (ni blanc ni rouge) et qu'un coeur plein se voit plus bas.

Une fonction pure : une capture et un catalogue en entree, aucun acces a l'appareil.
"""

from __future__ import annotations

import colorsys
import io
import json
from dataclasses import dataclass
from functools import lru_cache
from itertools import combinations
from pathlib import Path
from typing import Any, Final

import numpy as np

from insta_sender.transport.modeles import Capture

PROFIL_COLONNE_750X1334: Final = (
    Path(__file__).resolve().parent / "catalogue" / "colonne_reels_750x1334.json"
)


@dataclass(frozen=True)
class Zone:
    """Un rectangle de la capture, bornes basses incluses et hautes exclues."""

    x0: int
    y0: int
    x1: int
    y1: int

    def decaler(self, dy: int) -> Zone:
        """La meme zone, deplacee verticalement de `dy` pixels."""
        return Zone(self.x0, self.y0 + dy, self.x1, self.y1 + dy)

    def contient(self, x: int, y: int) -> bool:
        """Vrai si le point est dans la zone."""
        return self.x0 <= x < self.x1 and self.y0 <= y < self.y1


@dataclass(frozen=True)
class ProfilColonne:
    """Le profil de reference de la colonne de droite : pixels blancs par ligne."""

    x0: int
    x1: int
    y0: int
    """Premiere ligne du profil dans la mise en page de reference."""
    seuil_blanc: int
    """Un pixel est blanc si sa plus faible composante depasse ce seuil."""
    profil: tuple[int, ...]
    au_dessus: tuple[int, ...] = ()
    """Ce qu'on attend juste au-dessus de y0, qui descend dans la fenetre quand des
    compteurs manquent : du vide et le contour du coeur."""


def charger_profil_colonne(chemin: Path = PROFIL_COLONNE_750X1334) -> ProfilColonne:
    """Lit le profil de reference ; leve `ValueError` si sa longueur ne colle pas."""
    donnees = json.loads(chemin.read_text(encoding="utf-8"))
    profil = tuple(int(v) for v in donnees["profil"])
    if len(profil) != donnees["y1"] - donnees["y0"]:
        raise ValueError(f"{chemin.name} : {len(profil)} lignes pour y0..y1")
    return ProfilColonne(
        x0=donnees["x0"],
        x1=donnees["x1"],
        y0=donnees["y0"],
        seuil_blanc=donnees["seuil_blanc"],
        profil=profil,
        au_dessus=tuple(int(v) for v in donnees.get("au_dessus", ())),
    )


@dataclass(frozen=True)
class CatalogueReels:
    """Ou regarder et ou toucher sur l'ecran des Reels, pour une taille de capture."""

    largeur: int
    hauteur: int
    coeur: Zone
    """L'interieur du coeur, la ou il se remplit de rouge, dans la mise en page de
    reference ; deplace du decalage de la colonne sur chaque capture."""
    point_coeur: tuple[int, int]
    """Ou taper pour aimer, dans la mise en page de reference."""
    barre: Zone
    """Une bande de la barre d'onglets du bas."""
    auteur: Zone
    """Le pseudo et la legende de l'auteur du reel."""
    balayage: tuple[int, int, int]
    """`x`, `y` de depart et `y` d'arrivee d'un passage au reel suivant (250 px)."""
    bandes_barre: tuple[Zone, Zone]
    """Le fond de la barre d'onglets au-dessus et au-dessous des icones."""
    point_onglet_reels: tuple[int, int]
    """Ou taper pour aller sur l'onglet Reels."""
    cible_coeur: Zone
    """Le bouton coeur entier, dans la mise en page de reference : la main humaine y
    tire son tap, deplace du decalage de la colonne."""
    cible_onglet_reels: Zone
    """L'icone de l'onglet Reels, ou la main humaine tire son tap."""
    zone_balayage: Zone
    """Ou un balayage peut partir et arriver : la video, hors de la colonne de droite,
    de l'en-tete et de la barre d'onglets."""
    colonne: ProfilColonne
    """Le profil de reference de la colonne de droite, pour retrouver son decalage."""
    zones_interdites: tuple[Zone, ...] = ()
    """Ou aucun geste ne part : le bouton AssistiveTouch, dont un tap ouvre le menu."""
    px_par_mm: float = 326 / 25.4
    """La densite de l'ecran, pour mettre en pixels des gestes mesures en mm."""
    decalages: tuple[int, int] = (-130, 40)
    """Les decalages cherches, bornes comprises : moins d'une icone de part et d'autre."""
    seuil_colonne: float = 0.6
    """Correlation en dessous de laquelle la colonne est introuvable."""
    compteurs: tuple[int, ...] = (623, 777, 917, 1063)
    """Le haut de la bande de chaque compteur sous une icone (commentaire, repartage,
    envoi, signet), dans la mise en page de reference : un compteur absent retire sa
    bande, et tout ce qui est au-dessus descend de `pas_compteur`. Vide : pas de
    variante, la colonne est rigide."""
    pas_compteur: int = 51
    """La hauteur d'un compteur et de son blanc : releve sur kandycars_uae le 2026-11-16,
    le repartage 51 px plus bas, le commentaire et le coeur 102 px (deux compteurs)."""
    marge_variantes: float = 0.02
    """Une variante avec plus de compteurs retires ne l'emporte que si elle depasse les
    autres de cette marge : retirer une bande masque des lignes, ce qui aide un peu."""
    fin_sans_menu: int | None = 1110
    """Ou couper le profil pour le juger aussi sans le menu, que la vignette de la musique
    remplace parfois (2026-11-12) : chaque variante garde le meilleur des deux. None :
    tout le profil seulement."""
    lignes_coeur: tuple[int, int] | None = (423, 468)
    """Les lignes du coeur dans la mise en page de reference, avec son compteur dessous
    (y 498 a 514) : sans compteur, le coeur descend de `pas_compteur`. None : pas de
    compteur du coeur a juger, le coeur suit la colonne."""
    traits_menu: tuple[tuple[int, int], tuple[int, int]] = ((30, 44), (18, 32))
    """La largeur blanche des deux traits du menu « ≡ », le haut puis le bas (37 et 25
    releves), dans la colonne."""
    ecart_traits_menu: tuple[int, int] = (13, 19)
    """De combien de lignes le trait du bas suit celui du haut (16 releves)."""
    ecart_libelle_pub: tuple[int, int] = (75, 105)
    """Ou chercher le libelle « Ad » sous le trait haut du menu : 84 a 98 releves sur
    les quatre pubs de 2026-11-12 a 2026-11-16 (kuiu, soluna, burburcare, instagram)."""
    libelle_pub: tuple[int, int, int] = (8, 4, 20)
    """Le libelle « Ad » : sa hauteur minimale, sa largeur blanche minimale et maximale
    (11 a 15 lignes, 6 a 11 px releves)."""
    marge_lignes_coeur: int = 7
    """Les lignes de bord du coeur qu'on ne lit pas, en haut et en bas."""
    part_vide_coeur: float = 0.1
    """Part des lignes occupees, au plus, pour dire la place habituelle du coeur vide."""
    part_pleine_coeur: float = 0.8
    """Part des lignes occupees, au moins, pour voir un coeur 51 px plus bas."""
    ecart_max_barre: float = 6.0
    """Ecart de luminosite a la mediane au-dela duquel un pixel n'est pas le fond de la
    barre, et ecart maximal entre les medianes des deux bandes."""
    part_max_tache: float = 0.08
    """La part d'une bande de la barre qui peut s'ecarter de sa mediane : le point du
    curseur fait 34 px de large, 4,5 % de l'ecran."""
    icones_barre: tuple[int, ...] = (75, 225, 375, 525, 675)
    """Le centre des cinq icones d'onglet : une vraie barre les porte toutes."""
    bande_icones: tuple[int, int] = (1266, 1306)
    contraste_min_icones: float = 40.0
    """Ecart-type de luminosite minimal autour de chaque icone. Releve du 2026-11-11 :
    74 au moins sur une vraie barre, 0 sur la grille grise d'un profil qui charge, dont
    le bas uni passait pour le fond d'une barre."""
    seuil_coeur_rouge: float = 0.5
    """Part de pixels rouges francs au-dela de laquelle le coeur est aime."""
    seuil_barre_sombre: float = 100.0
    """Luminosite moyenne de la barre en dessous de laquelle on est sur les Reels."""
    seuil_changement: float = 0.012
    """Part de pixels blancs changes dans la zone de l'auteur pour un reel suivant."""
    seuil_changement_pseudo: float = 0.12
    """Part de pixels changes dans la signature du pseudo pour un autre auteur, au
    meilleur des glissements de +-3 px en hauteur. Etalonnage du 2026-11-11 sur les
    paires sures des essais (14 memes reels, 38 autres) : meme reel 9,8 % au plus,
    autre auteur 14,1 % au moins (hazey_haley contre lilith.moorex)."""
    fenetre_pseudo: Zone = Zone(20, 880, 400, 1130)
    """Ou chercher la ligne du pseudo : elle bouge avec les bandeaux, pas avec la colonne."""
    bord_pseudo: tuple[int, int] = (118, 146)
    """Le bord gauche du pseudo, juste a droite de l'avatar (122 a 140 releves)."""
    hauteur_pseudo: tuple[int, int] = (10, 26)
    """La hauteur de la ligne du pseudo (13 a 22 releves) ; la musique en fait 7."""
    avatar: tuple[int, int, int] = (70, 33, 44)
    """L'avatar : x de son centre, rayons interieur et exterieur de son contour."""
    seuil_avatar: float = 0.6
    """Part de la circonference ou le contour se voit, pour dire qu'un avatar est la."""
    cible_signet: Zone = Zone(664, 998, 716, 1056)
    """Le signet (enregistrer) entier, dans la mise en page de reference, deplace du
    decalage de la colonne : la main y tire son tap. Releve du 2026-11-15 sur les
    captures du 2026-11-11 : x 670 a 708, y 1005 a 1049."""
    interieur_signet: Zone = Zone(680, 1015, 698, 1038)
    """L'interieur du signet : blanc plein une fois enregistre, la video sinon."""
    seuil_signet_plein: float = 0.6
    """Part de pixels d'un blanc pur (plus de 240) de l'interieur au-dela de laquelle le
    signet est plein. Un fond video clair (206 a 214 sur trois captures sur 396) reste
    sous le seuil ; une video toute blanche passerait pour plein, et l'on n'enregistre
    pas : le cote sur, un tap sur un signet plein retirerait l'enregistrement."""

    def point_coeur_a(self, decalage: int) -> tuple[int, int]:
        """Ou taper pour aimer quand la colonne est decalee de `decalage` pixels."""
        x, y = self.point_coeur
        return x, y + decalage

    def interdit(self, x: int, y: int) -> bool:
        """Vrai si un geste en ce point tomberait dans une zone interdite."""
        return any(zone.contient(x, y) for zone in self.zones_interdites)


CATALOGUE_REELS_750X1334 = CatalogueReels(
    largeur=750,
    hauteur=1334,
    coeur=Zone(676, 432, 705, 460),
    point_coeur=(690, 445),
    barre=Zone(0, 1290, 750, 1310),
    auteur=Zone(20, 1060, 460, 1200),
    balayage=(320, 800, 550),
    bandes_barre=(Zone(0, 1240, 750, 1250), Zone(0, 1316, 750, 1334)),
    point_onglet_reels=(225, 1285),
    cible_coeur=Zone(665, 420, 716, 471),
    cible_onglet_reels=Zone(197, 1262, 254, 1308),
    zone_balayage=Zone(60, 300, 640, 1120),
    colonne=charger_profil_colonne(),
    zones_interdites=(Zone(610, 0, 750, 145),),
)
"""Releve sur le telephone 1953 le 2026-11-11 : iPhone SE, Instagram sous iOS 26.1.
La zone interdite est le bouton AssistiveTouch, marge comprise. Il etait en haut a
droite (628-745 x 297-415), ou la banniere remonte le coeur ; deplace le 2026-11-11 au
bord gauche (8-122 x 742-858), ou il cachait un coeur du fil sur dix ; deplace le
2026-11-15, avec l'accord de Baptiste, dans le coin en haut a droite (626-745 x 40-125,
sur le 1953 seulement), ou l'executant ne tape jamais : menus, notifications, filtres."""


@dataclass(frozen=True)
class EcranReels:
    """Ce que la capture dit de l'ecran."""

    est_reels: bool
    coeur_aime: bool
    """Faux si la colonne est introuvable : sans coeur, rien a dire."""
    decalage: int | None
    """Le deplacement vertical du coeur par rapport a la reference ; None si la colonne
    est introuvable (feuille ouverte, encart sans colonne). Egal a `decalage_colonne`
    quand aucun compteur ne manque."""
    barre_presente: bool
    """La barre d'onglets du bas est la : un onglet est a un tap."""
    texte_auteur: tuple[bool, ...]
    """Les pixels blancs de la zone de l'auteur, un sur deux, pour comparer deux reels."""
    pseudo: Zone | None = None
    """Le texte du pseudo de l'auteur, a taper pour ouvrir son profil ; None si on ne le
    trouve pas sans doute possible (encart, feuille, mise en page inconnue)."""
    signature_pseudo: tuple[bool, ...] | None = None
    """Les pixels blancs du pseudo, cales sur sa position, pour reconnaitre l'auteur
    quand la mise en page a change ; None sans pseudo lu."""
    signet_enregistre: bool = False
    """Le signet est plein : le contenu est deja enregistre. Faux sans colonne."""
    decalage_colonne: int | None = None
    """Le deplacement du bas de la colonne (le menu) ; None si elle est introuvable.
    C'est lui qui dit qu'une colonne est la."""
    decalage_signet: int | None = None
    """Le deplacement du signet : celui du bas, plus `pas_compteur` si son compteur
    manque ; None sans colonne."""
    est_pub: bool = False
    """Une publicite : le libelle « Ad » sous le menu de la colonne. On n'y aime, n'y
    enregistre ni n'y ouvre rien (consigne de Baptiste, 2026-11-17)."""


def _rouge_franc(pixel: tuple[int, int, int]) -> bool:
    """Un pixel du coeur aime : vif, de teinte magenta a orange.

    Instagram remplit le coeur d'un degrade qui varie : rouge vif, rose-magenta
    (242, 55, 146), orange-rouge (254, 89, 0) et rouge sombre (153, 43, 40, valeur
    0,6), tous vus sur le 1953 le 2026-11-11. Elargir la plage fait sauter un like
    devant une video rouge ou orange, jamais en retirer un.
    """
    teinte, saturation, valeur = colorsys.rgb_to_hsv(*(c / 255 for c in pixel))
    degres = teinte * 360
    return saturation >= 0.5 and valeur >= 0.45 and (degres >= 300 or degres <= 40)


def lire_zone_rvb(
    image: Any, pixels: np.ndarray, zone: Zone, pas: int = 1
) -> list[tuple[int, int, int]]:
    """Les pixels d'une zone, colonne par colonne (x puis y), en entiers Python.

    Meme resultat que `image.getpixel` point par point, en une tranche numpy : la
    lecture d'une capture des Reels passait pres de la moitie de son temps dans
    `getpixel` (2026-11-30). Les entiers sont rendus en `int` Python, pas en
    `uint8`, pour qu'une somme de trois canaux ne deborde pas. Une zone qui sort de
    l'image retombe sur `getpixel`, qui garde son propre comportement aux bords.
    """
    hauteur, largeur = pixels.shape[:2]
    if not (0 <= zone.x0 <= zone.x1 <= largeur and 0 <= zone.y0 <= zone.y1 <= hauteur):
        return [
            image.getpixel((x, y))
            for x in range(zone.x0, zone.x1, pas)
            for y in range(zone.y0, zone.y1, pas)
        ]
    tranche = pixels[zone.y0 : zone.y1 : pas, zone.x0 : zone.x1 : pas, :3]
    return [tuple(p) for p in tranche.transpose(1, 0, 2).reshape(-1, 3).tolist()]


def lire_ecran_reels(capture: Capture, catalogue: CatalogueReels) -> EcranReels:
    """Lit la capture ; leve `ValueError` si sa taille n'est pas celle du catalogue."""
    from PIL import Image

    image = Image.open(io.BytesIO(capture.donnees)).convert("RGB")
    attendu = (catalogue.largeur, catalogue.hauteur)
    for largeur, hauteur in (image.size, (capture.largeur, capture.hauteur)):
        if (largeur, hauteur) != attendu:
            raise ValueError(
                f"capture de {largeur} x {hauteur}, le catalogue attend "
                f"{catalogue.largeur} x {catalogue.hauteur}"
            )

    pixels = np.asarray(image)

    def lire_zone(zone: Zone, pas: int = 1) -> list[tuple[int, int, int]]:
        return lire_zone_rvb(image, pixels, zone, pas)

    barre = lire_zone(catalogue.barre, 5)
    luminosite = sum(sum(p) / 3 for p in barre) / len(barre)
    colonne = _decalage_colonne(pixels, catalogue)
    decalage_colonne = decalage_signet = decalage = None
    if colonne is not None:
        decalage_colonne, retires = colonne
        pas = catalogue.pas_compteur
        decalage_signet = decalage_colonne + pas * sum(
            1 for haut in retires if haut > catalogue.cible_signet.y0
        )
        decalage = _decalage_coeur(pixels, catalogue, decalage_colonne + pas * len(retires))
    dy = decalage or 0
    coeur = lire_zone(catalogue.coeur.decaler(dy))
    part_rouge = sum(_rouge_franc(p) for p in coeur) / len(coeur)
    texte = tuple(
        min(p) > 225 for p in lire_zone(catalogue.auteur.decaler(decalage_colonne or 0), 2)
    )
    pseudo = _zone_pseudo(pixels, catalogue)
    interieur = catalogue.interieur_signet.decaler(decalage_signet or 0)
    signet = pixels[interieur.y0 : interieur.y1, interieur.x0 : interieur.x1]
    signet_plein = (
        decalage_signet is not None
        and signet.size > 0
        and float((signet.min(axis=2) > 240).mean()) >= catalogue.seuil_signet_plein
    )
    # Une vraie barre, icones comprises : une grille sombre en bas d'un profil
    # donnait une bande sombre sans etre les Reels (essai T3 du 2026-11-11).
    barre_presente = _barre_presente(
        [lire_zone(z, 3) for z in catalogue.bandes_barre], catalogue
    ) and _icones_presentes(pixels, catalogue)
    return EcranReels(
        est_reels=barre_presente and luminosite < catalogue.seuil_barre_sombre,
        coeur_aime=decalage is not None and part_rouge > catalogue.seuil_coeur_rouge,
        decalage=decalage,
        barre_presente=barre_presente,
        texte_auteur=texte,
        pseudo=pseudo,
        signature_pseudo=_signature_pseudo(pixels, pseudo),
        signet_enregistre=signet_plein,
        decalage_colonne=decalage_colonne,
        decalage_signet=decalage_signet,
        est_pub=_est_pub(pixels, catalogue),
    )


_SIGNATURE_LIGNES = 24
"""La hauteur comparee de la signature du pseudo, en pixels."""
_SIGNATURE_COLONNES = 140
"""Sa largeur comparee : 280 px, une colonne sur deux."""
_SIGNATURE_GLISSEMENT = 3
"""Le glissement tolere en hauteur : le haut du pseudo se lit a 3 px pres selon le
fond (968 puis 971 pour farming.with.taylor sur l'herbe, essai du 2026-11-11). Pas de
glissement en largeur : il rapprocherait deux pseudos courts sous le seuil."""


def _signature_pseudo(pixels: np.ndarray, pseudo: Zone | None) -> tuple[bool, ...] | None:
    """Les pixels blancs du pseudo, cales sur son coin : 24 x 140, plus une marge de
    3 lignes au-dessus et au-dessous pour le glissement."""
    if pseudo is None:
        return None
    marge = _SIGNATURE_GLISSEMENT
    haut = pseudo.y0 - 2 - marge
    blanc = pixels[
        haut : haut + _SIGNATURE_LIGNES + 2 * marge, pseudo.x0 - 4 : pseudo.x0 + 276 : 2
    ]
    return tuple(bool(v) for v in (blanc.min(axis=2) > 215).ravel())


def _difference_de_signature(avant: tuple[bool, ...], apres: tuple[bool, ...]) -> float:
    """La part de pixels changes entre deux signatures, au meilleur glissement vertical."""
    marge = _SIGNATURE_GLISSEMENT
    forme = (_SIGNATURE_LIGNES + 2 * marge, _SIGNATURE_COLONNES)
    a = np.array(avant, dtype=bool).reshape(forme)
    b = np.array(apres, dtype=bool).reshape(forme)
    centre = a[marge : marge + _SIGNATURE_LIGNES]
    return min(
        float((centre != b[marge + dy : marge + dy + _SIGNATURE_LIGNES]).mean())
        for dy in range(-marge, marge + 1)
    )


def _icones_presentes(pixels: np.ndarray, catalogue: CatalogueReels) -> bool:
    """Vrai si les cinq icones d'onglet se detachent de leur fond."""
    haut, bas = catalogue.bande_icones
    luminosite = pixels[haut:bas].astype(float).mean(axis=2)
    return all(
        float(luminosite[:, max(0, x - 22) : x + 22].std()) >= catalogue.contraste_min_icones
        for x in catalogue.icones_barre
    )


def _zone_pseudo(pixels: np.ndarray, catalogue: CatalogueReels) -> Zone | None:
    """La ligne du pseudo : la premiere ligne de texte blanc qui commence juste a droite
    de l'avatar, de la bonne hauteur, avec un avatar a sa gauche.

    Les autres lignes commencent ailleurs, releve du 2026-11-11 sur 45 captures : la
    legende vers x 34, la banniere vers 92, « Made with Edits » vers 65 a 86. La ligne
    de musique commence comme le pseudo, mais ne fait que 7 px de haut. Le bord gauche
    se cherche a partir de x 110, au-dela de l'avatar, dont la photo peut etre blanche.
    """
    blanc = pixels.min(axis=2) > 215
    zone = _chercher_pseudo(blanc, 0.03, pixels, catalogue)
    if zone is not None:
        return zone
    # Repli : sur un fond tres clair, le blanc du fond se colle a la ligne du pseudo.
    # Un trait de lettre a un voisin nettement plus sombre a moins de 3 px ; l'interieur
    # d'une zone claire, non. Releve du 2026-11-11 : en repli, 3 reels de plus et
    # aucun de perdu sur les 90 captures ; les reels en collaboration restent sans pseudo.
    fenetre = catalogue.fenetre_pseudo
    luminosite = pixels[fenetre.y0 : fenetre.y1].astype(int).mean(axis=2)
    voisins = np.minimum.reduce([np.roll(luminosite, k, axis=1) for k in (-3, -2, -1, 1, 2, 3)])
    texte = np.zeros_like(blanc)
    texte[fenetre.y0 : fenetre.y1] = blanc[fenetre.y0 : fenetre.y1] & (
        luminosite - voisins > 50
    )
    return _chercher_pseudo(texte, 0.015, pixels, catalogue)


def _chercher_pseudo(
    masque: np.ndarray, part_ligne: float, pixels: np.ndarray, catalogue: CatalogueReels
) -> Zone | None:
    """La premiere ligne du masque qui a la forme d'un pseudo, avec un avatar a gauche."""
    fenetre = catalogue.fenetre_pseudo
    zone_masque = masque[fenetre.y0 : fenetre.y1, fenetre.x0 : fenetre.x1]
    actives = zone_masque.mean(axis=1) > part_ligne
    contour: tuple[np.ndarray, int] | None = None
    debut: int | None = None
    for rang, active in enumerate([*actives, False]):
        y = fenetre.y0 + rang
        if active and debut is None:
            debut = y
        if active or debut is None:
            continue
        haut, debut = debut, None
        zone = _texte_du_pseudo(masque, haut, y, catalogue)
        if zone is None:
            continue
        if contour is None:
            contour = _contour_bande_avatar(pixels, catalogue)
        if _avatar_a_gauche(contour, (haut + y) // 2, catalogue):
            return zone
    return None


def _contour_bande_avatar(
    pixels: np.ndarray, catalogue: CatalogueReels
) -> tuple[np.ndarray, int]:
    """La norme du gradient sur la seule bande ou l'avatar peut etre, et son premier y."""
    x_centre, _, rayon_max = catalogue.avatar
    marge = rayon_max + 50
    haut = max(0, catalogue.fenetre_pseudo.y0 - marge)
    bas = min(pixels.shape[0], catalogue.fenetre_pseudo.y1 + marge)
    droite = min(pixels.shape[1], x_centre + rayon_max + 4)
    gris = pixels[haut:bas, :droite].astype(float).mean(axis=2)
    gy, gx = np.gradient(gris)
    return np.hypot(gx, gy), haut


def _texte_du_pseudo(
    blanc: np.ndarray, haut: int, bas: int, catalogue: CatalogueReels
) -> Zone | None:
    hauteur_min, hauteur_max = catalogue.hauteur_pseudo
    if not hauteur_min <= bas - haut <= hauteur_max:
        return None
    colonnes = blanc[haut:bas, : catalogue.fenetre_pseudo.x1].sum(axis=0) >= 2
    depart = 110
    pleines = np.flatnonzero(colonnes[depart:])
    if not len(pleines):
        return None
    gauche = depart + int(pleines[0])
    if not catalogue.bord_pseudo[0] <= gauche <= catalogue.bord_pseudo[1]:
        return None
    # La fin du texte : le premier trou de plus de 20 px, avant le badge ou « Follow ».
    fin = gauche
    for x in range(gauche, len(colonnes)):
        if colonnes[x]:
            fin = x
        elif x - fin > 20:
            break
    if fin - gauche < 30:
        return None
    # On tape dans les sept premiers dixiemes : jamais sur un badge colle au nom.
    return Zone(gauche, haut, gauche + int(0.7 * (fin + 1 - gauche)), bas)


def _avatar_a_gauche(
    contour: tuple[np.ndarray, int], milieu: int, catalogue: CatalogueReels
) -> bool:
    """Vrai si un contour circulaire se voit a gauche de la ligne : l'avatar de l'auteur.

    Le gradient se lit sur la circonference, entre les deux rayons ; le centre de
    l'avatar est au niveau du pseudo ou jusqu'a 45 px plus bas, sous une ligne de
    musique. Deux avatars qui se chevauchent (un reel en collaboration, dont le pseudo
    ouvrirait une feuille de choix) ne font pas un cercle : rien n'est trouve.
    """
    norme, decalage_y = contour
    x_centre, rayon_min, rayon_max = catalogue.avatar
    angles = np.linspace(0, 2 * np.pi, 48, endpoint=False)
    rayons = np.arange(rayon_min, rayon_max + 1)
    hauteur, largeur = norme.shape
    for y_centre in range(milieu - 8 - decalage_y, milieu + 46 - decalage_y, 2):
        for x in (x_centre - 2, x_centre, x_centre + 2):
            xs = np.rint(x + np.outer(np.cos(angles), rayons)).astype(int)
            ys = np.rint(y_centre + np.outer(np.sin(angles), rayons)).astype(int)
            if xs.min() < 0 or ys.min() < 0 or xs.max() >= largeur or ys.max() >= hauteur:
                continue
            # np.gradient divise par deux : le seuil de 30 sur la difference centree vaut 15.
            visibles = (norme[ys, xs].max(axis=1) > 15).mean()
            if visibles >= catalogue.seuil_avatar:
                return True
    return False


Variante = tuple[tuple[int, ...], np.ndarray, np.ndarray | None]
"""Les compteurs retires, le profil de la fenetre centre reduit, et le meme coupe avant
le menu (None si l'on ne coupe pas)."""


def _reduit(profil: np.ndarray) -> np.ndarray:
    return (profil - profil.mean()) / profil.std()


@lru_cache(maxsize=8)
def _variantes(
    colonne: ProfilColonne, compteurs: tuple[int, ...], pas: int, fin_sans_menu: int | None
) -> tuple[Variante, ...]:
    """Le profil de reference et ses variantes sans un ou plusieurs compteurs.

    Chaque variante couvre exactement la fenetre de la reference, de y0 a y1 : une
    ligne au-dessus d'un compteur retire descend de `pas`, celles du compteur
    disparaissent, et le haut se remplit de ce qui etait au-dessus de y0 (`au_dessus` :
    du vide, le contour du coeur). Toutes se jugent ainsi sur les memes lignes ; un
    masque ferait gagner a bon compte celles qui cachent un haut abime (zoeyiso devant
    un ciel clair, 0,66 a tort contre 0,34).
    """
    haut = colonne.y0 - len(colonne.au_dessus)
    source = np.asarray(colonne.au_dessus + colonne.profil, dtype=float)
    y1 = colonne.y0 + len(colonne.profil)
    variantes = []
    for nombre in range(len(compteurs) + 1):
        for retires in combinations(compteurs, nombre):
            fenetre = np.full(y1 - colonne.y0, np.nan)
            for y in range(haut, y1):
                if any(debut <= y < debut + pas for debut in retires):
                    continue
                nouvelle = y + pas * sum(1 for debut in retires if debut > y)
                if colonne.y0 <= nouvelle < y1:
                    fenetre[nouvelle - colonne.y0] = source[y - haut]
            if np.isnan(fenetre).any():
                raise ValueError(f"variante {retires} : au_dessus trop court pour la remplir")
            court = (
                None
                if fin_sans_menu is None
                else _reduit(fenetre[: fin_sans_menu - colonne.y0])
            )
            variantes.append((retires, _reduit(fenetre), court))
    return tuple(variantes)


def _decalage_colonne(
    pixels: np.ndarray, catalogue: CatalogueReels
) -> tuple[int, tuple[int, ...]] | None:
    """Le decalage du bas de la colonne et les compteurs absents, ou None.

    Correlation normalisee du nombre de pixels blancs par ligne, pour chaque variante,
    sur la fenetre entiere et sur la fenetre sans le menu ; le meilleur des deux, au
    premier meilleur decalage. Parmi les variantes qui depassent le seuil, la meilleure,
    ou une qui retire moins de compteurs et n'est pas a plus de `marge_variantes`
    derriere.
    """
    colonne = catalogue.colonne
    blancs = (
        (pixels[:, colonne.x0 : colonne.x1].min(axis=2) > colonne.seuil_blanc)
        .sum(axis=1)
        .astype(float)
    )
    cumul = np.concatenate(([0.0], np.cumsum(blancs)))
    cumul_carres = np.concatenate(([0.0], np.cumsum(blancs * blancs)))
    decalages = np.arange(catalogue.decalages[0], catalogue.decalages[1] + 1)

    def meilleur(profil: np.ndarray) -> tuple[float, int]:
        """Le meilleur score et son premier decalage, le profil commencant en y0."""
        longueur = len(profil)
        departs = colonne.y0 + decalages
        valides = (departs >= 0) & (departs + longueur <= len(blancs))
        if not valides.any():
            return -np.inf, 0
        departs = departs[valides]
        # Le profil est centre : le produit avec la fenetre brute suffit.
        produits = np.correlate(blancs, profil, mode="valid")[departs]
        moyennes = (cumul[departs + longueur] - cumul[departs]) / longueur
        carres = (cumul_carres[departs + longueur] - cumul_carres[departs]) / longueur
        ecarts = np.sqrt(np.maximum(carres - moyennes * moyennes, 0.0))
        scores = np.full(len(departs), -np.inf)
        variees = ecarts > 1e-9
        scores[variees] = produits[variees] / (longueur * ecarts[variees])
        rang = int(np.argmax(scores))
        return float(scores[rang]), int(decalages[valides][rang])

    candidats = []
    for retires, complet, court in _variantes(
        colonne, catalogue.compteurs, catalogue.pas_compteur, catalogue.fin_sans_menu
    ):
        score, decalage = meilleur(complet)
        if court is not None:
            score, decalage = max((score, decalage), meilleur(court), key=lambda s: s[0])
        if score > catalogue.seuil_colonne:
            candidats.append((score, decalage, retires))
    if not candidats:
        return None
    plafond = max(candidat[0] for candidat in candidats)
    proches = [c for c in candidats if c[0] >= plafond - catalogue.marge_variantes]
    _, decalage, retires = min(proches, key=lambda c: (len(c[2]), -c[0]))
    return decalage, retires


def _est_pub(pixels: np.ndarray, catalogue: CatalogueReels) -> bool:
    """Vrai si un libelle « Ad » est sous un menu « ≡ » de la colonne de droite.

    Le menu se reconnait a ses deux traits blancs, isoles ; le libelle, a un petit bloc
    de texte etroit 75 a 105 lignes plus bas. Sous le menu d'un reel ordinaire, rien
    jusqu'a la barre d'onglets. Un libelle coupe (capture en plein defilement) passe
    inapercu : la capture suivante le montrera.
    """
    colonne = catalogue.colonne
    blancs = (pixels[:, colonne.x0 : colonne.x1].min(axis=2) > colonne.seuil_blanc).sum(axis=1)
    hauteur = len(blancs)
    (haut_min, haut_max), (bas_min, bas_max) = catalogue.traits_menu
    ecart_min, ecart_max = catalogue.ecart_traits_menu
    libelle_min, libelle_max = catalogue.ecart_libelle_pub
    hauteur_libelle, largeur_min, largeur_max = catalogue.libelle_pub
    for y in np.flatnonzero((blancs >= haut_min) & (blancs <= haut_max)):
        if y < 8 or y + ecart_max + 1 > hauteur:
            continue
        isole = blancs[y - 8 : y].max() <= 2 and blancs[y + 5 : y + ecart_min - 1].max() <= 2
        bas = blancs[y + ecart_min : y + ecart_max + 1].max()
        if not (isole and bas_min <= bas <= bas_max):
            continue
        dessous = blancs[y + libelle_min : min(y + libelle_max, hauteur)] >= 2
        # Le plus long bloc de lignes occupees sous le menu, et sa largeur.
        debut = None
        for rang, occupee in enumerate([*dessous, False]):
            if occupee and debut is None:
                debut = rang
            elif not occupee and debut is not None:
                largeur = int(blancs[y + libelle_min + debut : y + libelle_min + rang].max())
                if rang - debut >= hauteur_libelle and largeur_min <= largeur <= largeur_max:
                    return True
                debut = None
    return False


def _rouges_francs(pixels: np.ndarray) -> np.ndarray:
    """Les pixels d'un coeur aime, comme `_rouge_franc`, sur tout un tableau d'un coup."""
    rgb = pixels.astype(float)
    maxi, mini = rgb.max(axis=2), rgb.min(axis=2)
    ecart = maxi - mini
    rouge, vert, bleu = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    # Teinte de 300 a 40 degres : le rouge domine, et (vert - bleu) / ecart va de -1 a 2/3.
    teinte = np.where(ecart > 0, (vert - bleu) / np.where(ecart > 0, ecart, 1.0), 9.0)
    rouges: np.ndarray = (
        (rouge == maxi)
        & (teinte >= -1.0)
        & (teinte <= 40 / 60)
        & (ecart >= 0.5 * maxi)
        & (maxi >= 0.45 * 255)
    )
    return rouges


def _decalage_coeur(pixels: np.ndarray, catalogue: CatalogueReels, base: int) -> int:
    """Le decalage du coeur : `base` s'il a son compteur, `base + pas` s'il n'en a pas.

    `base` est celui du bas de la colonne, plus un pas par compteur absent en dessous.
    Par defaut le coeur a son compteur, comme avant le 2026-11-17. On ne le descend que
    devant un ecran net : rien (ni blanc ni rouge) au coeur de sa place habituelle, et
    un coeur plein 51 px plus bas. Un fond rouge (une pompe a essence derriere la
    colonne) ou clair garde la place habituelle. Se tromper ne retire jamais un like :
    le rouge se lit la ou l'on tape.
    """
    if catalogue.lignes_coeur is None:
        return base
    pas = catalogue.pas_compteur
    haut, bas = catalogue.lignes_coeur
    marge = catalogue.marge_lignes_coeur
    if haut + marge + base < 0 or bas + pas + base > pixels.shape[0]:
        return base
    colonne = catalogue.colonne

    def part_occupee(debut: int, fin: int) -> float:
        zone = pixels[debut + base : fin + base, colonne.x0 : colonne.x1]
        encre = (zone.min(axis=2) > colonne.seuil_blanc) | _rouges_francs(zone)
        return float((encre.sum(axis=1) >= 3).mean())

    place_vide = part_occupee(haut + marge, bas - marge) <= catalogue.part_vide_coeur
    plus_bas = (
        part_occupee(haut + pas + marge, bas + pas - marge) >= catalogue.part_pleine_coeur
    )
    return base + pas if place_vide and plus_bas else base


def _barre_presente(
    bandes: list[list[tuple[int, int, int]]], catalogue: CatalogueReels
) -> bool:
    """Vrai si chaque bande est unie et si toutes ont la meme teinte : le fond de la barre.

    Unie a une petite tache pres : le point gris du curseur, laisse sous l'onglet par
    le dernier tap, deborde dans la bande du bas (essai du 2026-11-12, barre lue
    absente 28 fois). On juge donc chaque bande sur sa mediane, et on tolere qu'une
    part `part_max_tache` de ses pixels s'en ecarte ; une grille ou une video, qui
    s'en ecartent partout, ne passent pas.
    """
    medianes = []
    for pixels in bandes:
        luminosites = np.array([sum(p) / 3 for p in pixels])
        mediane = float(np.median(luminosites))
        ecartes = float((np.abs(luminosites - mediane) > catalogue.ecart_max_barre).mean())
        if ecartes > catalogue.part_max_tache:
            return False
        medianes.append(mediane)
    return max(medianes) - min(medianes) <= catalogue.ecart_max_barre


def a_change_de_reel(avant: EcranReels, apres: EcranReels, catalogue: CatalogueReels) -> bool:
    """Vrai si l'auteur a change entre les deux ecrans.

    Si le pseudo est lu sur les deux, on compare le pseudo lui-meme, cale sur sa
    position : la mise en page d'un meme reel change d'un passage a l'autre (la
    banniere disparait, l'anneau de story aussi, et le pseudo bouge de 8 a 105 px),
    ce qui trompe une zone fixe. Sinon, la zone de l'auteur calee sur la colonne.
    """
    if avant.signature_pseudo is not None and apres.signature_pseudo is not None:
        part = _difference_de_signature(avant.signature_pseudo, apres.signature_pseudo)
        return part > catalogue.seuil_changement_pseudo
    differences = sum(
        a != b for a, b in zip(avant.texte_auteur, apres.texte_auteur, strict=True)
    )
    return differences / max(1, len(avant.texte_auteur)) > catalogue.seuil_changement
