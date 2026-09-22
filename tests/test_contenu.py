"""La source du contenu : bibliotheque, registre, choix de la source, parc d'un modele.

Section 1 bis.4 des specifications. Deux regles portent tout : un compte ne
publie jamais deux fois la meme source, et deux comptes du meme modele ne
publient jamais la meme source le meme jour. La seconde ne se verifie qu'en
faisant avancer plusieurs comptes ensemble, avec `simuler_modele`.
"""

from __future__ import annotations

import json
from collections import Counter
from datetime import date, timedelta
from pathlib import Path

import pytest
from ruamel.yaml import YAML

from insta_sender.contenu.bibliotheque import (
    Bibliotheque,
    ErreurBibliotheque,
    Source,
    TypesDeclares,
    bibliotheque_fictive,
    lire_bibliotheque,
    valider_source,
)
from insta_sender.contenu.moulinette import MoulinetteSimulee, tirer_parametres
from insta_sender.contenu.publicateur import (
    IssuePublication,
    PublicateurSimule,
    ResultatPublication,
)
from insta_sender.contenu.registre import (
    EntreeRegistre,
    RegistreFichier,
    RegistreMemoire,
    ReleveStats,
)
from insta_sender.contenu.source import SourceBibliotheque
from insta_sender.scenario.chargeur import charger_regles
from insta_sender.scenario.schema import ReglesWarmup, TypePublication
from insta_sender.simulation.flotte import simuler_modele
from insta_sender.simulation.moteur import ACTIVITE_PUBLICATION, Issue
from insta_sender.simulation.parcours import ChaineContenu, JourneeSimulee

MODELE = "modele_a"
DEBUT = date(2026, 9, 1)
WARMUP = range(0, 12)
_STORIES = (TypePublication.STORY_MODELE, TypePublication.STORY_LIFESTYLE)


@pytest.fixture(scope="module")
def types(regles: ReglesWarmup) -> TypesDeclares:
    """Les proprietes des types, telles que le fichier de regles les declare."""
    assert regles.publication is not None
    return regles.publication.types


def _source(type_publication: TypePublication, rang: int, legende: str | None = "") -> Source:
    """Une source fictive : les fichiers n'ont pas besoin d'exister pour le simulateur."""
    identifiant = f"{MODELE}/{type_publication.value}/{rang:02d}"
    nombre = 3 if type_publication is TypePublication.CARROUSEL else 1
    if legende == "":
        legende = None if type_publication in _STORIES else f"legende {identifiant}"
    return Source(
        identifiant=identifiant,
        modele=MODELE,
        type=type_publication,
        fichiers=tuple(Path(f"{identifiant}_{i}.jpg") for i in range(nombre)),
        legende=legende,
    )


def _bibliotheque(
    regles: ReglesWarmup, par_type: int, reels: int | None = None, carrousels: int = 0
) -> Bibliotheque:
    assert regles.publication is not None
    nombres = {TypePublication.CARROUSEL: carrousels}
    if reels is not None:
        nombres[TypePublication.REEL] = reels
    return bibliotheque_fictive(MODELE, regles.publication.types, par_type, nombres)


def _chaine(
    regles: ReglesWarmup, bibliotheque: Bibliotheque, registre: RegistreMemoire | None = None
) -> ChaineContenu:
    assert regles.publication is not None
    return ChaineContenu(
        modele=MODELE,
        source=SourceBibliotheque(
            bibliotheque,
            registre if registre is not None else RegistreMemoire(),
            MoulinetteSimulee(),
            regles.publication.sources,
        ),
        publicateur=PublicateurSimule(),
    )


def _publications(journees: list[JourneeSimulee]) -> list[tuple[str, date, str]]:
    """(compte, date, source) de chaque publication emise."""
    return [
        (journee.compte, journee.date, publication.media.source.identifiant)
        for journee in journees
        for publication in journee.publications
    ]


