"""L'appareil GeeLark et le balayage, couverts sans telephone : un faux client rejoue l'API.

Le point verifie avant tout le reste : le bail est pris avant l'allumage, rendu
seulement apres un arret confirme, et conserve quand l'arret est refuse.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest

from insta_sender.persistance.baux import Bail, DepotBaux, bail_vivant
from insta_sender.transport.appareil_geelark import AppareilGeelark, ErreurAppareil
from insta_sender.transport.balayage import eteindre_orphelins, eteindre_tout
from insta_sender.transport.client_geelark import (
    AuthJeton,
    ClientGeelark,
    CoordonneesAdb,
    EchecLot,
    ErreurGeelark,
    EtatAdb,
    ResultatLot,
    SansLimite,
    StatutTelephone,
    Telephone,
)

COORDS = CoordonneesAdb("t1", "10.0.0.1", 25219, "8c1da4")
PRET = EtatAdb({"t1": COORDS}, {})
PAS_PRET = EtatAdb({}, {"t1": 42002})


class _Horloge:
    """Une horloge que `dormir` fait avancer : aucun sommeil reel dans les tests."""

    def __init__(self) -> None:
        self.t = 100.0

    def lire(self) -> float:
        return self.t

    def dormir(self, duree: float) -> None:
        self.t += duree


class _FauxClient:
    """Rejoue l'API GeeLark : sequences de statuts et de coordonnees, codes de refus."""

    def __init__(
        self,
        statuts: Sequence[StatutTelephone | None] = (StatutTelephone.DEMARRE,),
        adb: Sequence[EtatAdb] = (PRET,),
        code_demarrage: int = 0,
        code_arret: int = 0,
        code_root: int = 0,
        captures: Sequence[tuple[int, str | None]] = ((2, "https://lien/capture.png"),),
        allumes: Sequence[str] = (),
    ) -> None:
        self._statuts = list(statuts)
        self._adb = list(adb)
        self._captures = list(captures)
        self.code_demarrage = code_demarrage
        self.code_arret = code_arret
        self.code_root = code_root
        self.allumes = list(allumes)
        self.appels: list[tuple[str, Any]] = []
        self.baux: DepotBaux | None = None
        """Le depot que l'appareil utilise, pour voir les baux au moment du demarrage."""
        self.baux_au_demarrage: list[str] | None = None

    def _lot(self, ids: Sequence[str], code: int) -> ResultatLot:
        if code == 0:
            return ResultatLot(tuple(ids), ())
        return ResultatLot((), tuple(EchecLot(i, code, f"code {code}") for i in ids))

    def demarrer_telephones(self, ids: Sequence[str]) -> ResultatLot:
        self.appels.append(("demarrer", list(ids)))
        if self.baux is not None:
            self.baux_au_demarrage = [b.telephone for b in self.baux.actifs()]
        return self._lot(ids, self.code_demarrage)

    def arreter_telephones(self, ids: Sequence[str]) -> ResultatLot:
        self.appels.append(("arreter", list(ids)))
        return self._lot(ids, self.code_arret)

    def statuts(self, ids: Sequence[str]) -> dict[str, StatutTelephone]:
        self.appels.append(("statuts", list(ids)))
        statut = self._statuts.pop(0) if len(self._statuts) > 1 else self._statuts[0]
        return {} if statut is None else dict.fromkeys(ids, statut)

    def activer_root(self, ids: Sequence[str], ouvert: bool = True) -> ResultatLot:
        self.appels.append(("root", list(ids)))
        return self._lot(ids, self.code_root)

    def activer_adb(self, ids: Sequence[str], ouvert: bool = True) -> None:
        self.appels.append(("adb", list(ids)))

    def coordonnees_adb(self, ids: Sequence[str]) -> EtatAdb:
        self.appels.append(("coordonnees", list(ids)))
        return self._adb.pop(0) if len(self._adb) > 1 else self._adb[0]

    def executer_shell(self, identifiant: str, commande: str) -> tuple[bool, str]:
        self.appels.append(("shell_api", commande))
        return True, f"api:{commande}"

    def demander_capture(self, identifiant: str) -> str:
        self.appels.append(("capture", identifiant))
        return "cap1"

    def resultat_capture(self, tache: str) -> tuple[int, str | None]:
        return self._captures.pop(0) if len(self._captures) > 1 else self._captures[0]

    def lister_telephones(self, **_: Any) -> list[Telephone]:
        return [Telephone(i, i, StatutTelephone.DEMARRE, None, None, {}) for i in self.allumes]


