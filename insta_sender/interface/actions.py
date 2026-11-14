"""Les actions sur un telephone, en JSON : une seule definition pour l'API et la CLI.

Ecrit le 2026-11-11. Une union discriminee par `type` decrit chaque action ;
`POST /appareils/{id}/actions` la recoit en corps, `insta appareil action` la
lit dans son argument, et chacune devient une primitive de `transport.modeles`.

Le modele ne controle que la forme : un type connu, des champs presents, des
pixels positifs, un texte non vide. Les bornes qui dependent de la plateforme,
longueur de texte, duree d'appui, position dans l'ecran, sont celles de
`CapacitesAppareil.verifier`, appelee avant tout appel reseau : un depassement
y devient `primitive.non_supportee` (422), et ne coute rien. Decision du
2026-11-11 : ne pas recopier ici les bornes d'ALI, qui changeraient avec
iRemotech.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, RootModel, ValidationError

from insta_sender.interface.operations import ErreurOperation, champs_fautifs
from insta_sender.transport.modeles import (
    AppuiLong,
    Balayage,
    Defilement,
    FermerApplication,
    NomTouche,
    Primitive,
    Recentrer,
    Tap,
    Texte,
    Touche,
)

Coordonnee = Annotated[int, Field(ge=0, le=10_000)]
"""Un pixel de la capture ; l'ecran de chaque appareil borne plus serre."""


class _Action(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ActionTap(_Action):
    """Une pression breve en (x, y), pixels de la capture."""

    type: Literal["tap"]
    x: Coordonnee
    y: Coordonnee

    def primitive(self) -> Tap:
        """La primitive que l'appareil joue."""
        return Tap(self.x, self.y)


class ActionAppuiLong(_Action):
    """Une pression tenue `appui_ms` millisecondes."""

    type: Literal["appui_long"]
    x: Coordonnee
    y: Coordonnee
    appui_ms: int = Field(ge=0)

    def primitive(self) -> AppuiLong:
        """La primitive que l'appareil joue."""
        return AppuiLong(self.x, self.y, self.appui_ms)


class ActionBalayage(_Action):
    """Un balayage de (x1, y1) a (x2, y2), au rythme de la plateforme."""

    type: Literal["balayage"]
    x1: Coordonnee
    y1: Coordonnee
    x2: Coordonnee
    y2: Coordonnee

    def primitive(self) -> Balayage:
        """La primitive que l'appareil joue."""
        return Balayage(self.x1, self.y1, self.x2, self.y2)


class ActionDefilement(_Action):
    """Faire defiler la vue de `dy` pixels a partir de (x, y), positif vers le bas."""

    type: Literal["defilement"]
    x: Coordonnee
    y: Coordonnee
    dy: int = Field(ge=-10_000, le=10_000)

    def primitive(self) -> Defilement:
        """La primitive que l'appareil joue."""
        return Defilement(self.x, self.y, self.dy)


class ActionTexte(_Action):
    """Saisir un texte dans le champ qui a le focus."""

    type: Literal["texte"]
    texte: str = Field(min_length=1)

    def primitive(self) -> Texte:
        """La primitive que l'appareil joue."""
        return Texte(self.texte)


class ActionTouche(_Action):
    """Presser un bouton systeme."""

    type: Literal["touche"]
    nom: NomTouche

    def primitive(self) -> Touche:
        """La primitive que l'appareil joue."""
        return Touche(self.nom)


class ActionRecentrer(_Action):
    """Remettre le pointeur a une position connue."""

    type: Literal["recentrer"]

    def primitive(self) -> Recentrer:
        """La primitive que l'appareil joue."""
        return Recentrer()


class ActionFermerApplication(_Action):
    """Fermer l'application au premier plan, par le selecteur d'apps."""

    type: Literal["fermer_application"]

    def primitive(self) -> FermerApplication:
        """La primitive que l'appareil joue."""
        return FermerApplication()


class CorpsAction(
    RootModel[
        Annotated[
            ActionTap
            | ActionAppuiLong
            | ActionBalayage
            | ActionDefilement
            | ActionTexte
            | ActionTouche
            | ActionRecentrer
            | ActionFermerApplication,
            Field(discriminator="type"),
        ]
    ]
):
    """Une action sur un telephone, distinguee par `type`."""

    def primitive(self) -> Primitive:
        """La primitive que l'appareil joue."""
        return self.root.primitive()


def primitive_depuis(donnees: Any) -> Primitive:
    """Une action en JSON vers une primitive : `{"type": "tap", "x": 10, "y": 20}`.

    Types : `tap`, `appui_long` (`appui_ms`), `balayage` (`x1`, `y1`, `x2`, `y2`),
    `defilement` (`dy`, positif vers le bas), `texte`, `touche` (`nom`),
    `recentrer`, `fermer_application` (l'application au premier plan). Les
    coordonnees sont en pixels de la capture.

    Raises:
        ErreurOperation: `argument` si l'action est mal formee ; le message nomme
            les champs fautifs sans recopier de valeur.
    """
    try:
        return CorpsAction.model_validate(donnees).primitive()
    except ValidationError as erreur:
        champs = champs_fautifs(erreur)
        raise ErreurOperation(
            "argument",
            "action : " + "; ".join(f"{c['champ']} : {c['message']}" for c in champs),
            {"champs": champs},
        ) from erreur
