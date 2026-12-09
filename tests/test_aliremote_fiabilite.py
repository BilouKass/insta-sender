"""Ce que l'adaptateur ALI fait quand le reseau ou le serveur flanche.

Chantier fiabilite du 2026-11-10 : aucune panne ne doit passer en silence. Une
coupure reseau sur une action est ambigue (le telephone a peut-etre agi) : elle
n'est reprise que si la plateforme garantit qu'un rejeu ne fait rien deux fois,
et remonte sinon avec `effet_incertain`.
"""

from __future__ import annotations

import time
from datetime import UTC, datetime
from typing import Any

import httpx
import pytest
from structlog.testing import capture_logs

from insta_sender.interface.appareils import RegistreAppareils
from insta_sender.interface.operations import STATUT_HTTP, traduire_erreur
from insta_sender.perception.perception import BesoinPerception, CapteurAppareil
from insta_sender.transport import erreurs
from insta_sender.transport.aliremote import PlateformeAli, depuis_options
from insta_sender.transport.aliremote.flux import FluxAli, ReglagesCanaux
from insta_sender.transport.aliremote.live import CanalLiveAli
from insta_sender.transport.aliremote.traduction import accuse_depuis
from insta_sender.transport.consommation import Poste
from insta_sender.transport.erreurs import (
    AccesRefuse,
    CanalPerdu,
    ControleRepris,
    DiffusionCoupee,
    ErreurPlateforme,
    LimiteDebit,
    PlateformeInjoignable,
)
from insta_sender.transport.modeles import Tap
from insta_sender.transport.profils import CAPACITES_ALIREMOTE, MODELE_COUT_ALIREMOTE
from insta_sender.transport.rejeu import AppareilRejeu, PlateformeRejeu
from tests.aliremote_simule import CLE, Panne, ServeurAli

IDENTIFIANT = "ph_simule_01"


@pytest.fixture
def serveur() -> ServeurAli:
    return ServeurAli()


def _plateforme(serveur: ServeurAli) -> PlateformeAli:
    plateforme = depuis_options(
        cle=CLE,
        url="https://api.simule/api/v1",
        temps_reel=False,
        transport=serveur.transport(),
        fabrique_ws=serveur.fabrique_ws,
    )
    plateforme.client.attendre = lambda _s: None
    return plateforme


def _requetes(serveur: ServeurAli, methode: str, suffixe: str) -> list[httpx.Request]:
    return [r for r in serveur.requetes if r.method == methode and r.url.path.endswith(suffixe)]


# -- coupures reseau -------------------------------------------------------------


def test_une_coupure_sur_une_action_est_reprise_avec_la_meme_cle(serveur: ServeurAli) -> None:
    appareil = _plateforme(serveur).appareil(IDENTIFIANT)
    serveur.injecter(Panne("POST", "/actions", 0, "", coupure=httpx.ReadTimeout))
    appareil.executer(Tap(10, 10))
    envois = _requetes(serveur, "POST", "/actions")
    assert len(envois) == 2
    assert len({r.headers["Idempotency-Key"] for r in envois}) == 1


def test_deux_coupures_sur_une_action_remontent_avec_effet_incertain(
    serveur: ServeurAli,
) -> None:
    appareil = _plateforme(serveur).appareil(IDENTIFIANT)
    serveur.injecter(Panne("POST", "/actions", 0, "", coupure=httpx.ReadTimeout, fois=2))
    with pytest.raises(PlateformeInjoignable) as erreur:
        appareil.executer(Tap(10, 10))
    assert erreur.value.effet_incertain is True
    assert erreur.value.code == "plateforme.injoignable"


def test_une_coupure_sur_un_appel_non_idempotent_n_est_jamais_reprise(
    serveur: ServeurAli,
) -> None:
    client = _plateforme(serveur).client
    serveur.injecter(Panne("POST", "/live", 0, "", coupure=httpx.ConnectError))
    with pytest.raises(PlateformeInjoignable) as erreur:
        client.requete("POST", f"/devices/{IDENTIFIANT}/live", json={"control": True})
    assert erreur.value.effet_incertain is True
    assert len(_requetes(serveur, "POST", "/live")) == 1


