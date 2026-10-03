"""Eteindre ce qui n'aurait pas du rester allume.

Deux balayages. `eteindre_orphelins` tourne au debut de chaque commande : il
eteint les telephones dont le bail appartient a un processus mort sur cette
machine. `eteindre_tout` est la commande de secours de l'operateur : elle eteint
tout telephone allume du compte, bail ou pas.

Un telephone qui refuse de s'eteindre garde son bail, pour que le balayage suivant
reessaie. Un telephone deja eteint, ou inconnu du compte, rend simplement son bail.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timedelta

from insta_sender.configuration.journalisation import journal
from insta_sender.persistance.baux import Bail, DepotBaux, bail_vivant
from insta_sender.transport.client_geelark import (
    CODES_DEJA_ETEINT,
    ClientGeelark,
    ErreurGeelark,
)

_journal = journal("transport.balayage")


def eteindre_un(client: ClientGeelark, baux: DepotBaux, telephone: str) -> bool:
    """Eteint un telephone et rend son bail. False, bail conserve, si l'arret est refuse.

    Un telephone deja eteint ou inconnu du compte n'a rien a eteindre : le bail est
    rendu et la fonction rend True.
    """
    try:
        client.arreter_telephones([telephone]).exiger(telephone, "/phone/stop")
    except ErreurGeelark as erreur:
        if erreur.code not in CODES_DEJA_ETEINT:
            _journal.error("balayage.arret_refuse", telephone=telephone, code=erreur.code)
            return False
    baux.rendre(telephone)
    return True


def eteindre_orphelins(
    client: ClientGeelark,
    baux: DepotBaux,
    vivant: Callable[[Bail], bool] = bail_vivant,
    age_max: timedelta | None = None,
    maintenant: datetime | None = None,
) -> list[str]:
    """Eteint les telephones des baux orphelins de cette machine. Rend ceux qui l'ont ete.

    `age_max` rend orphelin tout bail plus vieux, processus vivant ou pas : aucune
    session ne dure autant, et un telephone allume depuis plus longtemps est un oubli.
    """
    eteints = []
    for bail in baux.orphelins(vivant, age_max=age_max, maintenant=maintenant):
        _journal.warning(
            "balayage.orphelin",
            telephone=bail.telephone,
            processus=bail.processus,
            depuis=bail.debut.isoformat(),
        )
        if eteindre_un(client, baux, bail.telephone):
            eteints.append(bail.telephone)
    return eteints


def eteindre_tout(client: ClientGeelark, baux: DepotBaux) -> list[str]:
    """Eteint tout telephone allume du compte, bail ou pas. La commande de secours."""
    cibles = {bail.telephone for bail in baux.actifs()}
    cibles |= {telephone.identifiant for telephone in client.lister_telephones(allumes=True)}
    eteints = []
    for telephone in sorted(cibles):
        if eteindre_un(client, baux, telephone):
            eteints.append(telephone)
    _journal.info("balayage.tout", eteints=eteints)
    return eteints
