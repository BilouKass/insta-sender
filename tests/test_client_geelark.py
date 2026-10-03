"""Le client GeeLark, couvert sans reseau : un transport HTTP factice rejoue les reponses.

Les formes rejouees sont celles de la documentation Markdown officielle, verifiee
le 2026-10-01. Le vecteur de signature du mode cle est celui que GeeLark publie.
"""

from __future__ import annotations

import json
import uuid
from collections.abc import Callable
from typing import Any

import httpx
import pytest

from insta_sender.transport.client_geelark import (
    PAGES_MAX,
    AuthCle,
    AuthJeton,
    Chemins,
    ClientGeelark,
    CoordonneesAdb,
    ErreurGeelark,
    ErreurIncertaine,
    ErreurPartielle,
    ErreurQuota,
    ErreurTransitoire,
    LimiteurMemoire,
    SansLimite,
    StatutTache,
    StatutTelephone,
)

Reponse = Callable[[httpx.Request], httpx.Response]


def _enveloppe(code: int = 0, data: Any = None, msg: str = "success") -> httpx.Response:
    return httpx.Response(200, json={"traceId": "T", "code": code, "msg": msg, "data": data})


def _client(
    reponse: Reponse,
    tentatives: int = 4,
    limiteur: Any = None,
    dormir: Callable[[float], None] | None = None,
) -> ClientGeelark:
    """Un client sans attente reelle : limiteur neutre et sommeil de reprise instantane."""
    return ClientGeelark(
        AuthJeton("jeton-secret"),
        transport=httpx.MockTransport(reponse),
        limiteur=limiteur if limiteur is not None else SansLimite(),
        tentatives=tentatives,
        dormir=dormir or (lambda _s: None),
    )


class _Horloge:
    """Une horloge que le sommeil fait avancer, et qui retient chaque sommeil."""

    def __init__(self) -> None:
        self.t = 0.0
        self.sommeils: list[float] = []

    def dormir(self, duree: float) -> None:
        self.sommeils.append(duree)
        self.t += duree


class _LimiteurEnregistreur:
    """Retient chaque passage par le limiteur, pour prouver que le client l'appelle."""

    def __init__(self) -> None:
        self.chemins: list[str] = []

    def attendre(self, chemin: str) -> None:
        self.chemins.append(chemin)


class _Compteur:
    """Enchaine des reponses et retient les requetes recues."""

    def __init__(self, *reponses: httpx.Response) -> None:
        self.reponses = list(reponses)
        self.requetes: list[httpx.Request] = []

    def __call__(self, requete: httpx.Request) -> httpx.Response:
        self.requetes.append(requete)
        return self.reponses.pop(0) if len(self.reponses) > 1 else self.reponses[0]

    def corps(self, index: int = 0) -> Any:
        return json.loads(self.requetes[index].content)


# ---------------------------------------------------------------------------
# Protocole
# ---------------------------------------------------------------------------


def test_un_appel_porte_le_jeton_un_traceid_uuid_et_un_corps_json() -> None:
    """Les trois invariants : POST JSON, `traceId` UUID v4, `Authorization: Bearer`."""
    serveur = _Compteur(_enveloppe(data={"ok": 1}))
    with _client(serveur) as client:
        assert client.appeler(Chemins.TELEPHONES_STATUT, {"ids": ["t1"]}) == {"ok": 1}

    requete = serveur.requetes[0]
    assert requete.method == "POST"
    assert requete.url.path.endswith("/open/v1/phone/status")
    assert requete.headers["Authorization"] == "Bearer jeton-secret"
    assert requete.headers["Content-Type"] == "application/json"
    trace = requete.headers["traceId"]
    assert uuid.UUID(trace).version == 4
    assert trace == trace.upper()
    assert serveur.corps() == {"ids": ["t1"]}


