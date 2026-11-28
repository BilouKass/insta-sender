"""Lire les ecrans des messages et de la note : l'onglet, l'editeur, la musique, l'extrait.

Chantier M du 2026-11-16. Releve sur le 1953 (iPhone SE 750 x 1334, mode clair),
`captures/releve_1953_messages/`, hors depot : l'onglet Messages, l'editeur de note, le
selecteur de musique, un extrait ecoute, le choix de l'extrait, la note prete, puis
l'abandon (« Discard note? »). Rien n'a ete partage.

- **Messages** : un onglet de la barre du bas (l'avion, x 375), barre claire. L'avion de
  l'onglet actif est plein : 0,49 a 0,51 de pixels sombres, 0,23 au plus sur les autres
  barres claires (195 captures). En haut, le pseudo, la recherche Meta AI, puis la rangee
  des notes : la sienne (« Your note », avatar centre en x 108, y 420), et la carte. Plus
  bas, les conversations : jamais touchees (lire un message previent l'expediteur).
- **Editeur de note** : fond blanc, croix en haut a gauche, trois boutons sous l'avatar
  (musique x 270, lieu x 375, GIF x 480, y 760 ; le lieu n'est jamais touche), et
  « Share » en bas a droite : bleu pale tant que la note est vide (rouge 164), bleu vif
  quand elle a une musique (rouge 89). Une note musicale sans texte s'active : le premier
  point a valider du fichier de regles est leve.
- **Selecteur de musique** : une feuille sur l'editeur assombri (haut a 89), un champ
  « Search music » (jamais touche), les onglets « For you » (la liste suggeree du fichier
  de regles), « Trending », « Saved », parfois un bandeau « Link Spotify », puis des
  lignes : pochette a gauche (x 33 a 120), signet a droite (x 676 a 714, jamais touche).
  Une ligne se reconnait a son signet : 39 px de haut, 0,31 de pixels sombres ; la croix
  du bandeau Spotify n'en a pas la forme.
- **Extrait ecoute** : un tap sur une pochette joue l'extrait, la ligne passe en bleu, et
  un mini-lecteur sombre apparait en bas (y 1215 a 1305, moyenne 40) avec une fleche.
- **Choix de l'extrait** : la fleche ouvre « New song » et « Done » (bleu, x 675, y 795)
  sur une feuille blanche ; « Done » ramene a l'editeur, note prete.
- **Abandon** : la croix d'une note commencee demande « Discard note? » ; « Discard »
  (rouge, x 375, y 693) ramene aux messages.

Une fonction pure : une capture et un catalogue en entree, aucun acces a l'appareil.
"""

from __future__ import annotations

import io
from dataclasses import dataclass

import numpy as np

from insta_sender.perception.ecran_reels import Zone
from insta_sender.transport.modeles import Capture