def test_une_lecture_coupee_est_reprise_une_fois_puis_remonte_sans_effet(
    serveur: ServeurAli,
) -> None:
    client = _plateforme(serveur).client
    serveur.injecter(Panne("GET", "/usage", 0, "", coupure=httpx.ConnectError))
    assert "price" in client.lire("/usage")
    serveur.injecter(Panne("GET", "/usage", 0, "", coupure=httpx.ConnectError, fois=2))
    with pytest.raises(PlateformeInjoignable) as erreur:
        client.lire("/usage")
    assert erreur.value.effet_incertain is False


# -- reponses anormales ----------------------------------------------------------


def test_un_5xx_sans_code_connu_est_injoignable(serveur: ServeurAli) -> None:
    appareil = _plateforme(serveur).appareil(IDENTIFIANT)
    serveur.injecter(Panne("POST", "/actions", 502, "bad_gateway"))
    with pytest.raises(PlateformeInjoignable) as erreur:
        appareil.executer(Tap(10, 10))
    assert erreur.value.effet_incertain is True
    assert erreur.value.code_plateforme == "bad_gateway"


def test_une_redirection_n_est_pas_un_succes(serveur: ServeurAli) -> None:
    appareil = _plateforme(serveur).appareil(IDENTIFIANT)
    serveur.injecter(Panne("POST", "/actions", 302, "moved"))
    with pytest.raises(ErreurPlateforme):
        appareil.executer(Tap(10, 10))


def test_un_retry_after_trop_long_remonte_sans_attendre(serveur: ServeurAli) -> None:
    plateforme = _plateforme(serveur)
    attentes: list[float] = []
    plateforme.client.attendre = attentes.append
    appareil = plateforme.appareil(IDENTIFIANT)
    serveur.injecter(Panne("POST", "/actions", 429, "rate_limited", retry_after=3600))
    with pytest.raises(LimiteDebit) as erreur:
        appareil.executer(Tap(10, 10))
    assert attentes == []
    assert erreur.value.reessayer_dans_s == 3600


# -- accuse et tarifs ------------------------------------------------------------


def test_un_accuse_sans_device_ack_n_est_pas_confirme() -> None:
    # `device_ack` est obligatoire dans `ActionResult` : son absence est une anomalie,
    # on ne la lit jamais comme une confirmation.
    reponse = httpx.Response(200, json={"effect_observed": False})
    assert accuse_depuis(Tap(1, 1), reponse).confirme is False
    reponse = httpx.Response(200, text="<html>portail captif</html>")
    assert accuse_depuis(Tap(1, 1), reponse).confirme is False
    reponse = httpx.Response(200, json={"device_ack": True})
    assert accuse_depuis(Tap(1, 1), reponse).confirme is True


def test_un_tarif_illisible_par_coupure_n_est_pas_garde(serveur: ServeurAli) -> None:
    plateforme = _plateforme(serveur)
    serveur.prix["actions"] = 3
    serveur.injecter(Panne("GET", "/usage", 0, "", coupure=httpx.ConnectError, fois=2))
    assert plateforme.modele_cout == MODELE_COUT_ALIREMOTE
    assert plateforme.modele_cout.charge(Poste.ACTION) == {"credits": 3.0}


def test_une_cle_refusee_a_la_lecture_des_tarifs_remonte(serveur: ServeurAli) -> None:
    plateforme = _plateforme(serveur)
    serveur.injecter(Panne("GET", "/usage", 401, "unauthorized"))
    with pytest.raises(AccesRefuse):
        _ = plateforme.modele_cout


# -- canal live ------------------------------------------------------------------

