"""La simulation de flotte hors ligne : la demande, son controle, son execution."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Any, TypedDict

from pydantic import BaseModel, ConfigDict, Field, PrivateAttr, ValidationError, model_validator
from pydantic_core import InitErrorDetails, PydanticCustomError

from insta_sender.configuration.journalisation import journal
from insta_sender.interface.operations.contexte import Contexte
from insta_sender.interface.operations.erreurs import ErreurOperation, champs_fautifs
from insta_sender.interface.operations.regles import _chemin_regles
from insta_sender.scenario.chargeur import charger_regles

_journal = journal("interface.operations")


def lire_jours(texte: str) -> range:
    """Lit `0-11` ou `3` : une plage de jours du protocole, bornes comprises."""
    premier, _, dernier = texte.partition("-")
    try:
        debut = int(premier)
        fin = int(dernier) if dernier else debut
    except ValueError as erreur:
        raise ValueError(f"plage de jours illisible : {texte!r}, attendu 0-11") from erreur
    if fin < debut or debut < 0:
        raise ValueError(f"plage de jours invalide : {texte!r}")
    return range(debut, fin + 1)


def _champ_fautif(champ: str, valeur: Any, message: str) -> InitErrorDetails:
    """Une erreur de validation rattachee a son champ, avec un message deja redige."""
    return InitErrorDetails(
        type=PydanticCustomError("value_error", "{message}", {"message": message}),
        loc=(champ,),
        input=valeur,
    )


class DemandeSimulation(BaseModel):
    """Une simulation de flotte hors ligne : ses champs, leurs defauts, leurs controles.

    Ecrite une seule fois pour la ligne de commande, qui y lit ses defauts, pour
    l'API, dont le corps de `POST /simulations` en derive, et pour les
    operations, qui la recoivent deja controlee. La plage de jours et la date du
    jour 0 sont lues a la validation, une fois : `plage` et `date_debut`.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    comptes: int = Field(default=100, ge=1, description="nombre de comptes simules")
    jours: str = Field(default="0-11", description="jours du protocole, ex : 0-11 ou 3")
    profil: str | None = Field(default=None, description="profil de surcharge des regles")
    debut: str = Field(default="2026-09-12", description="date du jour 0, AAAA-MM-JJ")
    processus: int | None = Field(
        default=None,
        ge=1,
        description="processus fils ; 1 = dans le serveur, vide = automatique",
    )

    _plage: range = PrivateAttr()
    _date_debut: date = PrivateAttr()

    @model_validator(mode="after")
    def _lire_jours_et_date(self) -> DemandeSimulation:
        fautes: list[InitErrorDetails] = []
        try:
            self._plage = lire_jours(self.jours)
        except ValueError as erreur:
            fautes.append(_champ_fautif("jours", self.jours, str(erreur)))
        try:
            self._date_debut = date.fromisoformat(self.debut)
        except ValueError:
            message = f"date du jour 0 illisible : {self.debut!r}, attendu AAAA-MM-JJ"
            fautes.append(_champ_fautif("debut", self.debut, message))
        if fautes:
            raise ValidationError.from_exception_data(type(self).__name__, fautes)
        return self

    @property
    def plage(self) -> range:
        """Les jours du protocole a simuler, bornes comprises."""
        return self._plage

    @property
    def date_debut(self) -> date:
        """La date du jour 0."""
        return self._date_debut

    @classmethod
    def lire(cls, **valeurs: Any) -> DemandeSimulation:
        """La demande, ou `argument` qui nomme les champs fautifs sans recopier de valeur.

        Raises:
            ErreurOperation: `argument` si une valeur est refusee.
        """
        try:
            return cls(**valeurs)
        except ValidationError as erreur:
            champs = champs_fautifs(erreur)
            raise ErreurOperation(
                "argument",
                "; ".join(f"{c['champ']} : {c['message']}" for c in champs),
                {"champs": champs},
            ) from erreur


class SimulationVerifiee(TypedDict):
    """Une demande de simulation acceptee, et le nombre de journees qu'elle simulera."""

    comptes: int
    jours: str
    journees: int
    profil: str | None
    debut: str
    processus: int | None


def verifier_simulation(contexte: Contexte, demande: DemandeSimulation) -> SimulationVerifiee:
    """Controle une demande de simulation avant de la mettre en file.

    La demande a deja ses champs controles ; reste le profil, qui depend du
    fichier de regles. Le site recoit ainsi tout de suite un profil inconnu,
    plutot qu'un travail qui echoue quelques secondes plus tard.
    """
    chemin = _chemin_regles(contexte, None)
    if demande.profil:
        charger_regles(chemin, profil=demande.profil)
    return {
        "comptes": demande.comptes,
        "jours": demande.jours,
        "journees": demande.comptes * len(demande.plage),
        "profil": demande.profil,
        "debut": demande.debut,
        "processus": demande.processus,
    }


def simuler(
    contexte: Contexte,
    demande: DemandeSimulation,
    *,
    regles: Path | None = None,
    rapport: Path | None = None,
) -> dict[str, Any]:
    """Simule une flotte hors ligne et agrege : moyennes par jour, histogrammes, cout.

    Avec `rapport`, ecrit le JSON complet et sa version texte, et retire les
    histogrammes de la reponse : ils sont dans le fichier.
    """
    from insta_sender.simulation.rapport_simulation import rendre_texte, simuler_rapport

    chemin = _chemin_regles(contexte, regles)
    resultat = simuler_rapport(
        chemin,
        comptes=demande.comptes,
        jours=demande.plage,
        debut=demande.date_debut,
        profil=demande.profil,
        processus=demande.processus,
    )
    donnees = resultat.vers_dict()
    if rapport is not None:
        rapport.parent.mkdir(parents=True, exist_ok=True)
        rapport.write_text(
            json.dumps(donnees, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        texte = rapport.with_suffix(".txt")
        texte.write_text(rendre_texte(resultat), encoding="utf-8")
        donnees["rapport"] = str(rapport)
        donnees["rapport_texte"] = str(texte)
        del donnees["histogrammes"]
    _journal.info(
        "operation.simulation",
        comptes=demande.comptes,
        journees=resultat.journees,
        duree_s=round(resultat.duree_s, 1),
    )
    return donnees
