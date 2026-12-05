"""Lire le fil d'accueil d'Instagram sur une capture : y sommes-nous, ou aimer, qui ouvrir.

Chantier F (2026-11-13), le fil d'actualite dans l'executant reel. Des zones et des
couleurs relevees sur l'iPhone SE du telephone 1953 (750 x 1334, mode clair), dans
`captures/releve_1953_fil/`, hors depot : quinze captures du fil, du haut (stories,
encart Meta) a des posts, des reels integres, des carrousels et des publicites.

- **Sur le fil** : la barre d'onglets est claire (luminosite 228, contre 40 sur les
  Reels) et l'icone de l'accueil est pleine : 0,61 de pixels sombres dans son cadre,
  0,26 sur la messagerie, dont la barre est aussi claire.
- **La rangee d'actions** d'un post (coeur, commentaire, repartage, envoi, signet) se
  reconnait a son signet, au bord droit, sur fond blanc. Correlation normalisee avec
  le signet de reference, `catalogue/signet_fil_750x1334.json` : 0,99 a 1,0 sur les
  dix rangees relevees, 0,38 au plus ailleurs (images, encarts, en-tetes). Le coeur
  est au bord gauche de la meme rangee ; les compteurs, eux, deplacent le reste.
- **Aime** : le coeur aime est plein, rouge ; vide, c'est un contour noir. On compte
  les pixels vifs de teinte magenta a orange, comme sur les Reels.
- **Carrousel** : des points sous l'image, 54 px au-dessus du centre de la rangee,
  sur fond blanc ; le point de la diapositive affichee est bleu (85, 95, 255). Une
  video ou un reel integre descend jusqu'a la rangee : pas de fond blanc, pas de
  point, pas de carrousel.
- **En-tete d'un post** : un avatar rond a gauche (x 22 a 84, anneau de story
  jusqu'a 92), puis le pseudo en gras, sombre, qui commence en x 106 ou 107, sur fond
  blanc. Les en-tetes poses sur une video (reels integres) ont du texte blanc : on ne
  les lit pas, et l'on n'ouvre pas ce profil. Sur les quinze captures : neuf
  en-tetes lus, aucun faux (encart « Muse », legendes, stories du haut).

Le choix du post « courant » est une convention : la rangee la plus basse a l'ecran,
car c'est celle dont le post occupe le plus d'ecran au-dessus d'elle. Le pseudo
ouvert est le premier lisible en partant du haut.

Une fonction pure : une capture et un catalogue en entree, aucun acces a l'appareil.
"""

from __future__ import annotations

import colorsys
import io
import json
from collections.abc import Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Final, Literal

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view

from insta_sender.perception.ecran_reels import (
    CATALOGUE_REELS_750X1334,
    CatalogueReels,
    lire_ecran_reels,
)
from insta_sender.perception.geometrie import Zone
from insta_sender.transport.modeles import Capture

SIGNET_750X1334: Final = (
    Path(__file__).resolve().parent / "catalogue" / "signet_fil_750x1334.json"
)


@dataclass(frozen=True)
class ModeleSignet:
    """Le signet de reference, en niveaux de gris, et sa place dans la rangee."""

    x0: int
    x1: int
    centre: int
    """La ligne du modele qui est au centre de la rangee d'actions."""
    gris: tuple[tuple[int, ...], ...]

    @property
    def hauteur(self) -> int:
        """Le nombre de lignes du modele."""
        return len(self.gris)


def charger_signet(chemin: Path = SIGNET_750X1334) -> ModeleSignet:
    """Lit le modele ; leve `ValueError` si ses dimensions ne collent pas."""
    donnees = json.loads(chemin.read_text(encoding="utf-8"))
    gris = tuple(tuple(int(v) for v in ligne) for ligne in donnees["gris"])
    largeur = donnees["x1"] - donnees["x0"]
    if len(gris) != donnees["hauteur"] or any(len(ligne) != largeur for ligne in gris):
        raise ValueError(f"{chemin.name} : dimensions incoherentes")
    return ModeleSignet(donnees["x0"], donnees["x1"], donnees["centre"], gris)


_BARRE: Final = Zone(0, 1290, 750, 1310)
_ICONE_ACCUEIL: Final = Zone(52, 1262, 98, 1306)
_ZONE_BALAYAGE: Final = Zone(150, 260, 480, 1150)
_AUCUNE: Final = Zone(0, 0, 0, 0)


