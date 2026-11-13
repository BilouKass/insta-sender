"""La main d'un compte : ou tombent ses taps, comment partent ses balayages.

Deux etages, comme le prevoit `conception/gestes.md` (section 3) :

- **le style du compte**, tire une fois depuis sa graine : le doigt, le biais
  personnel du tap, sa precision, le couloir, le depart, la longueur et l'angle de
  ses balayages. Deux comptes n'ont jamais le meme ; un compte ne change pas de style.
- **chaque geste**, tire autour de ce style : la gaussienne de Bi et Zhai pour un tap,
  un processus AR(1) pour un balayage, parce que deux gestes successifs se
  ressemblent plus que deux gestes eloignes.

Les valeurs viennent de `regles/gestes_humains.yaml`, avec leurs sources. Le hasard
passe par `Aleatoire`, derive de la graine du compte (`derive("geste")`), si bien
que la meme graine rejoue les memes gestes.

Ce qu'un tirage ne fait jamais : sortir de sa cible, toucher une zone interdite
(le bouton AssistiveTouch, les « Follow »), repeter une primitive des derniers
gestes. Un tirage refuse est recommence ; au-dela de `tap.tirages_max`, un repli :
le centre de la cible pour un tap, le trait du style ramene dans la zone pour un
balayage. Le repli passe les memes controles ; s'il echoue aussi, `GesteImpossible`,
et aucun geste ne part.
"""

from __future__ import annotations

import math
from collections import deque
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np

from insta_sender.comportement.aleatoire import Aleatoire, graine_session
from insta_sender.geste.configuration_humaine import ConfigGestesHumains, Doigt
from insta_sender.transport.modeles import Balayage, Tap

Cadre = tuple[int, int, int, int]
"""Un rectangle en pixels de capture, `x0, y0, x1, y1`, bornes hautes exclues."""

_PAS_REPLI_PX = 3
"""Le pas des decalages essayes pour placer le trait de repli."""
_PORTEE_REPLI_PX = 60
"""Le plus grand decalage essaye, de chaque cote, en pixels."""
_DECALAGES_REPLI: tuple[tuple[int, int], ...] = tuple(
    sorted(
        (
            (dx, dy)
            for dx in range(-_PORTEE_REPLI_PX, _PORTEE_REPLI_PX + 1, _PAS_REPLI_PX)
            for dy in range(-_PORTEE_REPLI_PX, _PORTEE_REPLI_PX + 1, _PAS_REPLI_PX)
        ),
        key=lambda d: (abs(d[0]) + abs(d[1]), d),
    )
)
"""Les decalages du trait de repli, du plus proche au plus lointain."""


class GesteImpossible(Exception):
    """Aucun geste sur : la cible ou la zone ne laisse aucune place hors des interdits."""


@dataclass(frozen=True)
class StyleMoteur:
    """Ce qui est propre a un compte, tire une fois depuis sa graine."""

    doigt: Doigt
    biais_mm: tuple[float, float]
    """Le decalage moyen de ses taps par rapport au point vise, en mm."""
    precision: float
    """Le multiplicateur de la dispersion de ses taps ; 1 pour la moyenne."""
    depart_x: float
    """Le couloir de ses balayages, en fraction de la largeur."""
    depart_y: float
    """La hauteur de depart de ses balayages, en fraction de la hauteur."""
    longueur_mm: float
    angle_degres: float
    """L'inclinaison de ses balayages, vers le cote de sa main."""

    def vers_dict(self) -> dict[str, Any]:
        """Forme JSON, pour l'etat du compte : le style est persiste, jamais recalcule."""
        return {
            "doigt": self.doigt,
            "biais_mm": list(self.biais_mm),
            "precision": self.precision,
            "depart_x": self.depart_x,
            "depart_y": self.depart_y,
            "longueur_mm": self.longueur_mm,
            "angle_degres": self.angle_degres,
        }

    @classmethod
    def depuis_dict(cls, donnees: dict[str, Any]) -> StyleMoteur:
        """Relit la forme JSON."""
        biais = donnees["biais_mm"]
        return cls(
            doigt=donnees["doigt"],
            biais_mm=(float(biais[0]), float(biais[1])),
            precision=float(donnees["precision"]),
            depart_x=float(donnees["depart_x"]),
            depart_y=float(donnees["depart_y"]),
            longueur_mm=float(donnees["longueur_mm"]),
            angle_degres=float(donnees["angle_degres"]),
        )


