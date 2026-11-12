"""Les gestes humains : la configuration sourcee, le style par compte, les tirages par geste.

Chantier du 2026-11-11 (plan G1 a G5). Les valeurs vivent dans
`regles/gestes_humains.yaml`, chacune avec sa source ou l'etiquette « hypothese ».
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
import pytest
from pydantic import ValidationError
from ruamel.yaml import YAML

from insta_sender.comportement.aleatoire import Aleatoire
from insta_sender.geste.configuration_humaine import (
    FICHIER_GESTES_HUMAINS,
    ConfigGestesHumains,
    charger_config_gestes,
)
from insta_sender.geste.humain import (
    Cadre,
    GesteImpossible,
    MainHumaine,
    StyleMoteur,
    alea_de_session,
    style_depuis_graine,
    tirer_style,
)
from insta_sender.transport.modeles import Balayage, Tap

LARGEUR, HAUTEUR, PX_PAR_MM = 750, 1334, 326 / 25.4
"""L'iPhone SE du telephone 1953 : 750 x 1334 px a 326 ppi."""

# -- G1 : la configuration ------------------------------------------------------


@pytest.fixture(scope="module")
def config() -> ConfigGestesHumains:
    return charger_config_gestes()


def _brut() -> dict[str, Any]:
    donnees: dict[str, Any] = YAML(typ="safe").load(
        FICHIER_GESTES_HUMAINS.read_text(encoding="utf-8")
    )
    return donnees


def _ecrire(tmp_path: Path, donnees: dict[str, Any]) -> Path:
    chemin = tmp_path / "gestes.yaml"
    with chemin.open("w", encoding="utf-8") as fichier:
        YAML(typ="safe").dump(donnees, fichier)
    return chemin


def test_le_fichier_du_depot_se_charge(config: ConfigGestesHumains) -> None:
    assert set(config.doigts) == {"pouce_droit", "pouce_gauche", "index"}
    assert sum(config.doigts.values()) == pytest.approx(1.0)


def test_la_dispersion_du_tap_est_celle_de_bayesian_touch(config: ConfigGestesHumains) -> None:
    # Bi et Zhai, UIST 2013, tableau 2 : pouce et index, en mm.
    pouce = config.tap.dispersion["pouce"]
    assert (pouce.alpha_x, pouce.sigma_a2_x) == (0.0073, 1.35)
    assert (pouce.alpha_y, pouce.sigma_a2_y) == (0.0113, 1.18)
    index = config.tap.dispersion["index"]
    assert (index.alpha_x, index.sigma_a2_x) == (0.0075, 1.24)


def test_un_balayage_est_toujours_un_lancer(config: ConfigGestesHumains) -> None:
    # Sonde du 2026-11-09 : un balayage de 8 pas est lu comme un lancer au-dela
    # d'environ 150 a 200 px, soit 12 a 16 mm sur le SE.
    assert config.balayage.borne_longueur_mm.min >= 16.0
    assert config.balayage.longueur_mm.min >= config.balayage.borne_longueur_mm.min


def test_des_probabilites_de_doigt_qui_ne_somment_pas_a_un_sont_refusees(
    tmp_path: Path,
) -> None:
    donnees = _brut()
    donnees["doigts"]["index"] = 0.9
    with pytest.raises(ValidationError, match="somment"):
        charger_config_gestes(_ecrire(tmp_path, donnees))


def test_un_intervalle_renverse_est_refuse(tmp_path: Path) -> None:
    donnees = _brut()
    donnees["balayage"]["depart_y"] = {"min": 0.8, "max": 0.6}
    with pytest.raises(ValidationError, match="min"):
        charger_config_gestes(_ecrire(tmp_path, donnees))


def test_une_cle_inconnue_est_refusee(tmp_path: Path) -> None:
    donnees = _brut()
    donnees["tap"]["tremblement"] = 1.0
    with pytest.raises(ValidationError):
        charger_config_gestes(_ecrire(tmp_path, donnees))


def test_chaque_doigt_a_sa_dispersion_et_son_couloir(config: ConfigGestesHumains) -> None:
    for doigt in config.doigts:
        assert config.doigt_du_tap(doigt) in config.tap.dispersion
        assert doigt in config.balayage.depart_x
        assert doigt in config.balayage.angle_degres


# -- G2 : le style du compte et les tirages par geste ---------------------------

GRANDE: Cadre = (175, 467, 575, 867)
"""Une grande cible centree en (375, 667), pour ne pas tronquer la gaussienne."""


def _generateur(graine: int) -> Aleatoire:
    return Aleatoire(graine).derive("geste")