APRES_ECHEANCE = datetime(2099, 1, 1, 0, 1, tzinfo=UTC)
"""Une horloge passee l'echeance du simule : le fil renouvelle tout de suite."""


def _canal(serveur: ServeurAli) -> CanalLiveAli:
    return CanalLiveAli(
        _plateforme(serveur).client,
        IDENTIFIANT,
        "test",
        lambda _poste, _quantite: None,
        serveur.fabrique_ws,
        maintenant=lambda: APRES_ECHEANCE,
        delai_min_s=0.01,
    )


def _deplacer_jusqu_a_l_echec(canal: CanalLiveAli, delai_s: float = 3.0) -> ErreurPlateforme:
    fin = time.monotonic() + delai_s
    while time.monotonic() < fin:
        try:
            canal.deplacer(5, 5, False)
        except ErreurPlateforme as erreur:
            return erreur
        time.sleep(0.01)
    raise AssertionError("le canal ne s'est jamais declare perdu")


@pytest.mark.parametrize(
    "panne",
    [
        {"renew_after": None},
        {"token": None},
        {"control_url": "wss://box-refusee.simule/control"},
    ],
    ids=["echeance_absente", "jeton_absent", "nouveau_boitier_injoignable"],
)
def test_un_renouvellement_rate_perd_le_canal_et_le_dit(
    serveur: ServeurAli, panne: dict[str, Any]
) -> None:
    serveur.renouvellement = panne
    serveur.ws_refusees.add("wss://box-refusee.simule/control")
    canal = _canal(serveur)
    with capture_logs() as journaux:
        canal.ouvrir()
        erreur = _deplacer_jusqu_a_l_echec(canal)
        canal.fermer()
    assert isinstance(erreur, CanalPerdu)
    assert any(j["event"] == "aliremote.live_perdu" for j in journaux)


def test_une_coupure_au_renouvellement_perd_le_canal(serveur: ServeurAli) -> None:
    serveur.injecter(Panne("POST", "/renew", 0, "", coupure=httpx.ReadTimeout))
    canal = _canal(serveur)
    canal.ouvrir()
    assert isinstance(_deplacer_jusqu_a_l_echec(canal), CanalPerdu)
    canal.fermer()


def test_un_controle_pris_au_renouvellement_reste_un_controle_repris(
    serveur: ServeurAli,
) -> None:
    serveur.renouvellement = {"control": False}
    canal = _canal(serveur)
    canal.ouvrir()
    assert isinstance(_deplacer_jusqu_a_l_echec(canal), ControleRepris)
    canal.fermer()


def test_une_socket_morte_a_l_envoi_devient_canal_perdu(serveur: ServeurAli) -> None:
    canal = _canal(serveur)
    canal.ouvrir()
    serveur.connexions[-1].fermee = True
    with pytest.raises(CanalPerdu):
        canal.deplacer(1, 1, True)
    with pytest.raises(CanalPerdu):
        canal.deplacer(1, 1, False)
    canal.fermer()


# -- flux d'images ---------------------------------------------------------------


def _flux(serveur: ServeurAli) -> FluxAli:
    return FluxAli(
        _plateforme(serveur).client,
        IDENTIFIANT,
        750,
        1334,
        lambda _poste, _quantite: None,
        ReglagesCanaux(fabrique_ws=serveur.fabrique_ws, pause_reconnexion_s=0.01),
    )


def _attendre(condition: Any, delai_s: float = 3.0) -> None:
    fin = time.monotonic() + delai_s
    while time.monotonic() < fin:
        if condition():
            return
        time.sleep(0.01)
    raise AssertionError("condition jamais remplie")


def test_un_flux_qui_ne_revient_pas_leve_diffusion_coupee(serveur: ServeurAli) -> None:
    flux = _flux(serveur)
    with capture_logs() as journaux:
        flux.ouvrir()
        assert flux.derniere_trame() is not None
        connexion = serveur.connexions[-1]
        serveur.ws_refusees.add(connexion.url)
        connexion.close()

        def coupe() -> bool:
            try:
                flux.derniere_trame()
            except DiffusionCoupee:
                return True
            return False

        _attendre(coupe)
        flux.fermer()
    assert any(j["event"] == "aliremote.flux_perdu" for j in journaux)