def style_depuis_graine(config: ConfigGestesHumains, graine: int) -> StyleMoteur:
    """Le style d'un compte, depuis sa graine permanente : sa main, d'une session a
    l'autre et d'un jour a l'autre. Deux comptes, deux graines, deux mains."""
    return tirer_style(config, Aleatoire(graine).derive("geste:style"))


def alea_de_session(graine: int, jour_iso: str, index_session: int) -> Aleatoire:
    """Le hasard des gestes d'une session : autour du meme style, jamais les memes traits.

    Il derive de la graine de la session, reconstructible depuis l'etat du compte, si
    bien qu'une session se rejoue a l'identique et que deux sessions ne se repetent
    pas.
    """
    return Aleatoire(graine_session(graine, jour_iso, index_session)).derive("geste")


def tirer_style(config: ConfigGestesHumains, alea: Aleatoire) -> StyleMoteur:
    """Le style d'un compte, dans les intervalles du fichier."""
    doigts = list(config.doigts)
    doigt = alea.choisir(doigts, [config.doigts[d] for d in doigts])
    balayage = config.balayage
    biais = alea.generateur.normal(0.0, config.tap.biais_personnel_mm, size=2)
    precision = math.exp(alea.generateur.normal(0.0, config.tap.precision_personnelle_log))
    couloir, angle = balayage.depart_x[doigt], balayage.angle_degres[doigt]
    return StyleMoteur(
        doigt=doigt,
        biais_mm=(float(biais[0]), float(biais[1])),
        precision=float(precision),
        depart_x=alea.uniforme(couloir.min, couloir.max),
        depart_y=alea.uniforme(balayage.depart_y.min, balayage.depart_y.max),
        longueur_mm=alea.uniforme(balayage.longueur_mm.min, balayage.longueur_mm.max),
        angle_degres=alea.uniforme(angle.min, angle.max),
    )


def _dans(cadre: Cadre, x: int, y: int) -> bool:
    x0, y0, x1, y1 = cadre
    return x0 <= x < x1 and y0 <= y < y1


