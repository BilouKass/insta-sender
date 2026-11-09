"""La file des travaux longs : etats, erreurs traduites, conservation, ordre."""

from __future__ import annotations

import threading

from insta_sender.interface.operations import Echec, EchecOperation
from insta_sender.interface.travaux import Registre


def test_un_travail_passe_par_ses_etats_et_garde_son_resultat() -> None:
    registre = Registre()
    feu = threading.Event()

    def fonction() -> dict[str, int]:
        feu.wait(5)
        return {"valeur": 42}

    resume = registre.soumettre("essai", {"n": 1}, fonction)
    assert resume["etat"] in ("en_attente", "en_cours") and "resultat" not in resume
    feu.set()
    registre.attendre(resume["identifiant"], 5)
    travail = registre.lire(resume["identifiant"])
    assert travail is not None
    assert travail["etat"] == "termine" and travail["resultat"] == {"valeur": 42}
    assert travail["demande"] == {"n": 1} and travail["duree_s"] >= 0
    registre.fermer()


def test_un_echec_garde_ses_codes_et_une_panne_devient_interne() -> None:
    registre = Registre()

    def echec_prevu() -> None:
        raise EchecOperation(Echec([{"code": "argument", "message": "jours"}]))

    def panne() -> None:
        raise RuntimeError("boum")

    premier = registre.soumettre("essai", {}, echec_prevu)["identifiant"]
    second = registre.soumettre("essai", {}, panne)["identifiant"]
    registre.attendre(premier, 5)
    registre.attendre(second, 5)
    travail = registre.lire(premier)
    assert travail is not None and travail["etat"] == "echoue"
    assert travail["erreurs"] == [{"code": "argument", "message": "jours"}]
    assert "resultat" not in travail
    panne_lue = registre.lire(second)
    assert panne_lue is not None
    assert panne_lue["erreurs"] == [{"code": "interne", "message": "RuntimeError: boum"}]
    registre.fermer()


def test_un_seul_ouvrier_fait_attendre_les_suivants() -> None:
    registre = Registre(ouvriers=1)
    feu = threading.Event()
    premier = registre.soumettre("essai", {}, lambda: feu.wait(5))["identifiant"]
    second = registre.soumettre("essai", {}, lambda: "fait")["identifiant"]
    lu = registre.lire(second)
    assert lu is not None and lu["etat"] == "en_attente"
    feu.set()
    registre.attendre(second, 5)
    lu = registre.lire(second)
    assert lu is not None and lu["etat"] == "termine"
    assert [t["identifiant"] for t in registre.lister()] == [second, premier]
    registre.fermer()


def test_les_vieux_travaux_finis_sont_oublies_jamais_un_travail_en_cours() -> None:
    registre = Registre(conservation=2)
    feu = threading.Event()
    long = registre.soumettre("essai", {}, lambda: feu.wait(5))["identifiant"]
    feu.set()
    registre.attendre(long, 5)
    identifiants = []
    for rang in range(3):
        identifiant = registre.soumettre("essai", {"rang": rang}, lambda: None)["identifiant"]
        registre.attendre(identifiant, 5)
        identifiants.append(identifiant)
    restants = [t["identifiant"] for t in registre.lister()]
    assert len(restants) == 2 and restants[0] == identifiants[-1]
    assert registre.lire(long) is None and registre.lire("inexistant") is None
    registre.fermer()