@dataclass(frozen=True)
class CatalogueFil:
    """Ou regarder et ou toucher sur le fil d'accueil, pour une taille de capture."""

    largeur: int
    hauteur: int
    signet: ModeleSignet
    haut_contenu: int = 60
    """Sous la barre d'etat : rien au-dessus ne se lit ni ne se touche."""
    bas_contenu: int = 1236
    """Le haut de la barre d'onglets."""
    seuil_signet: float = 0.8
    """Correlation au-dessus de laquelle une rangee d'actions est la."""
    espacement_rangees: int = 60
    """Deux pics de correlation plus proches sont la meme rangee."""
    barre: Zone = _BARRE
    seuil_barre_claire: float = 200.0
    """Luminosite moyenne de la barre au-dessus de laquelle elle est claire."""
    icone_accueil: Zone = _ICONE_ACCUEIL
    part_sombre_accueil: float = 0.45
    """Part de pixels sombres de l'icone de l'accueil au-dessus de laquelle elle est
    pleine : 0,61 sur le fil, 0,26 sur la messagerie."""
    cible_onglet_accueil: Zone = _ICONE_ACCUEIL
    """L'icone de l'accueil, ou la main humaine tire son tap."""
    cible_coeur: tuple[int, int, int, int] = (18, -26, 78, 26)
    """Le bouton coeur : x0, dy0, x1, dy1 autour du centre de la rangee."""
    interieur_coeur: tuple[int, int, int, int] = (32, -10, 62, 10)
    """L'interieur du coeur, la ou il se remplit de rouge."""
    seuil_coeur_rouge: float = 0.3
    """Part de pixels rouges francs au-dela de laquelle le coeur est aime."""
    bande_points: tuple[int, int, int, int] = (250, -62, 500, -46)
    """Ou chercher les points d'un carrousel : x0, dy0, x1, dy1 autour de la rangee."""
    pixels_point_bleu: int = 6
    """Le point bleu d'un carrousel en fait au moins autant."""
    fond_points: float = 240.0
    """Luminosite mediane de la bande des points : le fond blanc sous l'image."""
    image_carrousel: tuple[int, int, int, int] = (150, -480, 720, -90)
    """Ou balayer un carrousel, au-dessus de sa rangee : x0, dy0, x1, dy1."""
    hauteur_min_image: int = 150
    """Sous cette hauteur visible, l'image d'un carrousel ne se balaie pas."""
    entete_x: tuple[int, int] = (96, 520)
    """Ou chercher le pseudo d'un en-tete : apres l'avatar, avant le bouton Follow."""
    hauteur_pseudo: tuple[int, int] = (14, 34)
    bord_pseudo: tuple[int, int] = (100, 112)
    """Le bord gauche du pseudo : 106 ou 107 sur les neuf en-tetes releves."""
    seuil_texte: int = 110
    """Un pixel du pseudo, gras et noir, est plus sombre que ceci."""
    marge_blanche: float = 240.0
    """La marge gauche d'un en-tete est blanche ; celle d'une video, non."""
    part_avatar: float = 0.5
    """Part non blanche du cadre de l'avatar : une photo, pas une ligne de texte."""
    zone_balayage: Zone = _ZONE_BALAYAGE
    """Ou un balayage peut partir et arriver : loin du haut (creer, notifications),
    de la colonne de droite (Follow, menus) et de la barre d'onglets."""
    part_signet_plein: float = 0.6
    """Part de pixels noirs de l'interieur du signet au-dela de laquelle il est plein."""
    fenetre_pub: tuple[int, int] = (-140, -30)
    """Ou chercher la bande d'appel a l'action d'une pub, par rapport au centre de la
    rangee : y 1057 a 1141 pour une rangee en 1189 (hofstrau, 2026-11-13)."""
    hauteur_bande_pub: int = 60
    """Lignes unies d'affilee, au moins (85 relevees)."""
    ecart_uni_pub: int = 14
    """Ecart a la mediane de la ligne en dessous duquel un pixel est le fond de la bande."""
    part_unie_pub: float = 0.75
    """Part d'une ligne au fond de la bande, au moins, bords compris."""
    contraste_pub: int = 60
    """Ecart au fond au-dela duquel un pixel est du texte ou le chevron."""
    texte_pub_x: tuple[int, int] = (20, 300)
    """Ou commence et finit le texte de l'appel (« Sign up » : x 35 a 131)."""
    chevron_pub_x: tuple[int, int] = (680, 740)
    """Ou est le chevron « > » (x 696 a 708 releves)."""
    largeur_chevron_pub: tuple[int, int] = (6, 24)
    hauteur_libelle_ad: tuple[int, int] = (12, 20)
    """La hauteur du libelle « Ad » sous le pseudo (16 a 17 relevees)."""
    largeur_libelle_ad: tuple[int, int] = (15, 40)
    """Sa largeur (25 relevee) ; les autres lignes sous un pseudo font 78 px et plus."""
    retrait_libelle_ad: int = 4
    """De combien il peut commencer apres le bord gauche du pseudo (0 releve)."""
    seuil_defilement: float = 10.0
    """Ecart moyen de gris entre deux vignettes au-dela duquel le fil a bouge."""


