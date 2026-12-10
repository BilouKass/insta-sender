"""L'adaptateur ALI sur un vrai telephone, et un seul : ne tourne que sur demande.

    uv run pytest -m appareil tests/test_aliremote_reel.py -s

Il faut dans `.env` : `INSTA_ALIREMOTE_CLE` (une cle limitee a ce telephone,
perimetres devices.read, devices.snapshot, devices.control, devices.stream) et
`INSTA_ALIREMOTE_APPAREIL` (son `public_id`). Sans l'un ou l'autre, tout est saute.

Regles de conduite, parce que le telephone porte un compte chauffe a la main :
- on ne prend jamais la main a une personne ou a une automatisation ;
- on reste sur l'ecran d'accueil, on n'ouvre jamais Instagram ;
- l'adaptateur refuse toute operation au-dela de `INSTA_ALIREMOTE_PLAFOND_CREDITS`
  (300 par defaut), et la fixture verifie la depense reelle par `GET /usage`.

Budget estime : 60 credits. Le canal live, sonde le 2026-12-10 puis mis de cote
(`archive/temps_reel/`), n'est plus essaye ici.
"""

from __future__ import annotations

import time
from collections.abc import Iterator

import pytest

from insta_sender.configuration.parametres import charger_parametres
from insta_sender.transport.aliremote import AppareilAli, PlateformeAli, depuis_options
from insta_sender.transport.appareil import session_appareil
from insta_sender.transport.modeles import Balayage, Controle, NomTouche, Recentrer, Touche

pytestmark = pytest.mark.appareil

PARAMETRES = charger_parametres()
if PARAMETRES.aliremote_cle is None or not PARAMETRES.aliremote_appareil:
    pytest.skip(
        "INSTA_ALIREMOTE_CLE et INSTA_ALIREMOTE_APPAREIL absents de .env",
        allow_module_level=True,
    )

ETIQUETTE = "insta-sender test (Claude)"
DOSSIER = PARAMETRES.dossier_donnees / "sonde_aliremote"


@pytest.fixture(scope="module")
def plateforme() -> Iterator[PlateformeAli]:
    assert PARAMETRES.aliremote_cle is not None
    plateforme = depuis_options(
        cle=PARAMETRES.aliremote_cle.get_secret_value(),
        url=PARAMETRES.aliremote_url,
        plafond_credits=PARAMETRES.aliremote_plafond_credits,
    )
    yield plateforme
    plateforme.fermer()


@pytest.fixture
def appareil(plateforme: PlateformeAli) -> Iterator[AppareilAli]:
    """Le telephone, seulement s'il est libre ; verifie la depense reelle a la fin."""
    appareil = plateforme.appareil(str(PARAMETRES.aliremote_appareil))
    etat = appareil.etat()
    if not (etat.en_ligne and etat.diffuse):
        pytest.skip(f"telephone indisponible : {etat}")
    if etat.controle in (Controle.PERSONNE, Controle.AUTOMATE):
        pytest.skip("quelqu'un tient le telephone : on ne prend pas la main")
    avant = appareil.consommation().compteurs.get("credits", 0.0)
    yield appareil
    depense = appareil.consommation().compteurs.get("credits", 0.0) - avant
    estime = appareil.estimation.compteurs
    print(f"\ncredits depenses sur {appareil.identifiant} : {depense:g} (estime {estime})")
    assert depense <= PARAMETRES.aliremote_plafond_credits


def test_releve_sur_l_ecran_d_accueil(appareil: AppareilAli) -> None:
    DOSSIER.mkdir(parents=True, exist_ok=True)
    cap = appareil.capacites
    milieu = cap.hauteur // 2
    with session_appareil(appareil, ETIQUETTE):
        assert appareil.etat().controle is Controle.NOUS
        appareil.executer(Recentrer())
        appareil.executer(Touche(NomTouche.ACCUEIL))

        debut = time.monotonic()
        avant = appareil.capture()
        latence_capture = time.monotonic() - debut

        debut = time.monotonic()
        accuse = appareil.executer(
            Balayage(int(cap.largeur * 0.8), milieu, int(cap.largeur * 0.2), milieu)
        )
        latence_action = time.monotonic() - debut
        apres = appareil.capture()
        appareil.executer(
            Balayage(int(cap.largeur * 0.2), milieu, int(cap.largeur * 0.8), milieu)
        )
        appareil.executer(Touche(NomTouche.ACCUEIL))

        flux = appareil.flux()
        debut = time.monotonic()
        flux.ouvrir()
        premiere_trame = time.monotonic() - debut
        time.sleep(5)
        trames = flux.trames_recues
        flux.fermer()

    (DOSSIER / "accueil_avant.jpg").write_bytes(avant.donnees)
    (DOSSIER / "accueil_apres_balayage.jpg").write_bytes(apres.donnees)
    print(
        f"\ncapture {cap.largeur}x{cap.hauteur} en {latence_capture * 1000:.0f} ms ; "
        f"balayage accuse en {latence_action * 1000:.0f} ms, confirme={accuse.confirme} ; "
        f"flux : premiere image en {premiere_trame * 1000:.0f} ms, {trames} images en ~5 s"
    )
    assert avant.donnees[:2] == b"\xff\xd8", "la capture est un JPEG"
    assert trames >= 1
