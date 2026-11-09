"""Le geste : une trajectoire calculee, puis reduite a ce que l'appareil sait jouer.

`trajectoire` porte le geste voulu, independant de toute plateforme. `reduction`
le traduit, par une fonction pure, en positions temps reel ou en primitives, et
dit ce qui s'est perdu en route. `pilotes` le joue sur un appareil. Le
generateur analytique de C4 viendra au-dessus, sans rien changer ici.
"""
