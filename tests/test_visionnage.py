"""Conformite du modele de visionnage d'un reel, et des formats rencontres.

Correction du 2026-09-12, a la suite d'une relecture de Baptiste. La premiere
redaction confondait deux grandeurs distinctes : la LONGUEUR du reel, qui est une
propriete du contenu, et le TEMPS PASSE dessus, qui est un comportement et qui en
depend. Elle tirait une duree de visionnage dans le vide, puis ajoutait un nombre
de "boucles" qui ne coutaient que 1,4 seconde chacune. On lisait donc un reel
regarde 78 secondes puis "boucle deux fois" en trois secondes.

Le modele actuel distingue quatre facons de regarder un reel :

    abandon precoce       on zappe avant le tiers
    fin nette             on va au bout puis on scrolle
    depassement de boucle le reel repart au debut, on est surpris, on scrolle
    revisionnage          on le laisse tourner une a trois fois de plus

Chaque test porte le nom de la remarque a laquelle il repond.
"""

from __future__ import annotations

from collections import Counter
from datetime import date

import pytest

from insta_sender.scenario.schema import ReglesWarmup
from insta_sender.simulation.lecture import ContenuVu, contenus_du_journal
from insta_sender.simulation.parcours import simuler_compte

DEBUT = date(2026, 9, 12)
NB_COMPTES = 25
JOURS = (4, 6, 8)


@pytest.fixture(scope="module")
def contenus(regles: ReglesWarmup) -> list[ContenuVu]:
    """Tous les contenus affiches pendant la simulation, toutes surfaces confondues."""
    trouves: list[ContenuVu] = []
    for index in range(NB_COMPTES):
        for journee in simuler_compte(regles, f"visionnage_{index:04d}", JOURS, DEBUT):
            for simulee in journee.sessions:
                trouves.extend(contenus_du_journal(simulee.journal))
    return trouves


@pytest.fixture(scope="module")
def reels(contenus: list[ContenuVu]) -> list[ContenuVu]:
    """Les reels effectivement regardes, au moins une passe."""
    trouves = [c for c in contenus if c.format == "reel" and c.passes]
    assert len(trouves) > 1000, "echantillon trop petit pour conclure"
    return trouves


@pytest.fixture(scope="module")
def formats(contenus: list[ContenuVu]) -> Counter:
    """Chaque format de contenu rencontre, avec la surface ou il l'a ete."""
    return Counter(f"{c.format}:{c.surface}" for c in contenus if c.surface)


