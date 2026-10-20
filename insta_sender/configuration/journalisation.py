"""Journalisation structuree : un evenement JSON par appel et par action, sur l'erreur standard.

La sortie standard est reservee aux reponses des commandes, qu'un agent lit en
JSON. Tout le reste, appels API, gestes, incidents, va sur l'erreur standard,
une ligne JSON par evenement, horodatee en UTC, pour etre rejouable et filtrable
sans analyser de la prose.
"""

from __future__ import annotations

import logging
import sys

import structlog

_CONFIGUREE = False


def configurer_journal(niveau: str = "info") -> None:
    """Configure structlog une fois pour le processus. Appeler avant tout evenement."""
    global _CONFIGUREE
    if _CONFIGUREE:
        return
    seuil = getattr(logging, niveau.upper(), logging.INFO)
    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso", utc=True, key="horodatage"),
            structlog.processors.StackInfoRenderer(),
            structlog.processors.format_exc_info,
            structlog.processors.JSONRenderer(ensure_ascii=False),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(seuil),
        # `sys.stderr` est relu a chaque evenement, pas fige a la configuration :
        # c'est ce qui laisse pytest capturer les lignes, et ce qui suit une
        # redirection decidee apres coup.
        logger_factory=lambda *_: structlog.PrintLogger(file=sys.stderr),
        cache_logger_on_first_use=False,
    )
    _CONFIGUREE = True


def journal(nom: str) -> structlog.stdlib.BoundLogger:
    """Un journal nomme par sous-systeme : `interface.cli`, `persistance.sqlite`..."""
    configurer_journal()
    return structlog.get_logger(sous_systeme=nom)  # type: ignore[no-any-return]