def _main(
    config: ConfigGestesHumains, graine: int = 1, style: StyleMoteur | None = None
) -> MainHumaine:
    generateur = _generateur(graine)
    style = style or tirer_style(config, generateur)
    return MainHumaine(config, style, generateur, LARGEUR, HAUTEUR, PX_PAR_MM)


def _style(doigt: str = "pouce_droit", **valeurs: Any) -> StyleMoteur:
    defauts: dict[str, Any] = {
        "biais_mm": (0.0, 0.0),
        "precision": 1.0,
        "depart_x": 0.6,
        "depart_y": 0.66,
        "longueur_mm": 24.0,
        "angle_degres": 8.0,
    }
    return StyleMoteur(doigt=doigt, **{**defauts, **valeurs})  # type: ignore[arg-type]


def test_le_style_se_tire_dans_les_intervalles_du_fichier(config: ConfigGestesHumains) -> None:
    balayage = config.balayage
    for graine in range(200):
        style = tirer_style(config, _generateur(graine))
        couloir = balayage.depart_x[style.doigt]
        assert couloir.min <= style.depart_x <= couloir.max
        assert balayage.depart_y.min <= style.depart_y <= balayage.depart_y.max
        assert balayage.longueur_mm.min <= style.longueur_mm <= balayage.longueur_mm.max
        angle = balayage.angle_degres[style.doigt]
        assert angle.min <= style.angle_degres <= angle.max
        assert style.precision > 0


def test_les_doigts_suivent_les_parts_de_hoober(config: ConfigGestesHumains) -> None:
    doigts = [tirer_style(config, _generateur(g)).doigt for g in range(3000)]
    for doigt, part in config.doigts.items():
        assert doigts.count(doigt) / len(doigts) == pytest.approx(part, abs=0.03)


def test_meme_graine_meme_style_et_memes_gestes(config: ConfigGestesHumains) -> None:
    cible: Cadre = (600, 400, 740, 500)
    a, b = _main(config, 42), _main(config, 42)
    assert a.style == b.style
    assert [a.taper(cible) for _ in range(20)] == [b.taper(cible) for _ in range(20)]
    gestes_a = [a.balayer_vers_le_haut() for _ in range(20)]
    assert gestes_a == [b.balayer_vers_le_haut() for _ in range(20)]


def test_deux_comptes_n_ont_pas_le_meme_style(config: ConfigGestesHumains) -> None:
    styles = {tirer_style(config, _generateur(g)) for g in range(50)}
    assert len(styles) == 50


def test_la_dispersion_du_tap_est_celle_de_bayesian_touch_mise_en_pixels(
    config: ConfigGestesHumains,
) -> None:
    main = _main(config, 7, _style())
    taps = [main.taper(GRANDE, diametre_mm=7.0) for _ in range(3000)]
    xs = np.array([t.x for t in taps], dtype=float)
    ys = np.array([t.y for t in taps], dtype=float)
    sigma_x, sigma_y = config.tap.dispersion["pouce"].ecarts_types_mm(7.0)
    assert xs.mean() == pytest.approx(375, abs=1.5)
    assert ys.mean() == pytest.approx(667, abs=1.5)
    assert xs.std() == pytest.approx(sigma_x * PX_PAR_MM, rel=0.08)
    assert ys.std() == pytest.approx(sigma_y * PX_PAR_MM, rel=0.08)


def test_le_biais_personnel_deplace_le_point_moyen(config: ConfigGestesHumains) -> None:
    main = _main(config, 3, _style(biais_mm=(1.0, -0.5)))
    taps = [main.taper(GRANDE, diametre_mm=7.0) for _ in range(3000)]
    assert np.mean([t.x for t in taps]) == pytest.approx(375 + PX_PAR_MM, abs=2.0)
    assert np.mean([t.y for t in taps]) == pytest.approx(667 - 0.5 * PX_PAR_MM, abs=2.0)


def test_un_tap_reste_dans_sa_cible_et_hors_des_zones_interdites(
    config: ConfigGestesHumains,
) -> None:
    cible: Cadre = (665, 420, 716, 471)  # le coeur du 1953, 4 mm de cote
    interdite: Cadre = (690, 400, 760, 450)  # recouvre le quart haut droit
    main = _main(config, 11)
    for _ in range(500):
        tap = main.taper(cible, (interdite,))
        assert isinstance(tap, Tap)
        assert 665 <= tap.x < 716 and 420 <= tap.y < 471
        assert not (690 <= tap.x < 760 and 400 <= tap.y < 450)


def test_un_tap_ne_repete_pas_un_tap_recent(config: ConfigGestesHumains) -> None:
    main = _main(config, 5)
    cible: Cadre = (600, 400, 700, 500)
    taps = [main.taper(cible) for _ in range(300)]
    fenetre = config.anti_rejeu.fenetre
    for rang, tap in enumerate(taps):
        assert tap not in taps[max(0, rang - fenetre) : rang]


