"""La main d'un compte pour une session reelle.

Correlation forte a l'interieur d'un compte, decorrelation entre les comptes
(chantier du 2026-11-12) :

- le **style** (doigt, couloir, longueur, angle, biais, precision) est tire une
  fois depuis la graine du compte, puis persiste dans son etat. Un changement de
  `gestes_humains.yaml` ne change donc pas la main de toute la flotte le meme jour,
  comme pour le profil de comportement ;
- le **hasard de chaque geste** derive de la graine de la session (date, rang) :
  deux sessions du meme compte ont la meme main mais jamais les memes traits, et
  une session se rejoue a l'identique.
"""

from __future__ import annotations

from insta_sender.compte.etat import EtatCompte
from insta_sender.geste.configuration_humaine import ConfigGestesHumains
from insta_sender.geste.humain import (
    MainHumaine,
    StyleMoteur,
    alea_de_session,
    style_depuis_graine,
)


def main_de_session(
    etat: EtatCompte,
    config: ConfigGestesHumains,
    jour_iso: str,
    index_session: int,
    largeur: int,
    hauteur: int,
    px_par_mm: float,
) -> MainHumaine:
    """La main du compte pour cette session ; tire et persiste son style a la premiere.

    `etat` est modifie en place quand le style n'y est pas encore : a l'appelant de
    l'enregistrer au depot, avec le reste de l'etat, a la fin de la session.
    """
    if etat.style_geste is None:
        etat.style_geste = style_depuis_graine(config, etat.graine).vers_dict()
    main = MainHumaine(
        config,
        StyleMoteur.depuis_dict(etat.style_geste),
        alea_de_session(etat.graine, jour_iso, index_session),
        largeur,
        hauteur,
        px_par_mm,
    )
    main.nouvelle_session()
    return main
