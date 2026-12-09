"""Une plateforme qui n'envoie rien : la preuve que le haut de la pile est portable.

`AppareilRejeu` remplit tout le contrat d'`Appareil` sans reseau. Il prend les
capacites et le modele de cout de la plateforme qu'on veut imiter, sert des
captures enregistrees en boucle, verifie chaque primitive comme le ferait un
adaptateur reel, decompte le forfait du jour et retient tout ce qu'on lui a
demande. On teste ainsi les actions, la perception et les pilotes sous le profil
d'iRemotech puis sous celui d'ALI, sans telephone et sans depense.
"""

from __future__ import annotations

import math
import time
from collections.abc import Callable, Sequence
from pathlib import Path

from insta_sender.transport.appareil import Plateforme
from insta_sender.transport.capacites import CapacitesAppareil
from insta_sender.transport.consommation import (
    Consommation,
    ConsommationAgence,
    ModeleCout,
    Poste,
)
from insta_sender.transport.erreurs import AppareilInconnu, DiffusionCoupee
from insta_sender.transport.modeles import (
    Accuse,
    Capture,
    Controle,
    DescriptionAppareil,
    EtatAppareil,
    MediaEnvoye,
    MediaSurAppareil,
    Primitive,
)


class FluxRejeu:
    """Un flux qui rend la capture courante comme derniere trame."""

    def __init__(self, appareil: AppareilRejeu) -> None:
        self._appareil = appareil
        self._ouvert_le: float | None = None
        self._trames = 0
        self._coupe = False

    def ouvrir(self) -> None:
        """Note l'heure d'ouverture, pour decompter les minutes de flux."""
        if self._ouvert_le is None:
            self._ouvert_le = self._appareil.horloge()
            self._coupe = False

    def couper(self) -> None:
        """Simule un flux tombe sans retour, comme un WebSocket qui ne se reconnecte pas."""
        self._coupe = True

    def fermer(self) -> None:
        """Decompte les minutes entamees, comme ALI le fait minute par minute."""
        if self._ouvert_le is None:
            return
        minutes = math.ceil((self._appareil.horloge() - self._ouvert_le) / 60.0)
        self._appareil.debiter(Poste.MINUTE_FLUX, max(1, minutes))
        self._ouvert_le = None

    def derniere_trame(self) -> Capture | None:
        """La capture courante, None si le flux est ferme, `DiffusionCoupee` s'il est coupe."""
        if self._ouvert_le is None:
            return None
        if self._coupe:
            raise DiffusionCoupee(f"flux de {self._appareil.identifiant} coupe")
        self._trames += 1
        self._appareil.debiter(Poste.TRAME)
        return self._appareil.image_courante()

    @property
    def trames_recues(self) -> int:
        """Les trames rendues depuis la creation."""
        return self._trames


class CanalRejeu:
    """Un canal temps reel qui retient les positions recues."""

    def __init__(self, cadence_max_hz: int) -> None:
        self._cadence = cadence_max_hz
        self.positions: list[tuple[int, int, bool]] = []

    @property
    def cadence_max_hz(self) -> int:
        """La cadence declaree par les capacites."""
        return self._cadence

    def deplacer(self, x: int, y: int, appuye: bool) -> None:
        """Retient la position. Ce que coute une trame de controle est [a sonder]."""
        self.positions.append((x, y, appuye))


