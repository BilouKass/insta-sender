"""Suite de contrat : ce que toute plateforme doit tenir pour etre interchangeable.

Une seule suite, parametree par implementation. Aujourd'hui le rejeu, sous le
profil d'iRemotech et sous celui d'ALI ; les adaptateurs reels s'ajouteront a
`FABRIQUES` en phase 3, sur reponses HTTP simulees, puis sur appareil sous le
marqueur `appareil`. Une plateforme qui ne passe pas cette suite n'est pas
branchable.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest

from insta_sender.transport.appareil import Appareil, Plateforme, session_appareil
from insta_sender.transport.consommation import Poste
from insta_sender.transport.erreurs import (
    AppareilInconnu,
    ErreurPlateforme,
    PlateformeIndisponible,
    PrimitiveNonSupportee,
)
from insta_sender.transport.fabrique import ouvrir_plateforme
from insta_sender.transport.modeles import (
    AppuiLong,
    Balayage,
    Controle,
    NomTouche,
    Recentrer,
    Tap,
    Texte,
    Touche,
)
from insta_sender.transport.profils import (
    CAPACITES_ALIREMOTE,
    CAPACITES_IREMOTECH,
    MODELE_COUT_ALIREMOTE,
    MODELE_COUT_IREMOTECH,
)
from insta_sender.transport.rejeu import plateforme_rejeu
from tests.aliremote_simule import CLE, ServeurAli, TelephoneSimule


def _aliremote_simule() -> Plateforme:
    """L'adaptateur ALI reel, branche sur le faux serveur : HTTP et WebSocket simules."""
    serveur = ServeurAli(
        {f"ph_simule_0{i}": TelephoneSimule(f"ph_simule_0{i}", f"19{i}") for i in (1, 2)}
    )
    return ouvrir_plateforme(
        "aliremote",
        cle=CLE,
        url="https://api.aliremote.com/api/v1",
        temps_reel=False,
        transport=serveur.transport(),
        fabrique_ws=serveur.fabrique_ws,
    )


FABRIQUES: dict[str, Callable[[], Plateforme]] = {
    "rejeu-iremotech": lambda: plateforme_rejeu(CAPACITES_IREMOTECH, MODELE_COUT_IREMOTECH, 2),
    "rejeu-aliremote": lambda: plateforme_rejeu(CAPACITES_ALIREMOTE, MODELE_COUT_ALIREMOTE, 2),
    "aliremote-simule": _aliremote_simule,
}


@pytest.fixture(params=sorted(FABRIQUES))
def plateforme(request: pytest.FixtureRequest) -> Plateforme:
    return FABRIQUES[request.param]()


@pytest.fixture
def appareil(plateforme: Plateforme) -> Appareil:
    return plateforme.appareil(plateforme.lister_appareils()[0].identifiant)


