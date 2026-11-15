"""Le journal d'audit : qui a fait quoi, quand, depuis ou.

Ecrit le 2026-11-15 (mode distant, W1). Plusieurs personnes piloteront l'outil :
chaque connexion, reussie ou non, chaque ecriture par l'API et chaque changement
d'utilisateur y laisse une ligne JSON, dans `donnees/audit.jsonl`. Le fichier ne
fait que grandir ; une ligne ne porte jamais de secret (ni jeton, ni signature, ni
corps de requete), seulement des noms, des chemins et des statuts.
"""

from __future__ import annotations

import json
import threading
from collections import deque
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

_VERROUS: dict[Path, threading.Lock] = {}
_VERROU_DES_VERROUS = threading.Lock()


def _verrou(chemin: Path) -> threading.Lock:
    with _VERROU_DES_VERROUS:
        return _VERROUS.setdefault(chemin.resolve(), threading.Lock())


class JournalAudit:
    """Un fichier JSON Lines, une ligne par evenement, ajoutee a la fin."""

    def __init__(self, chemin: str | Path) -> None:
        self.chemin = Path(chemin)

    def noter(
        self,
        qui: str | None,
        quoi: str,
        *,
        statut: int | None = None,
        ip: str | None = None,
        detail: dict[str, Any] | None = None,
        quand: datetime | None = None,
    ) -> dict[str, Any]:
        """Ajoute une ligne et la rend. `qui` vaut None pour un inconnu."""
        ligne: dict[str, Any] = {
            "quand": (quand or datetime.now(UTC)).isoformat(timespec="seconds"),
            "qui": qui,
            "quoi": quoi,
        }
        if statut is not None:
            ligne["statut"] = statut
        if ip is not None:
            ligne["ip"] = ip
        if detail:
            ligne["detail"] = detail
        texte = json.dumps(ligne, ensure_ascii=False) + "\n"
        self.chemin.parent.mkdir(parents=True, exist_ok=True)
        with _verrou(self.chemin), self.chemin.open("a", encoding="utf-8", newline="\n") as f:
            f.write(texte)
        return ligne

    def lire(self, limite: int = 100, qui: str | None = None) -> list[dict[str, Any]]:
        """Les `limite` dernieres lignes, les plus recentes en dernier ; filtrees par `qui`."""
        if not self.chemin.exists():
            return []
        dernieres: deque[dict[str, Any]] = deque(maxlen=max(limite, 0))
        with self.chemin.open(encoding="utf-8") as fichier:
            for brute in fichier:
                try:
                    ligne = json.loads(brute)
                except ValueError:
                    continue  # une ligne coupee par un arret brutal
                if qui is None or ligne.get("qui") == qui:
                    dernieres.append(ligne)
        return list(dernieres)