class AppareilRejeu:
    """Un appareil sans telephone, aux capacites et aux couts de son choix."""

    def __init__(
        self,
        identifiant: str,
        capacites: CapacitesAppareil,
        modele_cout: ModeleCout,
        images: Sequence[bytes] = (),
        horloge: Callable[[], float] = time.monotonic,
        peintre: Callable[[AppareilRejeu], bytes] | None = None,
    ) -> None:
        self._identifiant = identifiant
        self._capacites = capacites
        self.modele_cout = modele_cout
        self.images = list(images)
        self.horloge = horloge
        self.peintre = peintre
        """Dessine l'ecran quand aucune capture n'est enregistree : la demonstration."""
        self.etiquette: str | None = None
        self.primitives: list[Primitive] = []
        self.medias: list[MediaEnvoye] = []
        self._consommation = Consommation()
        self._image = 0
        self._flux = FluxRejeu(self) if capacites.flux_ips > 0 else None
        self.canal = CanalRejeu(capacites.pointeur_hz) if capacites.pointeur_hz > 0 else None

    @property
    def identifiant(self) -> str:
        """L'identifiant donne a la creation."""
        return self._identifiant

    @property
    def capacites(self) -> CapacitesAppareil:
        """Les capacites de la plateforme imitee."""
        return self._capacites

    def debiter(self, poste: Poste, quantite: float = 1.0) -> None:
        """Decompte une operation sur le forfait du jour."""
        self._consommation.ajouter(self.modele_cout.charge(poste, quantite))

    def image_courante(self) -> Capture:
        """La capture enregistree suivante, ou une image vide aux bonnes dimensions."""
        donnees = b""
        if self.images:
            donnees = self.images[self._image % len(self.images)]
            self._image += 1
        elif self.peintre is not None:
            donnees = self.peintre(self)
        return Capture(
            donnees, self._capacites.largeur, self._capacites.hauteur, self.horloge()
        )

    def etat(self) -> EtatAppareil:
        """Toujours en ligne ; tenu par nous entre `ouvrir` et `fermer`."""
        controle = Controle.NOUS if self.etiquette is not None else Controle.LIBRE
        return EtatAppareil(en_ligne=True, diffuse=True, controle=controle)

    def ouvrir(self, etiquette: str) -> None:
        """Prend l'appareil sous cette etiquette."""
        self.etiquette = etiquette

    def fermer(self) -> None:
        """Ferme le flux s'il est ouvert et rend l'appareil."""
        if self._flux is not None:
            self._flux.fermer()
        self.etiquette = None

    def capture(self) -> Capture:
        """Une capture, decomptee comme telle."""
        self.debiter(Poste.CAPTURE)
        return self.image_courante()

    def executer(self, primitive: Primitive) -> Accuse:
        """Verifie, retient et decompte la primitive ; ne pretend rien sur l'ecran."""
        self._capacites.verifier(primitive)
        self.primitives.append(primitive)
        self.debiter(Poste.ACTION)
        return Accuse(primitive, confirme=True, effet_observe=None)

    def envoyer_media(self, chemin: Path) -> MediaEnvoye:
        """Retient le fichier sans le copier, et decompte l'envoi."""
        octets = chemin.stat().st_size
        self.debiter(Poste.ENVOI)
        self.debiter(Poste.MEGAOCTET_ENVOYE, octets / 1_000_000)
        media = MediaEnvoye(f"rejeu-{len(self.medias) + 1}", chemin.name, octets)
        self.medias.append(media)
        return media

    def retirer_media(self, reference: str) -> None:
        """Oublie le fichier ; sans effet s'il n'y est plus."""
        self.debiter(Poste.REQUETE)
        self.medias = [m for m in self.medias if m.reference != reference]

    def lister_medias(self) -> list[MediaSurAppareil]:
        """Les fichiers retenus, du plus recent au plus ancien."""
        return [MediaSurAppareil(m.reference, "delivered") for m in reversed(self.medias)]

    def flux(self) -> FluxRejeu | None:
        """Le flux, si les capacites en declarent un."""
        return self._flux

    def pointeur_temps_reel(self) -> CanalRejeu | None:
        """Le canal, si les capacites en declarent un."""
        return self.canal

    def consommation(self) -> Consommation:
        """Ce qui a ete decompte depuis la creation."""
        return self._consommation

    def consommation_agence(self) -> ConsommationAgence | None:
        """Le rejeu n'a pas d'agence : None."""
        return None


