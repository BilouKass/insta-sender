"""La perception d'une simulation : les caracteristiques du contenu, tirees.

Sortie de `session.moteur` le 2026-12-06 : le moteur ne connait plus que le contrat
`Perception`, l'appelant choisit laquelle il lui donne. Elle vit dans `session` et
non dans `perception` parce qu'elle tire sur l'`Aleatoire` du compte, que la couche
perception n'a pas le droit d'importer.
"""

from __future__ import annotations

from insta_sender.comportement.aleatoire import Aleatoire
from insta_sender.perception.perception import CaracteristiquesContenu


class PerceptionSimulee:
    """Remplace la couche perception pendant une simulation.

    En execution reelle, ces variables viennent de l'ecran : les hashtags disent
    si le contenu appartient a la niche, les compteurs disent si l'engagement est
    eleve. Ici elles sont tirees, avec des proportions plausibles a reviser des
    que la premiere sonde aura mesure le reel.
    """

    def __init__(self, alea: Aleatoire, part_niche: float = 0.35) -> None:
        self.alea = alea
        """Le flux de la perception, `derive("perception")` de la session."""
        self.part_niche = part_niche

    def nouveau_contenu(self, orientation: str | None) -> CaracteristiquesContenu:
        """Tire les caracteristiques observables du contenu affiche."""
        part = self.part_niche if orientation == "niche_modele" else self.part_niche * 0.4
        # L'ordre des tirages est celui du modele d'origine : ne pas le changer,
        # l'empreinte du simulateur en depend.
        return CaracteristiquesContenu(
            contenu_dans_niche=self.alea.bernoulli(part),
            engagement_visible_eleve=self.alea.bernoulli(0.18),
            story_de_femme=self.alea.bernoulli(0.55),
            deja_abonne=self.alea.bernoulli(0.06),
        )