@dataclass(frozen=True, kw_only=True)
class CatalogueMessages:
    """Ou regarder et ou toucher dans les messages et la note, pour une taille de capture."""

    largeur: int = 750
    hauteur: int = 1334
    fonds_barre: tuple[Zone, ...]
    """Entre les icones de la barre du bas : clairs sur les onglets clairs."""
    seuil_barre_claire: float = 200.0
    icone_messages: Zone
    part_messages: float = 0.40
    """L'avion plein de l'onglet actif : 0,49 a 0,51 releves, 0,23 au plus ailleurs."""
    cible_onglet: Zone
    cible_ma_note: Zone
    """Son propre avatar, dans la rangee des notes : il ouvre l'editeur."""
    haut: Zone
    seuil_haut_blanc: float = 245.0
    """Le haut de l'editeur est blanc (254) ; assombri sous une feuille (88 a 89)."""
    haut_assombri: tuple[float, float] = (60.0, 120.0)
    croix: Zone
    part_croix: float = 0.12
    """La croix de l'editeur : 0,23 releve ; 0 sur les messages."""
    bouton_partager: Zone
    ecart_bleu_partager: float = 50.0
    """Bleu moins rouge du bouton « Share » : 87 pale, 155 vif, 0 ailleurs."""
    rouge_partager_actif_max: float = 125.0
    """Le rouge du bouton : 164 pale (note vide), 89 vif (note prete)."""
    cible_partager: Zone
    cible_musique: Zone
    cible_croix: Zone
    champ_musique: Zone
    champ_musique_clair: tuple[float, float] = (225.0, 248.0)
    """La pilule grise « Search music » (238) ; assombrie sous le choix de l'extrait (88)."""
    colonne_signets: Zone
    hauteur_signet: tuple[int, int] = (30, 50)
    part_signet: tuple[float, float] = (0.2, 0.45)
    """Un signet de ligne : 39 px de haut, 0,31 de pixels sombres en moyenne."""
    x_pochettes: tuple[int, int] = (40, 112)
    demi_pochette: int = 30
    """La moitie de la hauteur ou toucher une pochette, autour du centre de sa ligne."""
    lecteur: Zone
    seuil_lecteur_sombre: float = 80.0
    """Le mini-lecteur : moyenne 40 ; la liste blanche au meme endroit, 230 et plus."""
    vignette_lecteur: Zone
    """La pochette du mini-lecteur : elle change avec l'extrait joue."""
    cible_fleche: Zone
    fond_feuille_extrait: Zone
    seuil_feuille_blanche: float = 240.0
    bouton_termine: Zone
    part_bleu_termine: float = 0.06
    """Le texte bleu de « Done » : 0,15 releve, 0 sur les autres ecrans de la note."""
    cible_termine: Zone
    bouton_abandon: Zone
    part_rouge_abandon: float = 0.08
    """Le texte rouge de « Discard » : 0,20 releve."""
    carte_abandon: tuple[Zone, ...]
    seuil_carte_claire: float = 190.0
    """La carte claire de la question (214 a 224) : un reel rose passait sinon (97 a 127)."""
    texte_garder: Zone
    part_texte_garder: tuple[float, float] = (0.05, 0.40)
    """Le texte sombre de « Keep editing » : 0,18 releve ; 0,67 et plus sur un reel."""
    cible_abandon: Zone

    def cible_pochette(self, centre: int) -> Zone:
        """La pochette de la ligne centree en `centre` : la ou toucher pour l'ecouter."""
        x0, x1 = self.x_pochettes
        return Zone(x0, centre - self.demi_pochette, x1, centre + self.demi_pochette)


CATALOGUE_MESSAGES_750X1334 = CatalogueMessages(
    fonds_barre=(Zone(130, 1250, 170, 1320), Zone(580, 1250, 620, 1320)),
    icone_messages=Zone(352, 1262, 398, 1306),
    cible_onglet=Zone(352, 1262, 398, 1306),
    cible_ma_note=Zone(66, 380, 150, 462),
    haut=Zone(150, 45, 600, 125),
    croix=Zone(40, 65, 80, 105),
    bouton_partager=Zone(590, 1245, 705, 1295),
    cible_partager=Zone(600, 1252, 692, 1288),
    cible_musique=Zone(252, 742, 290, 780),
    cible_croix=Zone(40, 66, 80, 106),
    champ_musique=Zone(40, 230, 700, 285),
    colonne_signets=Zone(676, 560, 714, 1200),
    lecteur=Zone(40, 1215, 700, 1305),
    vignette_lecteur=Zone(50, 1232, 110, 1292),
    cible_fleche=Zone(652, 1242, 698, 1284),
    fond_feuille_extrait=Zone(150, 840, 600, 880),
    bouton_termine=Zone(630, 775, 715, 815),
    cible_termine=Zone(640, 780, 710, 812),
    bouton_abandon=Zone(300, 680, 450, 706),
    carte_abandon=(Zone(100, 600, 650, 640), Zone(100, 725, 650, 760)),
    texte_garder=Zone(285, 780, 465, 815),
    cible_abandon=Zone(300, 676, 450, 712),
)
"""Releve sur le telephone 1953 le 2026-11-16 : iPhone SE, Instagram sous iOS 26.1."""


@dataclass(frozen=True)
class EcranMessages:
    """Ce que la capture dit des messages et de la note."""

    est_messages: bool
    est_editeur_note: bool
    partage_actif: bool
    """L'editeur montre une note prete : « Share » bleu vif."""
    est_selecteur_musique: bool
    lignes_musique: tuple[int, ...]
    """Le centre vertical de chaque ligne de musique reconnue a son signet, de haut en bas."""
    lecteur_present: bool
    vignette_lecteur: tuple[float, ...] | None
    """La pochette du mini-lecteur en seize moyennes de gris, pour voir qu'elle change."""
    est_choix_extrait: bool
    est_abandon: bool

    @property
    def dans_la_note(self) -> bool:
        """Un ecran de la note, d'ou la croix ramene vers les messages."""
        return (
            self.est_editeur_note
            or self.est_selecteur_musique
            or self.est_choix_extrait
            or self.est_abandon
        )


