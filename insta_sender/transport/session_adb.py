"""Le lien ADB avec un telephone : connexion, `glogin`, shell, fichiers, sante.

GeeLark expose un ADB TCP distant par telephone, protege par une etape propre a
eux : `glogin <mot de passe>` dans le shell, a rejouer a chaque nouvelle
connexion. Tout le reste est de l'ADB standard, via `adbutils`, qui parle au
serveur adb local.

Ce module ne connait pas GeeLark : il recoit une adresse et un mot de passe. Il
ne decide rien non plus, il transporte. Les tests lui injectent un faux client,
donc aucun telephone n'est necessaire pour le couvrir.
"""

from __future__ import annotations

import subprocess
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Protocol

from insta_sender.configuration.journalisation import journal

_journal = journal("transport.adb")


class ErreurAdb(RuntimeError):
    """Le lien ADB a echoue : connexion refusee, glogin rejete, commande en erreur."""


class ClientAdb(Protocol):
    """Ce que `SessionAdb` attend du client adb. `adbutils.AdbClient` le satisfait."""

    def connect(self, addr: str, timeout: float | None = None) -> str:
        """`adb connect`, et rend le message du serveur."""
        ...

    def disconnect(self, addr: str, raise_error: bool = False) -> str:
        """`adb disconnect`."""
        ...

    def device(self, serial: str | None = None, transport_id: int | None = None) -> Any:
        """L'appareil designe par son serial, ici `ip:port`."""
        ...


NOM_ADB = "adb"
"""La valeur par defaut du reglage `ADB` : « trouve-le toi-meme »."""


def resoudre_adb(executable: str = NOM_ADB) -> str:
    """Le chemin de l'executable adb a lancer.

    Un chemin donne explicitement est rendu tel quel : une faute de frappe doit se
    voir, pas se faire corriger en silence. Le nom nu `adb` est confie a `adbutils`,
    qui regarde `ADBUTILS_ADB_PATH`, puis le PATH, puis le binaire qu'il embarque.
    C'est ce dernier point qui compte : la dependance qui parle a l'ADB apporte aussi
    l'executable, donc un poste sans platform-tools marche sans rien regler.

    Si rien n'est trouvable, rend `adb` : l'erreur nommee de `demarrer_serveur_adb`
    se lit mieux qu'une exception d'adbutils traversant la ligne de commande.
    """
    if executable != NOM_ADB:
        return executable
    try:
        from adbutils import adb_path

        return str(adb_path())
    except Exception:  # aucun adb trouvable : laisser l'erreur nommee se lever
        return executable


def demarrer_serveur_adb(executable: str = NOM_ADB, delai_s: float = 15.0) -> None:
    """`adb start-server`, idempotent. Sans serveur local, `adbutils` n'a personne a qui parler.

    `executable` passe par `resoudre_adb` : le nom nu `adb` retombe sur le binaire
    qu'embarque `adbutils` quand le PATH n'en a pas.

    Raises:
        ErreurAdb: si l'executable est introuvable ou refuse de demarrer.
    """
    chemin = resoudre_adb(executable)
    try:
        resultat = subprocess.run(
            [chemin, "start-server"],
            capture_output=True,
            text=True,
            timeout=delai_s,
            check=False,
        )
    except FileNotFoundError as erreur:
        raise ErreurAdb(
            f"executable adb introuvable : {chemin!r} ; `uv sync` l'installe,"
            " ou donne son chemin complet dans ADB"
        ) from erreur
    except subprocess.TimeoutExpired as erreur:
        raise ErreurAdb(f"adb start-server ne repond pas apres {delai_s} s") from erreur
    if resultat.returncode != 0:
        raise ErreurAdb(f"adb start-server a echoue : {resultat.stderr.strip()}")


