"""Le geste : la main d'un compte, ou tombent ses taps et comment partent ses balayages.

`humain` tire chaque geste autour du style du compte ; `configuration_humaine` lit
`regles/gestes_humains.yaml`. Les gestes partent en primitives REST (`Tap`,
`Balayage`) : un balayage est un trait droit entre deux points tires par la main.

Les trajectoires point par point et leur pilote temps reel (`trajectoire`,
`reduction`, `pilotes`) sont mis de cote le 2026-12-10 dans `archive/temps_reel/` :
le canal live d'ALI ne reproduit pas un lancer (voir le README de l'archive).
"""