def _sans_source(journees: list[JourneeSimulee]) -> int:
    return sum(
        1
        for journee in journees
        for evenement in journee.evenements()
        if evenement.issue is Issue.SANS_SOURCE
    )


# ---------------------------------------------------------------------------
# Bibliotheque
# ---------------------------------------------------------------------------


def test_un_carrousel_porte_de_deux_a_dix_photos(types: TypesDeclares) -> None:
    """Les bornes viennent de `publication.types.carrousel.fichiers`."""
    with pytest.raises(ErreurBibliotheque, match="attendu entre 2 et 10"):
        valider_source(
            Source("m/carrousel/x", "m", TypePublication.CARROUSEL, (Path("a"),), "l"), types
        )
    valider_source(
        Source("m/carrousel/x", "m", TypePublication.CARROUSEL, (Path("a"), Path("b")), "l"),
        types,
    )


def test_un_post_sans_legende_est_refuse(types: TypesDeclares) -> None:
    """Client, jour 3 : "un seul post avec music petite description"."""
    with pytest.raises(ErreurBibliotheque, match="legende manquante"):
        valider_source(Source("m/post/x", "m", TypePublication.POST, (Path("a"),)), types)


def test_une_story_ne_porte_pas_de_legende(types: TypesDeclares) -> None:
    with pytest.raises(ErreurBibliotheque, match="ne porte pas de legende"):
        valider_source(
            Source("m/story_modele/x", "m", TypePublication.STORY_MODELE, (Path("a"),), "t"),
            types,
        )


def test_une_legende_avec_un_lien_est_refusee(types: TypesDeclares) -> None:
    """Client, 1.5 : jamais de lien."""
    with pytest.raises(ErreurBibliotheque, match="lien"):
        valider_source(
            Source("m/post/x", "m", TypePublication.POST, (Path("a"),), "voir www.exemple.fr"),
            types,
        )


def test_les_regles_d_un_type_se_changent_dans_le_yaml(regles: ReglesWarmup) -> None:
    """Une legende devenue facultative pour le post : aucune ligne de Python a toucher."""
    assert regles.publication is not None
    post = regles.publication.types[TypePublication.POST].model_copy(
        update={"legende": "facultative"}
    )
    types = {**regles.publication.types, TypePublication.POST: post}
    valider_source(Source("m/post/x", "m", TypePublication.POST, (Path("a"),)), types)


def test_la_bibliotheque_se_lit_dans_un_dossier(tmp_path: Path, types: TypesDeclares) -> None:
    post = tmp_path / MODELE / "post" / "plage_01"
    post.mkdir(parents=True)
    (post / "photo.jpg").write_bytes(b"")
    (post / "legende.txt").write_text("  un apres-midi au soleil \n", encoding="utf-8")
    carrousel = tmp_path / MODELE / "carrousel" / "serie_01"
    carrousel.mkdir(parents=True)
    for nom in ("b.jpg", "a.jpg"):
        (carrousel / nom).write_bytes(b"")
    (carrousel / "legende.txt").write_text("serie", encoding="utf-8")

    bibliotheque = lire_bibliotheque(tmp_path, types)

    assert len(bibliotheque) == 2
    (lue,) = bibliotheque.sources(MODELE, TypePublication.POST)
    assert lue.identifiant == f"{MODELE}/post/plage_01"
    assert lue.legende == "un apres-midi au soleil"
    (serie,) = bibliotheque.sources(MODELE, TypePublication.CARROUSEL)
    assert [f.name for f in serie.fichiers] == ["a.jpg", "b.jpg"]


def test_un_dossier_de_type_inconnu_est_refuse(tmp_path: Path, types: TypesDeclares) -> None:
    (tmp_path / MODELE / "post_du_jour" / "x").mkdir(parents=True)
    with pytest.raises(ErreurBibliotheque, match="type inconnu"):
        lire_bibliotheque(tmp_path, types)


