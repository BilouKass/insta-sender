"""Le graphe de navigation, la pile, et la coherence des activites avec les ecrans.

Les quatre derniers tests sont les plus utiles : ils confrontent le fichier de
regles au graphe et trouvent, sans telephone, les activites qui melangent
navigation et tache. Deux d'entre eux epinglent une dette connue, relevee par la
revue du 2026-09-27 : la liste doit maigrir, jamais grossir.
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest

from insta_sender.perception.ecrans import (
    ECRAN_HERITE,
    Catalogue,
    Ecran,
    PileEcrans,
    Transition,
    charger_catalogue,
)
from insta_sender.scenario.schema import Activite, Noeud, ReglesWarmup

# Activites dont le corps declenche une action qui change d'ecran. Chacune est une
# sous-activite a extraire, avec son propre ecran, son entree et sa sortie.
DETTE_NAVIGATION_DANS_LE_CORPS = {
    ("explorer_profil", "regarder_stories_a_la_une"),
    ("explorer_profil", "consulter_abonnements"),
    ("publier_note", "ouvrir_selecteur_musique"),
    ("recherche_thematique", "ouvrir_reel_depuis_resultats"),
}

# Actions emises depuis une activite posee sur un autre ecran que celui qu'elles
# exigent. Reagir a une story suppose la visionneuse ouverte, aimer un commentaire
# suppose la feuille de commentaires, ecouter et choisir une musique supposent le
# selecteur ouvert.
DETTE_ACTION_SUR_LE_MAUVAIS_ECRAN = {
    ("explorer_profil", "reagir_story"),
    ("explorer_profil", "aimer_commentaire"),
    ("publier_note", "ecouter_extrait_suggere"),
    ("publier_note", "choisir_musique_suggeree"),
}


@pytest.fixture(scope="module")
def catalogue() -> Catalogue:
    """Le graphe de navigation livre avec le paquet perception."""
    return charger_catalogue()


def _noeuds(noeud: Noeud) -> Iterator[Noeud]:
    """Le noeud et tous ses descendants, quelle que soit sa forme."""
    yield noeud
    for enfant in noeud.sequence or []:
        yield from _noeuds(enfant)
    if noeud.boucle is not None:
        yield from _noeuds(noeud.boucle.iteration)
    if noeud.choix_pondere is not None:
        for branche in noeud.choix_pondere.branches:
            for enfant in branche.sequence:
                yield from _noeuds(enfant)
    for enfant in noeud.enchainer:
        yield from _noeuds(enfant)


def _actions_du_corps(activite: Activite) -> set[str]:
    """Les actions du corps seul : ni l'entree, ni la sortie."""
    if activite.corps is None:
        return set()
    return {n.action for n in _noeuds(activite.corps) if n.action is not None}


def _actions_d_entree(activite: Activite) -> set[str]:
    """Les actions de l'entree seule."""
    return {
        n.action for noeud in activite.entree for n in _noeuds(noeud) if n.action is not None
    }


def _arete(catalogue: Catalogue, depuis: Ecran, action: str) -> Transition:
    """L'arete qui part de cet ecran par cette action."""
    for arete in catalogue.aretes(depuis):
        if arete.action == action:
            return arete
    raise AssertionError(f"aucune arete {action} depuis {depuis.value}")


# ---------------------------------------------------------------------------
# Le graphe
# ---------------------------------------------------------------------------


def test_le_catalogue_se_charge_et_declare_tous_les_ecrans(catalogue: Catalogue) -> None:
    """Le chargement echoue si un ecran manque, donc le charger suffit a le verifier."""
    assert set(catalogue.barre_navigation) == set(Ecran)
    assert catalogue.action_retour == "revenir_en_arriere"
    assert catalogue.profondeur_max >= 1
    assert catalogue.version_application == "non_verifiee"


def test_les_onglets_sont_a_un_geste_de_toute_surface_qui_porte_la_barre(
    catalogue: Catalogue,
) -> None:
    """La barre du bas est la seule chose qui rende un onglet atteignable."""
    for depuis in Ecran:
        if not catalogue.a_la_barre(depuis):
            continue
        for onglet in catalogue.onglets:
            chemin = catalogue.chemin(depuis, onglet)
            assert chemin is not None and len(chemin) <= 1


def test_retaper_l_onglet_deja_actif_est_une_arete(catalogue: Catalogue) -> None:
    """Tranche le 2026-09-27 : un humain retape l'onglet ou il est, et la file remonte."""
    aretes = catalogue.aretes(Ecran.REELS_ONGLET)
    assert any(a.vers is Ecran.REELS_ONGLET and a.par_la_barre for a in aretes)


def test_un_reel_plein_ecran_ne_donne_acces_a_aucun_onglet(catalogue: Catalogue) -> None:
    """Observe le 2026-09-27 : sans la barre du bas, aucun onglet n'est atteignable."""
    for onglet in catalogue.onglets:
        assert catalogue.chemin(Ecran.REELS_PLEIN_ECRAN, onglet) is None