class _FauxSession:
    def __init__(self, adresse: str, echoue: bool = False) -> None:
        self.adresse = adresse
        self.echoue = echoue
        self.connectee = False
        self.commandes: list[str] = []

    def connecter(self) -> None:
        if self.echoue:
            from insta_sender.transport.session_adb import ErreurAdb

            raise ErreurAdb("glogin refuse")
        self.connectee = True

    def deconnecter(self) -> None:
        self.connectee = False

    def shell(self, commande: str, delai_s: float | None = None) -> str:
        self.commandes.append(commande)
        return f"adb:{commande}"

    def capture_ecran(self) -> bytes:
        return b"PNG-adb"

    def pousser(self, local: Path, distant: str) -> None:
        self.commandes.append(f"push {distant}")

    def tirer(self, distant: str, local: Path) -> None:
        self.commandes.append(f"pull {distant}")


def _appareil(
    client: _FauxClient, baux: DepotBaux, horloge: _Horloge, session_echoue: bool = False
) -> tuple[AppareilGeelark, dict[str, _FauxSession]]:
    sessions: dict[str, _FauxSession] = {}
    client.baux = baux

    def fabrique(coordonnees: CoordonneesAdb) -> Any:
        sessions["s"] = _FauxSession(coordonnees.adresse, session_echoue)
        return sessions["s"]

    appareil = AppareilGeelark(
        "t1",
        client,  # type: ignore[arg-type]
        baux,
        fabrique_session=fabrique,
        delai_demarrage_s=30.0,
        delai_adb_s=12.0,
        pas_s=3.0,
        horloge=horloge.lire,
        dormir=horloge.dormir,
        preparer_serveur_adb=lambda: None,
        telecharger=lambda lien: f"PNG-api:{lien}".encode(),
    )
    return appareil, sessions


def _noms(client: _FauxClient) -> list[str]:
    return [nom for nom, _ in client.appels]


def test_la_sequence_nominale_et_le_bail(tmp_path: Path) -> None:
    """Allumer, attendre, root, ADB, glogin ; le bail vit jusqu'a l'arret confirme."""
    client = _FauxClient(
        statuts=[StatutTelephone.EN_DEMARRAGE, StatutTelephone.DEMARRE], adb=[PAS_PRET, PRET]
    )
    baux = DepotBaux(tmp_path)
    horloge = _Horloge()
    appareil, sessions = _appareil(client, baux, horloge)

    appareil.demarrer()

    # Le bail existait deja quand /phone/start est parti : un processus tue entre la
    # reponse et l'ecriture d'un bail tardif laisserait un telephone facture invisible.
    assert client.baux_au_demarrage == ["t1"]
    assert _noms(client) == [
        "demarrer",
        "statuts",
        "statuts",
        "root",
        "adb",
        "coordonnees",
        "coordonnees",
    ]
    assert sessions["s"].adresse == "10.0.0.1:25219" and sessions["s"].connectee
    assert [b.telephone for b in baux.actifs()] == ["t1"]
    assert appareil.allume is True
    assert appareil.shell("id") == "adb:id"

    horloge.dormir(120)
    appareil.arreter()
    appareil.arreter()  # idempotent

    assert _noms(client).count("arreter") == 1
    assert baux.actifs() == []
    assert appareil.allume is False
    assert sessions["s"].connectee is False
    assert appareil.minutes_facturees() == pytest.approx((horloge.t - 100.0) / 60.0)


def test_un_telephone_absent_du_statut_pendant_l_allumage_est_attendu(tmp_path: Path) -> None:
    """Observe le 2026-10-03 : entre EN_DEMARRAGE et DEMARRE, /phone/status ne le rend plus."""
    client = _FauxClient(
        statuts=[StatutTelephone.EN_DEMARRAGE, None, None, StatutTelephone.DEMARRE]
    )
    baux = DepotBaux(tmp_path)
    appareil, _ = _appareil(client, baux, _Horloge())
    appareil.demarrer()
    assert _noms(client).count("statuts") == 4
    assert appareil.allume is True
    appareil.arreter()


