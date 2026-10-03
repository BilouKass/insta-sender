"""La documentation generee suit le code, et chaque code d'erreur a sa conduite a tenir.

`outils/maj_doc.py` produit les sections `AUTO-GENERATED` de `documentation/exploitation.md`
et `documentation/contribuer.md`. Ces tests font rougir la suite des qu'une commande, une
variable d'environnement, un code d'erreur, un evenement du journal ou un outil change
sans que la doc suive.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path
from types import ModuleType

RACINE = Path(__file__).resolve().parent.parent


def _maj_doc() -> ModuleType:
    """Charge `outils/maj_doc.py`, qui n'est pas dans un paquet."""
    spec = importlib.util.spec_from_file_location("maj_doc", RACINE / "outils" / "maj_doc.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_les_sections_generees_de_la_doc_sont_a_jour() -> None:
    """Une commande ou une variable ajoutee sans regenerer la doc fait echouer la suite."""
    perimees = _maj_doc().sections_perimees()
    assert not perimees, "A regenerer : uv run python outils/maj_doc.py\n" + "\n".join(perimees)


def test_chaque_code_d_erreur_a_sa_conduite_a_tenir() -> None:
    """Un nouveau code d'erreur dans la ligne de commande exige sa ligne dans le runbook."""
    orphelins = _maj_doc().codes_sans_conduite()
    assert not orphelins, "Codes sans conduite dans exploitation.md :\n" + "\n".join(orphelins)


def test_les_codes_d_erreur_lus_dans_le_code_sont_complets() -> None:
    """Le generateur trouve bien les codes, issues de connexion depliees comprises."""
    codes = {code for code, _ in _maj_doc().codes_erreur()}
    assert {"parametres.invalides", "geelark.<code>", "interne", "interrompu"} <= codes
    assert {"connexion.echec", "connexion.indeterminee"} <= codes
    assert "connexion.connecte" not in codes
