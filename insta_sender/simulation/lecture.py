"""Relire un journal de session : quels contenus ont ete affiches, et ce qu'on en a fait.

Le moteur journalise des actions, pas des contenus. Pour verifier une propriete
comme "aucun like sur un reel passe tres vite", il faut rattacher chaque like,
chaque enregistrement et chaque repost au contenu qu'il vise. Ce module fait ce
rattachement une seule fois, pour les tests comme pour les mesures.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field

from insta_sender.simulation.moteur import Evenement, Issue

AFFICHAGES: dict[str, str] = {
    "charger_reel": "reel",
    "afficher_photo": "photo",
    "afficher_carrousel": "carrousel",
    "charger_video": "video",
}
"""Action qui fait apparaitre un contenu a l'ecran, et le format de ce contenu."""

# Chaque passe sur le contenu affiche. Le depassement de boucle est compte a part.
_PASSES = {
    "regarder_reel",
    "revisionner_reel",
    "regarder_photo",
    "regarder_slide_carrousel",
    "regarder_video",
}

# Ce que le compte peut faire du contenu affiche, et le champ qui le note.
_MARQUES = {
    "ouvrir_profil_auteur": "profil_ouvert",
    "aimer_contenu": "aime",
    "sauvegarder_contenu": "sauvegarde",
    "republier_contenu": "republie",
}

# Actions qui font entrer sur une surface : elles disent ou le contenu est rencontre.
_SURFACES = {
    "aller_onglet_reels": "reels",
    "aller_onglet_fil": "fil",
    "ouvrir_reel_depuis_resultats": "recherche",
}


@dataclass
class ContenuVu:
    """Un contenu affiche, et ce que le compte en a fait."""

    format: str
    surface: str | None
    """Onglet Reels, fil ou recherche. None si aucune entree de surface n'a precede."""
    longueur_s: float
    retour: bool
    """Vrai si le contenu est revu apres un retour en arriere."""
    passes: list[float] = field(default_factory=list)
    depassement_s: float = 0.0
    revisionne: bool = False
    profil_ouvert: bool = False
    aime: bool = False
    sauvegarde: bool = False
    republie: bool = False

    @property
    def temps_s(self) -> float:
        """Temps reellement passe dessus, depassement de boucle compris."""
        return sum(self.passes) + self.depassement_s

    @property
    def ratio(self) -> float:
        """Part du contenu vue. Depasse 1 des qu'il y a revisionnage."""
        return self.temps_s / self.longueur_s if self.longueur_s > 0 else 0.0

    @property
    def interesse(self) -> bool:
        """Le compte a manifeste de l'interet : like, ou profil de l'auteur ouvert."""
        return self.aime or self.profil_ouvert

    @property
    def engage(self) -> bool:
        """Au moins une action d'interet sur ce contenu."""
        return self.aime or self.sauvegarde or self.republie


def contenus_du_journal(journal: Iterable[Evenement]) -> list[ContenuVu]:
    """Reconstitue les contenus affiches pendant une session, dans l'ordre.

    Seuls les evenements faits comptent. Une action d'interet se rattache au
    dernier contenu affiche, ce qui est exact parce que le fichier de regles les
    place toutes apres le visionnage et avant le balayage suivant.
    """
    contenus: list[ContenuVu] = []
    surface: str | None = None
    for evenement in journal:
        if evenement.issue is not Issue.FAITE:
            continue
        libelle = evenement.libelle
        if libelle in _SURFACES:
            surface = _SURFACES[libelle]
        if libelle in AFFICHAGES:
            contenus.append(
                ContenuVu(
                    format=AFFICHAGES[libelle],
                    surface=surface,
                    longueur_s=evenement.duree_s,
                    retour=evenement.activite == "retour_arriere",
                )
            )
        elif not contenus:
            continue
        elif libelle in _PASSES:
            contenus[-1].passes.append(evenement.duree_s)
            if libelle == "revisionner_reel":
                contenus[-1].revisionne = True
        elif libelle == "depasser_reprise_boucle":
            contenus[-1].depassement_s += evenement.duree_s
        elif libelle in _MARQUES:
            setattr(contenus[-1], _MARQUES[libelle], True)
    return contenus