def test_tout_ecran_est_atteignable_depuis_le_fil(catalogue: Catalogue) -> None:
    """Sauf INCONNU, qui n'a pas d'arete : on n'y va pas, on s'y retrouve."""
    for cible in Ecran:
        if cible is Ecran.INCONNU:
            continue
        assert catalogue.chemin(Ecran.FIL, cible) is not None, cible.value
    assert catalogue.aretes(Ecran.INCONNU) == ()


# ---------------------------------------------------------------------------
# La pile
# ---------------------------------------------------------------------------


def test_le_retour_depuis_un_reel_plein_ecran_ramene_a_la_recherche(
    catalogue: Catalogue,
) -> None:
    """Observation 1 de Baptiste, le 2026-09-27."""
    pile = PileEcrans(catalogue, Ecran.RECHERCHE)
    pile.appliquer(_arete(catalogue, Ecran.RECHERCHE, "ouvrir_reel_depuis_resultats"))
    assert pile.courant is Ecran.REELS_PLEIN_ECRAN
    assert pile.retour() is Ecran.RECHERCHE


def test_le_retour_depuis_un_profil_ouvert_depuis_un_reel_plein_ecran_y_ramene(
    catalogue: Catalogue,
) -> None:
    """Observation 2 de Baptiste : on retombe sur la meme configuration de reels."""
    pile = PileEcrans(catalogue, Ecran.RECHERCHE)
    pile.appliquer(_arete(catalogue, Ecran.RECHERCHE, "ouvrir_reel_depuis_resultats"))
    pile.appliquer(_arete(catalogue, Ecran.REELS_PLEIN_ECRAN, "ouvrir_profil_auteur"))
    assert pile.retour() is Ecran.REELS_PLEIN_ECRAN
    assert pile.profondeur == 1


def test_l_echappement_remonte_jusqu_a_la_barre_du_bas(catalogue: Catalogue) -> None:
    """La procedure de secours : deux retours depuis un profil ouvert depuis un reel."""
    pile = PileEcrans(catalogue, Ecran.RECHERCHE)
    pile.appliquer(_arete(catalogue, Ecran.RECHERCHE, "ouvrir_reel_depuis_resultats"))
    pile.appliquer(_arete(catalogue, Ecran.REELS_PLEIN_ECRAN, "ouvrir_profil_auteur"))

    echappee = pile.echapper()
    assert (echappee.retours, echappee.relance) == (2, False)

    itineraire = pile.itineraire(Ecran.FIL)
    assert itineraire.retours == 2
    assert [t.action for t in itineraire.transitions] == ["aller_onglet_fil"]
    assert itineraire.nb_gestes == 3


def test_taper_un_onglet_vide_la_pile(catalogue: Catalogue) -> None:
    """Depuis un onglet, un retour sort de l'application : la pile ne garde rien.

    L'arete est construite a la main, parce qu'aucune surface sans barre n'en porte
    dans le catalogue actuel. Le cas se presentera des que la question ouverte du
    2026-09-27 sera tranchee : si `profil_autre` garde la barre du bas, une pile
    profonde pourra taper un onglet directement.
    """
    pile = PileEcrans(catalogue, Ecran.RECHERCHE)
    pile.appliquer(_arete(catalogue, Ecran.RECHERCHE, "ouvrir_reel_depuis_resultats"))
    assert pile.profondeur == 1

    onglet = Transition(
        depuis=Ecran.REELS_PLEIN_ECRAN,
        vers=Ecran.FIL,
        action="aller_onglet_fil",
        element="onglet_fil",
        par_la_barre=True,
    )
    pile.appliquer(onglet)

    assert pile.ecrans() == (Ecran.FIL,)
    assert pile.profondeur == 0
    with pytest.raises(ValueError, match="pile vide"):
        pile.retour()


def test_une_transition_qui_ne_part_pas_du_courant_est_refusee(catalogue: Catalogue) -> None:
    """Un geste joue sur le mauvais ecran est une faute, pas une approximation."""
    pile = PileEcrans(catalogue, Ecran.FIL)
    with pytest.raises(ValueError, match="alors que la pile est sur fil"):
        pile.appliquer(_arete(catalogue, Ecran.RECHERCHE, "ouvrir_reel_depuis_resultats"))


def test_la_pile_est_une_croyance_et_la_perception_la_verite(catalogue: Catalogue) -> None:
    """Un ecran inattendu jette l'historique au lieu de jouer des gestes dans le vide."""
    pile = PileEcrans(catalogue, Ecran.RECHERCHE)
    pile.appliquer(_arete(catalogue, Ecran.RECHERCHE, "ouvrir_reel_depuis_resultats"))

    assert pile.confirmer(Ecran.REELS_PLEIN_ECRAN) is True
    assert pile.confirmer(Ecran.FIL) is False
    assert pile.ecrans() == (Ecran.FIL,)


def test_depuis_un_ecran_inconnu_il_faut_relancer(catalogue: Catalogue) -> None:
    """INCONNU n'a pas d'arete : la recuperation tente ses sorties de secours, puis relance."""
    pile = PileEcrans(catalogue, Ecran.INCONNU)
    itineraire = pile.itineraire(Ecran.FIL)
    assert itineraire.relance is True
    assert itineraire.nb_gestes == 0