# -- la main d'un compte, d'une session a l'autre (2026-11-12) ---------------------


def test_le_style_d_un_compte_ne_depend_que_de_sa_graine(config: ConfigGestesHumains) -> None:
    assert style_depuis_graine(config, 42) == style_depuis_graine(config, 42)
    styles = {style_depuis_graine(config, graine) for graine in range(30)}
    assert len(styles) == 30, "deux comptes n'ont jamais la meme main"


def test_le_style_fait_l_aller_retour_json(config: ConfigGestesHumains) -> None:
    import json

    style = style_depuis_graine(config, 7)
    relu = StyleMoteur.depuis_dict(json.loads(json.dumps(style.vers_dict())))
    assert relu == style


def _gestes_de_session(
    config: ConfigGestesHumains, style: StyleMoteur, jour: str, rang: int
) -> list[Balayage]:
    main = MainHumaine(
        config, style, alea_de_session(7, jour, rang), LARGEUR, HAUTEUR, PX_PAR_MM
    )
    main.nouvelle_session()
    return [main.balayer_vers_le_haut() for _ in range(10)]


def test_deux_sessions_d_un_compte_ont_sa_main_mais_pas_les_memes_gestes(
    config: ConfigGestesHumains,
) -> None:
    style = style_depuis_graine(config, 7)
    matin = _gestes_de_session(config, style, "2026-11-12", 1)
    soir = _gestes_de_session(config, style, "2026-11-12", 2)
    lendemain = _gestes_de_session(config, style, "2026-11-13", 1)
    assert not set(matin) & set(soir) and not set(matin) & set(lendemain)
    # Une session se rejoue a l'identique depuis sa graine.
    assert _gestes_de_session(config, style, "2026-11-12", 1) == matin
    # Le couloir reste celui du compte, quelle que soit la session.
    for gestes in (matin, soir, lendemain):
        assert np.mean([b.x1 for b in gestes]) == pytest.approx(
            style.depart_x * LARGEUR, abs=30
        )


def test_un_balayage_part_du_couloir_du_compte_et_monte(config: ConfigGestesHumains) -> None:
    main = _main(config, 9, _style(depart_x=0.62))
    balayages = [main.balayer_vers_le_haut() for _ in range(2000)]
    assert all(isinstance(b, Balayage) for b in balayages)
    assert all(b.y2 < b.y1 for b in balayages)
    assert np.mean([b.x1 for b in balayages]) == pytest.approx(0.62 * LARGEUR, abs=4)
    assert np.mean([b.y1 for b in balayages]) == pytest.approx(0.66 * HAUTEUR, abs=4)
    # Le pouce droit incline le trait vers la droite.
    assert np.mean([b.x2 - b.x1 for b in balayages]) > 0
    bornes = config.balayage.borne_longueur_mm
    for b in balayages:
        longueur_mm = float(np.hypot(b.x2 - b.x1, b.y2 - b.y1)) / PX_PAR_MM
        assert bornes.min - 0.2 <= longueur_mm <= bornes.max + 0.2


def test_le_pouce_gauche_incline_le_trait_vers_la_gauche(config: ConfigGestesHumains) -> None:
    main = _main(config, 9, _style("pouce_gauche", depart_x=0.38))
    ecarts = [b.x2 - b.x1 for b in (main.balayer_vers_le_haut() for _ in range(500))]
    assert np.mean(ecarts) < 0


def test_deux_balayages_successifs_se_ressemblent(config: ConfigGestesHumains) -> None:
    # AR(1) : la correlation d'un balayage au suivant est l'autocorrelation du fichier.
    main = _main(config, 13, _style("index", depart_x=0.5, angle_degres=0.0))
    xs = np.array([main.balayer_vers_le_haut().x1 for _ in range(4000)], dtype=float)
    correlation = np.corrcoef(xs[:-1], xs[1:])[0, 1]
    assert correlation == pytest.approx(config.balayage.autocorrelation, abs=0.06)


def test_la_vitesse_du_moteur_allonge_le_balayage(config: ConfigGestesHumains) -> None:
    def longueur_moyenne(vitesse: str) -> float:
        main = _main(config, 21)
        gestes = [main.balayer_vers_le_haut(vitesse) for _ in range(800)]
        return float(np.mean([np.hypot(b.x2 - b.x1, b.y2 - b.y1) for b in gestes]))

    lent, moyen = longueur_moyenne("tres_lent"), longueur_moyenne("moyen")
    assert lent < moyen < longueur_moyenne("frenetique")
    assert longueur_moyenne("inconnue") == pytest.approx(moyen)


