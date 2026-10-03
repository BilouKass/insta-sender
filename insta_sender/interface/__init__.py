"""Interface : la ligne de commande, pensee pour etre pilotee par un agent.

Toute commande sort du JSON sur la sortie standard, dans une enveloppe unique
`{"ok", "donnees", "erreurs"}`, et ses journaux sur l'erreur standard. Toute
commande est idempotente, et celles qui coutent de l'argent acceptent `--a-blanc`.
"""
