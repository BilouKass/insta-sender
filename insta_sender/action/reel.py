"""L'executant reel des Reels : regarder, aimer et passer au suivant sur un vrai telephone.

Premiere tranche reelle (2026-11-11). Les actions du fichier de regles, sous le nom
meme que le moteur emet, jouees sur un `Appareil` et verifiees sur l'image par la
perception minimale de `perception/ecran_reels.py` ; toute autre action est refusee
en `ECHOUEE`. Un nom d'activite (`visionner_reel`, `defiler_reels`) n'arrive jamais
ici : le moteur n'emet que les actions de ses arbres. `tests/test_couverture_executant.py`
tient la liste de celles qui manquent encore.

- `charger_reel`, `regarder_reel`, `revisionner_reel`, `depasser_reprise_boucle` :
  laisser passer la duree prevue, sans toucher l'ecran.
- `scroller_reel_suivant` : capture, balayage du catalogue, capture ; faite si
  l'auteur a change.
- `aller_onglet_reels` : capture ; sans barre d'onglets (profil, reel plein ecran),
  echec sans geste, et le moteur coupe l'activite ; sinon tap sur l'onglet, meme
  s'il est deja actif, comme un humain ; faite si l'ecran est celui des Reels, relu
  une fois si l'onglet tarde, jamais retape.
- `aimer_contenu` : capture ; pas sur les Reels, la session s'arrete (on ne tape
  jamais a l'aveugle) ; colonne de droite introuvable (encart, feuille ouverte),
  echec sans geste ; coeur deja rouge, on ne tape pas, car un tap retirerait le
  like ; sinon tap sur le coeur, a la place ou la colonne l'a mis (une banniere le
  remonte de 96 px), capture, faite si le coeur est rouge.

Aucun geste ne part dans une zone interdite du catalogue, le bouton AssistiveTouch :
l'action echoue sans rien toucher.

Les erreurs de la plateforme se traduisent ainsi : quelqu'un a pris la main, le canal
est perdu ou le telephone hors ligne, la session s'interrompt ; une requete de geste
partie sans reponse fait relire l'ecran (post-condition vraie : faite, sinon effet
incertain, jamais un geste rejoue) ; toute autre erreur rend l'action `ECHOUEE`, avec
le code de l'erreur en raison.

La duree rendue est toujours le temps reellement ecoule, lu sur l'horloge injectee.
"""

from __future__ import annotations

import time
from collections.abc import Callable

import structlog

from insta_sender.action.executant import (
    DemandeAction,
    IssueAction,
    ResultatAction,
    SessionInterrompue,
)
from insta_sender.geste.humain import Cadre, MainHumaine
from insta_sender.perception.ecran_reels import (
    CATALOGUE_REELS_750X1334,
    CatalogueReels,
    EcranReels,
    Zone,
    a_change_de_reel,
    lire_ecran_reels,
)
from insta_sender.transport.appareil import Appareil
from insta_sender.transport.erreurs import (
    AppareilHorsLigne,
    CanalPerdu,
    ControleRepris,
    ErreurPlateforme,
    PlateformeInjoignable,
)
from insta_sender.transport.modeles import Balayage, Primitive, Tap

_journal = structlog.get_logger(sous_systeme="action.reel")

INTERRUPTIONS = (ControleRepris, CanalPerdu, AppareilHorsLigne)
"""Les erreurs apres lesquelles continuer la session n'a plus de sens."""

IssueEtRaison = tuple[IssueAction, str]
"""Ce qu'une action rend, avant que la duree mesuree s'y ajoute."""


def vitesse_du_detail(detail: str) -> str | None:
    """La categorie de vitesse que le moteur a mise dans le detail d'une demande.

    Le moteur ecrit `type_geste / categorie`, eventuellement precede de
    `passe i/n, ` : `swipe_vertical_haut / rapide` donne `rapide`.
    """
    dernier = detail.split(", ")[-1]
    if " / " not in dernier:
        return None
    return dernier.rsplit(" / ", 1)[1].strip() or None


def _cadre(zone: Zone) -> Cadre:
    return zone.x0, zone.y0, zone.x1, zone.y1