CATALOGUE_FIL_750X1334 = CatalogueFil(largeur=750, hauteur=1334, signet=charger_signet())
"""Releve sur le telephone 1953 le 2026-11-13 : iPhone SE, Instagram sous iOS 26.1."""


@dataclass(frozen=True)
class RangeeFil:
    """La rangee d'actions d'un post visible a l'ecran."""

    y: int
    """Le centre de la rangee."""
    coeur: Zone
    """Le bouton coeur, ou taper pour aimer."""
    coeur_aime: bool
    point_carrousel: int | None
    """L'abscisse du point bleu d'un carrousel ; None si le post n'en est pas un."""
    image: Zone | None
    """Ou balayer le carrousel ; None sans carrousel ou si trop peu d'image se voit."""
    signet: Zone = _AUCUNE
    """Le signet (enregistrer), au bord droit de la rangee : la main y tire son tap."""
    signet_enregistre: bool = False
    """Le signet est plein, noir : le post est deja enregistre (2026-11-15)."""
    est_pub: bool = False
    """Une publicite : la bande d'appel a l'action (« Sign up > ») juste au-dessus de
    la rangee. On n'y aime ni n'y enregistre rien (consigne de Baptiste, 2026-11-17)."""


@dataclass(frozen=True)
class EcranFil:
    """Ce que la capture dit du fil."""

    est_fil: bool
    barre_presente: bool
    rangees: tuple[RangeeFil, ...]
    """Les rangees d'actions, du haut vers le bas."""
    pseudos: tuple[Zone, ...]
    """Les pseudos d'en-tete lisibles, a taper pour ouvrir le profil, du haut vers le bas."""
    vignette: tuple[int, ...]
    """Le contenu en gris, sous-echantillonne, pour dire si le fil a bouge."""
    entetes_pub: tuple[Zone, ...] = ()
    """Les pseudos d'en-tete suivis du libelle « Ad » : des pubs, jamais ouvertes."""


def _rouge_franc(pixel: np.ndarray) -> bool:
    teinte, saturation, valeur = colorsys.rgb_to_hsv(*(float(c) / 255 for c in pixel))
    degres = teinte * 360
    return saturation >= 0.5 and valeur >= 0.45 and (degres >= 300 or degres <= 40)


def lire_ecran_fil(
    capture: Capture,
    catalogue: CatalogueFil = CATALOGUE_FIL_750X1334,
    reels: CatalogueReels = CATALOGUE_REELS_750X1334,
) -> EcranFil:
    """Lit la capture ; leve `ValueError` si sa taille n'est pas celle du catalogue."""
    from PIL import Image

    ecran_reels = lire_ecran_reels(capture, reels)
    image = Image.open(io.BytesIO(capture.donnees)).convert("RGB")
    if image.size != (catalogue.largeur, catalogue.hauteur):
        raise ValueError(
            f"capture de {image.size[0]} x {image.size[1]}, le catalogue attend "
            f"{catalogue.largeur} x {catalogue.hauteur}"
        )
    pixels = np.asarray(image)
    gris = pixels.astype(float).mean(axis=2)

    barre = catalogue.barre
    claire = float(gris[barre.y0 : barre.y1, barre.x0 : barre.x1].mean())
    icone = catalogue.icone_accueil
    pleine = float((gris[icone.y0 : icone.y1, icone.x0 : icone.x1] < 100).mean())
    est_fil = (
        ecran_reels.barre_presente
        and claire >= catalogue.seuil_barre_claire
        and pleine >= catalogue.part_sombre_accueil
    )
    vignette = gris[catalogue.haut_contenu + 40 : catalogue.bas_contenu - 36 : 16, ::16]
    pseudos = _pseudos(gris, catalogue)
    entetes_pub = tuple(p for p in pseudos if _libelle_ad(gris, p, catalogue))
    rangees = _rangees(pixels, gris, catalogue)
    # Une rangee dont l'en-tete, entre la rangee precedente et elle, est celui d'une pub,
    # est une pub, meme sans bande d'appel visible.
    hauts = [catalogue.haut_contenu] + [r.y for r in rangees]
    rangees = [
        replace(r, est_pub=True)
        if not r.est_pub and any(haut < p.y0 < r.y for p in entetes_pub)
        else r
        for r, haut in zip(rangees, hauts, strict=False)
    ]
    return EcranFil(
        est_fil=est_fil,
        barre_presente=ecran_reels.barre_presente,
        rangees=tuple(rangees),
        pseudos=tuple(pseudos),
        vignette=tuple(int(v) for v in vignette.ravel()),
        entetes_pub=entetes_pub,
    )


