"""La chaine de contenu des vraies journees : depot, executant, retrait, reprise.

Chantier du 2026-12-01 (phase 2 de la publication). L'organisateur joue ici sur le
telephone simule : l'executant simule « publie » ce qu'on lui demande, et le poste
simule note ce qui est depose et retire. Une petite bibliotheque d'images generees
tient lieu de celle du client.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from pathlib import Path

import pytest
from PIL import Image

from insta_sender.contenu.bibliotheque import Source, lire_bibliotheque
from insta_sender.contenu.moulinette import MoulinetteMinimale, tirer_parametres
from insta_sender.contenu.publicateur import IssuePublication, PublicateurExecutant
from insta_sender.contenu.registre import RegistreFichier
from insta_sender.contenu.source import SourceBibliotheque
from insta_sender.orchestration.contenu import ContenuDuJour, medias_pour_executant
from insta_sender.orchestration.horloges import HorlogeSimulee
from insta_sender.orchestration.journee import ouvrir_journee
from insta_sender.orchestration.organisateur import (
    PLAFOND_AGENCE_ATTEINT,
    PosteSimule,
    ReglagesOrganisateur,
    organiser_jour,
)
from insta_sender.persistance.affectations import Affectation
from insta_sender.persistance.depot import DepotFichiers
from insta_sender.persistance.journees import RegistreJournees
from insta_sender.scenario.schema import ReglesWarmup, TypePublication
from insta_sender.session.parcours import ChaineContenu
from insta_sender.transport.consommation import ConsommationAgence
from insta_sender.transport.erreurs import ErreurPlateforme

DEBUT = date(2026, 11, 2)
JOUR = DEBUT + timedelta(days=3)  # J3 : un post et deux stories
TEL = "ph_test"
FUSEAU = "Europe/Paris"
MODELE = "ava"


def _image(chemin: Path, couleur: tuple[int, int, int]) -> None:
    chemin.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (120, 150), couleur).save(chemin, format="JPEG")


@pytest.fixture
def bibliotheque(tmp_path: Path) -> Path:
    """Trois sources par type publie a J3 : posts legendes, stories sans legende."""
    racine = tmp_path / "bibliotheque"
    for type_, legende in (("post", True), ("story_modele", False), ("story_lifestyle", False)):
        for rang in range(3):
            dossier = racine / MODELE / type_ / f"{rang:02d}"
            _image(dossier / "01.jpg", (40 * rang, 90, 200 - 30 * rang))
            if legende:
                (dossier / "legende.txt").write_text(f"legende {type_} {rang}", "utf-8")
    return racine


def _source(regles: ReglesWarmup, bibliotheque: Path, tmp_path: Path) -> SourceBibliotheque:
    assert regles.publication is not None
    return SourceBibliotheque(
        lire_bibliotheque(bibliotheque, regles.publication.types),
        RegistreFichier(tmp_path / "registre.json"),
        MoulinetteMinimale(tmp_path / "medias"),
        regles.publication.sources,
    )


def _affectation(modele: str | None = MODELE) -> Affectation:
    return Affectation("ava_1", TEL, "ava.un", FUSEAU, DEBUT, modele=modele)


def _a(heure: int) -> datetime:
    zone = _affectation().zone
    return datetime(JOUR.year, JOUR.month, JOUR.day, heure, 5, tzinfo=zone)


class PosteQuiRate(PosteSimule):
    """Un poste dont le depot du fichier `rate` echoue, comme une livraison ALI ratee."""

    def __init__(self, horloge: HorlogeSimulee, rate: int) -> None:
        super().__init__(horloge)
        self.rate = rate

    def deposer_media(self, chemin: Path) -> str:
        if len(self.deposes) + 1 == self.rate:
            self.deposes.append(chemin)
            raise ErreurPlateforme("livraison non confirmee")
        return super().deposer_media(chemin)


# -- la moulinette minimale -----------------------------------------------------------


def test_la_moulinette_rend_des_octets_propres_a_chaque_compte(tmp_path: Path) -> None:
    _image(tmp_path / "src" / "01.jpg", (120, 40, 200))
    source = Source(
        "ava/post/00", MODELE, TypePublication.POST, (tmp_path / "src" / "01.jpg",), "x"
    )
    moulinette = MoulinetteMinimale(tmp_path / "medias")
    (un,) = moulinette.transformer(source, tirer_parametres("compte_1", source))
    (deux,) = moulinette.transformer(source, tirer_parametres("compte_2", source))
    (encore,) = moulinette.transformer(source, tirer_parametres("compte_1", source))
    assert un.read_bytes() == encore.read_bytes()  # la meme graine, les memes octets
    assert un.read_bytes() != deux.read_bytes()
    assert un.read_bytes() != source.fichiers[0].read_bytes()
    with Image.open(un) as image:
        assert image.size[0] < 120 and image.size[1] < 150  # rognee de chaque bord


def test_une_video_passe_telle_quelle(tmp_path: Path) -> None:
    video = tmp_path / "src" / "01.mp4"
    video.parent.mkdir(parents=True)
    video.write_bytes(b"pas une image")
    source = Source("ava/reel/00", MODELE, TypePublication.REEL, (video,), "x")
    (rendu,) = MoulinetteMinimale(tmp_path / "medias").transformer(
        source, tirer_parametres("c", source)
    )
    assert rendu == video


# -- une journee entiere ---------------------------------------------------------------


def test_les_medias_du_jour_sont_deposes_le_matin_puis_retires_le_soir(
    regles: ReglesWarmup, bibliotheque: Path, tmp_path: Path
) -> None:
    source = _source(regles, bibliotheque, tmp_path)
    horloge = HorlogeSimulee(_a(0))
    poste = PosteSimule(horloge)
    reglages = ReglagesOrganisateur(contenu=ContenuDuJour(source, PublicateurExecutant()))
    journees = RegistreJournees(tmp_path / "journees")
    organiser_jour(
        regles,
        DepotFichiers(tmp_path / "comptes"),
        journees,
        [_affectation()],
        poste,
        horloge,
        reglages,
    )
    journal = journees.charger("ava_1", JOUR)
    assert journal is not None and journal.close
    assert len(journal.medias) == 3  # un post, deux stories
    assert len(poste.deposes) == 3
    assert sorted(poste.retires) == sorted(
        r for m in journal.medias.values() for r in m["references"]
    )
    assert all(m["retire"] and m["echec"] is None for m in journal.medias.values())
    # Les fichiers deposes sont les variantes de la moulinette, pas les sources.
    assert all(str(tmp_path / "medias") in str(chemin) for chemin in poste.deposes)
    # Les publications emises sont conclues au registre.
    conclues = [e for e in source.registre.entrees() if e.issue is not None]
    assert len(conclues) == 3
    assert all(e.issue is IssuePublication.REUSSIE for e in conclues)


def test_un_depot_rate_libere_la_source_et_la_journee_continue(
    regles: ReglesWarmup, bibliotheque: Path, tmp_path: Path
) -> None:
    source = _source(regles, bibliotheque, tmp_path)
    horloge = HorlogeSimulee(_a(0))
    poste = PosteQuiRate(horloge, rate=2)
    reglages = ReglagesOrganisateur(contenu=ContenuDuJour(source, PublicateurExecutant()))
    journees = RegistreJournees(tmp_path / "journees")
    organiser_jour(
        regles,
        DepotFichiers(tmp_path / "comptes"),
        journees,
        [_affectation()],
        poste,
        horloge,
        reglages,
    )
    journal = journees.charger("ava_1", JOUR)
    assert journal is not None and journal.close
    rates = [m for m in journal.medias.values() if m["echec"]]
    assert len(rates) == 1 and "livraison non confirmee" in rates[0]["echec"]
    # Deux publications seulement au registre : la source ratee est liberee.
    assert len(source.registre.entrees()) == 2
    assert len(poste.retires) == 2


def test_un_compte_sans_modele_ne_depose_rien(
    regles: ReglesWarmup, bibliotheque: Path, tmp_path: Path
) -> None:
    source = _source(regles, bibliotheque, tmp_path)
    horloge = HorlogeSimulee(_a(0))
    poste = PosteSimule(horloge)
    reglages = ReglagesOrganisateur(contenu=ContenuDuJour(source, PublicateurExecutant()))
    organiser_jour(
        regles,
        DepotFichiers(tmp_path / "comptes"),
        RegistreJournees(tmp_path / "journees"),
        [_affectation(modele=None)],
        poste,
        horloge,
        reglages,
    )
    assert poste.deposes == [] and source.registre.entrees() == ()


def test_une_reprise_ne_reserve_ni_ne_depose_une_seconde_fois(
    regles: ReglesWarmup, bibliotheque: Path, tmp_path: Path
) -> None:
    source = _source(regles, bibliotheque, tmp_path)
    contenu = ChaineContenu(MODELE, source, PublicateurExecutant())
    depot = DepotFichiers(tmp_path / "comptes")
    journees = RegistreJournees(tmp_path / "journees")
    # Une premiere ouverture reserve et note ; l'organisateur s'arrete avant de deposer.
    premiere = ouvrir_journee(regles, depot, journees, _affectation(), JOUR, None, contenu)
    assert premiere is not None and len(premiere.journal.medias) == 3
    reservees = len(source.registre.entrees())
    # Au redemarrage, la journee reprise depose ce qui manque, sans rien reserver.
    horloge = HorlogeSimulee(_a(0))
    poste = PosteSimule(horloge)
    reglages = ReglagesOrganisateur(contenu=ContenuDuJour(source, PublicateurExecutant()))
    organiser_jour(regles, depot, journees, [_affectation()], poste, horloge, reglages)
    assert len(source.registre.entrees()) == reservees == 3
    assert len(poste.deposes) == 3
    journal = journees.charger("ava_1", JOUR)
    assert journal is not None and journal.close
    assert all(m["retire"] for m in journal.medias.values())


def test_l_executant_recoit_les_fichiers_deposes_et_les_legendes(
    regles: ReglesWarmup, bibliotheque: Path, tmp_path: Path
) -> None:
    source = _source(regles, bibliotheque, tmp_path)
    contenu = ChaineContenu(MODELE, source, PublicateurExecutant())
    ouverte = ouvrir_journee(
        regles,
        DepotFichiers(tmp_path / "comptes"),
        RegistreJournees(tmp_path / "journees"),
        _affectation(),
        JOUR,
        None,
        contenu,
    )
    assert ouverte is not None
    # Rien n'est encore depose : l'executant ne recoit rien.
    assert medias_pour_executant(ouverte) == ({}, {})
    for entree in ouverte.journal.medias.values():
        entree["references"] = [f"ref-{f}" for f in entree["fichiers"]]
    fichiers, legendes = medias_pour_executant(ouverte)
    assert set(fichiers) == {int(r) for r in ouverte.journal.medias}
    rang_post = next(
        r for r, m in ouverte.en_cours.medias.items() if m.source.type is TypePublication.POST
    )
    assert legendes == {rang_post: ouverte.en_cours.medias[rang_post].source.legende}
    media = ouverte.en_cours.medias[rang_post]
    assert fichiers[rang_post] == (media.fichiers[0].read_bytes(),)


# -- le plafond de l'agence (phase 3) --------------------------------------------------


def test_aucune_session_ne_fait_depasser_le_forfait_de_l_agence(
    regles: ReglesWarmup, tmp_path: Path
) -> None:
    horloge = HorlogeSimulee(_a(0))
    poste = PosteSimule(horloge)
    # Les assistantes ont presque epuise le forfait du jour : rien ne part.
    poste.agence = ConsommationAgence(utilises=20_400, inclus=20_500)
    journees = RegistreJournees(tmp_path / "journees")
    bilan = organiser_jour(
        regles,
        DepotFichiers(tmp_path / "comptes"),
        journees,
        [_affectation(modele=None)],
        poste,
        horloge,
    )
    assert bilan.faites == []
    assert bilan.manquees and all(
        PLAFOND_AGENCE_ATTEINT in raison for raison in bilan.manquees.values()
    )


def test_un_plafond_d_agence_explicite_remplace_le_forfait(
    regles: ReglesWarmup, tmp_path: Path
) -> None:
    horloge = HorlogeSimulee(_a(0))
    poste = PosteSimule(horloge)
    poste.agence = ConsommationAgence(utilises=20_400, inclus=20_500)
    bilan = organiser_jour(
        regles,
        DepotFichiers(tmp_path / "comptes"),
        RegistreJournees(tmp_path / "journees"),
        [_affectation(modele=None)],
        poste,
        horloge,
        ReglagesOrganisateur(plafond_agence=1_000_000),
    )
    assert bilan.faites and not bilan.manquees
