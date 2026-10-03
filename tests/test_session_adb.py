"""Le lien ADB, couvert sans telephone : un faux client rejoue ce que le serveur adb repond."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from insta_sender.transport.session_adb import (
    ErreurAdb,
    SessionAdb,
    demarrer_serveur_adb,
    resoudre_adb,
)


class _FauxSync:
    def __init__(self) -> None:
        self.pousses: list[tuple[Path, str]] = []
        self.tires: list[tuple[str, Path]] = []

    def push(self, src: Path, dst: str) -> int:
        self.pousses.append((Path(src), dst))
        return 0

    def pull(self, src: str, dst: Path, exist_ok: bool = False) -> int:
        self.tires.append((src, Path(dst)))
        Path(dst).write_bytes(b"contenu")
        return 0


class _FauxAppareil:
    """Repond aux commandes shell comme un telephone GeeLark apres glogin."""

    def __init__(self, reponses: dict[str, Any] | None = None) -> None:
        self.reponses = {"echo pret": "pret", "glogin secret": "", **(reponses or {})}
        self.commandes: list[str] = []
        self.sync = _FauxSync()

    def shell(
        self, cmd: str, timeout: float | None = None, encoding: str | None = "utf-8"
    ) -> Any:
        self.commandes.append(cmd)
        reponse = self.reponses.get(cmd, "")
        if encoding is None:
            return reponse if isinstance(reponse, bytes) else str(reponse).encode()
        return reponse


class _FauxClient:
    def __init__(
        self, message: str = "connected to 10.0.0.1:5555", appareil: Any = None
    ) -> None:
        self.message = message
        self.appareil = appareil or _FauxAppareil()
        self.connexions: list[str] = []
        self.deconnexions: list[str] = []

    def connect(self, addr: str, timeout: float | None = None) -> str:
        self.connexions.append(addr)
        return self.message

    def disconnect(self, addr: str, raise_error: bool = False) -> str:
        self.deconnexions.append(addr)
        return "disconnected"

    def device(self, serial: str | None = None, transport_id: int | None = None) -> Any:
        return self.appareil


def test_connecter_rejoue_glogin_puis_verifie_le_shell() -> None:
    """La sequence GeeLark : connect, glogin, commande temoin. Dans cet ordre."""
    client = _FauxClient()
    session = SessionAdb("10.0.0.1:5555", "secret", client)
    assert session.connectee is False

    session.connecter()

    assert client.connexions == ["10.0.0.1:5555"]
    assert client.appareil.commandes == ["glogin secret", "echo pret"]
    assert session.connectee is True
    assert session.shell("echo pret") == "pret"


def test_une_connexion_refusee_par_le_serveur_est_une_erreur_nommee() -> None:
    """`adb connect` repond toujours 200 : c'est le texte qui dit non."""
    client = _FauxClient("unable to connect to 10.0.0.1:5555")
    session = SessionAdb("10.0.0.1:5555", "secret", client)
    with pytest.raises(ErreurAdb, match="adb connect"):
        session.connecter()
    assert session.connectee is False


def test_un_glogin_refuse_arrete_tout() -> None:
    """Sans glogin, le shell GeeLark n'executera rien d'utile : autant echouer tout de suite."""
    appareil = _FauxAppareil({"glogin mauvais": "login failed"})
    session = SessionAdb("10.0.0.1:5555", "mauvais", _FauxClient(appareil=appareil))
    with pytest.raises(ErreurAdb, match="glogin refuse"):
        session.connecter()


def test_un_shell_muet_est_une_erreur() -> None:
    """Un lien ouvert dont le shell ne repond pas n'est pas un lien."""
    appareil = _FauxAppareil({"echo pret": ""})
    session = SessionAdb("10.0.0.1:5555", None, _FauxClient(appareil=appareil))
    with pytest.raises(ErreurAdb, match="shell muet"):
        session.connecter()


def test_rien_ne_passe_avant_connecter() -> None:
    """Oublier `connecter` est une faute de programmation, dite clairement."""
    session = SessionAdb("10.0.0.1:5555", None, _FauxClient())
    with pytest.raises(ErreurAdb, match="appeler connecter"):
        session.shell("id")
    assert session.en_vie() is False