def _libelle_ad(gris: np.ndarray, pseudo: Zone, catalogue: CatalogueFil) -> bool:
    """Vrai si la ligne sous le pseudo est le libelle court « Ad » d'une pub.

    Releve du 2026-11-13 (hofstrau) : 25 px de large, 16 a 17 de haut, pile sous le
    debut du pseudo. Ailleurs (« Suggested for you », la musique, un lieu), cette ligne
    fait 78 px au moins, ou il n'y en a pas.
    """
    haut, bas = pseudo.y1 + 2, min(pseudo.y1 + 40, gris.shape[0])
    sombre = gris[haut:bas, pseudo.x0 : catalogue.entete_x[1]] < catalogue.seuil_texte
    lignes = np.flatnonzero(sombre.sum(axis=1) >= 2)
    colonnes = np.flatnonzero(sombre.any(axis=0))
    if lignes.size == 0 or colonnes.size == 0:
        return False
    hauteur_min, hauteur_max = catalogue.hauteur_libelle_ad
    largeur_min, largeur_max = catalogue.largeur_libelle_ad
    hauteur = int(lignes[-1] - lignes[0]) + 1
    largeur = int(colonnes[-1] - colonnes[0]) + 1
    return (
        int(colonnes[0]) <= catalogue.retrait_libelle_ad
        and hauteur_min <= hauteur <= hauteur_max
        and largeur_min <= largeur <= largeur_max
    )


def _rangees(pixels: np.ndarray, gris: np.ndarray, catalogue: CatalogueFil) -> list[RangeeFil]:
    """Les rangees d'actions : les pics de correlation avec le signet de reference.

    Deux modeles : le signet vide, et le meme rempli de noir, celui d'un post deja
    enregistre (2026-11-15) ; sans le second, la rangee d'un post enregistre se perdait,
    et son coeur avec elle. La meilleure des deux correlations l'emporte.
    """
    signet = catalogue.signet
    vide = np.asarray(signet.gris, dtype=float)
    plein = vide.copy()
    for ligne in plein:  # chaque ligne remplie entre les deux bords du contour
        bords = np.flatnonzero(ligne < 128)
        if len(bords) >= 2:
            ligne[bords[0] : bords[-1] + 1] = 20.0
    bande = gris[catalogue.haut_contenu : catalogue.bas_contenu, signet.x0 : signet.x1]
    fenetres = sliding_window_view(bande, vide.shape)[:, 0]
    moyennes = fenetres.mean(axis=(1, 2))
    ecarts = fenetres.std(axis=(1, 2))
    centres = fenetres - moyennes[:, None, None]
    scores = np.zeros(len(fenetres))
    for brut in (vide, plein):
        modele = (brut - brut.mean()) / brut.std()
        with np.errstate(divide="ignore", invalid="ignore"):
            un = (centres * modele).mean(axis=(1, 2)) / ecarts
        scores = np.maximum(scores, np.nan_to_num(un, nan=0.0, posinf=0.0, neginf=0.0))
    rangees: list[RangeeFil] = []
    rang = 0
    while rang < len(scores):
        if scores[rang] < catalogue.seuil_signet:
            rang += 1
            continue
        pic = rang + int(np.argmax(scores[rang : rang + catalogue.espacement_rangees]))
        y = catalogue.haut_contenu + pic + signet.centre
        rangees.append(_rangee(pixels, gris, y, catalogue))
        rang = pic + catalogue.espacement_rangees
    return rangees