def test_une_trame_qui_n_est_pas_un_objet_ne_tue_pas_le_flux(serveur: ServeurAli) -> None:
    flux = _flux(serveur)
    flux.ouvrir()
    connexion = serveur.connexions[-1]
    connexion.pousser("[1, 2]")
    connexion.pousser('"texte"')
    connexion.pousser(b"\xff\xd8 seconde image")

    def seconde() -> bool:
        trame = flux.derniere_trame()
        return trame is not None and trame.donnees == b"\xff\xd8 seconde image"

    _attendre(seconde)
    flux.fermer()


def _rejeu() -> AppareilRejeu:
    return AppareilRejeu("rejeu", CAPACITES_ALIREMOTE, MODELE_COUT_ALIREMOTE, [b"\xff\xd8 a"])


def test_le_flux_du_rejeu_se_coupe_comme_celui_d_ali() -> None:
    appareil = _rejeu()
    flux = appareil.flux()
    assert flux is not None
    flux.ouvrir()
    assert flux.derniere_trame() is not None
    flux.couper()
    with pytest.raises(DiffusionCoupee):
        flux.derniere_trame()
    flux.fermer()
    flux.ouvrir()
    assert flux.derniere_trame() is not None, "rouvrir repart d'un flux sain"
    flux.fermer()


def test_le_capteur_retombe_sur_la_capture_quand_le_flux_est_coupe() -> None:
    appareil = _rejeu()
    flux = appareil.flux()
    assert flux is not None
    flux.ouvrir()
    flux.couper()
    # Le flux coupe leve : une image ne peut venir que de la capture a la demande.
    observation = CapteurAppareil(appareil).observer(BesoinPerception.TRAME)
    assert observation.image is not None
    flux.fermer()


def test_le_relais_mjpeg_s_arrete_quand_le_flux_est_coupe() -> None:
    plateforme = PlateformeRejeu([_rejeu()], MODELE_COUT_ALIREMOTE)
    registre = RegistreAppareils(lambda: plateforme, nettoyage_auto=False, ips=50.0)
    parties = registre.regarder("rejeu")
    assert b"\xff\xd8" in next(parties)
    flux = plateforme.appareil("rejeu").flux()
    assert flux is not None
    with capture_logs() as journaux:
        flux.couper()
        reste = list(parties)
    assert reste == [] or all(b"\xff\xd8" in p for p in reste)
    assert any(j["event"] == "appareil.flux_coupe" for j in journaux)
    registre.fermer()


# -- registre des telephones -----------------------------------------------------


def _registre_de_deux() -> tuple[RegistreAppareils, list[float], list[AppareilRejeu]]:
    appareils = [
        AppareilRejeu(f"rejeu-{n}", CAPACITES_ALIREMOTE, MODELE_COUT_ALIREMOTE, [b"\xff\xd8"])
        for n in (1, 2)
    ]
    plateforme = PlateformeRejeu(appareils, MODELE_COUT_ALIREMOTE)
    horloge = [1000.0]
    registre = RegistreAppareils(
        lambda: plateforme,
        nettoyage_auto=False,
        horloge=lambda: horloge[0],
        inactivite_session_s=120,
        abandon_flux_s=10_000,
    )
    return registre, horloge, appareils


