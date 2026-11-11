"""La couche action : jouer une action metier sur un appareil et dire ce qui s'est passe.

`executant` porte le contrat que le moteur de session appelle (`Executant`, une
demande, un resultat) ; `simule` l'executant du simulateur, qui rend la duree
prevue et ne touche rien ; `reel` l'executant des Reels, qui lit l'ecran, joue le
geste et verifie la post-condition sur l'image. La couche ne connait d'un appareil
que les contrats de `transport`, et ne nomme aucune plateforme.
"""