def test_les_reels_sont_courts(reels: list[ContenuVu]) -> None:
    """Baptiste : "un reel c'est TRES souvent plus court, surtout dans les niches"."""
    longueurs = sorted(r.longueur_s for r in reels)
    mediane = longueurs[len(longueurs) // 2]
    assert mediane <= 15.0, f"mediane {mediane:.1f} s, trop long pour une niche"
    part_courte = sum(1 for x in longueurs if x <= 15) / len(longueurs)
    assert part_courte > 0.55, f"seulement {part_courte:.0%} de reels sous 15 s"
    part_longue = sum(1 for x in longueurs if x > 60) / len(longueurs)
    assert part_longue < 0.05, f"{part_longue:.1%} de reels de plus d'une minute"


def test_le_temps_passe_suit_la_longueur_du_reel(reels: list[ContenuVu]) -> None:
    """Baptiste : regarder un reel 78 s puis le boucler deux fois n'est pas coherent.

    Le temps passe est desormais une fraction de la longueur, donc le ratio est
    borne par le nombre de passes possibles.
    """
    for reel in reels:
        assert reel.ratio <= 6.0, (
            f"reel de {reel.longueur_s:.1f} s regarde {reel.temps_s:.1f} s"
        )
    for reel in (r for r in reels if not r.revisionne):
        assert reel.temps_s <= reel.longueur_s + 6.0


def test_un_reel_long_est_rarement_revisionne(reels: list[ContenuVu]) -> None:
    """Baptiste : "un reel long ne sera que peu revisionne"."""
    courts = [r for r in reels if r.longueur_s <= 15]
    longs = [r for r in reels if r.longueur_s > 25]
    assert courts and longs
    taux_court = sum(r.revisionne for r in courts) / len(courts)
    taux_long = sum(r.revisionne for r in longs) / len(longs)
    assert taux_long < taux_court / 2, (
        f"revisionnage : {taux_court:.1%} sur les courts, {taux_long:.1%} sur les longs"
    )


def test_le_depassement_de_boucle_est_bref(reels: list[ContenuVu]) -> None:
    """Baptiste : fin de reel, rebouclage au debut, surprise, puis scroll.

    C'est un sursaut d'une a deux secondes, pas un second visionnage.
    """
    depassements = [r.depassement_s for r in reels if r.depassement_s > 0]
    assert depassements, "aucun depassement de boucle simule"
    assert max(depassements) <= 5.0
    mediane = sorted(depassements)[len(depassements) // 2]
    assert 0.5 <= mediane <= 2.5, f"mediane du depassement {mediane:.1f} s"


def test_le_depassement_de_boucle_est_frequent(reels: list[ContenuVu]) -> None:
    """Baptiste : "il y a aussi TRES SOUVENT le scenario de fin de reel"."""
    taux = sum(1 for r in reels if r.depassement_s > 0) / len(reels)
    assert 0.15 < taux < 0.40, f"{taux:.0%} de depassements de boucle"


def test_les_passes_de_revisionnage_ne_sont_pas_identiques(reels: list[ContenuVu]) -> None:
    """Baptiste : "le bouclage de video multiple est legerement trop regulier".

    Chaque passe tire sa propre fraction. Deux passes rigoureusement egales
    trahiraient une duree tiree une fois puis multipliee par le nombre de tours.
    """
    multiples = [r for r in reels if len(r.passes) >= 2]
    assert multiples, "aucun revisionnage multiple simule"
    identiques = sum(
        1 for r in multiples if len({round(p, 3) for p in r.passes}) < len(r.passes)
    )
    assert identiques / len(multiples) < 0.02, "des passes rigoureusement identiques"


def test_les_quatre_comportements_sont_tous_representes(reels: list[ContenuVu]) -> None:
    """Aucun des quatre ne doit devenir marginal au point de disparaitre."""
    parts = {
        "abandon": sum(1 for r in reels if r.ratio < 0.6) / len(reels),
        "fin nette": sum(1 for r in reels if 0.6 <= r.ratio <= 1.1 and r.depassement_s == 0)
        / len(reels),
        "depassement": sum(1 for r in reels if r.depassement_s > 0) / len(reels),
        "revisionnage": sum(1 for r in reels if r.revisionne) / len(reels),
    }
    for nom, part in parts.items():
        assert part > 0.05, f"{nom} : {part:.1%}, devenu marginal"


def test_le_revisionnage_de_niche_va_jusqu_a_trois_passes(reels: list[ContenuVu]) -> None:
    """Client : "le laisser tourner en boucle 2 a 3 fois" pour nicher le compte."""
    passes = [len(r.passes) for r in reels if r.revisionne]
    assert max(passes) >= 3
    assert max(len(r.passes) for r in reels) <= 4


def test_le_like_suit_le_ratio_et_non_la_duree_brute(regles: ReglesWarmup) -> None:
    """Un reel court vu en entier doit valoir mieux qu'un reel long abandonne.

    C'est le point qui rendait le modele precedent incoherent : il ne regardait
    que les secondes ecoulees, donc un reel de 60 s abandonne au tiers battait un
    reel de 6 s regarde deux fois.
    """
    modele = regles.modeles_probabilite["p_aimer_contenu"]
    court_vu_en_entier = modele.evaluer(
        {
            "ratio_visionnage": 2.1,
            "temps_visionnage_s": 12.6,
            "video_bouclee": 1,
            "jour_protocole": 9,
        }
    )
    long_abandonne = modele.evaluer(
        {
            "ratio_visionnage": 0.33,
            "temps_visionnage_s": 20.0,
            "video_bouclee": 0,
            "jour_protocole": 9,
        }
    )
    assert court_vu_en_entier > long_abandonne


def test_un_reel_long_vu_en_entier_est_plus_aime_qu_un_court(regles: ReglesWarmup) -> None:
    """Baptiste : un like est plus probable sur un reel qu'on regarde longtemps.

    Le ratio reste le premier signal, mais a ratio egal, le temps passe compte :
    aller au bout d'un reel de 40 secondes engage plus qu'aller au bout d'un reel
    de 8 secondes. Sans ce test, un reglage qui annulerait le poids du temps
    absolu passerait inapercu.
    """
    modele = regles.modeles_probabilite["p_aimer_contenu"]
    court = modele.evaluer(
        {"ratio_visionnage": 0.95, "temps_visionnage_s": 7.6, "jour_protocole": 9}
    )
    long = modele.evaluer(
        {"ratio_visionnage": 0.95, "temps_visionnage_s": 38.0, "jour_protocole": 9}
    )
    assert long > 1.3 * court


# ---------------------------------------------------------------------------
# Formats du fil
#
# Correction du 2026-09-12. Baptiste : "il y a un quiproquo sur les publications
# et reels". Un REEL est vertical, il se boucle, et il apparait aussi bien dans
# son onglet dedie que dans le fil. Un POST du fil est carre : photo, carrousel
# ou video. Les deux peuvent etre aimes, d'ou l'action `aimer_contenu`. Depuis le
# 2026-09-21, "publication" designe ce que le compte publie lui-meme.
# ---------------------------------------------------------------------------


def test_le_fil_melange_les_quatre_formats(formats: Counter) -> None:
    """Baptiste : le fil contient des publications carrees ET des reels."""
    du_fil = {cle: n for cle, n in formats.items() if cle.endswith(":fil")}
    attendus = {"reel:fil", "photo:fil", "carrousel:fil", "video:fil"}
    assert attendus <= set(du_fil), f"formats manquants : {attendus - set(du_fil)}"
    total = sum(du_fil.values())
    for cle in attendus:
        assert du_fil[cle] / total > 0.08, f"{cle} marginal : {du_fil[cle] / total:.1%}"


def test_un_reel_se_rencontre_dans_les_deux_onglets(formats: Counter) -> None:
    """Le meme contenu vertical existe des deux cotes, il n'est pas propre a un onglet."""
    assert formats["reel:reels"] > 0
    assert formats["reel:fil"] > 0


def test_un_post_carre_ne_se_rencontre_que_dans_le_fil(formats: Counter) -> None:
    """Baptiste : "quand tu scroll dans un reel tu n'as alors QUE des reels".

    L'onglet Reels et les resultats de recherche sont des files verticales
    mono-format. Les posts carres n'existent que dans le fil.
    """
    for surface in ("reels", "recherche"):
        for format_carre in ("photo", "carrousel", "video"):
            assert formats[f"{format_carre}:{surface}"] == 0, (
                f"{format_carre} rencontre dans {surface}"
            )


def test_la_recherche_ne_donne_que_des_reels(formats: Counter) -> None:
    """Baptiste : "dans l'onglet de recherche il n'y a QUE des reels"."""
    assert formats["reel:recherche"] > 0, "aucun reel ouvert depuis la recherche"


def test_la_part_de_reels_dans_le_fil_augmente_avec_les_jours(
    regles: ReglesWarmup,
) -> None:
    """Instagram ne classe pas par format, il classe par engagement observe.

    "Instagram ranks every post by how each user usually engages - not by format.
    If someone often watches and shares videos, they'll see more videos."
    Guide de l'algorithme Instagram, Buffer 2026.

    Un compte qui ne consomme que du reel voit donc son fil converger vers le
    reel. Le melange n'est pas un reglage du warmup, c'est un de ses RESULTATS,
    et c'est un indicateur de reussite plus honnete qu'un compteur d'actions.
    """
    part = {}
    for jour_protocole in (3, 11):
        poids = {
            nom: regles.modeles_probabilite[f"part_{nom}_dans_fil"].evaluer(
                {"jour_protocole": jour_protocole}
            )
            for nom in ("reel", "photo", "carrousel", "video")
        }
        part[jour_protocole] = poids["reel"] / sum(poids.values())
    assert part[11] > part[3] * 1.3, (
        f"part de reels : {part[3]:.0%} au jour 3, {part[11]:.0%} au jour 11"
    )


def test_un_reel_est_plus_aime_qu_une_photo(regles: ReglesWarmup) -> None:
    """Le rebouclage et le revisionnage sont des signaux d'interet qu'une photo n'a pas.

    Sans ce test, une regression qui casserait le cumul du temps de visionnage
    passerait inapercue : une photo se retrouverait aimee plus souvent qu'un reel
    revisionne trois fois.
    """
    modele = regles.modeles_probabilite["p_aimer_contenu"]
    photo = modele.evaluer(
        {"ratio_visionnage": 1.0, "temps_visionnage_s": 3.2, "jour_protocole": 9}
    )
    reel_revisionne = modele.evaluer(
        {
            "ratio_visionnage": 2.8,
            "temps_visionnage_s": 22.0,
            "video_bouclee": 1,
            "jour_protocole": 9,
        }
    )
    assert reel_revisionne > 2 * photo
