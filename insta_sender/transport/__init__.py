"""Le seul paquet qui parle a une plateforme d'appareils.

Ce qui est ici se lit en deux etages.

Les **contrats**, communs a toutes les plateformes : `modeles` (primitives,
capture, accuse), `capacites` (ce qu'un appareil sait jouer), `consommation`
(ce que coute une operation), `erreurs` (codes stables), `appareil` (les
protocoles `Plateforme`, `Appareil`, `SourceTrames`, `CanalPointeur`) et
`fabrique` (le choix de la plateforme par son nom). Le reste du projet n'importe
que ces modules-la.

Les **implementations** : `rejeu`, qui n'envoie rien et sert les tests, puis un
sous-paquet par plateforme reelle. `aliremote/` est ecrit et retenu (decision Q1) ;
`iremotech/` reste une option, pas encore ecrite.
`profils` donne les capacites et les couts de reference de chacune, sources par
les fiches de `documentation/`. Seuls les sous-paquets de plateforme ont le droit
d'importer `httpx` ou `websockets` ; un test d'architecture y veille.
"""