class ExecutantReel:
    """Un `Executant` qui joue les Reels sur un appareil et verifie chaque geste a l'image."""

    def __init__(
        self,
        appareil: Appareil,
        catalogue: CatalogueReels = CATALOGUE_REELS_750X1334,
        attendre: Callable[[float], None] = time.sleep,
        horloge: Callable[[], float] = time.monotonic,
        stabilisation_s: float = 0.5,
        main: MainHumaine | None = None,
    ) -> None:
        self._appareil = appareil
        self._catalogue = catalogue
        self._attendre = attendre
        self._horloge = horloge
        self._stabilisation_s = stabilisation_s
        """Pause entre un geste et la capture qui le verifie : l'animation se termine."""
        self._main = main
        """La main du compte : ou tombent ses taps, comment partent ses balayages, et ses
        pauses. Sans elle, chaque geste vise le point exact du catalogue."""
        self.dernier_geste: Primitive | None = None
        """La primitive jouee par la derniere action, pour le journal de l'appelant."""
        self._actions: dict[str, Callable[[DemandeAction], IssueEtRaison]] = {
            "charger_reel": self._regarder,
            "regarder_reel": self._regarder,
            "revisionner_reel": self._regarder,
            "depasser_reprise_boucle": self._regarder,
            "scroller_reel_suivant": self._defiler,
            "aimer_contenu": self._aimer,
            "aller_onglet_reels": self._aller_onglet_reels,
        }

    @property
    def actions_supportees(self) -> frozenset[str]:
        """Les actions du moteur que cet executant joue ; les autres rendent `ECHOUEE`."""
        return frozenset(self._actions)

    def executer(self, demande: DemandeAction) -> ResultatAction:
        """Joue l'action ; leve `SessionInterrompue` si la session doit s'arreter."""
        debut = self._horloge()
        action = self._actions.get(demande.nom)
        self.dernier_geste = None
        try:
            if action is None:
                issue, raison = IssueAction.ECHOUEE, "non supportee"
            else:
                issue, raison = action(demande)
        except SessionInterrompue as interruption:
            _journal.warning(
                "reel.action",
                nom=demande.nom,
                issue="interrompue",
                raison=str(interruption),
                duree_s=round(self._horloge() - debut, 3),
            )
            raise
        except INTERRUPTIONS as erreur:
            raison = f"{erreur.code} : {erreur.message}"
            _journal.warning(
                "reel.action",
                nom=demande.nom,
                issue="interrompue",
                raison=raison,
                duree_s=round(self._horloge() - debut, 3),
            )
            raise SessionInterrompue(raison) from erreur
        except ErreurPlateforme as erreur:
            issue, raison = IssueAction.ECHOUEE, erreur.code
        resultat = ResultatAction(issue, self._horloge() - debut, raison)
        _journal.info(
            "reel.action",
            nom=demande.nom,
            issue=resultat.issue.value,
            raison=resultat.raison,
            duree_s=round(resultat.duree_s, 3),
            geste=repr(self.dernier_geste) if self.dernier_geste is not None else None,
        )
        return resultat

    def attendre(self, secondes: float) -> float:
        """Laisse passer ce temps ; rend le temps mesure, pas le temps demande."""
        debut = self._horloge()
        self._attendre(secondes)
        return self._horloge() - debut

    # -- les actions -------------------------------------------------------------

    def _regarder(self, demande: DemandeAction) -> IssueEtRaison:
        self._attendre(demande.duree_prevue_s)
        return IssueAction.FAITE, ""

    def _defiler(self, demande: DemandeAction) -> IssueEtRaison:
        avant = self._lire_sur_les_reels()
        if self._main is None:
            x, y_depart, y_arrivee = self._catalogue.balayage
            balayage = Balayage(x, y_depart, x, y_arrivee)
        else:
            balayage = self._main.balayer_vers_le_haut(
                vitesse_du_detail(demande.detail),
                _cadre(self._catalogue.zone_balayage),
                self._interdites(),
            )

        def suivant(ecran: EcranReels) -> bool:
            return a_change_de_reel(avant, ecran, self._catalogue)

        return self._geste(balayage, suivant, "meme reel")

    def _aimer(self, demande: DemandeAction) -> IssueEtRaison:
        avant = self._lire_sur_les_reels()
        if avant.decalage is None:
            # Pas de colonne (encart, feuille ouverte) : on ne sait pas ou est le coeur.
            return IssueAction.ECHOUEE, "coeur introuvable"
        if avant.coeur_aime:
            # Taper sur un coeur rouge retirerait le like : on ne touche a rien.
            return IssueAction.ECHOUEE, "deja aime"

        def aime(ecran: EcranReels) -> bool:
            return ecran.coeur_aime

        if self._main is None:
            tap = Tap(*self._catalogue.point_coeur_a(avant.decalage))
        else:
            cible = self._catalogue.cible_coeur.decaler(avant.decalage)
            tap = self._main.taper(_cadre(cible), self._interdites())
        return self._geste(tap, aime, "coeur toujours vide")

    def _aller_onglet_reels(self, demande: DemandeAction) -> IssueEtRaison:
        if not self._lire().barre_presente:
            # Taper ici toucherait une vignette ou la video : on ne touche a rien.
            return IssueAction.ECHOUEE, "pas de barre d'onglets"

        def sur_les_reels(ecran: EcranReels) -> bool:
            return ecran.est_reels and ecran.barre_presente

        if self._main is None:
            tap = Tap(*self._catalogue.point_onglet_reels)
        else:
            cible = _cadre(self._catalogue.cible_onglet_reels)
            tap = self._main.taper(cible, self._interdites())
        return self._geste(tap, sur_les_reels, "pas arrive sur les Reels", relire=True)

    # -- outils ------------------------------------------------------------------

    def _geste(
        self,
        primitive: Primitive,
        verifier: Callable[[EcranReels], bool],
        raison_echec: str,
        relire: bool = False,
    ) -> IssueEtRaison:
        """Joue la primitive puis verifie la post-condition sur une nouvelle capture.

        `relire` laisse une seconde chance a un ecran lent a s'afficher : une autre
        pause, une autre capture, jamais un autre geste. Un geste qui toucherait une
        zone interdite (le bouton AssistiveTouch) ne part pas.
        """
        if self._interdit(primitive):
            return IssueAction.ECHOUEE, "geste dans une zone interdite"
        self.dernier_geste = primitive
        try:
            self._appareil.executer(primitive)
        except PlateformeInjoignable as erreur:
            if not erreur.effet_incertain:
                raise
            return self._trancher_le_doute(verifier)
        self._attendre(self._pause())
        if verifier(self._lire()):
            return IssueAction.FAITE, ""
        if relire:
            self._attendre(self._pause())
            if verifier(self._lire()):
                return IssueAction.FAITE, ""
        return IssueAction.ECHOUEE, raison_echec

    def _pause(self) -> float:
        """La pause avant de relire l'ecran : tiree par la main, sinon fixe."""
        if self._main is None:
            return self._stabilisation_s
        return self._main.pause_stabilisation()

    def _interdites(self) -> tuple[Cadre, ...]:
        return tuple(_cadre(zone) for zone in self._catalogue.zones_interdites)

    def _interdit(self, primitive: Primitive) -> bool:
        """Vrai si la primitive toucherait une zone interdite du catalogue."""
        if isinstance(primitive, Tap):
            points = [(primitive.x, primitive.y)]
        elif isinstance(primitive, Balayage):
            points = [(primitive.x1, primitive.y1), (primitive.x2, primitive.y2)]
        else:
            points = []
        return any(self._catalogue.interdit(x, y) for x, y in points)

    def _trancher_le_doute(self, verifier: Callable[[EcranReels], bool]) -> IssueEtRaison:
        """Le geste est parti sans reponse : l'ecran dit s'il a agi, sinon c'est incertain."""
        try:
            self._attendre(self._pause())
            ecran = lire_ecran_reels(self._appareil.capture(), self._catalogue)
        except (ErreurPlateforme, ValueError):
            return IssueAction.INCERTAINE, "geste sans reponse, ecran illisible"
        if verifier(ecran):
            return IssueAction.FAITE, "geste sans reponse, effet constate"
        return IssueAction.INCERTAINE, "geste sans reponse, effet non constate"

    def _lire(self) -> EcranReels:
        """Capture et lit l'ecran ; une capture que le catalogue ne lit pas arrete tout."""
        try:
            return lire_ecran_reels(self._appareil.capture(), self._catalogue)
        except ValueError as erreur:
            raise SessionInterrompue(f"capture illisible : {erreur}") from erreur

    def _lire_sur_les_reels(self) -> EcranReels:
        """L'ecran avant un geste ; s'il n'est pas celui des Reels, la session s'arrete."""
        ecran = self._lire()
        if not ecran.est_reels:
            raise SessionInterrompue("ecran inattendu : pas sur les Reels, aucun geste joue")
        return ecran