def test_un_demarrage_refuse_eteint_et_rend_le_bail(tmp_path: Path) -> None:
    """Le refus remonte avec son code, et il ne reste ni telephone allume ni bail."""
    client = _FauxClient(code_demarrage=43004)
    baux = DepotBaux(tmp_path)
    appareil, _ = _appareil(client, baux, _Horloge())
    with pytest.raises(ErreurGeelark) as info:
        appareil.demarrer()
    assert info.value.code == 43004
    assert client.baux_au_demarrage == ["t1"]
    assert "arreter" in _noms(client)
    assert baux.actifs() == []


def test_un_telephone_inconnu_ne_laisse_pas_de_bail_indelebile(tmp_path: Path) -> None:
    """42001 au demarrage puis a l'arret : rien a eteindre, le bail est rendu, et c'est
    l'erreur du demarrage qui remonte, pas celle de l'arret."""
    client = _FauxClient(code_demarrage=42001, code_arret=42001)
    baux = DepotBaux(tmp_path)
    appareil, _ = _appareil(client, baux, _Horloge())
    with pytest.raises(ErreurGeelark) as info:
        appareil.demarrer()
    assert info.value.chemin == "/phone/start"
    assert info.value.code == 42001
    assert baux.actifs() == []


def test_un_arret_refuse_apres_un_demarrage_rate_ne_masque_pas_la_cause(
    tmp_path: Path,
) -> None:
    """L'arret echoue a son tour : il est journalise, le bail reste pour le balayage, et
    l'erreur qui remonte est celle du demarrage."""
    client = _FauxClient(code_demarrage=43004, code_arret=43005)
    baux = DepotBaux(tmp_path)
    appareil, _ = _appareil(client, baux, _Horloge())
    with pytest.raises(ErreurGeelark) as info:
        appareil.demarrer()
    assert (info.value.chemin, info.value.code) == ("/phone/start", 43004)
    assert [b.telephone for b in baux.actifs()] == ["t1"]


def test_deja_allume_n_est_pas_un_refus(tmp_path: Path) -> None:
    """43009 « already opened » : on continue comme si l'allumage avait reussi."""
    client = _FauxClient(code_demarrage=43009)
    appareil, sessions = _appareil(client, DepotBaux(tmp_path), _Horloge())
    appareil.demarrer()
    assert sessions["s"].connectee


def test_un_telephone_qui_ne_demarre_jamais_est_eteint(tmp_path: Path) -> None:
    """Passe le delai, on eteint, on rend le bail, et on dit le dernier statut vu."""
    client = _FauxClient(statuts=[StatutTelephone.EN_DEMARRAGE])
    baux = DepotBaux(tmp_path)
    appareil, _ = _appareil(client, baux, _Horloge())
    with pytest.raises(ErreurAppareil, match=r"jamais demarre.*EN_DEMARRAGE"):
        appareil.demarrer()
    assert "arreter" in _noms(client)
    assert baux.actifs() == []


def test_des_coordonnees_adb_jamais_pretes_sont_une_erreur_nommee(tmp_path: Path) -> None:
    """L'ADB est asynchrone ; passe le delai, l'erreur porte le dernier code vu."""
    client = _FauxClient(adb=[PAS_PRET])
    baux = DepotBaux(tmp_path)
    appareil, _ = _appareil(client, baux, _Horloge())
    with pytest.raises(ErreurAppareil, match="dernier code 42002"):
        appareil.demarrer()
    assert "arreter" in _noms(client)
    assert baux.actifs() == []


@pytest.mark.parametrize("code", [42001, 49002])
def test_un_code_adb_definitif_n_attend_pas_le_delai(tmp_path: Path, code: int) -> None:
    """Inconnu ou modele sans ADB : attendre n'y changera rien, et chaque seconde coute."""
    client = _FauxClient(adb=[EtatAdb({}, {"t1": code})])
    baux = DepotBaux(tmp_path)
    appareil, _ = _appareil(client, baux, _Horloge())
    with pytest.raises(ErreurAppareil, match=f"ADB impossible sur t1 : code {code}"):
        appareil.demarrer()
    assert _noms(client).count("coordonnees") == 1
    assert "arreter" in _noms(client)
    assert baux.actifs() == []


