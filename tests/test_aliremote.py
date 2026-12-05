"""L'adaptateur ALI Remote contre le faux serveur : traduction, erreurs, plafond, canaux.

Aucun reseau, aucun credit. Ce que la suite de contrat commune verifie deja
(session rendue, socle jouable, refus gratuit) n'est pas repete ici ; on teste ce
qui est propre a ALI.
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

import httpx
import pytest

from insta_sender.geste.pilotes import PiloteRest, PiloteTempsReel, choisir_pilote
from insta_sender.geste.trajectoire import Trajectoire, TypeGeste
from insta_sender.transport.aliremote import AppareilAli, PlateformeAli, depuis_options
from insta_sender.transport.aliremote.client import URL_DEFAUT
from insta_sender.transport.aliremote.traduction import vers_action
from insta_sender.transport.appareil import session_appareil
from insta_sender.transport.consommation import Poste
from insta_sender.transport.erreurs import (
    AccesRefuse,
    AppareilHorsLigne,
    AppareilInconnu,
    AppareilSansReponse,
    ControleRepris,
    ErreurPlateforme,
    ForfaitEpuise,
    LimiteDebit,
    PlateformeInjoignable,
    PrimitiveNonSupportee,
)
from insta_sender.transport.modeles import (
    AppuiLong,
    Balayage,
    Chemin,
    Defilement,
    NomTouche,
    OuvrirApplication,
    Recentrer,
    Tap,
    Texte,
    Touche,
)
from tests.aliremote_simule import CLE, Panne, ServeurAli, TelephoneSimule

IDENTIFIANT = "ph_simule_01"


@pytest.fixture
def serveur() -> ServeurAli:
    return ServeurAli()


def _plateforme(serveur: ServeurAli, **options: Any) -> PlateformeAli:
    options.setdefault("temps_reel", False)
    plateforme = depuis_options(
        cle=CLE,
        url=URL_DEFAUT,
        transport=serveur.transport(),
        fabrique_ws=serveur.fabrique_ws,
        **options,
    )
    plateforme.client.attendre = lambda _secondes: None
    return plateforme


def _appareil(serveur: ServeurAli, **options: Any) -> AppareilAli:
    return _plateforme(serveur, **options).appareil(IDENTIFIANT)


def _requetes(serveur: ServeurAli, methode: str, suffixe: str) -> list[Any]:
    return [r for r in serveur.requetes if r.method == methode and r.url.path.endswith(suffixe)]


def _attendre(condition: Any, delai_s: float = 2.0) -> bool:
    fin = time.monotonic() + delai_s
    while time.monotonic() < fin:
        if condition():
            return True
        time.sleep(0.01)
    return False


# -- traduction ------------------------------------------------------------------


@pytest.mark.parametrize(
    ("primitive", "attendu"),
    [
        (Tap(10, 20), {"type": "tap", "x": 10, "y": 20}),
        (AppuiLong(10, 20, 800), {"type": "long_press", "x": 10, "y": 20, "hold_ms": 800}),
        (
            Balayage(1, 2, 3, 4),
            {"type": "swipe", "x1": 1, "y1": 2, "x2": 3, "y2": 4, "precise": True},
        ),
        (
            Defilement(5, 6, -300),
            {"type": "scroll", "x": 5, "y": 6, "dy": -300, "precise": True},
        ),
        (Texte("salut"), {"type": "text", "text": "salut"}),
        (Touche(NomTouche.ACCUEIL), {"type": "press", "name": "home"}),
        (Touche(NomTouche.MULTITACHE), {"type": "press", "name": "appswitcher"}),
        (OuvrirApplication("instagram"), {"type": "app_launch", "url": "instagram://"}),
        (Recentrer(), {"type": "calibrate"}),
    ],
)
def test_chaque_primitive_a_son_action(primitive: Any, attendu: dict[str, Any]) -> None:
    assert vers_action(primitive) == attendu


@pytest.mark.parametrize(
    "primitive",
    [Tap(1, 1, 80), Chemin(((0, 0), (5, 5)), 100), OuvrirApplication("reglages")],
    ids=["tap_avec_duree", "chemin", "application_inconnue"],
)
def test_ce_qu_ali_ne_sait_pas_faire_est_refuse(primitive: Any) -> None:
    with pytest.raises(PrimitiveNonSupportee):
        vers_action(primitive)


# -- appels et erreurs -------------------------------------------------------------


def test_la_cle_va_dans_l_en_tete_jamais_dans_l_adresse(serveur: ServeurAli) -> None:
    appareil = _appareil(serveur)
    appareil.executer(Tap(10, 10))
    appareil.capture()
    assert serveur.requetes
    for requete in serveur.requetes:
        assert requete.headers["Authorization"] == f"Bearer {CLE}"
        assert CLE not in str(requete.url)


def test_une_cle_absente_est_refusee_avant_tout_appel() -> None:
    with pytest.raises(AccesRefuse):
        depuis_options(cle="", url=URL_DEFAUT, temps_reel=False)


def test_la_cle_se_lit_sous_ses_deux_noms(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from insta_sender.configuration.parametres import Parametres

    for nom in ("INSTA_ALIREMOTE_CLE", "ALIREMOTE_APIKEY"):
        monkeypatch.delenv(nom, raising=False)
    env = tmp_path / ".env"
    env.write_text("ALIREMOTE_APIKEY=ali_live_ancien_nom\n", encoding="utf-8")
    cle = Parametres(_env_file=env).aliremote_cle  # type: ignore[call-arg]
    assert cle is not None and cle.get_secret_value() == "ali_live_ancien_nom"
    env.write_text(
        "ALIREMOTE_APIKEY=ali_live_ancien_nom\nINSTA_ALIREMOTE_CLE=ali_live_projet\n",
        encoding="utf-8",
    )
    cle = Parametres(_env_file=env).aliremote_cle  # type: ignore[call-arg]
    assert cle is not None and cle.get_secret_value() == "ali_live_projet", (
        "le nom du projet prime"
    )
    cle = Parametres(_env_file=None, aliremote_cle="ali_live_par_nom").aliremote_cle  # type: ignore[call-arg]
    assert cle is not None and cle.get_secret_value() == "ali_live_par_nom"


def test_la_taille_de_capture_vient_du_telephone() -> None:
    serveur = ServeurAli({"ph_x": TelephoneSimule("ph_x", "x", largeur=405, hauteur=720)})
    appareil = _plateforme(serveur).appareil("ph_x")
    assert (appareil.capacites.largeur, appareil.capacites.hauteur) == (405, 720)
    capture = appareil.capture()
    assert (capture.largeur, capture.hauteur) == (405, 720)


def test_une_reponse_202_n_est_pas_confirmee(serveur: ServeurAli) -> None:
    serveur.statut_actions = 202
    accuse = _appareil(serveur).executer(Balayage(100, 900, 100, 300))
    assert accuse.confirme is False and accuse.effet_observe is False


def test_un_geste_n_est_jamais_dit_observe(serveur: ServeurAli) -> None:
    appareil = _appareil(serveur)
    assert appareil.executer(Balayage(100, 900, 100, 300)).effet_observe is False
    assert appareil.executer(Tap(10, 10)).effet_observe is None


@pytest.mark.parametrize(
    ("statut", "code", "classe"),
    [
        (503, "device_offline", AppareilHorsLigne),
        (409, "device_in_use", ControleRepris),
        (402, "credits_exhausted", ForfaitEpuise),
        (429, "quota_exceeded", ForfaitEpuise),
        (403, "key_unscoped", AccesRefuse),
        (403, "scope_required", AccesRefuse),
        (409, "device_not_provisioned_for_action", AppareilSansReponse),
        (422, "command_rejected", ErreurPlateforme),
    ],
)
def test_chaque_code_ali_devient_notre_erreur(
    serveur: ServeurAli, statut: int, code: str, classe: type[ErreurPlateforme]
) -> None:
    appareil = _appareil(serveur)
    serveur.injecter(Panne("POST", "/actions", statut, code))
    with pytest.raises(classe) as erreur:
        appareil.executer(Tap(10, 10))
    assert erreur.value.code_plateforme == code
    assert "req_simule" in erreur.value.message


def test_un_telephone_inconnu_est_appareil_inconnu(serveur: ServeurAli) -> None:
    with pytest.raises(AppareilInconnu):
        _plateforme(serveur).appareil("ph_absent")


def test_une_limite_de_debit_est_reprise_une_fois_avec_la_meme_cle(serveur: ServeurAli) -> None:
    plateforme = _plateforme(serveur)
    attentes: list[float] = []
    plateforme.client.attendre = attentes.append
    appareil = plateforme.appareil(IDENTIFIANT)
    serveur.injecter(Panne("POST", "/actions", 429, "rate_limited", retry_after=0.25))
    appareil.executer(Tap(10, 10))
    assert attentes == [0.25]
    cles = {r.headers["Idempotency-Key"] for r in _requetes(serveur, "POST", "/actions")}
    assert len(_requetes(serveur, "POST", "/actions")) == 2 and len(cles) == 1


def test_deux_limites_de_debit_de_suite_remontent(serveur: ServeurAli) -> None:
    appareil = _appareil(serveur)
    serveur.injecter(Panne("POST", "/actions", 429, "rate_limited", retry_after=0.1, fois=2))
    with pytest.raises(LimiteDebit):
        appareil.executer(Tap(10, 10))


def test_l_aide_muette_n_est_jamais_reprise_en_boucle(serveur: ServeurAli) -> None:
    appareil = _appareil(serveur)
    serveur.injecter(Panne("POST", "/actions", 409, "device_not_provisioned_for_action"))
    with pytest.raises(AppareilSansReponse):
        appareil.executer(Texte("bonjour"))
    assert len(_requetes(serveur, "POST", "/actions")) == 1


def test_une_personne_qui_prend_la_main_arrete_l_adaptateur(serveur: ServeurAli) -> None:
    appareil = _appareil(serveur)
    serveur.telephones[IDENTIFIANT].detenteur = "person"
    with pytest.raises(ControleRepris):
        appareil.executer(Tap(10, 10))


# -- plafond et credits ------------------------------------------------------------


def test_le_plafond_refuse_avant_d_envoyer(serveur: ServeurAli) -> None:
    # 1 credit de lecture du telephone, puis 2 par tap : le troisieme tap passerait a 7.
    appareil = _appareil(serveur, plafond_credits=5)
    appareil.executer(Tap(10, 10))
    appareil.executer(Tap(10, 10))
    with pytest.raises(ForfaitEpuise, match="rien n'a ete envoye"):
        appareil.executer(Tap(10, 10))
    assert len(serveur.actions) == 2
    assert serveur.credits(IDENTIFIANT) == 5


def test_la_consommation_est_celle_du_serveur(serveur: ServeurAli) -> None:
    appareil = _appareil(serveur)
    appareil.executer(Tap(10, 10))
    appareil.capture()
    assert appareil.consommation().compteurs == {"credits": 1 + 2 + 10}
    assert appareil.consommation().remise_a_zero == "2026-11-10T00:00:00Z"
    assert sum(appareil.estimation.compteurs.values()) == 13


def test_les_prix_viennent_du_compte(serveur: ServeurAli) -> None:
    serveur.prix["actions"] = 3
    assert _plateforme(serveur).modele_cout.charge(Poste.ACTION) == {"credits": 3.0}


def test_l_inventaire_suit_les_pages(serveur: ServeurAli) -> None:
    serveur.telephones = {f"ph_{i}": TelephoneSimule(f"ph_{i}", str(i)) for i in range(5)}
    serveur.taille_page = 2
    plateforme = _plateforme(serveur)
    assert [d.identifiant for d in plateforme.lister_appareils()] == [
        f"ph_{i}" for i in range(5)
    ]


# -- session, flux, canal live -----------------------------------------------------


def test_la_session_est_declaree_puis_relachee_meme_en_echec(serveur: ServeurAli) -> None:
    appareil = _appareil(serveur)
    flux = appareil.flux()
    with pytest.raises(RuntimeError), session_appareil(appareil, "insta-sender test"):
        flux.ouvrir()
        assert flux.derniere_trame() is not None
        raise RuntimeError("panne")
    assert json.loads(_requetes(serveur, "POST", "/control-session")[0].content) == {
        "label": "insta-sender test"
    }
    assert _requetes(serveur, "DELETE", "/control-session")
    assert serveur.telephones[IDENTIFIANT].detenteur == "free"
    assert all(connexion.fermee for connexion in serveur.connexions)


def test_le_flux_s_authentifie_par_en_tete_et_accuse_chaque_image(serveur: ServeurAli) -> None:
    appareil = _appareil(serveur)
    flux = appareil.flux()
    flux.ouvrir()
    (connexion,) = serveur.connexions
    assert connexion.url.startswith("wss://") and connexion.url.endswith("/stream?fps=2")
    assert connexion.entetes == {"Authorization": f"Bearer {CLE}"}
    assert _attendre(lambda: {"type": "ack"} in connexion.messages_envoyes())
    flux.fermer()
    assert flux.derniere_trame() is None
    assert appareil.estimation.compteurs["credits"] >= 20, "une minute de flux entamee"


def test_le_flux_se_reconnecte_quand_le_serveur_l_annonce(serveur: ServeurAli) -> None:
    flux = _appareil(serveur).flux()
    flux.ouvrir()
    serveur.connexions[0].pousser(json.dumps({"type": "closing", "reconnect": True}))
    assert _attendre(lambda: len(serveur.connexions) == 2)
    flux.fermer()


def test_le_canal_live_porte_le_pointeur(serveur: ServeurAli) -> None:
    appareil = _appareil(serveur, temps_reel=True)
    with session_appareil(appareil, "test live"):
        canal = appareil.pointeur_temps_reel()
        assert canal is not None and appareil.capacites.pointeur_hz == canal.cadence_max_hz
        assert isinstance(choisir_pilote(appareil), PiloteTempsReel)
        canal.deplacer(10, 20, True)
        canal.deplacer(10, 20, False)
        (controle,) = serveur.connexions
        envoyes = controle.messages_envoyes()
        assert envoyes[0] == {"type": "auth", "token": "jeton_live"}
        assert [m["data"]["buttons"] for m in envoyes[1:]] == [1, 0]
        assert envoyes[1]["device_id"] == "ref_" + IDENTIFIANT
    assert _requetes(serveur, "DELETE", "/live/11111111-2222-3333-4444-555555555555")
    assert appareil.pointeur_temps_reel() is None and appareil.capacites.pointeur_hz == 0


def test_sans_live_on_retombe_sur_le_pilote_rest(serveur: ServeurAli) -> None:
    serveur.telephones[IDENTIFIANT].live_disponible = False
    appareil = _appareil(serveur, temps_reel=True)
    with session_appareil(appareil, "test live"):
        assert appareil.pointeur_temps_reel() is None
        pilote = choisir_pilote(appareil)
        assert isinstance(pilote, PiloteRest)
        balayage = Trajectoire(TypeGeste.BALAYAGE, ((0, 0.5, 0.8), (300, 0.5, 0.2)))
        pilote.jouer(balayage)
    assert serveur.actions[-1]["type"] == "swipe" and serveur.actions[-1]["precise"] is True


def test_un_media_est_depose_au_stockage_sans_la_cle(
    serveur: ServeurAli, tmp_path: Path
) -> None:
    fichier = tmp_path / "photo.jpg"
    fichier.write_bytes(b"\xff\xd8 photo")
    media = _appareil(serveur).envoyer_media(fichier, intervalle_s=0)
    assert media.reference == "asset_simule" and media.octets == len(b"\xff\xd8 photo")
    (depot,) = [r for r in serveur.requetes if r.url.host == "stockage.simule"]
    assert depot.method == "PUT" and depot.headers["Content-Type"] == "image/jpeg"
    assert "Authorization" not in depot.headers
    assert _requetes(serveur, "POST", "/media/asset_simule/complete")


class ServeurSansStockage(ServeurAli):
    """Le stockage ne repond pas : la connexion tombe au depot."""

    def repondre(self, requete: httpx.Request) -> httpx.Response:
        if requete.url.host == "stockage.simule":
            self.requetes.append(requete)
            raise httpx.ConnectError("coupure simulee", request=requete)
        return super().repondre(requete)


def test_une_coupure_au_depot_devient_plateforme_injoignable(tmp_path: Path) -> None:
    """Avant le 2026-12-06, la coupure `httpx` sortait brute de l'adaptateur."""
    fichier = tmp_path / "photo.jpg"
    fichier.write_bytes(b"\xff\xd8 photo")
    with pytest.raises(PlateformeInjoignable, match="depot vers le stockage") as erreur:
        _appareil(ServeurSansStockage()).envoyer_media(fichier, intervalle_s=0)
    assert erreur.value.effet_incertain