def test_le_code_de_l_enveloppe_fait_foi_meme_en_http_200() -> None:
    """GeeLark repond 200 avec `code` 42001 : c'est une erreur, nommee par son code."""
    serveur = _Compteur(_enveloppe(code=42001, msg="Cloud phone not found"))
    with _client(serveur) as client, pytest.raises(ErreurGeelark) as info:
        client.appeler(Chemins.TELEPHONES_DEMARRER, {"ids": ["t1"]})
    assert info.value.code == 42001
    assert "Cloud phone not found" in str(info.value)
    assert "jeton-secret" not in str(info.value)


def test_un_debit_depasse_attend_la_minute_suivante_avant_de_reessayer() -> None:
    """40007 dit « levee la minute suivante » : une seule reprise, apres soixante secondes.

    Le faux serveur refuse tant que soixante secondes simulees ne sont pas passees.
    Une reprise exponentielle courte retomberait dans la meme minute et echouerait.
    """
    horloge = _Horloge()
    requetes: list[float] = []

    def serveur(_requete: httpx.Request) -> httpx.Response:
        requetes.append(horloge.t)
        if horloge.t < 60.0:
            return _enveloppe(code=40007, msg="Too many requests")
        return _enveloppe(data={"ok": 1})

    with _client(serveur, dormir=horloge.dormir) as client:
        assert client.appeler(Chemins.TELEPHONES_STATUT, {"ids": ["t1"]}) == {"ok": 1}
    assert requetes == [0.0, 60.0]
    assert horloge.sommeils == [60.0]


def test_une_erreur_reseau_reste_sur_une_reprise_courte() -> None:
    """Coupure ou 5xx : l'exponentielle courte, pas la minute reservee au debit."""
    horloge = _Horloge()
    serveur = _Compteur(httpx.Response(503), httpx.Response(503), _enveloppe(data={"ok": 1}))
    with _client(serveur, dormir=horloge.dormir) as client:
        assert client.appeler(Chemins.TELEPHONES_STATUT, {"ids": ["t1"]}) == {"ok": 1}
    assert all(s < 10 for s in horloge.sommeils) and len(horloge.sommeils) == 2


def test_un_blocage_de_deux_heures_ne_se_retente_jamais() -> None:
    """40014 bloque le compte deux heures : reessayer n'arrangerait rien, on s'arrete net."""
    serveur = _Compteur(_enveloppe(code=40014, msg="locked for two hours"))
    with _client(serveur) as client, pytest.raises(ErreurQuota):
        client.appeler(Chemins.TELEPHONES_STATUT, {"ids": ["t1"]})
    assert len(serveur.requetes) == 1


def test_un_serveur_en_erreur_est_retente_jusqu_a_la_limite() -> None:
    """Un 503 est transitoire ; passe le nombre de tentatives, l'erreur remonte telle quelle."""
    serveur = _Compteur(httpx.Response(503, text="indisponible"))
    with _client(serveur, tentatives=3) as client, pytest.raises(ErreurTransitoire):
        client.appeler(Chemins.TELEPHONES_STATUT, {"ids": ["t1"]})
    assert len(serveur.requetes) == 3