def _socle(appareil: Appareil) -> list[object]:
    """Les primitives que tout appareil doit savoir jouer."""
    cap = appareil.capacites
    cx, cy = cap.largeur // 2, cap.hauteur // 2
    appui = max(800, cap.appui_long_ms[0])
    return [
        Tap(cx, cy),
        AppuiLong(cx, cy, appui),
        Balayage(cx, cap.hauteur * 3 // 4, cx, cap.hauteur // 4),
        Texte("bonjour"),
        Touche(NomTouche.ACCUEIL),
        Recentrer(),
    ]


def test_l_inventaire_rend_des_appareils_joignables(plateforme: Plateforme) -> None:
    descriptions = plateforme.lister_appareils()
    assert descriptions
    for description in descriptions:
        assert (
            plateforme.appareil(description.identifiant).identifiant == description.identifiant
        )


def test_un_appareil_inconnu_est_une_erreur_de_plateforme(plateforme: Plateforme) -> None:
    with pytest.raises(AppareilInconnu) as erreur:
        plateforme.appareil("n-existe-pas")
    assert erreur.value.code == "appareil.inconnu"


def test_la_session_rend_l_appareil_meme_en_echec(appareil: Appareil) -> None:
    with pytest.raises(RuntimeError), session_appareil(appareil, "test"):
        assert appareil.etat().controle is Controle.NOUS
        raise RuntimeError("panne au milieu de la session")
    assert appareil.etat().controle is not Controle.NOUS


def test_la_capture_est_dans_l_espace_des_capacites(appareil: Appareil) -> None:
    capture = appareil.capture()
    assert (capture.largeur, capture.hauteur) == (
        appareil.capacites.largeur,
        appareil.capacites.hauteur,
    )


def test_le_socle_se_joue_partout_sans_pretendre_a_la_reussite(appareil: Appareil) -> None:
    for primitive in _socle(appareil):
        accuse = appareil.executer(primitive)  # type: ignore[arg-type]
        assert accuse.primitive == primitive
        assert not hasattr(accuse, "reussi")


def test_une_primitive_refusee_ne_coute_rien(appareil: Appareil) -> None:
    avant = dict(appareil.consommation().compteurs)
    with pytest.raises(PrimitiveNonSupportee):
        appareil.executer(Tap(-1, 0))
    assert appareil.consommation().compteurs == avant


def test_chaque_action_est_decomptee(plateforme: Plateforme, appareil: Appareil) -> None:
    avant = dict(appareil.consommation().compteurs)
    appareil.executer(Tap(10, 10))
    for compteur, unites in plateforme.modele_cout.charge(Poste.ACTION).items():
        assert appareil.consommation().compteurs[compteur] == avant.get(compteur, 0) + unites


def test_les_capacites_facultatives_concordent_avec_leur_declaration(
    appareil: Appareil,
) -> None:
    assert (appareil.flux() is None) == (appareil.capacites.flux_ips == 0)
    assert (appareil.pointeur_temps_reel() is None) == (appareil.capacites.pointeur_hz == 0)


def test_le_flux_se_ferme_avec_la_session(appareil: Appareil) -> None:
    flux = appareil.flux()
    if flux is None:
        pytest.skip("pas de flux sur ce profil")
    with session_appareil(appareil, "test"):
        flux.ouvrir()
        assert flux.derniere_trame() is not None
    assert flux.derniere_trame() is None


def test_un_media_depose_se_liste_puis_se_retire(appareil: Appareil, tmp_path: Path) -> None:
    fichier = tmp_path / "photo.jpg"
    fichier.write_bytes(b"\xff\xd8 photo")
    media = appareil.envoyer_media(fichier)
    assert [m.reference for m in appareil.lister_medias() if m.present] == [media.reference]
    appareil.retirer_media(media.reference)
    assert not [m for m in appareil.lister_medias() if m.present]
    appareil.retirer_media(media.reference)  # deja retire : sans effet


def test_les_codes_d_erreur_sont_stables_et_uniques() -> None:
    def sous_classes(classe: type[ErreurPlateforme]) -> list[type[ErreurPlateforme]]:
        directes = classe.__subclasses__()
        return directes + [c for d in directes for c in sous_classes(d)]

    codes = [classe.code for classe in [ErreurPlateforme, *sous_classes(ErreurPlateforme)]]
    assert len(codes) == len(set(codes))
    assert all("." in code and code == code.lower() for code in codes)


def test_la_fabrique_construit_le_rejeu_et_refuse_l_inconnu() -> None:
    plateforme = ouvrir_plateforme("rejeu", imiter="aliremote", appareils=3)
    assert len(plateforme.lister_appareils()) == 3
    with pytest.raises(PlateformeIndisponible):
        ouvrir_plateforme("geelark")


def test_l_adaptateur_iremotech_est_annonce_mais_pas_encore_ecrit() -> None:
    """A retirer quand `iremotech/` existera."""
    with pytest.raises(PlateformeIndisponible):
        ouvrir_plateforme("iremotech")