class SessionAdb:
    """Un lien ADB ouvert vers un telephone, `glogin` compris.

    `connecter` se rejoue sans danger : une reconnexion refait `glogin`, parce
    que l'authentification GeeLark ne survit pas a une coupure du lien.
    """

    def __init__(
        self,
        adresse: str,
        mot_de_passe: str | None,
        client: ClientAdb,
        delai_s: float = 30.0,
    ) -> None:
        self.adresse = adresse
        self._mot_de_passe = mot_de_passe
        self._client = client
        self.delai_s = delai_s
        self._appareil: Any = None

    @property
    def connectee(self) -> bool:
        """Un appareil a ete obtenu et `glogin` a passe."""
        return self._appareil is not None

    def connecter(self) -> None:
        """`adb connect`, puis `glogin`, puis une commande temoin.

        Raises:
            ErreurAdb: si le serveur refuse l'adresse, si `glogin` echoue ou si le
                shell ne repond pas.
        """
        debut = time.perf_counter()
        with self._traduire("connexion"):
            message = self._client.connect(self.adresse, timeout=self.delai_s)
            if "connected to" not in message or message.startswith(
                ("unable", "failed", "cannot")
            ):
                raise ErreurAdb(f"adb connect {self.adresse} : {message.strip()}")
            appareil = self._client.device(serial=self.adresse)
            if self._mot_de_passe:
                reponse = str(
                    appareil.shell(f"glogin {self._mot_de_passe}", timeout=self.delai_s)
                )
                if "fail" in reponse.lower() or "error" in reponse.lower():
                    raise ErreurAdb(f"glogin refuse sur {self.adresse} : {reponse.strip()}")
            temoin = str(appareil.shell("echo pret", timeout=self.delai_s)).strip()
            if temoin != "pret":
                raise ErreurAdb(f"shell muet sur {self.adresse} : {temoin!r}")
        self._appareil = appareil
        _journal.info(
            "adb.connectee",
            adresse=self.adresse,
            duree_ms=round((time.perf_counter() - debut) * 1000),
        )

    def deconnecter(self) -> None:
        """`adb disconnect`. Sans erreur si le lien etait deja ferme."""
        self._appareil = None
        try:
            self._client.disconnect(self.adresse, raise_error=False)
        except Exception as erreur:  # fermer ne doit jamais lever
            _journal.warning(
                "adb.deconnexion_impossible", adresse=self.adresse, erreur=str(erreur)
            )

    def _exiger(self) -> Any:
        if self._appareil is None:
            raise ErreurAdb(f"lien ADB non ouvert vers {self.adresse} : appeler connecter()")
        return self._appareil

    @contextmanager
    def _traduire(self, operation: str) -> Iterator[None]:
        """Toute exception d'adbutils ou du reseau devient une `ErreurAdb` nommee.

        adbutils leve `AdbError`, `AdbTimeout` ou une erreur de socket. Sans cette
        traduction, elles traversent l'appareil et la ligne de commande sans enveloppe
        JSON, et un agent qui pilote la commande n'a rien a lire.
        """
        try:
            yield
        except ErreurAdb:
            raise
        except Exception as erreur:
            raise ErreurAdb(
                f"{operation} ADB sur {self.adresse} : {type(erreur).__name__} {erreur}"
            ) from erreur

    def shell(self, commande: str, delai_s: float | None = None) -> str:
        """Execute une commande et rend sa sortie texte, derniere ligne vide retiree."""
        debut = time.perf_counter()
        appareil = self._exiger()
        with self._traduire("shell"):
            sortie = appareil.shell(commande, timeout=delai_s or self.delai_s)
        _journal.debug(
            "adb.shell",
            adresse=self.adresse,
            commande=commande[:120],
            duree_ms=round((time.perf_counter() - debut) * 1000),
        )
        return str(sortie)

    def shell_octets(self, commande: str, delai_s: float | None = None) -> bytes:
        """Execute une commande et rend sa sortie brute. Pour `screencap -p`."""
        appareil = self._exiger()
        with self._traduire("shell"):
            sortie = appareil.shell(commande, timeout=delai_s or self.delai_s, encoding=None)
        return bytes(sortie)

    def pousser(self, local: Path, distant: str) -> None:
        """Copie un fichier local sur le telephone."""
        appareil = self._exiger()
        with self._traduire("envoi"):
            appareil.sync.push(local, distant)
        _journal.info(
            "adb.pousse", adresse=self.adresse, distant=distant, octets=local.stat().st_size
        )

    def tirer(self, distant: str, local: Path) -> None:
        """Copie un fichier du telephone en local, en ecrasant."""
        local.parent.mkdir(parents=True, exist_ok=True)
        appareil = self._exiger()
        with self._traduire("reception"):
            appareil.sync.pull(distant, local, exist_ok=True)
        _journal.info("adb.tire", adresse=self.adresse, distant=distant)

    def capture_ecran(self) -> bytes:
        """Une capture PNG par `screencap -p`, sans passer par l'API GeeLark."""
        return self.shell_octets("screencap -p")

    def en_vie(self, delai_s: float = 5.0) -> bool:
        """Le lien repond-il encore. Ne leve jamais."""
        if self._appareil is None:
            return False
        try:
            return str(self._appareil.shell("echo pret", timeout=delai_s)).strip() == "pret"
        except Exception:  # un lien mort est une reponse, pas une erreur
            return False
