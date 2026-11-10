"""L'infrastructure transverse : parametres lus dans l'environnement, journal structure,
ecriture atomique des fichiers.

C'est la couche du bas, que tous les paquets sauf `transport` peuvent importer, et
qui n'importe aucun autre paquet du projet (`tests/test_architecture.py`).
Repris de la phase GeeLark le 2026-10-20 pour les parametres et le journal ;
`fichiers.py` y est venu le 2026-11-10, depuis `persistance`, pour casser le cycle
`scenario` <-> `persistance`.
"""