def test_une_coupure_reseau_est_transitoire() -> None:
    """Une exception de transport httpx devient une erreur transitoire, donc retentee."""

    def coupe(requete: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("reseau coupe", request=requete)

    with (
        _client(coupe, tentatives=2) as client,
        pytest.raises(ErreurTransitoire, match="reseau coupe"),
    ):
        client.appeler(Chemins.TELEPHONES_STATUT, {"ids": ["t1"]})


def test_un_lot_partiel_porte_le_detail() -> None:
    """40006 : certains identifiants ont echoue, les details sont dans `donnees`."""
    detail = {"failDetails": [{"id": "t2", "code": 42001, "msg": "not found"}]}
    serveur = _Compteur(_enveloppe(code=40006, data=detail, msg="partial"))
    with _client(serveur) as client, pytest.raises(ErreurPartielle) as info:
        client.appeler(Chemins.TELEPHONES_ARRETER, {"ids": ["t1", "t2"]})
    assert info.value.donnees == detail


def test_la_signature_du_mode_cle_reproduit_le_vecteur_officiel() -> None:
    """Le vecteur officiel : SHA-256 de appId + traceId + ts + nonce + cle, en majuscules."""
    auth = AuthCle(
        "eH6gQR4oHr3FsZpI36La01IW",
        "YjmFIUuq0oJgSDJ42fxLEb6R1qjjqf",
        horloge_ms=lambda: 1716972892166,
    )
    entetes = auth.entetes("db6094ab-3797-4186-84d5-b0b58eebad56")
    assert entetes == {
        "appId": "eH6gQR4oHr3FsZpI36La01IW",
        "ts": "1716972892166",
        "nonce": "db6094",
        "sign": "6280C080AF7C3CCE168F15C913E3444A00A618CB0E16038EED9811D6E3366BDD",
    }
    assert "YjmFIUuq0oJgSDJ42fxLEb6R1qjjqf" not in repr(auth)


def test_le_limiteur_dort_quand_la_minute_est_pleine() -> None:
    """Trois appels par minute : le quatrieme attend que le premier ait soixante secondes."""
    horloge = {"t": 1000.0}
    sommeils: list[float] = []

    def dormir(duree: float) -> None:
        sommeils.append(duree)
        horloge["t"] += duree

    limiteur = LimiteurMemoire(
        par_minute=3, marge=1.0, horloge=lambda: horloge["t"], dormir=dormir
    )
    for _ in range(3):
        limiteur.attendre("/phone/status")
    assert sommeils == []
    limiteur.attendre("/phone/status")
    assert len(sommeils) == 1 and 59.9 < sommeils[0] <= 60.1
    # Un autre chemin a sa propre fenetre : la limite est par API.
    limiteur.attendre("/phone/start")
    assert len(sommeils) == 1


def test_le_limiteur_tient_aussi_la_fenetre_d_une_heure() -> None:
    """Trois appels par heure, espaces d'une minute : le quatrieme attend la fin de l'heure."""
    horloge = _Horloge()
    horloge.t = 1000.0
    limiteur = LimiteurMemoire(
        par_minute=1000,
        par_heure=3,
        marge=1.0,
        horloge=lambda: horloge.t,
        dormir=horloge.dormir,
    )
    for _ in range(3):
        limiteur.attendre("/phone/status")
        horloge.t += 61.0
    limiteur.attendre("/phone/status")
    assert len(horloge.sommeils) == 1
    assert 3400 < horloge.sommeils[0] < 3420


def test_le_limiteur_par_defaut_garde_une_marge() -> None:
    """Deux cents par minute moins dix pour cent : la place d'un autre processus."""
    horloge = _Horloge()
    limiteur = LimiteurMemoire(horloge=lambda: horloge.t, dormir=horloge.dormir)
    for _ in range(180):
        limiteur.attendre("/phone/status")
    assert horloge.sommeils == []
    limiteur.attendre("/phone/status")
    assert len(horloge.sommeils) == 1


def test_le_client_passe_par_le_limiteur_a_chaque_tentative() -> None:
    """Supprimer l'appel au limiteur ferait sauter le debit en production : on le prouve."""
    limiteur = _LimiteurEnregistreur()
    serveur = _Compteur(httpx.Response(503))
    with (
        _client(serveur, tentatives=3, limiteur=limiteur) as client,
        pytest.raises(ErreurTransitoire),
    ):
        client.appeler(Chemins.TELEPHONES_STATUT, {"ids": ["t1"]})
    assert limiteur.chemins == [Chemins.TELEPHONES_STATUT] * 3


# ---------------------------------------------------------------------------
# Ce qui ne se retente pas
# ---------------------------------------------------------------------------


def test_un_login_dont_la_reponse_se_perd_n_est_jamais_renvoye() -> None:
    """Un ReadTimeout sur instagramLogin : la tache existe peut-etre, la renvoyer en creerait
    une seconde. Une seule requete, et une erreur qui dit l'incertitude."""

    def perdu(requete: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("reponse perdue", request=requete)

    serveur = _Compteur(_enveloppe(data={"taskId": "B"}))
    envois: list[str] = []

    def transport(requete: httpx.Request) -> httpx.Response:
        envois.append(requete.url.path)
        return perdu(requete) if len(envois) == 1 else serveur(requete)

    with _client(transport) as client, pytest.raises(ErreurIncertaine, match="peut-etre"):
        client.lancer_login_instagram("t1", "c", "m", planifie_a_s=1)
    assert len(envois) == 1


def test_un_login_jamais_parti_peut_etre_renvoye() -> None:
    """Une erreur de connexion garantit que rien n'est parti : la reprise est sure."""
    envois: list[str] = []

    def transport(requete: httpx.Request) -> httpx.Response:
        envois.append(requete.url.path)
        if len(envois) == 1:
            raise httpx.ConnectError("refuse", request=requete)
        return _enveloppe(data={"taskId": "A"})

    with _client(transport) as client:
        assert client.lancer_login_instagram("t1", "c", "m", planifie_a_s=1) == "A"
    assert len(envois) == 2


def test_un_5xx_sur_un_appel_qui_cree_n_est_pas_renvoye() -> None:
    """Un 500 sur instagramLogin : la tache a peut-etre ete creee avant l'erreur."""
    serveur = _Compteur(httpx.Response(500))
    with _client(serveur) as client, pytest.raises(ErreurIncertaine):
        client.lancer_login_instagram("t1", "c", "m", planifie_a_s=1)
    assert len(serveur.requetes) == 1


def test_un_timeout_sur_une_lecture_est_retente() -> None:
    """Relire un statut deux fois ne cree rien : la reprise reste permise."""
    envois: list[str] = []

    def transport(requete: httpx.Request) -> httpx.Response:
        envois.append(requete.url.path)
        if len(envois) == 1:
            raise httpx.ReadTimeout("lent", request=requete)
        return _enveloppe(data={"successDetails": []})

    with _client(transport) as client:
        assert client.statuts(["t1"]) == {}
    assert len(envois) == 2


def test_47002_n_est_ni_retente_ni_un_blocage_du_compte() -> None:
    """Ambigu dans la doc : ressources insuffisantes ou verrou. Ni reprise, ni ErreurQuota."""
    serveur = _Compteur(_enveloppe(code=47002, msg="resources insufficient"))
    with _client(serveur) as client, pytest.raises(ErreurGeelark) as info:
        client.appeler(Chemins.TELEPHONES_STATUT, {"ids": ["t1"]})
    assert info.value.code == 47002
    assert not isinstance(info.value, (ErreurQuota, ErreurTransitoire))
    assert len(serveur.requetes) == 1


# ---------------------------------------------------------------------------
# Lots entierement echoues : le cas de tout appel a un seul telephone
# ---------------------------------------------------------------------------


def test_un_arret_entierement_refuse_rend_le_detail_par_telephone() -> None:
    """40009 : le lot a tout rate, et le detail dit pourquoi. 42002 = deja eteint."""
    data = {
        "totalAmount": 1,
        "successAmount": 0,
        "failAmount": 1,
        "failDetails": [{"code": 42002, "id": "t1", "msg": "not running"}],
    }
    with _client(_Compteur(_enveloppe(code=40009, data=data, msg="all failed"))) as client:
        resultat = client.arreter_telephones(["t1"])
    assert resultat.reussis == ()
    assert resultat.echecs[0].code == 42002


def test_un_demarrage_entierement_refuse_rend_le_detail_par_telephone() -> None:
    """40009 avec 43009, tolere par prudence : le vrai compte rend un succes (2026-10-03)."""
    data = {"failDetails": [{"code": 43009, "id": "t1", "msg": "already opened"}]}
    with _client(_Compteur(_enveloppe(code=40009, data=data, msg="all failed"))) as client:
        resultat = client.demarrer_telephones(["t1"])
    assert resultat.echecs[0].code == 43009


def test_un_40009_sans_detail_reste_une_erreur() -> None:
    """Sans `failDetails`, il n'y a rien a traduire par telephone : l'erreur remonte."""
    serveur = _Compteur(_enveloppe(code=40009, data=None, msg="all failed"))
    with _client(serveur) as client, pytest.raises(ErreurGeelark) as info:
        client.arreter_telephones(["t1"])
    assert info.value.code == 40009


def test_un_arret_reussi_sans_success_details_se_lit_en_complement() -> None:
    """La description de /phone/stop ne liste que failDetails : le reste a reussi.

    Sans ce repli, `exiger` levait « absent de la reponse », l'arret passait pour
    refuse, et le bail restait coince sur un telephone pourtant eteint.
    """
    data = {
        "totalAmount": 2,
        "successAmount": 1,
        "failAmount": 1,
        "failDetails": [{"code": 43005, "id": "t2", "msg": "task running"}],
    }
    with _client(_Compteur(_enveloppe(code=40006, data=data, msg="partial"))) as client:
        resultat = client.arreter_telephones(["t1", "t2"])
    assert resultat.reussis == ("t1",)
    assert resultat.echecs[0].code == 43005
    resultat.exiger("t1", Chemins.TELEPHONES_ARRETER)


def test_la_forme_reelle_de_phone_stop_se_lit_comme_un_succes() -> None:
    """Rejouee telle que le vrai compte l'a rendue le 2026-10-03 : les compteurs, rien d'autre.

    Meme forme pour un telephone deja eteint : un succes, pas 42002.
    """
    data = {"totalAmount": 1, "successAmount": 1, "failAmount": 0}
    with _client(_Compteur(_enveloppe(data=data))) as client:
        resultat = client.arreter_telephones(["639801543834468620"])
    assert resultat.reussis == ("639801543834468620",)
    assert resultat.echecs == ()
    resultat.exiger("639801543834468620", Chemins.TELEPHONES_ARRETER)


def test_un_second_demarrage_reel_est_un_succes() -> None:
    """Forme reelle du 2026-10-03, telephone deja allume : succes, `chargingMethod` vide."""
    data = {
        "totalAmount": 1,
        "successAmount": 1,
        "failAmount": 0,
        "successDetails": [
            {"id": "t1", "url": "https://phone.example/x", "chargingMethod": ""}
        ],
    }
    with _client(_Compteur(_enveloppe(data=data))) as client:
        client.demarrer_telephones(["t1"]).exiger("t1", Chemins.TELEPHONES_DEMARRER)


def test_un_arret_avec_success_details_s_y_fie() -> None:
    """Quand successDetails est la, comme dans l'exemple officiel, c'est lui qui fait foi."""
    data = {"successDetails": [{"id": "t1", "serialName": "a", "status": 2}]}
    with _client(_Compteur(_enveloppe(data=data))) as client:
        resultat = client.arreter_telephones(["t1", "t2"])
    assert resultat.reussis == ("t1",)
    with pytest.raises(ErreurGeelark, match="t2 absent de la reponse"):
        resultat.exiger("t2", Chemins.TELEPHONES_ARRETER)


def test_lister_sans_identifiants_lit_toutes_les_pages() -> None:
    """`eteindre-tout` doit voir le cent unieme telephone allume comme le premier."""

    def page(debut: int, nombre: int) -> httpx.Response:
        items = [{"id": f"t{i}", "status": 0} for i in range(debut, debut + nombre)]
        return _enveloppe(data={"total": 5, "items": items})

    serveur = _Compteur(page(0, 2), page(2, 2), page(4, 1))
    with _client(serveur) as client:
        telephones = client.lister_telephones(allumes=True, taille=2)
    assert [t.identifiant for t in telephones] == ["t0", "t1", "t2", "t3", "t4"]
    assert [serveur.corps(i)["page"] for i in range(3)] == [1, 2, 3]
    assert all(serveur.corps(i)["openStatus"] == 1 for i in range(3))


def test_une_api_qui_ignore_la_page_ne_boucle_pas_sans_fin() -> None:
    """Toujours la meme page pleine, sans `total` : la lecture s'arrete a PAGES_MAX."""
    pleine = _enveloppe(data={"items": [{"id": "t1", "status": 0}]})
    serveur = _Compteur(pleine)
    with _client(serveur) as client:
        client.lister_telephones(taille=1)
    assert len(serveur.requetes) == PAGES_MAX


def test_lister_des_identifiants_se_decoupe_par_cent() -> None:
    """La doc borne `ids` a cent pour /phone/list : cent cinquante font deux appels."""
    serveur = _Compteur(_enveloppe(data={"items": [{"id": "x", "status": 0}]}))
    with _client(serveur) as client:
        telephones = client.lister_telephones(identifiants=[f"t{i}" for i in range(150)])
    assert [len(serveur.corps(i)["ids"]) for i in range(2)] == [100, 50]
    assert len(telephones) == 2


# ---------------------------------------------------------------------------
# Formes typees
# ---------------------------------------------------------------------------


def test_demarrer_rend_les_reussites_et_les_echecs_par_identifiant() -> None:
    """La forme de /phone/start : successDetails avec url, failDetails avec code."""
    data = {
        "totalAmount": 2,
        "successAmount": 1,
        "failAmount": 1,
        "successDetails": [
            {"id": "t1", "url": "https://x", "chargingMethod": "Per-minute usage"}
        ],
        "failDetails": [{"code": 43004, "id": "t2", "msg": "expired"}],
    }
    with _client(_Compteur(_enveloppe(data=data))) as client:
        resultat = client.demarrer_telephones(["t1", "t2"])
    assert resultat.reussis == ("t1",)
    assert resultat.echecs[0].code == 43004
    resultat.exiger("t1", Chemins.TELEPHONES_DEMARRER)
    with pytest.raises(ErreurGeelark) as info:
        resultat.exiger("t2", Chemins.TELEPHONES_DEMARRER)
    assert info.value.code == 43004


def test_statuts_lit_la_forme_de_phone_status_et_decoupe_par_cent() -> None:
    """0 Started, 1 Starting, 2 Shut down, 3 Expired ; cent identifiants par appel."""
    serveur = _Compteur(
        _enveloppe(
            data={
                "successDetails": [
                    {"id": "t1", "serialName": "a", "status": 1},
                    {"id": "t2", "serialName": "b", "status": 0},
                ],
                "failDetails": [{"code": 42001, "id": "t3", "msg": "env not found"}],
            }
        )
    )
    with _client(serveur) as client:
        statuts = client.statuts([f"t{i}" for i in range(150)])
    assert statuts == {"t1": StatutTelephone.EN_DEMARRAGE, "t2": StatutTelephone.DEMARRE}
    assert len(serveur.requetes) == 2
    assert len(serveur.corps(0)["ids"]) == 100 and len(serveur.corps(1)["ids"]) == 50


def test_root_lit_un_code_par_telephone_dans_items() -> None:
    """La forme propre a /root/setStatus : data.items[] avec code, msg, id."""
    data = {
        "items": [
            {"code": 42002, "msg": "phone is not running", "id": "t1"},
            {"code": 0, "msg": "success", "id": "t2"},
        ]
    }
    serveur = _Compteur(_enveloppe(data=data))
    with _client(serveur) as client:
        resultat = client.activer_root(["t1", "t2"])
    assert serveur.corps() == {"ids": ["t1", "t2"], "open": True}
    assert resultat.reussis == ("t2",)
    assert resultat.echecs[0].code == 42002


def test_coordonnees_adb_separent_les_prets_de_ceux_qui_attendent() -> None:
    """port arrive en chaine ; un code 42002 vient avec des champs vides."""
    data = {
        "items": [
            {"code": 0, "id": "t1", "ip": "124.71.210.176", "pwd": "8c1da4", "port": "25219"},
            {"code": 42002, "id": "t2", "ip": "", "pwd": "", "port": ""},
        ]
    }
    with _client(_Compteur(_enveloppe(data=data))) as client:
        etat = client.coordonnees_adb(["t1", "t2"])
    assert etat.coordonnees == {
        "t1": CoordonneesAdb("t1", "124.71.210.176", 25219, "8c1da4"),
    }
    assert etat.coordonnees["t1"].adresse == "124.71.210.176:25219"
    assert etat.en_attente == {"t2": 42002}


def test_activer_adb_envoie_ids_et_open() -> None:
    """La forme de /adb/setStatus : ids et open, sans data en retour."""
    serveur = _Compteur(_enveloppe())
    with _client(serveur) as client:
        client.activer_adb(["t1"], ouvert=True)
    assert serveur.corps() == {"ids": ["t1"], "open": True}


def test_executer_shell_envoie_id_et_cmd() -> None:
    """Le champ s'appelle `cmd`, pas `command` ; la reponse porte status et output."""
    serveur = _Compteur(_enveloppe(data={"status": True, "output": "uid=0(root)"}))
    with _client(serveur) as client:
        assert client.executer_shell("t1", "id") == (True, "uid=0(root)")
    assert serveur.corps() == {"id": "t1", "cmd": "id"}


def test_login_instagram_puis_interrogation_de_la_tache() -> None:
    """instagramLogin rend taskId ; task/query rend le statut et le code d'echec."""
    serveur = _Compteur(
        _enveloppe(data={"taskId": "558017255909123564"}),
        _enveloppe(
            data={
                "total": 1,
                "items": [
                    {
                        "id": "558017255909123564",
                        "status": 4,
                        "failCode": 20130,
                        "failDesc": "Account password is wrong",
                        "cost": 61,
                    }
                ],
            }
        ),
    )
    with _client(serveur) as client:
        tache = client.lancer_login_instagram(
            "t1", "compte@x.com", "mdp", planifie_a_s=1741846843, nom="login t1"
        )
        taches = client.interroger_taches([tache])

    assert serveur.corps(0) == {
        "id": "t1",
        "scheduleAt": 1741846843,
        "account": "compte@x.com",
        "password": "mdp",
        "name": "login t1",
    }
    assert serveur.corps(1) == {"ids": ["558017255909123564"]}
    assert taches[tache].statut is StatutTache.ECHOUEE
    assert taches[tache].statut.finale is True
    assert taches[tache].code_echec == 20130
    assert taches[tache].cout_s == 61


def test_annuler_rend_le_complement_des_echecs() -> None:
    """cancel et restart ne listent que les echecs : le reste a reussi."""
    data = {"failDetails": [{"id": "b", "code": 48001, "msg": "status does not allow"}]}
    with _client(_Compteur(_enveloppe(code=40006, data=data, msg="partial"))) as client:
        resultat = client.annuler_taches(["a", "b"])
    assert resultat.reussis == ("a",)
    assert resultat.echecs[0].code == 48001


def test_lire_rappel_rend_none_quand_aucune_url_n_est_posee() -> None:
    """51001 n'est pas une erreur pour nous : il n'y a simplement pas de rappel."""
    with _client(_Compteur(_enveloppe(code=51001, msg="Callback URL not set"))) as client:
        assert client.lire_rappel() is None
    with _client(_Compteur(_enveloppe(data={"url": "https://moi/rappel"}))) as client:
        assert client.lire_rappel() == "https://moi/rappel"


def test_lire_rappel_rend_none_sur_une_url_vide() -> None:
    """La forme reelle, observee le 2026-10-02 : code 0 et `url` vide, pas de 51001."""
    with _client(_Compteur(_enveloppe(data={"url": ""}))) as client:
        assert client.lire_rappel() is None


def test_lister_telephones_lit_la_version_android_et_le_pays() -> None:
    """Seul /phone/list expose osVersion et countryName : c'est ce qui isole Android 15 US."""
    data = {
        "total": 1,
        "page": 1,
        "pageSize": 100,
        "items": [
            {
                "id": "t1",
                "serialName": "us-15-01",
                "status": 2,
                "equipmentInfo": {"osVersion": "Android 15.0", "countryName": "United States"},
            }
        ],
    }
    serveur = _Compteur(_enveloppe(data=data))
    with _client(serveur) as client:
        telephones = client.lister_telephones(allumes=False)
    assert serveur.corps() == {"page": 1, "pageSize": 100, "openStatus": 0}
    assert telephones[0].statut is StatutTelephone.ETEINT
    assert telephones[0].version_android == "Android 15.0"
    assert telephones[0].pays == "United States"