def test_un_glogin_refuse_eteint_le_telephone(tmp_path: Path) -> None:
    """Un lien ADB refuse ne laisse pas un telephone allume derriere lui."""
    client = _FauxClient()
    baux = DepotBaux(tmp_path)
    appareil, _ = _appareil(client, baux, _Horloge(), session_echoue=True)
    from insta_sender.transport.session_adb import ErreurAdb

    with pytest.raises(ErreurAdb):
        appareil.demarrer()
    assert "arreter" in _noms(client)
    assert baux.actifs() == []


def test_un_modele_sans_root_est_tolere(tmp_path: Path) -> None:
    """43016 : pas de root sur ce modele. On le note, et on continue vers l'ADB."""
    client = _FauxClient(code_root=43016)
    appareil, sessions = _appareil(client, DepotBaux(tmp_path), _Horloge())
    appareil.demarrer()
    assert appareil.root_refuse is True
    assert sessions["s"].connectee


def test_un_arret_refuse_garde_le_bail(tmp_path: Path) -> None:
    """Le telephone est peut-etre encore allume : le bail reste pour le balayage suivant."""
    client = _FauxClient(code_arret=43005)
    baux = DepotBaux(tmp_path)
    appareil, _ = _appareil(client, baux, _Horloge())
    appareil.demarrer()
    with pytest.raises(ErreurGeelark) as info:
        appareil.arreter()
    assert info.value.code == 43005
    assert [b.telephone for b in baux.actifs()] == ["t1"]
    assert appareil.allume is True


def test_un_arret_sur_un_telephone_deja_eteint_rend_le_bail(tmp_path: Path) -> None:
    """42002 « not running » a l'arret n'est pas une erreur : le but est atteint."""
    client = _FauxClient(code_arret=42002)
    baux = DepotBaux(tmp_path)
    appareil, _ = _appareil(client, baux, _Horloge())
    appareil.demarrer()
    appareil.arreter()
    assert baux.actifs() == []


def test_sans_adb_le_shell_et_la_capture_passent_par_l_api(tmp_path: Path) -> None:
    """Le repli qui permet de sonder un profil dont l'ADB ne s'ouvre pas."""
    client = _FauxClient(captures=[(1, None), (2, "https://lien/c.png")])
    horloge = _Horloge()
    appareil = AppareilGeelark(
        "t1",
        client,  # type: ignore[arg-type]
        DepotBaux(tmp_path),
        avec_adb=False,
        pas_s=1.0,
        horloge=horloge.lire,
        dormir=horloge.dormir,
        preparer_serveur_adb=lambda: None,
        telecharger=lambda lien: f"PNG-api:{lien}".encode(),
    )
    appareil.demarrer()
    assert appareil.session is None
    assert appareil.shell("id") == "api:id"
    assert appareil.capture_ecran() == b"PNG-api:https://lien/c.png"
    with pytest.raises(ErreurAppareil, match="pas de lien ADB"):
        appareil.pousser(tmp_path / "x", "/sdcard/x")
    appareil.arreter()


def test_le_gestionnaire_de_contexte_eteint_meme_sur_exception(tmp_path: Path) -> None:
    """`with` garantit l'arret sur le chemin ordinaire et sur une exception."""
    client = _FauxClient()
    baux = DepotBaux(tmp_path)
    appareil, _ = _appareil(client, baux, _Horloge())
    with pytest.raises(RuntimeError, match="boum"), appareil:
        raise RuntimeError("boum")
    assert "arreter" in _noms(client)
    assert baux.actifs() == []


# ---------------------------------------------------------------------------
# Balayage
# ---------------------------------------------------------------------------


def test_le_balayage_eteint_les_orphelins_et_rend_leurs_baux(tmp_path: Path) -> None:
    """Un bail dont le processus est mort designe un telephone a eteindre."""
    baux = DepotBaux(tmp_path)
    baux.prendre("t1")
    client = _FauxClient()
    assert eteindre_orphelins(client, baux, vivant=lambda _pid: True) == []  # type: ignore[arg-type]
    assert eteindre_orphelins(client, baux, vivant=lambda _pid: False) == [  # type: ignore[arg-type]
        "t1"
    ]
    assert ("arreter", ["t1"]) in client.appels
    assert baux.actifs() == []


def test_un_orphelin_qui_refuse_de_s_eteindre_garde_son_bail(tmp_path: Path) -> None:
    """Le balayage suivant reessaiera : rien n'est oublie en silence."""
    baux = DepotBaux(tmp_path)
    baux.prendre("t1")
    client = _FauxClient(code_arret=43005)
    assert eteindre_orphelins(client, baux, vivant=lambda _pid: False) == []  # type: ignore[arg-type]
    assert [b.telephone for b in baux.actifs()] == ["t1"]


