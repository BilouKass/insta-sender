"""La couche action : jouer une action metier sur un appareil et dire ce qui s'est passe.

`executant` porte le contrat que le moteur de session appelle (`Executant`, une
demande, un resultat) ; `simule` l'executant du simulateur, qui rend la duree
prevue et ne touche rien. L'executant reel, qui lira l'ecran, jouera le geste et
verifiera la post-condition, viendra ici aussi. La couche ne connait d'un
appareil que les contrats de `transport`, et ne nomme aucune plateforme.
"""