def test_fichiers_et_capture(tmp_path: Path) -> None:
    """Pousser, tirer et capturer passent par le lien, jamais par l'API GeeLark."""
    appareil = _FauxAppareil({"screencap -p": b"\x89PNG..."})
    session = SessionAdb("10.0.0.1:5555", None, _FauxClient(appareil=appareil))
    session.connecter()

    local = tmp_path / "media.jpg"
    local.write_bytes(b"jpeg")
    session.pousser(local, "/sdcard/DCIM/media.jpg")
    assert appareil.sync.pousses == [(local, "/sdcard/DCIM/media.jpg")]

    cible = tmp_path / "sortie" / "dump.xml"
    session.tirer("/sdcard/dump.xml", cible)
    assert cible.read_bytes() == b"contenu"

    assert session.capture_ecran().startswith(b"\x89PNG")
    assert session.en_vie() is True


def test_deconnecter_ne_leve_jamais() -> None:
    """Fermer un lien deja mort doit rester silencieux : on est souvent en train d'eteindre."""

    class _ClientQuiRale(_FauxClient):
        def disconnect(self, addr: str, raise_error: bool = False) -> str:
            raise RuntimeError("serveur adb parti")

    session = SessionAdb("10.0.0.1:5555", None, _ClientQuiRale())
    session.connecter()
    session.deconnecter()
    assert session.connectee is False


class _AdbTimeout(Exception):
    """Imite `adbutils.AdbTimeout`, qui derive d'`Exception` et non d'`ErreurAdb`."""


def test_un_delai_d_adbutils_devient_une_erreur_adb_a_la_connexion() -> None:
    """Sans traduction, l'exception traverse la ligne de commande sans enveloppe JSON."""

    class _ClientLent(_FauxClient):
        def connect(self, addr: str, timeout: float | None = None) -> str:
            raise _AdbTimeout("connect timeout")

    session = SessionAdb("10.0.0.1:5555", None, _ClientLent())
    with pytest.raises(ErreurAdb, match=r"connexion ADB.*_AdbTimeout"):
        session.connecter()
    assert session.connectee is False


def test_un_delai_d_adbutils_devient_une_erreur_adb_dans_le_shell() -> None:
    """Meme traduction pour une commande, un envoi et une reception."""

    class _AppareilLent(_FauxAppareil):
        def shell(
            self, cmd: str, timeout: float | None = None, encoding: str | None = "utf-8"
        ) -> Any:
            if cmd == "lent":
                raise _AdbTimeout("shell timeout")
            return super().shell(cmd, timeout, encoding)

    session = SessionAdb("10.0.0.1:5555", None, _FauxClient(appareil=_AppareilLent()))
    session.connecter()
    with pytest.raises(ErreurAdb, match="shell ADB"):
        session.shell("lent")


def test_un_chemin_adb_donne_explicitement_n_est_jamais_remplace() -> None:
    """Une faute de frappe dans `ADB` doit se voir, pas se faire corriger en silence."""
    assert resoudre_adb("D:/outils/adb.exe") == "D:/outils/adb.exe"


def test_le_nom_nu_retombe_sur_l_adb_qu_embarque_adbutils() -> None:
    """Rien a installer ni a regler : la dependance qui parle a l'ADB apporte l'executable.

    Verifie le 2026-10-02 sur un poste sans platform-tools et sans `adb` dans le PATH :
    l'etape 4 de la mise en route d'`exploitation.md` demandait un reglage manuel pour rien.
    """
    chemin = Path(resoudre_adb("adb"))
    assert chemin.is_file()
    assert chemin.stem == "adb"


def test_sans_aucun_adb_trouvable_le_nom_nu_est_rendu_tel_quel(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Mieux vaut l'erreur nommee de `demarrer_serveur_adb` qu'une exception d'adbutils.

    Elle traverserait la ligne de commande sans enveloppe JSON, et un agent qui pilote
    la commande n'aurait rien a lire.
    """
    import adbutils

    def refuser() -> str:
        raise RuntimeError("No adb exe could be found")

    monkeypatch.setattr(adbutils, "adb_path", refuser)
    assert resoudre_adb("adb") == "adb"


def test_un_executable_adb_introuvable_devient_une_erreur_lisible() -> None:
    """Le message dit quoi faire, pas seulement ce qui a echoue."""
    with pytest.raises(ErreurAdb, match="introuvable"):
        demarrer_serveur_adb("adb_qui_n_existe_pas")