# ---------------------------------------------------------------------------
# Registre et moulinette
# ---------------------------------------------------------------------------


def _entree(source: str = "m/post/00", compte: str = "c1") -> EntreeRegistre:
    return EntreeRegistre(
        source, "m", compte, TypePublication.POST, DEBUT, {"graine_variante": 7}
    )


def test_le_registre_refuse_une_source_deja_recue_par_le_compte() -> None:
    registre = RegistreMemoire()
    registre.reserver(_entree())
    registre.reserver(_entree(compte="c2"))
    with pytest.raises(ValueError, match="deja recu"):
        registre.reserver(_entree())


def test_on_ne_conclut_qu_une_variante_reservee() -> None:
    with pytest.raises(KeyError):
        RegistreMemoire().conclure(
            "m/post/00", "c1", ResultatPublication(IssuePublication.REUSSIE)
        )


def test_le_registre_json_fait_l_aller_retour(tmp_path: Path) -> None:
    chemin = tmp_path / "registre.json"
    registre = RegistreFichier(chemin)
    registre.reserver(_entree())
    registre.conclure(
        "m/post/00", "c1", ResultatPublication(IssuePublication.REUSSIE, "grille")
    )

    donnees = json.loads(chemin.read_text(encoding="utf-8"))
    assert donnees["entrees"][0]["date"] == "2026-09-01"
    assert donnees["entrees"][0]["issue"] == "reussie"
    relu = RegistreFichier(chemin).entrees()
    assert relu == registre.entrees()
    assert relu[0].issue is IssuePublication.REUSSIE
    assert relu[0].parametres == {"graine_variante": 7}


def test_les_parametres_de_moulinette_sont_propres_au_compte_et_stables() -> None:
    source = _source(TypePublication.POST, 0)
    assert tirer_parametres("c1", source) == tirer_parametres("c1", source)
    assert tirer_parametres("c1", source) != tirer_parametres("c2", source)


# ---------------------------------------------------------------------------
# Le parc d'un modele
# ---------------------------------------------------------------------------


def _verifier_les_deux_regles(publications: list[tuple[str, date, str]]) -> None:
    par_compte = Counter((compte, source) for compte, _, source in publications)
    assert max(par_compte.values()) == 1, "une source publiee deux fois sur un compte"
    par_jour = Counter((jour, source) for _, jour, source in publications)
    assert max(par_jour.values()) == 1, "une source publiee le meme jour sur deux comptes"


def test_neuf_sources_par_type_suffisent_a_neuf_comptes_lances_le_meme_jour(
    regles: ReglesWarmup,
) -> None:
    """Section 1 bis.4 : neuf comptes du meme modele font leur warmup ensemble.

    Un tirage glouton au hasard en laissait plusieurs sans source : c'est la
    rotation de `SourceBibliotheque` qui tient ce test.
    """
    debuts = {f"compte_{k}": DEBUT for k in range(9)}
    journees = list(
        simuler_modele(regles, debuts, WARMUP, _chaine(regles, _bibliotheque(regles, 9)))
    )

    assert _sans_source(journees) == 0
    publications = _publications(journees)
    _verifier_les_deux_regles(publications)
    assert Counter(compte for compte, _, _ in publications) == {c: 28 for c in debuts}


def test_des_warmups_decales_partagent_la_bibliotheque(regles: ReglesWarmup) -> None:
    debuts = {f"compte_{k}": DEBUT + timedelta(days=k) for k in range(9)}
    journees = list(
        simuler_modele(regles, debuts, WARMUP, _chaine(regles, _bibliotheque(regles, 9)))
    )

    assert _sans_source(journees) == 0
    _verifier_les_deux_regles(_publications(journees))