@pytest.mark.parametrize(
    "corps",
    [
        httpx.Response(200, json=["pas", "un", "objet"]),
        httpx.Response(200, content=b"<html>pas du JSON</html>"),
        httpx.Response(200, json={"devices": {IDENTIFIANT: {"tap": {"credits": "beaucoup"}}}}),
    ],
)
def test_un_usage_illisible_devient_une_erreur_de_plateforme(
    serveur: ServeurAli, corps: httpx.Response, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Le transport traduit a sa frontiere : les appelants n'attrapent qu'`ErreurPlateforme`."""
    appareil = _appareil(serveur)
    monkeypatch.setattr(serveur, "_usage", lambda: corps)
    with pytest.raises(ErreurPlateforme, match="reponse illisible") as erreur:
        appareil.consommation()
    assert erreur.value.code_plateforme == "reponse_illisible"


def _envoyer(appareil: AppareilAli, tmp_path: Path, nom: str) -> str:
    fichier = tmp_path / nom
    fichier.write_bytes(b"\xff\xd8 " + nom.encode())
    return appareil.envoyer_media(fichier, intervalle_s=0).reference


def test_un_media_se_retire_et_le_retrait_est_attendu(
    serveur: ServeurAli, tmp_path: Path
) -> None:
    appareil = _appareil(serveur)
    reference = _envoyer(appareil, tmp_path, "photo.jpg")
    appareil.retirer_media(reference, intervalle_s=0)
    (retrait,) = _requetes(serveur, "DELETE", f"/media/{reference}")
    assert retrait.headers.get("Idempotency-Key")
    assert serveur.medias[reference] == "removed"
    assert [m.present for m in appareil.lister_medias()] == [False]


def test_retirer_un_media_deja_parti_ne_leve_pas(serveur: ServeurAli, tmp_path: Path) -> None:
    appareil = _appareil(serveur)
    reference = _envoyer(appareil, tmp_path, "photo.jpg")
    appareil.retirer_media(reference, intervalle_s=0)
    appareil.retirer_media(reference, intervalle_s=0)  # 404 not_found : deja fait


def test_un_retrait_non_confirme_laisse_le_media_tenu_pour_present(
    serveur: ServeurAli, tmp_path: Path
) -> None:
    appareil = _appareil(serveur)
    reference = _envoyer(appareil, tmp_path, "photo.jpg")
    serveur.statut_retrait = "delivered"
    with pytest.raises(ErreurPlateforme) as erreur:
        appareil.retirer_media(reference, intervalle_s=0)
    assert erreur.value.code_plateforme == "removal_unconfirmed"
    assert appareil.lister_medias()[0].present


def test_un_retrait_bloque_finit_sans_reponse(serveur: ServeurAli, tmp_path: Path) -> None:
    # La fenetre « Delete Always » d'iOS jamais repondue : le retrait reste en `removing`.
    appareil = _appareil(serveur)
    reference = _envoyer(appareil, tmp_path, "photo.jpg")
    serveur.statut_retrait = "removing"
    with pytest.raises(AppareilSansReponse, match="Delete Always"):
        appareil.retirer_media(reference, delai_s=0, intervalle_s=0)


def test_la_liste_des_medias_va_du_plus_recent_au_plus_ancien(
    serveur: ServeurAli, tmp_path: Path
) -> None:
    appareil = _appareil(serveur)
    premier = _envoyer(appareil, tmp_path, "a.jpg")
    second = _envoyer(appareil, tmp_path, "b.jpg")
    assert [m.reference for m in appareil.lister_medias()] == [second, premier]
    assert all(m.present for m in appareil.lister_medias())


def test_un_echec_de_livraison_passager_n_est_pas_cru(
    serveur: ServeurAli, tmp_path: Path
) -> None:
    serveur.echecs_de_livraison = 2
    media = _envoyer(_appareil(serveur), tmp_path, "photo.jpg")
    assert media == "asset_simule"


def test_un_echec_de_livraison_qui_dure_remonte_avec_la_reference(
    serveur: ServeurAli, tmp_path: Path
) -> None:
    serveur.echecs_de_livraison = 1_000
    fichier = tmp_path / "photo.jpg"
    fichier.write_bytes(b"\xff\xd8 photo")
    with pytest.raises(ErreurPlateforme, match="asset_simule") as erreur:
        _appareil(serveur).envoyer_media(fichier, intervalle_s=0, grace_echec_s=0)
    assert erreur.value.code_plateforme == "unconfirmed"


def test_les_credits_de_l_agence_se_lisent_avec_ceux_des_autres_cles(
    serveur: ServeurAli,
) -> None:
    serveur.credits_autres_cles = 4_000
    appareil = _appareil(serveur)
    appareil.capture()
    agence = appareil.consommation_agence()
    assert agence.inclus == 6_000 * len(serveur.telephones) + 2_500
    assert agence.utilises == serveur.credits(IDENTIFIANT) + 4_000 > 4_000