def test_un_telephone_en_panne_ne_bloque_pas_le_nettoyage_des_autres() -> None:
    registre, horloge, (premier, second) = _registre_de_deux()
    registre.prendre("rejeu-1", "test")
    registre.prendre("rejeu-2", "test")
    flux = premier.flux()
    assert flux is not None

    def ouverture_en_panne() -> None:
        raise ConnectionError("boitier injoignable")

    # Un spectateur regarde encore le premier : rendre sa session rouvre son flux, qui echoue.
    registre.regarder("rejeu-1")
    flux.ouvrir = ouverture_en_panne  # type: ignore[method-assign]
    horloge[0] += 121
    with capture_logs() as journaux:
        registre.nettoyer()
    assert second.etiquette is None, "le second telephone a bien ete rendu"
    assert any(
        j["event"] == "appareil.nettoyage_echoue" and j["appareil"] == "rejeu-1"
        for j in journaux
    )
    registre.fermer()


def test_une_liberation_ratee_a_l_arret_est_journalisee() -> None:
    registre, _horloge, (premier, second) = _registre_de_deux()
    registre.prendre("rejeu-1", "test")
    registre.prendre("rejeu-2", "test")

    def fermeture_en_panne() -> None:
        raise ConnectionError("DELETE perdu")

    premier.fermer = fermeture_en_panne  # type: ignore[method-assign]
    with capture_logs() as journaux:
        registre.fermer()
    assert second.etiquette is None
    assert any(
        j["event"] == "appareil.liberation_echouee" and j["appareil"] == "rejeu-1"
        for j in journaux
    )


# -- liberation ------------------------------------------------------------------


def test_une_session_mal_rendue_est_journalisee_sans_lever(serveur: ServeurAli) -> None:
    appareil = _plateforme(serveur).appareil(IDENTIFIANT)
    appareil.ouvrir("test")
    serveur.injecter(
        Panne("DELETE", "/control-session", 0, "", coupure=httpx.ConnectError, fois=10)
    )
    with capture_logs() as journaux:
        appareil.fermer()
    echecs = [j for j in journaux if j["event"] == "aliremote.liberation_echouee"]
    assert len(echecs) == 1 and echecs[0]["appareil"] == IDENTIFIANT
    assert echecs[0]["quoi"] == "session_controle"
    assert len(_requetes(serveur, "DELETE", "/control-session")) == 4


def test_une_liberation_coupee_au_reveil_est_reprise(serveur: ServeurAli) -> None:
    # Essai du 2026-11-12 : au reveil de l'ordinateur, le reseau n'etait pas revenu et
    # l'unique DELETE est parti dans le vide ; le bail n'a expire que de lui-meme.
    plateforme = _plateforme(serveur)
    attentes: list[float] = []
    plateforme.client.attendre = attentes.append
    appareil = plateforme.appareil(IDENTIFIANT)
    appareil.ouvrir("test")
    serveur.injecter(
        Panne("DELETE", "/control-session", 0, "", coupure=httpx.ConnectError, fois=2)
    )
    with capture_logs() as journaux:
        appareil.fermer()
    assert not [j for j in journaux if j["event"] == "aliremote.liberation_echouee"]
    assert len(_requetes(serveur, "DELETE", "/control-session")) == 3
    assert attentes == [2.0, 5.0]
    assert appareil.etiquette is None


# -- ce que l'interface en garde -------------------------------------------------


def test_l_echec_garde_le_code_d_origine_et_le_delai() -> None:
    echec = traduire_erreur(
        LimiteDebit("trop vite", reessayer_dans_s=2.0, code_plateforme="rate_limited")
    )
    assert echec.erreurs[0]["code"] == "plateforme.limite_debit"
    assert echec.donnees == {"code_plateforme": "rate_limited", "reessayer_dans_s": 2.0}
    echec = traduire_erreur(PlateformeInjoignable("coupure", effet_incertain=True))
    assert echec.donnees == {"effet_incertain": True}
    assert echec.statut_http == 504


def test_chaque_erreur_de_plateforme_a_un_statut_http() -> None:
    classes: list[Any] = [
        c
        for c in vars(erreurs).values()
        if isinstance(c, type) and issubclass(c, ErreurPlateforme)
    ]
    manquants = {c.code for c in classes} - set(STATUT_HTTP)
    assert not manquants, manquants