def ecart_vignettes(avant: tuple[float, ...], apres: tuple[float, ...]) -> float:
    """L'ecart moyen, en niveaux de gris, entre deux pochettes du mini-lecteur."""
    return float(np.mean(np.abs(np.asarray(avant) - np.asarray(apres))))


def lire_ecran_messages(
    capture: Capture, catalogue: CatalogueMessages = CATALOGUE_MESSAGES_750X1334
) -> EcranMessages:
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

    def couleurs(zone: Zone) -> np.ndarray:
        return rvb[zone.y0 : zone.y1, zone.x0 : zone.x1]

    def part_sombre(zone: Zone) -> float:
        return float((tranche(zone) < 100).mean())

    def moyenne(zone: Zone) -> float:
        return float(tranche(zone).mean())

    barre_claire = all(
        moyenne(zone) >= catalogue.seuil_barre_claire for zone in catalogue.fonds_barre
    )
    avion_plein = part_sombre(catalogue.icone_messages) >= catalogue.part_messages
    est_messages = barre_claire and avion_plein

    haut = moyenne(catalogue.haut)
    bas, hauts = catalogue.haut_assombri
    assombri = bas <= haut <= hauts
    partager = couleurs(catalogue.bouton_partager)
    rouge = float(partager[..., 0].mean())
    bouton_bleu = float(partager[..., 2].mean()) - rouge >= catalogue.ecart_bleu_partager
    est_editeur = (
        haut >= catalogue.seuil_haut_blanc
        and part_sombre(catalogue.croix) >= catalogue.part_croix
        and bouton_bleu
    )

    champ = moyenne(catalogue.champ_musique)
    clair_min, clair_max = catalogue.champ_musique_clair
    est_selecteur = assombri and clair_min <= champ <= clair_max
    lecteur = est_selecteur and moyenne(catalogue.lecteur) < catalogue.seuil_lecteur_sombre

    def vignette() -> tuple[float, ...]:
        zone = catalogue.vignette_lecteur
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

    def lignes() -> tuple[int, ...]:
        colonne = catalogue.colonne_signets
        profil = (tranche(colonne) < 100).mean(axis=1)
        haut_min, haut_max = catalogue.hauteur_signet
        part_min, part_max = catalogue.part_signet
        centres: list[int] = []
        debut: int | None = None
        for rang, valeur in enumerate([*profil, 0.0]):
            if valeur > 0.05 and debut is None:
                debut = rang
            elif valeur <= 0.05 and debut is not None:
                hauteur = rang - debut
                part = float(profil[debut:rang].mean())
                if haut_min <= hauteur <= haut_max and part_min <= part <= part_max:
                    centres.append(colonne.y0 + (debut + rang) // 2)
                debut = None
        return tuple(centres)

    feuille_extrait = (
        assombri
        and champ <= hauts
        and moyenne(catalogue.fond_feuille_extrait) >= catalogue.seuil_feuille_blanche
    )
    termine = couleurs(catalogue.bouton_termine)
    bleu_termine = float(((termine[..., 2] > 180) & (termine[..., 0] < 130)).mean())
    abandon = couleurs(catalogue.bouton_abandon)
    rouge_abandon = float(((abandon[..., 0] > 180) & (abandon[..., 1] < 90)).mean())
    garder_min, garder_max = catalogue.part_texte_garder
    question = (
        all(moyenne(z) >= catalogue.seuil_carte_claire for z in catalogue.carte_abandon)
        and garder_min <= part_sombre(catalogue.texte_garder) <= garder_max
        and rouge_abandon >= catalogue.part_rouge_abandon
    )
    return EcranMessages(
        est_messages=est_messages,
        est_editeur_note=est_editeur,
        partage_actif=est_editeur and rouge <= catalogue.rouge_partager_actif_max,
        est_selecteur_musique=est_selecteur,
        lignes_musique=lignes() if est_selecteur else (),
        lecteur_present=lecteur,
        vignette_lecteur=vignette() if lecteur else None,
        est_choix_extrait=feuille_extrait and bleu_termine >= catalogue.part_bleu_termine,
        est_abandon=not est_messages and question,
    )