def _rangee(pixels: np.ndarray, gris: np.ndarray, y: int, catalogue: CatalogueFil) -> RangeeFil:
    x0, dy0, x1, dy1 = catalogue.cible_coeur
    coeur = Zone(x0, y + dy0, x1, y + dy1)
    ix0, idy0, ix1, idy1 = catalogue.interieur_coeur
    interieur = pixels[y + idy0 : y + idy1, ix0:ix1].reshape(-1, 3)
    part_rouge = sum(_rouge_franc(p) for p in interieur) / max(1, len(interieur))

    point: int | None = None
    bx0, bdy0, bx1, bdy1 = catalogue.bande_points
    haut, bas = y + bdy0, y + bdy1
    if haut >= catalogue.haut_contenu:
        bande = pixels[haut:bas, bx0:bx1].astype(int)
        rouge, bleu = bande[..., 0], bande[..., 2]
        bleus = (bleu > 200) & (rouge < 130) & (bleu - rouge > 100)
        fond = float(np.median(gris[haut:bas, bx0:bx1]))
        if int(bleus.sum()) >= catalogue.pixels_point_bleu and fond >= catalogue.fond_points:
            point = bx0 + round(float(np.nonzero(bleus)[1].mean()))

    # Le signet : x 685 a 719 releves ; plein et noir une fois le post enregistre.
    signet = Zone(678, y - 28, 726, y + 28)
    interieur = gris[y - 10 : y + 10, 694:711]
    signet_plein = float((interieur < 60).mean()) >= catalogue.part_signet_plein

    image: Zone | None = None
    if point is not None:
        ix0, idy0, ix1, idy1 = catalogue.image_carrousel
        zone = Zone(ix0, max(catalogue.haut_contenu + 40, y + idy0), ix1, y + idy1)
        if zone.y1 - zone.y0 >= catalogue.hauteur_min_image:
            image = zone
    return RangeeFil(
        y=y,
        coeur=coeur,
        coeur_aime=part_rouge > catalogue.seuil_coeur_rouge,
        point_carrousel=point,
        image=image,
        signet=signet,
        signet_enregistre=signet_plein,
        est_pub=_bande_pub(pixels, y, catalogue),
    )


def _bande_pub(pixels: np.ndarray, y: int, catalogue: CatalogueFil) -> bool:
    """Vrai si une bande d'appel a l'action est juste au-dessus de la rangee `y`.

    Releve du 2026-11-13 (hofstrau, `14_fil.jpg`) : une bande unie de toute la largeur,
    85 lignes, un texte a gauche (« Sign up », x 35 a 131), un chevron a droite (x 696 a
    708), rien entre les deux. Une video sombre est unie aussi, mais sans texte a gauche
    ni chevron. Se tromper vers « pub » fait seulement sauter un like.
    """
    haut_relatif, bas_relatif = catalogue.fenetre_pub
    haut = max(catalogue.haut_contenu, y + haut_relatif)
    bas = y + bas_relatif
    if bas - haut < catalogue.hauteur_bande_pub:
        return False
    bande = pixels[haut:bas].astype(int)
    medianes = np.median(bande, axis=1)
    proches = np.abs(bande - medianes[:, None, :]).max(axis=2) <= catalogue.ecart_uni_pub
    unies = (
        (proches.mean(axis=1) >= catalogue.part_unie_pub)
        & proches[:, :8].all(axis=1)
        & proches[:, -8:].all(axis=1)
        & (medianes.min(axis=1) < catalogue.marge_blanche)
    )
    # La plus longue suite de lignes unies.
    meilleure, debut, longueur = (0, 0), 0, 0
    for rang, unie in enumerate(unies):
        longueur = longueur + 1 if unie else 0
        if longueur == 1:
            debut = rang
        if longueur > meilleure[0]:
            meilleure = (longueur, debut)
    longueur, debut = meilleure
    if longueur < catalogue.hauteur_bande_pub:
        return False
    bloc = bande[debut : debut + longueur]
    fond = np.median(bloc.reshape(-1, 3), axis=0)
    marques = (np.abs(bloc - fond).max(axis=2) > catalogue.contraste_pub).mean(axis=0) >= 0.1
    colonnes = np.flatnonzero(marques)
    if colonnes.size == 0:
        return False
    texte_x0, texte_x1 = catalogue.texte_pub_x
    chevron_x0, chevron_x1 = catalogue.chevron_pub_x
    texte = bool(((colonnes >= texte_x0) & (colonnes < texte_x1)).any())
    chevron = colonnes[(colonnes >= chevron_x0) & (colonnes < chevron_x1)]
    entre = bool(((colonnes >= texte_x1) & (colonnes < chevron_x0)).any())
    largeur_min, largeur_max = catalogue.largeur_chevron_pub
    return (
        texte
        and not entre
        and chevron.size > 0
        and largeur_min <= int(chevron.max() - chevron.min()) + 1 <= largeur_max
    )