def test_un_balayage_reste_dans_sa_zone_et_hors_des_zones_interdites(
    config: ConfigGestesHumains,
) -> None:
    zone: Cadre = (60, 300, 640, 1120)
    interdite: Cadre = (0, 735, 130, 865)  # AssistiveTouch au bord gauche
    for graine in range(40):
        main = _main(config, graine)
        for _ in range(50):
            b = main.balayer_vers_le_haut("frenetique", zone, (interdite,))
            for x, y in ((b.x1, b.y1), (b.x2, b.y2)):
                assert 60 <= x < 640 and 300 <= y < 1120
                assert not (0 <= x < 130 and 735 <= y < 865)


def test_un_couloir_hors_de_la_zone_donne_quand_meme_un_balayage_sur(
    config: ConfigGestesHumains,
) -> None:
    # Essai du 2026-11-11 : le couloir du compte (x 481) depasse la zone de la liste
    # des abonnements (x < 470) ; le repli partait sans controle, dans les « Follow ».
    zone: Cadre = (110, 420, 470, 1250)
    follow: Cadre = (520, 240, 726, 1334)
    assistive: Cadre = (0, 735, 130, 865)
    main = _main(config, 2, _style(depart_x=0.641, depart_y=0.676, angle_degres=8.549))
    traits = [main.balayer_vers_le_haut(None, zone, (follow, assistive)) for _ in range(60)]
    traits += [main.balayer_vers_le_bas(None, zone, (follow, assistive)) for _ in range(60)]
    for b in traits:
        for x, y in ((b.x1, b.y1), (b.x2, b.y2)):
            assert 110 <= x < 470 and 420 <= y < 1250
            assert not (520 <= x < 726 and 240 <= y < 1334)
            assert not (0 <= x < 130 and 735 <= y < 865)
    # Meme en repli, la main ne rejoue pas un trait de ses derniers gestes.
    fenetre = config.anti_rejeu.fenetre
    for rang, trait in enumerate(traits):
        assert trait not in traits[max(0, rang - fenetre) : rang]


def test_sans_place_pour_un_balayage_sur_aucun_geste_n_est_rendu(
    config: ConfigGestesHumains,
) -> None:
    main = _main(config, 2)
    with pytest.raises(GesteImpossible):
        main.balayer_vers_le_haut(None, (300, 400, 330, 1200))  # 30 px de large
    with pytest.raises(GesteImpossible):
        main.balayer_vers_le_haut(None, (0, 0, LARGEUR, HAUTEUR), ((0, 0, LARGEUR, HAUTEUR),))


def test_un_tap_dont_la_cible_est_toute_interdite_n_est_pas_rendu(
    config: ConfigGestesHumains,
) -> None:
    main = _main(config, 2)
    with pytest.raises(GesteImpossible):
        main.taper((600, 400, 700, 500), ((590, 390, 710, 510),))


def test_un_balayage_vers_le_bas_repasse_le_trait_du_compte_a_l_envers(
    config: ConfigGestesHumains,
) -> None:
    zone: Cadre = (60, 300, 640, 1120)
    interdite: Cadre = (0, 735, 130, 865)
    main = _main(config, 23, _style(depart_x=0.6))
    descentes = [main.balayer_vers_le_bas("rapide", zone, (interdite,)) for _ in range(500)]
    assert all(b.y2 > b.y1 for b in descentes)
    # Le pouce droit revient sur son arc : le trait descend vers la gauche.
    assert np.mean([b.x2 - b.x1 for b in descentes]) < 0
    # Il part du haut et arrive dans le couloir du compte.
    assert np.mean([b.x2 for b in descentes]) == pytest.approx(0.6 * LARGEUR, abs=6)
    assert np.mean([b.y2 for b in descentes]) == pytest.approx(0.66 * HAUTEUR, abs=6)
    for b in descentes:
        for x, y in ((b.x1, b.y1), (b.x2, b.y2)):
            assert 60 <= x < 640 and 300 <= y < 1120
            assert not (0 <= x < 130 and 735 <= y < 865)
    assert len(set(descentes)) == len(descentes)


def test_la_pause_de_stabilisation_est_tiree_et_bornee(config: ConfigGestesHumains) -> None:
    main = _main(config, 17)
    pauses = [main.pause_stabilisation() for _ in range(3000)]
    reglage = config.pause_stabilisation
    assert all(reglage.min_s <= p <= reglage.max_s for p in pauses)
    assert float(np.median(pauses)) == pytest.approx(reglage.mediane_s, rel=0.05)
    assert len(set(pauses)) > 2500