def test_deux_comptes_ne_publient_jamais_la_meme_legende_le_meme_jour(
    regles: ReglesWarmup,
) -> None:
    """La regle porte sur le texte : deux sources peuvent partager une legende."""
    sources = (
        [
            _source(TypePublication.POST, rang, legende=f"legende {rang % 5}")
            for rang in range(10)
        ]
        + [
            _source(t, rang)
            for t in (TypePublication.STORY_MODELE, TypePublication.STORY_LIFESTYLE)
            for rang in range(10)
        ]
        + [_source(TypePublication.REEL, rang) for rang in range(3)]
    )
    debuts = {f"compte_{k}": DEBUT for k in range(3)}
    journees = list(
        simuler_modele(
            regles,
            debuts,
            WARMUP,
            _chaine(regles, Bibliotheque(sources, regles.publication.types)),
        )
    )

    legendes = [
        (journee.compte, journee.date, p.media.source.legende)
        for journee in journees
        for p in journee.publications
        if p.prevue.type is TypePublication.POST
    ]
    assert legendes
    assert max(Counter((c, legende) for c, _, legende in legendes).values()) == 1
    assert max(Counter((jour, legende) for _, jour, legende in legendes).values()) == 1


def test_une_bibliotheque_epuisee_ne_bloque_pas_le_compte(regles: ReglesWarmup) -> None:
    """Trois posts pour neuf jours : six posts manques, journalises, sans temps passe."""
    registre = RegistreMemoire()
    assert regles.publication is not None
    bibliotheque = Bibliotheque(
        [_source(TypePublication.POST, rang) for rang in range(3)]
        + [
            _source(t, rang)
            for t in (TypePublication.STORY_MODELE, TypePublication.STORY_LIFESTYLE)
            for rang in range(9)
        ]
        + [_source(TypePublication.REEL, 0)],
        regles.publication.types,
    )
    journees = list(
        simuler_modele(regles, {"seul": DEBUT}, WARMUP, _chaine(regles, bibliotheque, registre))
    )

    manques = [e for j in journees for e in j.evenements() if e.issue is Issue.SANS_SOURCE]
    assert [e.libelle for e in manques] == ["publier_post"] * 6
    assert all(e.duree_s == 0 for e in manques)
    assert Counter(e.type for e in registre.entrees())[TypePublication.POST] == 3
    assert all(e.issue is IssuePublication.REUSSIE for e in registre.entrees())


def test_le_maintien_publie_un_carrousel_de_plusieurs_photos(regles: ReglesWarmup) -> None:
    """Client, 1.3 : "un carrousel + un reels pour commencer", chaque jour de maintien."""
    chaine = _chaine(regles, _bibliotheque(regles, 9, reels=4, carrousels=3))
    journees = list(simuler_modele(regles, {"seul": DEBUT}, range(0, 15), chaine))

    carrousels = [
        p
        for j in journees
        for p in j.publications
        if p.prevue.type is TypePublication.CARROUSEL
    ]
    assert len(carrousels) == 3
    assert all(
        j.date > DEBUT + timedelta(days=11)
        for j in journees
        if j.publications
        and any(p.prevue.type is TypePublication.CARROUSEL for p in j.publications)
    )
    assert all(len(p.media.fichiers) == 3 for p in carrousels)
    evenements = [e for j in journees for e in j.evenements()]
    assert all(
        e.activite == ACTIVITE_PUBLICATION
        for e in evenements
        if e.libelle.startswith("publier_")
    )


# ---------------------------------------------------------------------------
# Rien de perdu en silence, et la remontee d'information
# ---------------------------------------------------------------------------


def test_une_source_liberee_redevient_disponible() -> None:
    registre = RegistreMemoire()
    registre.reserver(_entree())
    registre.liberer("m/post/00", "c1")
    assert registre.entrees() == ()
    registre.reserver(_entree())
    with pytest.raises(KeyError):
        registre.liberer("m/post/01", "c1")


