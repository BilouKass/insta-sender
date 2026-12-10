"""La reduction d'une trajectoire, sous chaque profil de plateforme.

Proprietes plutot qu'exemples : quelle que soit la trajectoire, ce qu'on envoie
est jouable par l'appareil, le poser et la levee sont conserves, et ce qui s'est
perdu est dit.
"""

from __future__ import annotations

import itertools
import math

import pytest
from hypothesis import assume, given
from hypothesis import strategies as st

from insta_sender.geste.reduction import (
    Fidelite,
    reduire_rest,
    reduire_temps_reel,
)
from insta_sender.geste.trajectoire import Trajectoire, TypeGeste, vers_pixels
from insta_sender.transport.capacites import CapacitesAppareil
from insta_sender.transport.modeles import AppuiLong, Balayage, Chemin, Tap
from insta_sender.transport.profils import CAPACITES_ALIREMOTE, CAPACITES_IREMOTECH

PROFILS = [CAPACITES_IREMOTECH, CAPACITES_ALIREMOTE]


@st.composite
def balayages(draw: st.DrawFn) -> Trajectoire:
    # 250 points depassent les 200 du chemin d'iRemotech et forcent le sous-echantillonnage.
    n = draw(st.sampled_from([2, 3, 5, 12, 40, 250]))
    pas = draw(st.lists(st.floats(0.5, 40.0), min_size=n - 1, max_size=n - 1))
    instants = [0.0]
    for ecart in pas:
        instants.append(instants[-1] + ecart)
    coordonnee = st.floats(0.0, 1.0)
    xs = draw(st.lists(coordonnee, min_size=n, max_size=n))
    ys = draw(st.lists(coordonnee, min_size=n, max_size=n))
    assume(math.hypot(xs[-1] - xs[0], ys[-1] - ys[0]) >= 0.01)
    return Trajectoire(TypeGeste.BALAYAGE, tuple(zip(instants, xs, ys, strict=True)))


def _extremites(
    trajectoire: Trajectoire, cap: CapacitesAppareil
) -> tuple[tuple[int, int], ...]:
    return (
        vers_pixels(*trajectoire.depart, cap.largeur, cap.hauteur),
        vers_pixels(*trajectoire.arrivee, cap.largeur, cap.hauteur),
    )


@pytest.mark.parametrize("cap", PROFILS, ids=["iremotech", "aliremote"])
@given(trajectoire=balayages())
def test_la_reduction_rest_est_toujours_jouable(
    cap: CapacitesAppareil, trajectoire: Trajectoire
) -> None:
    reduction = reduire_rest(trajectoire, cap)
    assert len(reduction.primitives) == 1
    for primitive in reduction.primitives:
        cap.verifier(primitive)
    primitive = reduction.primitives[0]
    depart, arrivee = _extremites(trajectoire, cap)
    if isinstance(primitive, Chemin):
        assert primitive.points[0] == depart and primitive.points[-1] == arrivee
        assert len(primitive.points) <= cap.chemin_max_points
    else:
        assert isinstance(primitive, Balayage)
        assert (primitive.x1, primitive.y1) == depart and (
            primitive.x2,
            primitive.y2,
        ) == arrivee
    assert "profil_vitesse" in reduction.pertes


@given(trajectoire=balayages())
def test_le_temps_reel_respecte_la_cadence_et_les_extremites(trajectoire: Trajectoire) -> None:
    cap = CAPACITES_IREMOTECH
    reduction = reduire_temps_reel(trajectoire, cap)
    assert reduction.fidelite is Fidelite.TEMPS_REEL and not reduction.primitives
    positions = reduction.positions
    assert (positions[0][1:], positions[-1][1:]) == _extremites(trajectoire, cap)
    assert positions[-1][0] == trajectoire.duree_ms
    periode = 1000.0 / cap.pointeur_hz
    if len(positions) > 2:
        # Un geste plus court qu'une periode garde ses deux extremites, rien d'autre.
        for avant, apres in itertools.pairwise(positions):
            assert apres[0] - avant[0] >= periode - 1e-9
    for _, x, y in positions:
        assert cap.dans_l_ecran(x, y)


def test_un_balayage_chez_ali_est_une_marche_fixe_et_le_dit() -> None:
    trajectoire = Trajectoire(
        TypeGeste.BALAYAGE, ((0, 0.5, 0.8), (180, 0.5, 0.5), (420, 0.5, 0.2))
    )
    reduction = reduire_rest(trajectoire, CAPACITES_ALIREMOTE)
    assert reduction.fidelite is Fidelite.MARCHE_FIXE
    assert {"profil_vitesse", "forme", "duree"} <= reduction.pertes
    assert reduction.ecart_duree_ms == 330 - 420


def test_le_meme_balayage_chez_iremotech_garde_sa_forme_et_sa_duree() -> None:
    trajectoire = Trajectoire(
        TypeGeste.BALAYAGE, ((0, 0.5, 0.8), (180, 0.55, 0.5), (420, 0.5, 0.2))
    )
    reduction = reduire_rest(trajectoire, CAPACITES_IREMOTECH)
    assert reduction.fidelite is Fidelite.CHEMIN
    (chemin,) = reduction.primitives
    assert isinstance(chemin, Chemin) and chemin.duree_ms == 420 and len(chemin.points) == 3
    assert reduction.pertes == {"profil_vitesse"}


def test_un_tap_garde_son_appui_la_ou_il_se_regle() -> None:
    tap = Trajectoire(TypeGeste.TAP, ((0, 0.5, 0.5), (85, 0.5, 0.5)))
    iremotech = reduire_rest(tap, CAPACITES_IREMOTECH)
    assert iremotech.primitives == (Tap(442, 960, 85),) and not iremotech.pertes
    ali = reduire_rest(tap, CAPACITES_ALIREMOTE)
    assert ali.primitives == (Tap(374, 666),) and ali.pertes == {"duree_appui"}


def test_un_appui_trop_long_pour_un_tap_devient_un_appui_long() -> None:
    appui = Trajectoire(TypeGeste.TAP, ((0, 0.5, 0.5), (800, 0.5, 0.5)))
    for cap in PROFILS:
        (primitive,) = reduire_rest(appui, cap).primitives
        assert isinstance(primitive, AppuiLong) and primitive.appui_ms == 800


def test_le_temps_reel_exige_un_canal() -> None:
    trajectoire = Trajectoire(TypeGeste.BALAYAGE, ((0, 0.5, 0.8), (300, 0.5, 0.2)))
    with pytest.raises(ValueError, match="temps reel"):
        reduire_temps_reel(trajectoire, CAPACITES_ALIREMOTE)


@pytest.mark.parametrize(
    "points",
    [
        (),
        ((5, 0.5, 0.5), (10, 0.5, 0.4)),
        ((0, 0.5, 0.5), (0, 0.5, 0.4)),
        ((0, 0.5, 0.5), (10, 1.2, 0.4)),
        ((0, 0.5, 0.5), (10, 0.501, 0.5)),
    ],
    ids=["vide", "debut_decale", "instants_egaux", "hors_ecran", "trop_court"],
)
def test_une_trajectoire_impossible_est_refusee(points: tuple[tuple[float, ...], ...]) -> None:
    with pytest.raises(ValueError):
        Trajectoire(TypeGeste.BALAYAGE, points)  # type: ignore[arg-type]