class PlateformeRejeu:
    """Un inventaire d'appareils de rejeu partageant capacites et couts."""

    nom = "rejeu"

    def __init__(self, appareils: Sequence[AppareilRejeu], modele_cout: ModeleCout) -> None:
        self._appareils = {appareil.identifiant: appareil for appareil in appareils}
        self._modele_cout = modele_cout

    @property
    def modele_cout(self) -> ModeleCout:
        """Le modele de cout de la plateforme imitee."""
        return self._modele_cout

    def lister_appareils(self) -> list[DescriptionAppareil]:
        """Les appareils, tries par identifiant."""
        return [
            DescriptionAppareil(identifiant, identifiant, self.nom, appareil.etat())
            for identifiant, appareil in sorted(self._appareils.items())
        ]

    def appareil(self, identifiant: str) -> AppareilRejeu:
        """L'appareil de ce nom, ou `AppareilInconnu`."""
        try:
            return self._appareils[identifiant]
        except KeyError:
            raise AppareilInconnu(f"aucun appareil {identifiant!r}") from None

    def suivi_instagram(self) -> None:
        """Le rejeu ne suit aucun compte Instagram."""
        return

    def fermer(self) -> None:
        """Rien a rendre : le rejeu ne tient aucune connexion."""


def plateforme_rejeu(
    capacites: CapacitesAppareil,
    modele_cout: ModeleCout,
    nombre: int = 1,
    images: Sequence[bytes] = (),
    dessin: bool = False,
) -> PlateformeRejeu:
    """Une plateforme de `nombre` appareils identiques, nommes `rejeu-01`, `rejeu-02`...

    `dessin` leur fait peindre un ecran synthetique, pour la page de demonstration.
    """
    peintre = peindre_ecran if dessin else None
    appareils = [
        AppareilRejeu(f"rejeu-{i:02d}", capacites, modele_cout, images, peintre=peintre)
        for i in range(1, nombre + 1)
    ]
    return PlateformeRejeu(appareils, modele_cout)


def peindre_ecran(appareil: AppareilRejeu) -> bytes:
    """Un ecran synthetique en JPEG : l'heure, les dernieres primitives, le dernier tap.

    Sert a voir le flux et le controle du site bouger sans telephone. Rend des
    octets vides si Pillow, de l'extra `appareil`, n'est pas installe.
    """
    try:
        from io import BytesIO

        from PIL import Image, ImageDraw
    except ImportError:
        return b""
    largeur, hauteur = appareil.capacites.largeur, appareil.capacites.hauteur
    image = Image.new("RGB", (largeur, hauteur), (24, 29, 38))
    dessin = ImageDraw.Draw(image)
    pas = max(40, largeur // 8)
    for x in range(0, largeur, pas):
        dessin.line([(x, 0), (x, hauteur)], fill=(36, 43, 56))
    for y in range(0, hauteur, pas):
        dessin.line([(0, y), (largeur, y)], fill=(36, 43, 56))
    dessin.text((24, 24), f"rejeu {appareil.identifiant}", fill=(229, 233, 240))
    dessin.text((24, 48), time.strftime("%H:%M:%S"), fill=(152, 162, 179))
    for rang, primitive in enumerate(reversed(appareil.primitives[-8:])):
        dessin.text((24, 96 + 22 * rang), repr(primitive)[:70], fill=(141, 179, 245))
    for primitive in reversed(appareil.primitives):
        point = getattr(primitive, "x", None), getattr(primitive, "y", None)
        if point[0] is not None and point[1] is not None:
            x, y = int(point[0]), int(point[1])
            dessin.ellipse(
                [(x - 19, y - 19), (x + 19, y + 19)], outline=(240, 179, 92), width=4
            )
            break
    sortie = BytesIO()
    image.save(sortie, format="JPEG", quality=70)
    return sortie.getvalue()


def depuis_options(
    imiter: str = "iremotech", appareils: int = 1, dessin: bool = False
) -> Plateforme:
    """Le point d'entree de la fabrique : un rejeu au profil d'une plateforme reelle."""
    from insta_sender.transport import profils

    profils_connus = {
        "iremotech": (profils.CAPACITES_IREMOTECH, profils.MODELE_COUT_IREMOTECH),
        "aliremote": (profils.CAPACITES_ALIREMOTE, profils.MODELE_COUT_ALIREMOTE),
    }
    if imiter not in profils_connus:
        raise ValueError(f"profil inconnu {imiter!r}, attendu {sorted(profils_connus)}")
    capacites, cout = profils_connus[imiter]
    return plateforme_rejeu(capacites, cout, appareils, dessin=dessin)
