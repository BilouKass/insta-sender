"""L'executant du simulateur : tout reussit, en exactement le temps prevu.

C'est ce qui garde le simulateur identique au bit pres a ce qu'il etait avant le
port : la duree rendue est la duree demandee, l'issue toujours `FAITE`, et rien
n'est tire ni retenu (dix mille comptes ne doivent rien accumuler ici).
"""

from __future__ import annotations

from insta_sender.action.executant import DemandeAction, IssueAction, ResultatAction


class ExecutantSimule:
    """Un `Executant` qui ne touche rien et ne se trompe jamais."""

    def executer(self, demande: DemandeAction) -> ResultatAction:
        """L'action est faite, en exactement sa duree prevue."""
        return ResultatAction(IssueAction.FAITE, demande.duree_prevue_s)

    def attendre(self, secondes: float) -> float:
        """Le temps demande passe, ni plus ni moins."""
        return secondes
