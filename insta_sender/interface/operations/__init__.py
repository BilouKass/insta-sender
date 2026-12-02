"""Les operations de l'outil, communes a la ligne de commande et a l'API HTTP.

Une operation recoit un `Contexte` et des arguments nommes, renvoie des donnees
serialisables en JSON, et signale un echec en levant une exception. Elle ne sait
rien de la facon dont on l'appelle : ni typer, ni HTTP, ni sortie standard.

La traduction d'une exception en code stable vit ici aussi, une seule fois, pour
que `insta compte etat inconnu` et `GET /comptes/inconnu` repondent le meme
`compte.inconnu`. Chaque code porte le statut HTTP que l'API renverra.

Ecrit le 2026-11-09, phase 1 du plan de l'API : le corps des commandes sort de
`cli.py` sans changer leur comportement. Decoupe en paquet le 2026-11-11, un
module par sujet ; ce fichier reexporte tout, si bien que
`from insta_sender.interface.operations import X` et `operations.X` marchent
comme avant.

- `contexte` : les parametres lus et le depot ouvert ;
- `erreurs` : codes stables, statuts HTTP, enveloppe, `executer` ;
- `regles` : validation, schema, lecture, edition, historique ;
- `parametres` : lecture des parametres et reecriture du `.env` ;
- `simulation` : la demande de simulation, son controle, son execution ;
- `comptes` : liste et etat des comptes du depot ;
- `affectations` : quel compte vit sur quel telephone, sous quel pseudo ;
- `flotte` : le rapport du matin ;
- `contenu` : la bibliotheque, son stock par compte, ses vignettes.
"""

from __future__ import annotations

from insta_sender.interface.operations.affectations import (
    affecter_compte,
    lister_affectations,
    retirer_affectation,
)
from insta_sender.interface.operations.comptes import LigneCompte, etat_compte, lister_comptes
from insta_sender.interface.operations.contenu import lister_bibliotheque, vignette_source
from insta_sender.interface.operations.contexte import (
    Contexte,
    construire_contexte,
    ouvrir_depot,
)
from insta_sender.interface.operations.erreurs import (
    STATUT_HTTP,
    Echec,
    EchecOperation,
    ErreurOperation,
    champs_fautifs,
    echec_parametres,
    executer,
    reussite,
    traduire_erreur,
    une_erreur,
)
from insta_sender.interface.operations.flotte import rapport_flotte
from insta_sender.interface.operations.parametres import (
    PARAMETRES_AU_DEMARRAGE,
    LigneParametre,
    ParametresEcrits,
    ParametresLus,
    lire_parametres,
    modifier_parametres,
)
from insta_sender.interface.operations.regles import (
    EditionRendue,
    ReglesValidees,
    ResumeRegles,
    TexteValide,
    dossier_historique,
    historique_regles,
    lire_regles,
    modifier_regles,
    remplacer_texte_regles,
    restaurer_regles,
    resumer_regles,
    schema_regles,
    valider_regles,
    valider_texte_regles,
)
from insta_sender.interface.operations.simulation import (
    DemandeSimulation,
    SimulationVerifiee,
    lire_jours,
    simuler,
    verifier_simulation,
)

__all__ = [
    "PARAMETRES_AU_DEMARRAGE",
    "STATUT_HTTP",
    "Contexte",
    "DemandeSimulation",
    "Echec",
    "EchecOperation",
    "EditionRendue",
    "ErreurOperation",
    "LigneCompte",
    "LigneParametre",
    "ParametresEcrits",
    "ParametresLus",
    "ReglesValidees",
    "ResumeRegles",
    "SimulationVerifiee",
    "TexteValide",
    "affecter_compte",
    "champs_fautifs",
    "construire_contexte",
    "dossier_historique",
    "echec_parametres",
    "etat_compte",
    "executer",
    "historique_regles",
    "lire_jours",
    "lire_parametres",
    "lire_regles",
    "lister_affectations",
    "lister_bibliotheque",
    "lister_comptes",
    "modifier_parametres",
    "modifier_regles",
    "ouvrir_depot",
    "rapport_flotte",
    "remplacer_texte_regles",
    "restaurer_regles",
    "resumer_regles",
    "retirer_affectation",
    "reussite",
    "schema_regles",
    "simuler",
    "traduire_erreur",
    "une_erreur",
    "valider_regles",
    "valider_texte_regles",
    "verifier_simulation",
    "vignette_source",
]