def test_eteindre_tout_vise_les_baux_et_les_telephones_allumes(tmp_path: Path) -> None:
    """La commande de secours : tout ce que le compte montre allume, bail ou pas."""
    baux = DepotBaux(tmp_path)
    baux.prendre("t1")
    client = _FauxClient(allumes=["t9"])
    assert eteindre_tout(client, baux) == ["t1", "t9"]  # type: ignore[arg-type]


def test_un_numero_de_processus_reattribue_ne_protege_pas_un_bail_mort(tmp_path: Path) -> None:
    """Windows reattribue les numeros : un processus vivant cree a une autre heure est un
    autre processus, et le bail du mort doit etre balaye."""
    baux = DepotBaux(tmp_path)
    vrai = baux.prendre("t1")
    assert vrai.cree_processus is not None
    assert bail_vivant(vrai) is True

    usurpe = Bail(
        vrai.telephone, vrai.processus, vrai.hote, vrai.debut, vrai.cree_processus - 3600
    )
    (tmp_path / "t1.json").write_text(json.dumps(usurpe.vers_dict()), encoding="utf-8")
    assert bail_vivant(usurpe) is False

    client = _FauxClient()
    assert eteindre_orphelins(client, baux) == ["t1"]  # type: ignore[arg-type]
    assert baux.actifs() == []


def test_un_bail_trop_vieux_est_balaye_meme_processus_vivant(tmp_path: Path) -> None:
    """Aucune session ne dure deux heures : au-dela, c'est un oubli, et il coute."""
    baux = DepotBaux(tmp_path)
    baux.prendre("t1", maintenant=datetime(2026, 10, 2, 8, 0, tzinfo=UTC))
    client = _FauxClient()
    plus_tard = datetime(2026, 10, 2, 9, 30, tzinfo=UTC)
    beaucoup_plus_tard = datetime(2026, 10, 2, 10, 30, tzinfo=UTC)
    vivant = lambda _bail: True  # noqa: E731
    assert (
        eteindre_orphelins(
            client,  # type: ignore[arg-type]
            baux,
            vivant=vivant,
            age_max=timedelta(hours=2),
            maintenant=plus_tard,
        )
        == []
    )
    assert eteindre_orphelins(
        client,  # type: ignore[arg-type]
        baux,
        vivant=vivant,
        age_max=timedelta(hours=2),
        maintenant=beaucoup_plus_tard,
    ) == ["t1"]


# ---------------------------------------------------------------------------
# De bout en bout : le vrai client sur un serveur factice
# ---------------------------------------------------------------------------


def test_deja_allume_et_deja_eteint_tiennent_avec_le_vrai_client(tmp_path: Path) -> None:
    """Un seul telephone, donc des lots entierement echoues : 40009 avec 43009 au
    demarrage, 40009 avec 42002 a l'arret. Le cycle passe et le bail est rendu."""
    reponses = {
        "/open/v1/phone/start": {
            "code": 40009,
            "msg": "all failed",
            "data": {"failDetails": [{"code": 43009, "id": "t1", "msg": "already opened"}]},
        },
        "/open/v1/phone/status": {
            "code": 0,
            "data": {"successDetails": [{"id": "t1", "serialName": "a", "status": 0}]},
        },
        "/open/v1/phone/stop": {
            "code": 40009,
            "msg": "all failed",
            "data": {"failDetails": [{"code": 42002, "id": "t1", "msg": "not running"}]},
        },
    }

    def serveur(requete: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200, json={"traceId": "T", "msg": "", **reponses[requete.url.path]}
        )

    client = ClientGeelark(
        AuthJeton("x"),
        transport=httpx.MockTransport(serveur),
        limiteur=SansLimite(),
        dormir=lambda _s: None,
    )
    baux = DepotBaux(tmp_path)
    horloge = _Horloge()
    appareil = AppareilGeelark(
        "t1",
        client,
        baux,
        avec_root=False,
        avec_adb=False,
        horloge=horloge.lire,
        dormir=horloge.dormir,
        preparer_serveur_adb=lambda: None,
    )
    with appareil:
        assert [b.telephone for b in baux.actifs()] == ["t1"]
    assert baux.actifs() == []
    assert baux.actifs() == []
