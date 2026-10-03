"""La connexion Instagram par tache GeeLark, suivie jusqu'a son issue, sans reseau."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import pytest

from insta_sender.transport.client_geelark import StatutTache, Tache
from insta_sender.transport.connexion import (
    ConnexionGeelark,
    ConnexionMaison,
    IssueConnexion,
    connexion_par_nom,
)


class _Horloge:
    def __init__(self) -> None:
        self.t = 0.0

    def lire(self) -> float:
        return self.t

    def dormir(self, duree: float) -> None:
        self.t += duree


class _FauxClient:
    """Rend une tache, puis une suite de statuts a chaque interrogation."""

    def __init__(self, statuts: Sequence[tuple[StatutTache, int | None, str | None]]) -> None:
        self._statuts = list(statuts)
        self.lancements: list[dict[str, Any]] = []
        self.interrogations = 0

    def lancer_login_instagram(
        self, telephone: str, compte: str, mot_de_passe: str, **reste: Any
    ) -> str:
        self.lancements.append(
            {"telephone": telephone, "compte": compte, "mot_de_passe": mot_de_passe, **reste}
        )
        return "tache-1"

    def interroger_taches(self, ids: Sequence[str]) -> dict[str, Tache]:
        self.interrogations += 1
        statut, code, desc = (
            self._statuts.pop(0) if len(self._statuts) > 1 else self._statuts[0]
        )
        return {i: Tache(i, statut, code, desc, 61 if statut.finale else None, {}) for i in ids}


def _connexion(client: _FauxClient, horloge: _Horloge) -> ConnexionGeelark:
    return ConnexionGeelark(
        client,  # type: ignore[arg-type]
        pas_s=10.0,
        horloge=horloge.lire,
        dormir=horloge.dormir,
        maintenant_s=lambda: 1741846843.7,
    )


def test_une_connexion_reussie_suit_la_tache_jusqu_a_terminee(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """En attente, en cours, terminee : trois interrogations, une issue connectee."""
    client = _FauxClient(
        [
            (StatutTache.EN_ATTENTE, None, None),
            (StatutTache.EN_COURS, None, None),
            (StatutTache.TERMINEE, None, None),
        ]
    )
    horloge = _Horloge()
    resultat = _connexion(client, horloge).connecter("t1", "compte@x.com", "mdp-secret")

    assert resultat.reussie and resultat.issue is IssueConnexion.CONNECTE
    assert resultat.tache == "tache-1"
    assert client.interrogations == 3
    assert resultat.duree_s == pytest.approx(20.0)
    assert client.lancements[0]["planifie_a_s"] == 1741846843
    assert client.lancements[0]["mot_de_passe"] == "mdp-secret"
    assert "mdp-secret" not in capsys.readouterr().err


def test_un_echec_porte_le_code_et_la_raison() -> None:
    """20130 « Account password is wrong » remonte tel quel, pour decider de la suite."""
    client = _FauxClient([(StatutTache.ECHOUEE, 20130, "Account password is wrong")])
    resultat = _connexion(client, _Horloge()).connecter("t1", "c", "m")
    assert resultat.issue is IssueConnexion.ECHEC
    assert resultat.code_echec == 20130
    assert resultat.description == "Account password is wrong"


def test_une_tache_annulee_est_une_issue_a_part() -> None:
    """Annulee n'est ni un echec ni une expiration : l'appelant decide."""
    client = _FauxClient([(StatutTache.ANNULEE, None, None)])
    assert (
        _connexion(client, _Horloge()).connecter("t1", "c", "m").issue is IssueConnexion.ANNULEE
    )


def test_une_tache_qui_n_aboutit_pas_expire() -> None:
    """Passe le delai, on rend la main : la tache GeeLark continue de son cote."""
    client = _FauxClient([(StatutTache.EN_COURS, None, None)])
    resultat = _connexion(client, _Horloge()).connecter("t1", "c", "m", delai_s=35.0)
    assert resultat.issue is IssueConnexion.EXPIREE
    assert resultat.tache == "tache-1"
    assert client.interrogations == 5


def test_la_connexion_maison_n_est_pas_ecrite_et_le_dit() -> None:
    """Le point de branchement existe, mais il ne passe jamais pour un login reussi."""
    with pytest.raises(NotImplementedError, match="premier_contact"):
        ConnexionMaison().connecter("t1", "c", "m")


def test_le_choix_par_nom() -> None:
    """`geelark` et `maison` sont les deux noms connus."""
    client = _FauxClient([(StatutTache.TERMINEE, None, None)])
    assert connexion_par_nom("geelark", client).nom == "geelark"  # type: ignore[arg-type]
    assert connexion_par_nom("maison", client).nom == "maison"  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="connexion inconnue"):
        connexion_par_nom("autre", client)  # type: ignore[arg-type]