def test_les_releves_s_accumulent_et_survivent_au_json(tmp_path: Path) -> None:
    """Une courbe par publication : un releve a chaque consultation."""
    chemin = tmp_path / "registre.json"
    registre = RegistreFichier(chemin)
    registre.reserver(_entree())
    registre.noter_releve("m/post/00", "c1", ReleveStats(DEBUT))
    registre.noter_releve("m/post/00", "c1", ReleveStats(DEBUT + timedelta(days=1), vues=12))
    relu = RegistreFichier(chemin).releves("c1")
    assert [r.vues for r in relu["m/post/00"]] == [None, 12]
    assert RegistreFichier(chemin).releves("c2") == {}


def test_un_registre_ecrit_avant_les_releves_se_relit(tmp_path: Path) -> None:
    chemin = tmp_path / "registre.json"
    ancien = _entree().vers_dict()
    del ancien["releves"]
    chemin.write_text(json.dumps({"entrees": [ancien]}), encoding="utf-8")
    assert RegistreFichier(chemin).entrees()[0].releves == ()


def test_chaque_publication_consultee_laisse_un_releve(regles: ReglesWarmup) -> None:
    """Client, 2026-09-22 : les stats de chaque publication, pour la remontee."""
    registre = RegistreMemoire()
    chaine = _chaine(regles, _bibliotheque(regles, 9), registre)
    journees = list(simuler_modele(regles, {"seul": DEBUT}, range(0, 13), chaine))
    consultees = sum(
        len(c.rangs_du_jour) + len(c.reportees) for j in journees for c in j.consultations
    )
    releves = registre.releves("seul")
    assert sum(len(r) for r in releves.values()) == consultees
    assert all(r.vues is None for liste in releves.values() for r in liste)


def _regles_modifiees(
    chemin_regles: Path, tmp_path: Path, **surcharges: object
) -> ReglesWarmup:
    donnees = YAML(typ="rt").load(chemin_regles.read_text(encoding="utf-8"))
    for chemin, valeur in surcharges.items():
        *debut, dernier = chemin.split("__")
        parent = donnees
        for morceau in debut:
            parent = parent[morceau]
        parent[dernier] = valeur
    fichier = tmp_path / "regles.yaml"
    YAML(typ="rt").dump(donnees, fichier)
    return charger_regles(fichier)


def test_une_publication_non_placee_ne_reserve_aucune_source(
    chemin_regles: Path, tmp_path: Path
) -> None:
    """Sans allongement possible et avec de longues marges, certaines ne tiennent pas.

    Elles sont rendues dans `non_placees`, et aucune source n'est reservee pour elles.
    """
    regles = _regles_modifiees(
        chemin_regles,
        tmp_path,
        publication__placement__allongement_max_min=0.0,
        publication__placement__consommation_avant_min={
            "type": "uniforme",
            "bas": 6,
            "haut": 8,
        },
    )
    registre = RegistreMemoire()
    chaine = _chaine(regles, _bibliotheque(regles, 9), registre)
    journees = list(simuler_modele(regles, {"seul": DEBUT}, range(3, 12), chaine))
    non_placees = sum(len(j.placement.non_placees) for j in journees)
    placees = sum(len(j.placement.publications) for j in journees)
    assert non_placees > 0
    assert len(registre.entrees()) == placees


def test_une_publication_non_emise_libere_sa_source(
    chemin_regles: Path, tmp_path: Path
) -> None:
    """Le garde-fou `max_activites` coupe la session : ce qui reste est journalise
    `prevue mais non emise`, et sa source est rendue au registre."""
    regles = _regles_modifiees(
        chemin_regles, tmp_path, plans_journee__standard__enchainement__max_activites=1
    )
    registre = RegistreMemoire()
    chaine = _chaine(regles, _bibliotheque(regles, 9), registre)
    journees = list(simuler_modele(regles, {"seul": DEBUT}, range(3, 8), chaine))
    non_emises = [e for j in journees for e in j.evenements() if e.issue is Issue.NON_EMISE]
    publiees = sum(len(j.publications) for j in journees)
    assert non_emises
    assert len(registre.entrees()) == publiees