def _pseudos(gris: np.ndarray, catalogue: CatalogueFil) -> list[Zone]:
    """Les pseudos d'en-tete : une ligne de texte sombre juste apres un avatar rond.

    Le bord gauche est le premier trait apres un blanc de 8 px a partir de x 96 :
    l'anneau d'une story deborde jusqu'a x 92, une legende commence en x 25 et ne
    laisse pas ce blanc.
    """
    sombre = gris < catalogue.seuil_texte
    gauche_x, droite_x = catalogue.entete_x
    actives = sombre[:, gauche_x:droite_x].mean(axis=1) > 0.02
    hauteur_min, hauteur_max = catalogue.hauteur_pseudo
    pseudos: list[Zone] = []
    y = catalogue.haut_contenu
    while y < catalogue.bas_contenu:
        if not actives[y]:
            y += 1
            continue
        haut = y
        while y < catalogue.bas_contenu and actives[y]:
            y += 1
        bas = y
        if not hauteur_min <= bas - haut <= hauteur_max:
            continue
        colonnes = sombre[haut:bas, :droite_x].sum(axis=0) >= 2
        bord = next(
            (
                x
                for x in range(gauche_x, gauche_x + 44)
                if colonnes[x] and not colonnes[x - 8 : x].any()
            ),
            None,
        )
        if bord is None or not catalogue.bord_pseudo[0] <= bord <= catalogue.bord_pseudo[1]:
            continue
        if float(np.median(gris[haut:bas, 0:12])) < catalogue.marge_blanche:
            continue
        milieu = haut + 12
        avatar = gris[max(0, milieu - 26) : milieu + 26, 30:76]
        if float((avatar < 235).mean()) < catalogue.part_avatar:
            continue
        fin = bord
        for x in range(bord, droite_x):
            if colonnes[x]:
                fin = x
            elif x - fin > 20:
                break
        if fin - bord < 30:
            continue
        # On tape dans les sept premiers dixiemes : jamais sur un badge colle au nom.
        pseudos.append(Zone(bord, haut, bord + int(0.7 * (fin + 1 - bord)), bas))
        y = bas + 50  # la seconde ligne de l'en-tete : « Suggested for you », la musique
    return pseudos


def a_defile(avant: EcranFil, apres: EcranFil, catalogue: CatalogueFil) -> bool:
    """Vrai si le contenu du fil a change entre les deux ecrans.

    Une video qui joue change aussi des pixels : se tromper vers « a defile » est sans
    danger, le moteur croit voir un autre post et regarde encore le meme.
    """
    a = np.asarray(avant.vignette, dtype=float)
    b = np.asarray(apres.vignette, dtype=float)
    if a.shape != b.shape:
        return True
    return float(np.abs(a - b).mean()) > catalogue.seuil_defilement


def _touche(zone: Zone, interdites: Sequence[Zone]) -> bool:
    return any(
        zone.x0 < autre.x1 and autre.x0 < zone.x1 and zone.y0 < autre.y1 and autre.y0 < zone.y1
        for autre in interdites
    )


def rangee_courante(
    ecran: EcranFil,
    interdites: Sequence[Zone] = (),
    catalogue: CatalogueFil | None = None,
    cible: Literal["coeur", "signet"] = "coeur",
) -> RangeeFil | None:
    """La rangee du post courant : la plus basse dont la `cible` se touche sans risque.

    Une cible qui deborde du contenu, ou qui touche une zone interdite (le bouton
    AssistiveTouch), ne compte pas : on ne tape jamais a moitie. Le coeur est au bord
    gauche, le signet au bord droit : un coeur sous AssistiveTouch n'empeche pas
    d'enregistrer (sonde du 2026-11-15).
    """
    catalogue = catalogue or CATALOGUE_FIL_750X1334
    for rangee in reversed(ecran.rangees):
        zone = rangee.coeur if cible == "coeur" else rangee.signet
        if zone.y0 < catalogue.haut_contenu or zone.y1 > catalogue.bas_contenu:
            continue
        if _touche(zone, interdites):
            continue
        return rangee
    return None
