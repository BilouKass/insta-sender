"""La ligne de commande : enveloppe JSON, codes d'erreur stables, `--a-blanc`, balayage."""

from __future__ import annotations

import json
from collections.abc import Sequence
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from insta_sender.configuration.parametres import Parametres
from insta_sender.interface import cli
from insta_sender.persistance.baux import DepotBaux
from insta_sender.transport.client_geelark import ErreurIncertaine, StatutTache, Tache
from tests.test_appareil_geelark import _FauxClient, _FauxSession

lanceur = CliRunner()


class _FauxClientComplet(_FauxClient):
    """Le faux client de l'appareil, plus les taches de connexion et une fermeture."""

    def __init__(self, *args: Any, taches: Sequence[StatutTache] = (), **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._taches = list(taches)
        self.ferme = False

    def fermer(self) -> None:
        self.ferme = True

    def lancer_login_instagram(self, *args: Any, **kwargs: Any) -> str:
        self.appels.append(("login", kwargs.get("nom")))
        return "tache-1"

    def interroger_taches(self, ids: Sequence[str]) -> dict[str, Tache]:
        statut = self._taches.pop(0) if len(self._taches) > 1 else self._taches[0]
        code = 20130 if statut is StatutTache.ECHOUEE else None
        return {i: Tache(i, statut, code, "mdp faux" if code else None, 10, {}) for i in ids}


def _installer(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, client: _FauxClientComplet
) -> DepotBaux:
    """Branche un contexte factice : pas de reseau, pas d'adb, pas de sommeil."""
    for nom in ("GEELARK_TOKEN", "GEELARK_URL"):
        monkeypatch.delenv(nom, raising=False)
    baux = DepotBaux(tmp_path / "baux")

    def fabrique(balayer: bool) -> cli.Contexte:
        return cli.Contexte(
            parametres=Parametres(_env_file=None, geelark_token="x"),  # type: ignore[call-arg]
            client=client,  # type: ignore[arg-type]
            baux=baux,
            balayes=["t-orphelin"] if balayer else [],
            fabrique_session=lambda c: _FauxSession(c.adresse),  # type: ignore[arg-type,return-value]
            preparer_serveur_adb=lambda: None,
            dormir=lambda _s: None,
        )

    monkeypatch.setattr(cli, "FABRIQUE_CONTEXTE", fabrique)
    return baux


def _json(resultat: Any) -> dict[str, Any]:
    """La sortie standard est du JSON, et rien d'autre."""
    return json.loads(resultat.stdout)


def test_lister_sort_une_enveloppe_ok_et_signale_le_balayage(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """ok, donnees, erreurs vides ; et le balayage des orphelins apparait a part."""
    client = _FauxClientComplet(allumes=["t9"])
    _installer(monkeypatch, tmp_path, client)
    resultat = lanceur.invoke(cli.application, ["telephone", "lister", "--allumes"])
    assert resultat.exit_code == 0, resultat.output
    enveloppe = _json(resultat)
    assert enveloppe["ok"] is True and enveloppe["erreurs"] == []
    assert enveloppe["donnees"]["telephones"][0]["identifiant"] == "t9"
    assert enveloppe["balayage"] == {"telephones_orphelins_eteints": ["t-orphelin"]}
    assert client.ferme is True


def test_une_erreur_porte_un_code_stable_et_sort_en_echec(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Un telephone inconnu : ok false, code `argument`, code de sortie 1, toujours du JSON."""
    client = _FauxClientComplet()
    client.statuts = lambda _ids: {}  # type: ignore[method-assign]
    _installer(monkeypatch, tmp_path, client)
    resultat = lanceur.invoke(cli.application, ["telephone", "statut", "--id", "inconnu"])
    assert resultat.exit_code == 1
    enveloppe = _json(resultat)
    assert enveloppe["ok"] is False
    assert enveloppe["erreurs"][0]["code"] == "argument"
    assert "inconnu" in enveloppe["erreurs"][0]["message"]


def test_cycle_allume_verifie_et_eteint_avec_les_minutes(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """La validation de la phase 1 : shell par ADB, minutes comptees, bail rendu."""
    client = _FauxClientComplet()
    baux = _installer(monkeypatch, tmp_path, client)
    resultat = lanceur.invoke(cli.application, ["telephone", "cycle", "--id", "t1"])
    assert resultat.exit_code == 0, resultat.output
    donnees = _json(resultat)["donnees"]
    assert donnees["shell_id"] == "adb:id"
    assert donnees["adb"] is True
    assert donnees["minutes_facturees"] >= 0
    cycle = [n for n, _ in client.appels if n in ("demarrer", "arreter")]
    assert cycle == ["demarrer", "arreter"]
    assert baux.actifs() == []


def test_a_blanc_ne_touche_pas_au_telephone(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """`--a-blanc` decrit les etapes et n'appelle ni start ni stop."""
    client = _FauxClientComplet()
    _installer(monkeypatch, tmp_path, client)
    arguments = ["telephone", "cycle", "--id", "t1", "--a-blanc"]
    resultat = lanceur.invoke(cli.application, arguments)
    assert resultat.exit_code == 0
    donnees = _json(resultat)["donnees"]
    assert donnees["a_blanc"] is True and "phone/stop" in donnees["etapes"]
    assert client.appels == []


def test_eteindre_tout_rend_la_liste(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Baux et telephones allumes, tous eteints, listes."""
    client = _FauxClientComplet(allumes=["t9"])
    baux = _installer(monkeypatch, tmp_path, client)
    baux.prendre("t1")
    resultat = lanceur.invoke(cli.application, ["telephone", "eteindre-tout"])
    assert resultat.exit_code == 0, resultat.output
    assert _json(resultat)["donnees"] == {"eteints": ["t1", "t9"]}
    assert baux.actifs() == []


def test_connecter_lit_le_mot_de_passe_dans_l_environnement(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Sans variable, refus net ; avec, la tache GeeLark est suivie jusqu'a son issue."""
    client = _FauxClientComplet(taches=[StatutTache.EN_COURS, StatutTache.TERMINEE])
    _installer(monkeypatch, tmp_path, client)
    monkeypatch.delenv("INSTAGRAM_MOT_DE_PASSE", raising=False)
    arguments = ["compte", "connecter", "--telephone", "t1", "--compte", "moi@x.com"]

    refus = lanceur.invoke(cli.application, arguments)
    assert refus.exit_code == 1
    assert _json(refus)["erreurs"][0]["code"] == "argument"

    monkeypatch.setenv("INSTAGRAM_MOT_DE_PASSE", "secret")
    monkeypatch.setattr(cli, "connexion_par_nom", _connexion_rapide(client))
    succes = lanceur.invoke(cli.application, arguments)
    assert succes.exit_code == 0, succes.output
    donnees = _json(succes)["donnees"]
    assert donnees["issue"] == "connecte" and donnees["implementation"] == "geelark"
    assert "secret" not in succes.stdout


def test_un_login_echoue_sort_en_erreur_avec_le_code_geelark(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """L'issue devient le code d'erreur, et le detail reste dans donnees."""
    client = _FauxClientComplet(taches=[StatutTache.ECHOUEE])
    _installer(monkeypatch, tmp_path, client)
    monkeypatch.setenv("INSTAGRAM_MOT_DE_PASSE", "secret")
    monkeypatch.setattr(cli, "connexion_par_nom", _connexion_rapide(client))
    resultat = lanceur.invoke(
        cli.application, ["compte", "connecter", "--telephone", "t1", "--compte", "moi@x.com"]
    )
    assert resultat.exit_code == 1
    enveloppe = _json(resultat)
    assert enveloppe["erreurs"][0]["code"] == "connexion.echec"
    assert enveloppe["donnees"]["code_echec"] == 20130


def test_eteindre_rend_le_bail_d_un_telephone_deja_eteint(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """42002 a l'arret : rien a eteindre, la commande reussit et le bail disparait."""
    client = _FauxClientComplet(code_arret=42002)
    baux = _installer(monkeypatch, tmp_path, client)
    baux.prendre("t1")
    resultat = lanceur.invoke(cli.application, ["telephone", "eteindre", "--id", "t1"])
    assert resultat.exit_code == 0, resultat.output
    assert _json(resultat)["donnees"] == {"telephone": "t1", "eteint": True}
    assert baux.actifs() == []


def test_eteindre_refuse_garde_le_bail_et_le_dit(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """43005, tache en cours : l'arret est refuse, le bail reste pour le balayage suivant."""
    client = _FauxClientComplet(code_arret=43005)
    baux = _installer(monkeypatch, tmp_path, client)
    baux.prendre("t1")
    resultat = lanceur.invoke(cli.application, ["telephone", "eteindre", "--id", "t1"])
    assert resultat.exit_code == 1
    assert _json(resultat)["erreurs"][0]["code"] == "appareil"
    assert [b.telephone for b in baux.actifs()] == ["t1"]


def test_eteindre_tout_ne_balaie_pas_avant_et_ne_le_signale_pas(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """La commande de secours fait le balayage elle-meme : pas de cle `balayage`."""
    client = _FauxClientComplet()
    _installer(monkeypatch, tmp_path, client)
    resultat = lanceur.invoke(cli.application, ["telephone", "eteindre-tout"])
    assert resultat.exit_code == 0
    assert "balayage" not in _json(resultat)


def test_la_connexion_maison_repond_non_ecrit(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Le point de branchement existe et le dit, avec un code stable."""
    _installer(monkeypatch, tmp_path, _FauxClientComplet())
    monkeypatch.setenv("INSTAGRAM_MOT_DE_PASSE", "secret")
    arguments = ["compte", "connecter", "--telephone", "t1", "--compte", "c", "--par", "maison"]
    resultat = lanceur.invoke(cli.application, arguments)
    assert resultat.exit_code == 1
    assert _json(resultat)["erreurs"][0]["code"] == "non_ecrit"


def test_une_tache_de_login_peut_etre_creee_n_est_pas_relancee(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """La reponse s'est perdue : l'issue est indeterminee, et rien n'est relance."""
    client = _FauxClientComplet(taches=[StatutTache.TERMINEE])

    def perdue(*_args: Any, **_kwargs: Any) -> str:
        client.appels.append(("login", None))
        raise ErreurIncertaine("/rpa/task/instagramLogin", -1, "peut-etre recue")

    client.lancer_login_instagram = perdue  # type: ignore[method-assign]
    _installer(monkeypatch, tmp_path, client)
    monkeypatch.setenv("INSTAGRAM_MOT_DE_PASSE", "secret")
    monkeypatch.setattr(cli, "connexion_par_nom", _connexion_rapide(client))
    resultat = lanceur.invoke(
        cli.application, ["compte", "connecter", "--telephone", "t1", "--compte", "c"]
    )
    assert resultat.exit_code == 1
    assert _json(resultat)["erreurs"][0]["code"] == "connexion.indeterminee"
    assert [n for n, _ in client.appels if n == "login"] == ["login"]


def test_une_erreur_imprevue_sort_quand_meme_en_json(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Un agent qui pilote la commande a toujours quelque chose a lire."""
    client = _FauxClientComplet()

    def casse(**_kwargs: Any) -> Any:
        raise RuntimeError("inattendu")

    client.lister_telephones = casse  # type: ignore[method-assign]
    _installer(monkeypatch, tmp_path, client)
    resultat = lanceur.invoke(cli.application, ["telephone", "lister"])
    assert resultat.exit_code == 1
    erreur = _json(resultat)["erreurs"][0]
    assert erreur["code"] == "interne" and "RuntimeError" in erreur["message"]


def test_une_interruption_eteint_le_telephone_et_sort_en_json(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Ctrl+C, ou SIGTERM traduit, en plein cycle : le `with` eteint le telephone."""
    client = _FauxClientComplet()
    baux = _installer(monkeypatch, tmp_path, client)

    def interrompu(_self: Any, _commande: str, _delai_s: float | None = None) -> str:
        raise KeyboardInterrupt("signal 15")

    monkeypatch.setattr(_FauxSession, "shell", interrompu)
    resultat = lanceur.invoke(cli.application, ["telephone", "cycle", "--id", "t1"])
    assert resultat.exit_code == 1
    assert _json(resultat)["erreurs"][0]["code"] == "interrompu"
    assert ("arreter", ["t1"]) in client.appels
    assert baux.actifs() == []


def test_sigterm_devient_une_interruption() -> None:
    """Par defaut SIGTERM tue sans `finally` ; traduit, il passe par l'arret du telephone."""
    with pytest.raises(KeyboardInterrupt, match="signal 15"):
        cli._interrompre(15, None)


def test_une_erreur_de_parametres_ne_recopie_aucun_secret(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Le texte d'une ValidationError porte tout le `.env` : un mot de passe pose a cote
    du jeton sortait en clair sur la sortie standard. Seuls les noms de champs sortent."""
    env = tmp_path / ".env"
    env.write_text(
        "GEELARK_TOKKEN=jeton-mal-orthographie-123\n"
        "INSTAGRAM_MOT_DE_PASSE=hunter2-dans-dotenv\n",
        encoding="utf-8",
    )
    for nom in ("GEELARK_TOKEN", "GEELARK_URL", "INSTAGRAM_MOT_DE_PASSE"):
        monkeypatch.delenv(nom, raising=False)
    monkeypatch.setattr(
        cli,
        "charger_parametres",
        lambda: Parametres(_env_file=env),  # type: ignore[call-arg]
    )
    resultat = lanceur.invoke(cli.application, ["telephone", "lister"])

    assert resultat.exit_code == 1
    enveloppe = _json(resultat)
    assert enveloppe["erreurs"][0]["code"] == "parametres.invalides"
    assert enveloppe["donnees"]["champs"][0]["champ"] == "geelark_token"
    for secret in ("hunter2", "jeton-mal", "orthographie"):
        assert secret not in resultat.output


def test_le_vrai_contexte_balaie_le_bon_dossier_avec_l_age_maximal(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """`construire_contexte` sans faux : le depot vise `dossier_baux`, et le balayage
    recoit l'age maximal des parametres. Une regression ici supprimerait la deuxieme
    protection contre les telephones oublies sans qu'aucun autre test ne rougisse."""
    for nom in ("GEELARK_URL", "DUREE_MAX_BAIL_MIN"):
        monkeypatch.delenv(nom, raising=False)
    monkeypatch.setenv("GEELARK_TOKEN", "x")
    monkeypatch.setenv("DOSSIER_DONNEES", str(tmp_path))
    appels: list[tuple[Path, Any]] = []

    def balayage(_client: Any, baux: DepotBaux, age_max: Any = None, **_: Any) -> list[str]:
        appels.append((baux.dossier, age_max))
        return ["t-vieux"]

    monkeypatch.setattr(cli, "eteindre_orphelins", balayage)
    contexte = cli.construire_contexte(True)
    contexte.client.fermer()

    assert appels == [(tmp_path / "baux", timedelta(minutes=120))]
    assert contexte.balayes == ["t-vieux"]
    assert cli.construire_contexte(False).balayes == []
    assert len(appels) == 1


def _connexion_rapide(client: _FauxClientComplet) -> Any:
    """Une ConnexionGeelark sans sommeil reel, pour la ligne de commande."""
    from insta_sender.transport.connexion import ConnexionGeelark

    def fabrique(nom: str, _client: Any) -> ConnexionGeelark:
        assert nom == "geelark"
        return ConnexionGeelark(
            client,  # type: ignore[arg-type]
            pas_s=1.0,
            horloge=lambda: 0.0,
            dormir=lambda _s: None,
        )

    return fabrique


def test_la_cli_choisit_le_mode_d_authentification_des_parametres(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Jeton present : Bearer. Paire seule : signature. Le `.env` de Baptiste n'avait
    que la paire sous un mauvais nom, et chaque appel finissait en 40003."""
    for nom in ("GEELARK_TOKEN", "GEELARK_APP_ID", "GEELARK_API_KEY"):
        monkeypatch.delenv(nom, raising=False)
    jeton = cli.authentification(
        Parametres(_env_file=None, geelark_token="t")  # type: ignore[call-arg]
    )
    assert jeton.entetes("ABCDEF-1234") == {"Authorization": "Bearer t"}

    cle = cli.authentification(
        Parametres(_env_file=None, geelark_app_id="equipe", geelark_api_key="k")  # type: ignore[call-arg]
    )
    entetes = cle.entetes("ABCDEF-1234")
    assert entetes["appId"] == "equipe"
    assert entetes["nonce"] == "ABCDEF"
    assert set(entetes) == {"appId", "ts", "nonce", "sign"}
    assert "k" not in entetes.values()