class MainHumaine:
    """Tire les gestes d'un compte autour de son style, sur un ecran donne."""

    def __init__(
        self,
        config: ConfigGestesHumains,
        style: StyleMoteur,
        alea: Aleatoire,
        largeur: int,
        hauteur: int,
        px_par_mm: float,
    ) -> None:
        self.config = config
        self.style = style
        self._generateur = alea.generateur
        self._largeur = largeur
        self._hauteur = hauteur
        self._px_par_mm = px_par_mm
        self._derive_mm = (0.0, 0.0)
        """Le deplacement de la prise dans la session en cours, nul avant la premiere."""
        self._etat_balayage: np.ndarray | None = None
        """Les ecarts du dernier balayage au style : x, y (mm), longueur relative, angle."""
        self._recents: deque[Tap | Balayage] = deque(maxlen=config.anti_rejeu.fenetre)

    def nouvelle_session(self) -> None:
        """Une autre session : la prise se replace un peu autrement."""
        derive = self._generateur.normal(0.0, self.config.tap.derive_session_mm, size=2)
        self._derive_mm = (float(derive[0]), float(derive[1]))

    # -- tap ---------------------------------------------------------------------

    def taper(
        self,
        cible: Cadre,
        interdites: Sequence[Cadre] = (),
        diametre_mm: float | None = None,
    ) -> Tap:
        """Un tap vise au centre de `cible`, tombe ou la main le met, dans la cible.

        `diametre_mm` regle la dispersion (Bi et Zhai) ; par defaut le petit cote de
        la cible.
        """
        x0, y0, x1, y1 = cible
        px = self._px_par_mm
        diametre = diametre_mm if diametre_mm is not None else min(x1 - x0, y1 - y0) / px
        dispersion = self.config.tap.dispersion[self.config.doigt_du_tap(self.style.doigt)]
        sigma_x, sigma_y = dispersion.ecarts_types_mm(diametre)
        etalement = self.style.precision * px
        centre_x, centre_y = (x0 + x1 - 1) / 2, (y0 + y1 - 1) / 2
        moyenne_x = centre_x + (self.style.biais_mm[0] + self._derive_mm[0]) * px
        moyenne_y = centre_y + (self.style.biais_mm[1] + self._derive_mm[1]) * px
        for _ in range(self.config.tap.tirages_max):
            x = round(self._generateur.normal(moyenne_x, sigma_x * etalement))
            y = round(self._generateur.normal(moyenne_y, sigma_y * etalement))
            tap = Tap(x, y)
            if (
                _dans(cible, x, y)
                and not any(_dans(zone, x, y) for zone in interdites)
                and tap not in self._recents
            ):
                self._recents.append(tap)
                return tap
        repli = Tap(round(centre_x), round(centre_y))
        if not _dans(cible, repli.x, repli.y) or any(
            _dans(zone, repli.x, repli.y) for zone in interdites
        ):
            raise GesteImpossible(f"aucun tap sur dans la cible {cible}")
        self._recents.append(repli)
        return repli

    # -- balayage ----------------------------------------------------------------

    def balayer_vers_le_haut(
        self,
        vitesse: str | None = None,
        zone: Cadre | None = None,
        interdites: Sequence[Cadre] = (),
    ) -> Balayage:
        """Le passage au contenu suivant : un trait vers le haut, incline vers la main.

        `vitesse` est la categorie que le moteur a tiree pour ce geste : la duree du
        balayage etant fixe chez ALI, elle en regle la longueur. Une categorie
        inconnue vaut `moyen`.
        """
        return self._balayer(vitesse, zone, interdites, inverse=False)

    def balayer_vers_le_bas(
        self,
        vitesse: str | None = None,
        zone: Cadre | None = None,
        interdites: Sequence[Cadre] = (),
    ) -> Balayage:
        """Le retour au contenu precedent : le trait du compte, parcouru a l'envers.

        Le pouce repasse sur son propre arc, du haut vers son couloir de depart.
        """
        return self._balayer(vitesse, zone, interdites, inverse=True)

    def balayer_vers_la_gauche(self, zone: Cadre, interdites: Sequence[Cadre] = ()) -> Balayage:
        """La diapositive suivante d'un carrousel : un trait de droite a gauche dans `zone`.

        HYPOTHESE (chantier F, 2026-11-13), faute de releve : le depart dans le quart
        droit de la zone, a mi-hauteur, disperse comme un depart de balayage vertical ;
        la longueur du compte, bornee a 70 % de la largeur ; une legere pente tiree
        comme l'angle d'un balayage. Aucun geste sur : `GesteImpossible`.
        """
        x0, y0, x1, y1 = zone
        px = self._px_par_mm
        reglage = self.config.balayage
        bornes = reglage.borne_longueur_mm
        variation = reglage.variation
        for _ in range(self.config.tap.tirages_max):
            ecart = self._generateur.normal(0.0, 1.0, size=4)
            depart_x = x0 + 0.78 * (x1 - x0) + ecart[0] * variation.depart_x_mm * px
            depart_y = (y0 + y1) / 2 + ecart[1] * variation.depart_y_mm * px
            longueur_mm = self.style.longueur_mm * (1 + ecart[2] * variation.longueur_relative)
            longueur = min(min(max(longueur_mm, bornes.min), bornes.max) * px, 0.7 * (x1 - x0))
            pente = math.radians(ecart[3] * variation.angle_degres)
            balayage = Balayage(
                round(depart_x),
                round(depart_y),
                round(depart_x - longueur * math.cos(pente)),
                round(depart_y + longueur * math.sin(pente)),
            )
            if self._admissible(balayage, zone, interdites):
                self._recents.append(balayage)
                return balayage
        raise GesteImpossible(f"aucun balayage horizontal sur dans la zone {zone}")

    def _balayer(
        self,
        vitesse: str | None,
        zone: Cadre | None,
        interdites: Sequence[Cadre],
        inverse: bool,
    ) -> Balayage:
        zone = zone or (0, 0, self._largeur, self._hauteur)
        reglage = self.config.balayage
        ecarts_types = np.array(
            [
                reglage.variation.depart_x_mm,
                reglage.variation.depart_y_mm,
                reglage.variation.longueur_relative,
                reglage.variation.angle_degres,
            ]
        )
        rho = reglage.autocorrelation
        multiplicateurs: dict[str, float] = {
            str(nom): valeur for nom, valeur in reglage.vitesse_longueur.items()
        }
        multiplicateur = multiplicateurs.get(vitesse or "moyen", 1.0)
        precedent = self._etat_balayage
        for _ in range(self.config.tap.tirages_max):
            innovation = self._generateur.normal(0.0, 1.0, size=4) * ecarts_types
            if precedent is None:
                etat = innovation
            else:
                etat = rho * precedent + math.sqrt(1 - rho**2) * innovation
            balayage = self._tracer(etat, multiplicateur, inverse)
            if self._admissible(balayage, zone, interdites):
                self._etat_balayage = etat
                self._recents.append(balayage)
                return balayage
        trait = self._tracer(np.zeros(4), multiplicateur, inverse)
        repli = self._replier(trait, zone, interdites)
        self._recents.append(repli)
        return repli

    def _replier(self, trait: Balayage, zone: Cadre, interdites: Sequence[Cadre]) -> Balayage:
        """Le trait du style, ramene dans la zone, puis decale pas a pas jusqu'a passer
        les memes controles qu'un tirage : dans la zone, hors des zones interdites, pas
        rejoue. Le couloir d'un compte peut deborder d'une zone etroite (la liste des
        abonnements, essai du 2026-11-11) : le repli ne part jamais sans controle.
        """
        x0, y0, x1, y1 = zone
        xs, ys = (trait.x1, trait.x2), (trait.y1, trait.y2)
        if max(xs) - min(xs) >= x1 - x0 or max(ys) - min(ys) >= y1 - y0:
            raise GesteImpossible(f"aucun balayage ne tient dans la zone {zone}")
        rentre_x = max(0, x0 - min(xs)) - max(0, max(xs) - (x1 - 1))
        rentre_y = max(0, y0 - min(ys)) - max(0, max(ys) - (y1 - 1))
        for dx, dy in _DECALAGES_REPLI:
            ox, oy = rentre_x + dx, rentre_y + dy
            candidat = Balayage(trait.x1 + ox, trait.y1 + oy, trait.x2 + ox, trait.y2 + oy)
            if self._admissible(candidat, zone, interdites):
                return candidat
        raise GesteImpossible(f"aucun balayage sur dans la zone {zone}")

    def _tracer(self, etat: np.ndarray, multiplicateur: float, inverse: bool) -> Balayage:
        px = self._px_par_mm
        bornes = self.config.balayage.borne_longueur_mm
        x1 = self.style.depart_x * self._largeur + etat[0] * px
        y1 = self.style.depart_y * self._hauteur + etat[1] * px
        longueur_mm = self.style.longueur_mm * multiplicateur * (1 + etat[2])
        longueur = min(max(longueur_mm, bornes.min), bornes.max) * px
        angle = math.radians(self.style.angle_degres + etat[3])
        cote = -1.0 if self.style.doigt == "pouce_gauche" else 1.0
        x2 = x1 + cote * longueur * math.sin(angle)
        y2 = y1 - longueur * math.cos(angle)
        if inverse:
            return Balayage(round(x2), round(y2), round(x1), round(y1))
        return Balayage(round(x1), round(y1), round(x2), round(y2))

    def _admissible(self, balayage: Balayage, zone: Cadre, interdites: Sequence[Cadre]) -> bool:
        points = ((balayage.x1, balayage.y1), (balayage.x2, balayage.y2))
        return (
            all(_dans(zone, x, y) for x, y in points)
            and not any(_dans(z, x, y) for z in interdites for x, y in points)
            and balayage not in self._recents
        )

    # -- pauses ------------------------------------------------------------------

    def pause_stabilisation(self) -> float:
        """La pause entre un geste et la capture qui le verifie, en secondes."""
        reglage = self.config.pause_stabilisation
        tiree = math.exp(
            self._generateur.normal(math.log(reglage.mediane_s), reglage.ecart_type_log)
        )
        return min(max(tiree, reglage.min_s), reglage.max_s)