def test_au_dela_de_la_profondeur_maximale_on_relance(catalogue: Catalogue) -> None:
    """Depiler a l'aveugle coute plus cher qu'un redemarrage propre."""
    pile = PileEcrans(catalogue, Ecran.FIL)
    pile.appliquer(_arete(catalogue, Ecran.FIL, "ouvrir_profil_auteur"))
    pile.appliquer(_arete(catalogue, Ecran.PROFIL_AUTRE, "ouvrir_reel_depuis_grille"))
    pile.appliquer(_arete(catalogue, Ecran.REELS_PLEIN_ECRAN, "ouvrir_profil_auteur"))
    pile.appliquer(_arete(catalogue, Ecran.PROFIL_AUTRE, "ouvrir_post_depuis_grille"))
    pile.appliquer(_arete(catalogue, Ecran.PUBLICATION_OUVERTE, "ouvrir_commentaires"))

    assert pile.profondeur > catalogue.profondeur_max
    assert pile.echapper().relance is True


def test_toute_surface_atteinte_depuis_le_fil_sait_revenir_a_un_onglet(
    catalogue: Catalogue,
) -> None:
    """Le rattrapage marche depuis n'importe ou le graphe mene, sans relance."""
    for cible in Ecran:
        if cible is Ecran.INCONNU:
            continue
        pile = PileEcrans(catalogue, Ecran.FIL)
        chemin = catalogue.chemin(Ecran.FIL, cible)
        assert chemin is not None
        for arete in chemin:
            pile.appliquer(arete)
        itineraire = pile.itineraire(Ecran.REELS_ONGLET)
        assert not itineraire.relance, cible.value


# ---------------------------------------------------------------------------
# Le fichier de regles confronte au graphe
# ---------------------------------------------------------------------------


def test_les_ecrans_declares_par_les_activites_existent(regles: ReglesWarmup) -> None:
    """Un ecran d'activite est un noeud du graphe, ou `herite` de l'appelante."""
    inconnus = [
        f"{nom} : {activite.ecran}"
        for nom, activite in regles.activites.items()
        if activite.ecran != ECRAN_HERITE and activite.ecran not in set(Ecran)
    ]
    assert not inconnus, "Ecrans hors du graphe :\n" + "\n".join(inconnus)


ENTREES_SANS_CHANGEMENT_D_ECRAN: dict[str, str] = {
    "scroller_reel_precedent": (
        "2026-11-11 : remonter d'un reel ne change pas d'ecran, mais c'est ce qui amene "
        "sur le reel du retour arriere ; en entree, son echec coupe l'activite au lieu "
        "de laisser aimer le reel courant"
    ),
}
"""Entrees qui amenent la ou l'activite se joue sans changer d'ecran, et pourquoi."""


def test_toute_action_d_entree_est_une_arete_du_graphe(
    regles: ReglesWarmup, catalogue: Catalogue
) -> None:
    """Une entree est de la navigation, donc une arete doit exister.

    Sauf les entrees declarees dans `ENTREES_SANS_CHANGEMENT_D_ECRAN`, qui amenent sur
    un autre contenu de la meme surface.
    """
    navigation = catalogue.actions_de_navigation() | set(ENTREES_SANS_CHANGEMENT_D_ECRAN)
    manquantes = [
        f"{nom} : {action}"
        for nom, activite in regles.activites.items()
        for action in sorted(_actions_d_entree(activite))
        if action not in navigation
    ]
    assert not manquantes, "Entrees sans arete dans le graphe :\n" + "\n".join(manquantes)


def test_la_dette_de_navigation_dans_un_corps_ne_grossit_pas(
    regles: ReglesWarmup, catalogue: Catalogue
) -> None:
    """Une action qui change d'ecran appartient a `entree`, pas au corps.

    La liste epinglee vient de la revue du 2026-09-27. Elle doit maigrir a mesure
    que les activites sont redecoupees, et toute nouvelle entree est une regression.
    """
    navigation = catalogue.actions_de_navigation()
    trouvees = {
        (nom, action)
        for nom, activite in regles.activites.items()
        for action in _actions_du_corps(activite)
        if action in navigation
    }
    assert trouvees == DETTE_NAVIGATION_DANS_LE_CORPS


def test_la_dette_d_action_sur_le_mauvais_ecran_ne_grossit_pas(
    regles: ReglesWarmup, catalogue: Catalogue
) -> None:
    """Une action qui exige un ecran ne s'emet pas depuis une activite posee ailleurs.

    Les activites `herite` sont hors controle : leur ecran est celui de l'appelante,
    donc il n'est pas connu ici.
    """
    trouvees = {
        (nom, action)
        for nom, activite in regles.activites.items()
        if activite.ecran != ECRAN_HERITE
        for action in _actions_du_corps(activite)
        if (exige := catalogue.actions_sur_ecran.get(action)) is not None
        and exige.value != activite.ecran
    }
    assert trouvees == DETTE_ACTION_SUR_LE_MAUVAIS_ECRAN
