"""Conformite du fichier de regles au protocole ecrit par le client.

Ce fichier est le contrat. Chaque test porte le nom d'une phrase de
`documentation/reponde_client.md`, ou d'une decision prise ensuite avec le client,
et verifie qu'elle est tenue par simulation, sans aucun telephone et sans aucun
cout.

C'est le niveau de validation qui manque a la plupart des projets de ce type :
un fichier de regles qui CHARGE n'est pas un fichier qui DIT CE QU'ON VEUT.
Sans ces mesures, une probabilite mal reglee ne se voit qu'apres trois semaines
de warmup sur des comptes payants.

L'echantillon est volontairement modeste pour rester rapide. Les seuils sont
larges : ils attrapent une regle cassee, pas une derive de quelques pour cent.
"""

from __future__ import annotations

import statistics as st
from collections import Counter
from dataclasses import dataclass
from datetime import date
from itertools import pairwise

import pytest

from insta_sender.comportement.aleatoire import Aleatoire, graine_compte
from insta_sender.scenario.personnalite import AjustementsJour
from insta_sender.scenario.plan_journee import planifier_journee
from insta_sender.scenario.schema import ReglesWarmup
from insta_sender.simulation.lecture import ContenuVu, contenus_du_journal
from insta_sender.simulation.moteur import Issue
from insta_sender.simulation.parcours import simuler_compte

NB_COMPTES = 40
JOURS = range(1, 12)
DEBUT = date(2026, 9, 12)
_MINUTES_PAR_JOUR = 1440

# Toutes les etapes d'une note, de l'ouverture de l'editeur au partage.
_PARCOURS_NOTE = (
    "ouvrir_creation_note",
    "ouvrir_selecteur_musique",
    "ecouter_extrait_suggere",
    "choisir_musique_suggeree",
    "partager_note",
)


@dataclass
class JourSimule:
    """Le resultat mesurable d'une journee simulee."""

    compte: str
    jour: int
    minutes: float
    """Budget planifie."""
    minutes_passees: float
    """Temps reellement couvert par les sessions."""
    nb_sessions: int
    durees_sessions: tuple[float, ...]
    actions: Counter
    saturations: Counter
    contenus_par_session: tuple[tuple[ContenuVu, ...], ...]
    instants_notes: tuple[float, ...]
    """Minutes depuis le jour 0, pour mesurer l'ecart entre deux notes."""
    notes_sans_musique: int
    instants_abonnements: tuple[float, ...]
    """Minutes depuis le jour 0 de chaque abonnement, pour mesurer leur espacement."""

    @property
    def contenus(self) -> list[ContenuVu]:
        """Les contenus de toutes les sessions de la journee."""
        return [contenu for session in self.contenus_par_session for contenu in session]


def _simuler_tout(regles: ReglesWarmup) -> list[JourSimule]:
    """Deroule NB_COMPTES comptes du jour 1 au jour 11 et mesure chaque journee."""
    resultats: list[JourSimule] = []
    for index in range(NB_COMPTES):
        identifiant = f"compte_us_{index:04d}"
        for journee in simuler_compte(regles, identifiant, JOURS, DEBUT):
            assert journee.plan is not None
            actions: Counter = Counter()
            saturations: Counter = Counter()
            instants_notes: list[float] = []
            instants_abonnements: list[float] = []
            notes_sans_musique = 0
            musique_choisie = False
            minutes_passees = 0.0

            for simulee in journee.sessions:
                fin = simulee.session.debut_minutes
                for evenement in simulee.journal:
                    if evenement.issue is Issue.QUOTA_SATURE:
                        saturations[evenement.libelle] += 1
                    if evenement.issue is not Issue.FAITE:
                        continue
                    actions[evenement.libelle] += 1
                    if evenement.temps_consomme:
                        fin = max(fin, evenement.minute + evenement.duree_s / 60)
                    if evenement.libelle == "ouvrir_creation_note":
                        musique_choisie = False
                    elif evenement.libelle == "choisir_musique_suggeree":
                        musique_choisie = True
                    elif evenement.libelle == "partager_note":
                        instants_notes.append(
                            journee.jour.jour * _MINUTES_PAR_JOUR + evenement.minute
                        )
                        notes_sans_musique += not musique_choisie
                    elif evenement.libelle == "suivre_compte":
                        instants_abonnements.append(
                            journee.jour.jour * _MINUTES_PAR_JOUR + evenement.minute
                        )
                fin = min(fin, simulee.session.fin_minutes)
                minutes_passees += fin - simulee.session.debut_minutes

            resultats.append(
                JourSimule(
                    compte=identifiant,
                    jour=journee.jour.jour,
                    minutes=journee.plan.minutes_totales,
                    minutes_passees=minutes_passees,
                    nb_sessions=len(journee.sessions),
                    durees_sessions=tuple(s.duree_minutes for s in journee.plan.sessions),
                    actions=actions,
                    saturations=saturations,
                    contenus_par_session=tuple(
                        tuple(contenus_du_journal(s.journal)) for s in journee.sessions
                    ),
                    instants_notes=tuple(instants_notes),
                    notes_sans_musique=notes_sans_musique,
                    instants_abonnements=tuple(instants_abonnements),
                )
            )
    return resultats


def _reels(journees: list[JourSimule], jours: range | tuple[int, ...]) -> list[ContenuVu]:
    """Les reels regardes sur les jours demandes, sans les reels revus apres un retour."""
    return [
        contenu
        for journee in journees
        if journee.jour in jours
        for contenu in journee.contenus
        if contenu.format == "reel" and not contenu.retour
    ]


def _taux(contenus: list[ContenuVu], champ: str) -> float:
    """Part des contenus pour lesquels le champ est vrai."""
    assert contenus, "aucun contenu dans la selection"
    return sum(getattr(c, champ) for c in contenus) / len(contenus)


def _par_compte(journees: list[JourSimule], action: str) -> dict[str, list[int]]:
    """Pour chaque compte, le jour de chaque occurrence de l'action."""
    jours: dict[str, list[int]] = {}
    for journee in journees:
        jours.setdefault(journee.compte, []).extend([journee.jour] * journee.actions[action])
    return jours


def _max_sur_sept_jours(jours: list[int]) -> int:
    """Le plus grand nombre d'occurrences sur une fenetre glissante de sept jours."""
    return max(
        (sum(1 for jour in jours if fin - 7 < jour <= fin) for fin in JOURS),
        default=0,
    )


@pytest.fixture(scope="module")
def journees(regles: ReglesWarmup) -> list[JourSimule]:
    """Toutes les journees simulees, partagees par les tests du module."""
    return _simuler_tout(regles)


# ---------------------------------------------------------------------------
# Interdictions
# ---------------------------------------------------------------------------


def test_aucune_action_interdite_jamais(
    journees: list[JourSimule], regles: ReglesWarmup
) -> None:
    """Client : "Aussi ne jamais mettre de commentaire", et les interdictions derivees."""
    for journee in journees:
        for action in regles.interdictions:
            assert journee.actions[action] == 0, f"jour {journee.jour} : {action}"


# ---------------------------------------------------------------------------
# Montee en capacites
# ---------------------------------------------------------------------------


def test_aucun_engagement_les_deux_premiers_jours(journees: list[JourSimule]) -> None:
    """Client, jour 1 : "aucun follow, aucun like de commentaire, aucun like"."""
    interdites = (
        "suivre_compte",
        "aimer_contenu",
        "sauvegarder_contenu",
        "aimer_commentaire",
        "republier_contenu",
        "reagir_story",
        *_PARCOURS_NOTE,
    )
    for journee in (j for j in journees if j.jour <= 2):
        for action in interdites:
            assert journee.actions[action] == 0, f"jour {journee.jour} : {action}"


def test_ni_repost_ni_note_avant_le_jour_quatre(journees: list[JourSimule]) -> None:
    """Le repost et la note arrivent au jour 4.

    Tout le parcours de la note est verifie, pas seulement le partage : un editeur
    ouvert puis abandonne au jour 3 serait un geste anormal meme sans publication.
    """
    for journee in (j for j in journees if j.jour <= 3):
        for action in ("republier_contenu", *_PARCOURS_NOTE):
            assert journee.actions[action] == 0, f"jour {journee.jour} : {action}"


def test_aucune_reaction_story_avant_le_jour_cinq(journees: list[JourSimule]) -> None:
    """Client : les reponses aux stories apparaissent au jour 5."""
    for journee in (j for j in journees if j.jour <= 4):
        assert journee.actions["reagir_story"] == 0


def test_l_engagement_demarre_bien_au_jour_trois(journees: list[JourSimule]) -> None:
    """Sans ce controle, une capacite pourrait etre debloquee sans jamais servir."""
    apres = [j for j in journees if j.jour >= 3]
    for action in ("suivre_compte", "aimer_contenu", "sauvegarder_contenu"):
        assert sum(j.actions[action] for j in apres) > 0, f"{action} jamais emise"


def test_les_capacites_du_jour_quatre_servent(journees: list[JourSimule]) -> None:
    """Repost et note sont debloques au jour 4 : chacun doit etre emis."""
    apres = [j for j in journees if j.jour >= 4]
    for action in ("republier_contenu", "partager_note"):
        assert sum(j.actions[action] for j in apres) > 0, f"{action} jamais emise"


# ---------------------------------------------------------------------------
# Le budget quotidien
# ---------------------------------------------------------------------------


def test_entre_quinze_et_vingt_cinq_minutes(journees: list[JourSimule]) -> None:
    """Client : "chaque jour il faut faire entre 15 a 25 minutes de warm up".

    Pendant le warmup, sans exception : le jour de rupture n'existe qu'en maintien.
    """
    for journee in journees:
        assert 15.0 <= journee.minutes <= 25.0


def test_le_temps_reellement_passe_suit_le_budget(journees: list[JourSimule]) -> None:
    """Le budget planifie ne suffit pas : il faut que les sessions le remplissent.

    Revue du 2026-09-15 : le moteur s'arretait apres quatre activites, ou trois les jours
    de decouverte, meme s'il restait du temps, et des journees reelles tombaient sous les
    quinze minutes.
    """
    ratios = [j.minutes_passees / j.minutes for j in journees]
    assert st.mean(ratios) > 0.95, f"{st.mean(ratios):.0%} du budget reellement passe"
    courtes = sum(1 for j in journees if j.minutes_passees < 14.0) / len(journees)
    assert courtes < 0.03, f"{courtes:.1%} de journees reelles sous 14 minutes"


def test_jamais_deux_fois_la_meme_duree(journees: list[JourSimule]) -> None:
    """Client : "jamais a chaque fois le meme nombre de minutes".

    Lu comme : trois budgets consecutifs ne tiennent jamais tous dans une minute.
    On tolere un faible taux de relachement : la contrainte est appliquee par
    rejet borne, et un rejet impossible est signale plutot que boucle.
    """
    violations = total = 0
    par_compte: dict[str, list[float]] = {}
    for journee in journees:
        par_compte.setdefault(journee.compte, []).append(journee.minutes)
    for valeurs in par_compte.values():
        for index in range(2, len(valeurs)):
            total += 1
            trio = valeurs[index - 2 : index + 1]
            if max(trio) - min(trio) < 1.0:
                violations += 1
    assert violations / total < 0.02, f"{violations}/{total} series de trois budgets serres"


def test_jamais_une_seule_session_par_jour(journees: list[JourSimule]) -> None:
    """Client : "ne doit pas se faire en une seule fois le soir, mais en 3 fois"."""
    for journee in journees:
        assert 2 <= journee.nb_sessions <= 4


def test_trois_sessions_dans_la_majorite_des_cas(journees: list[JourSimule]) -> None:
    """Client : "plutot en 3 fois"."""
    repartition = Counter(j.nb_sessions for j in journees)
    assert repartition[3] / len(journees) > 0.45


def test_aucune_session_minuscule(journees: list[JourSimule]) -> None:
    """Une session de vingt secondes est une signature, pas un comportement."""
    for journee in journees:
        assert min(journee.durees_sessions) >= 3.0 - 1e-6


def test_les_sessions_sont_de_durees_inegales(journees: list[JourSimule]) -> None:
    """Trois sessions rigoureusement egales seraient un motif."""
    ecarts = [max(j.durees_sessions) - min(j.durees_sessions) for j in journees]
    assert st.mean(ecarts) > 1.5


# ---------------------------------------------------------------------------
# Abonnements
# ---------------------------------------------------------------------------


def test_un_a_trois_abonnements_par_jour(journees: list[JourSimule]) -> None:
    """Client : "follow entre 1 a 3 personnes".

    C'est la mesure qui a fait corriger p_suivre_apres_profil : la premiere
    redaction produisait 0.59 abonnement par jour avec 51 % de journees a zero.
    """
    apres = [j for j in journees if j.jour >= 3]
    valeurs = [j.actions["suivre_compte"] for j in apres]
    assert max(valeurs) <= 3, "plus de 3 abonnements sur une journee"
    assert 1.0 <= st.mean(valeurs) <= 2.2, f"moyenne {st.mean(valeurs):.2f} hors cible"
    zero = sum(1 for v in valeurs if v == 0) / len(valeurs)
    assert zero < 0.30, f"{zero:.0%} de journees sans aucun abonnement"


def test_les_abonnements_sont_espaces(journees: list[JourSimule]) -> None:
    """Client : "espacer aussi le moment ou le bot s'abonne aux gens".

    Revue du 2026-09-15 : le delai minimal etait declare dans le fichier de regles
    mais ignore par le moteur, et deux abonnements pouvaient se suivre a la minute.
    La loi du delai ne descend jamais sous 12 minutes.
    """
    par_compte: dict[str, list[float]] = {}
    for journee in journees:
        par_compte.setdefault(journee.compte, []).extend(journee.instants_abonnements)
    for compte, instants in par_compte.items():
        instants.sort()
        for avant, apres in pairwise(instants):
            assert apres - avant >= 12.0, f"{compte} : abonnements a {apres - avant:.1f} min"


# ---------------------------------------------------------------------------
# Le like
#
# Revu le 2026-09-15 avec le client. La consigne d'origine, "liker peu de
# videos, cela doit rester une mecanique rare", produisait 2 a 3 % de reels
# aimes. Nouvelle cible : 20 a 30 % une fois le warmup installe, avec trois
# regles de forme donnees par Baptiste.
# ---------------------------------------------------------------------------


def test_vingt_a_trente_pourcent_des_reels_sont_aimes(journees: list[JourSimule]) -> None:
    """Baptiste : "t'approcher de 20 a 30 % de reels likes serait coherent"."""
    taux = _taux(_reels(journees, range(8, 12)), "aime")
    assert 0.20 <= taux <= 0.30, f"{taux:.1%} des reels aimes du jour 8 au jour 11"


def test_le_like_monte_en_charge_avant_de_plafonner(journees: list[JourSimule]) -> None:
    """La montee commence au jour 3 : la cible de 20 a 30 % n'est atteinte qu'au jour 8."""
    debut = _taux(_reels(journees, (3, 4)), "aime")
    milieu = _taux(_reels(journees, (5, 6, 7)), "aime")
    fin = _taux(_reels(journees, range(8, 12)), "aime")
    assert 0.0 < debut < milieu < fin, f"{debut:.1%}, {milieu:.1%}, {fin:.1%}"
    assert debut < 0.18, f"{debut:.1%} des reels aimes des le jour 3"


def test_aucune_action_d_interet_sur_un_contenu_passe_tres_vite(
    journees: list[JourSimule],
) -> None:
    """Baptiste : "pas de like sur un reel passe tres vite".

    Etendu a l'enregistrement et au repost : on ne republie pas ce qu'on n'a pas
    regarde. Le seuil de 3 s est celui qu'Instagram documente comme signal negatif
    de visionnage. La presence de la garde sur chaque noeud est verifiee en plus,
    structurellement, dans test_scenario.
    """
    for journee in journees:
        for contenu in journee.contenus:
            trop_vite = contenu.temps_s < 3.0 or (
                contenu.temps_s < 10 and contenu.temps_s < 0.5 * contenu.longueur_s
            )
            if trop_vite:
                assert not contenu.engage, f"jour {journee.jour} : {contenu}"


def test_ouvrir_le_profil_rend_le_like_plus_probable(journees: list[JourSimule]) -> None:
    """Baptiste : un like est plus probable sur un contenu dont on va verifier le profil."""
    reels = _reels(journees, range(8, 12))
    avec = _taux([c for c in reels if c.profil_ouvert], "aime")
    sans = _taux([c for c in reels if not c.profil_ouvert], "aime")
    assert avec > 1.5 * sans, f"profil ouvert {avec:.1%}, sinon {sans:.1%}"


def test_un_reel_regarde_longtemps_est_plus_aime(journees: list[JourSimule]) -> None:
    """Baptiste : un like est plus probable sur un reel qu'on regarde longtemps."""
    reels = _reels(journees, range(8, 12))
    tranches = ((3.0, 6.0), (6.0, 12.0), (12.0, 25.0), (25.0, float("inf")))
    taux = [
        _taux([c for c in reels if bas <= c.temps_s < haut], "aime") for bas, haut in tranches
    ]
    assert taux == sorted(taux), f"taux par tranche de temps : {taux}"
    assert taux[-1] > 2 * taux[0]


def test_le_plafond_de_likes_ne_mord_qu_exceptionnellement(
    journees: list[JourSimule],
) -> None:
    """Le plafond est un filet. S'il mordait chaque jour, le volume deviendrait un motif."""
    apres = [j for j in journees if j.jour >= 3]
    assert max(j.actions["aimer_contenu"] for j in apres) <= 34
    mordues = sum(1 for j in apres if j.saturations["aimer_contenu"] > 0)
    assert mordues / len(apres) < 0.10, f"plafond atteint {mordues}/{len(apres)} jours"


# ---------------------------------------------------------------------------
# Le retour arriere
# ---------------------------------------------------------------------------


def test_le_retour_arriere_ne_revient_que_sur_le_reel_zappe(
    journees: list[JourSimule],
) -> None:
    """Client : "remonter sur une video deja vue, scrollee trop vite".

    Revue du 2026-09-15 : le retour se declenchait sur le premier reel d'une
    surface, vers un reel inexistant, et remontait parfois de deux ou trois reels
    deja aimes, que le moteur aimait une seconde fois. Le reel revu doit donc
    exister, preceder immediatement le reel courant, avoir ete zappe, et n'avoir
    recu aucune action d'interet. Un retour ne s'enchaine jamais sur un autre : il
    viserait le reel repasse, deja regarde et peut-etre deja aime.
    """
    retours = 0
    for journee in journees:
        for contenus in journee.contenus_par_session:
            for rang, contenu in enumerate(contenus):
                if not contenu.retour:
                    continue
                retours += 1
                assert rang >= 2, f"jour {journee.jour} : retour sans reel precedent"
                zappe, courant = contenus[rang - 2], contenus[rang - 1]
                assert zappe.format == courant.format == "reel"
                assert not zappe.retour, f"jour {journee.jour} : retour en chaine"
                assert not courant.retour, f"jour {journee.jour} : retour en chaine"
                assert zappe.temps_s < 2.5, f"jour {journee.jour} : {zappe}"
                assert not zappe.engage, f"jour {journee.jour} : {zappe}"
    assert retours > 0, "aucun retour arriere simule"


def test_le_retour_arriere_ne_remonte_que_d_un_reel(journees: list[JourSimule]) -> None:
    """Un seul balayage vers le bas par retour. L'ecart tolere vient d'une session coupee."""
    for journee in journees:
        retours = sum(c.retour for c in journee.contenus)
        balayages = journee.actions["scroller_reel_precedent"]
        assert 0 <= balayages - retours <= journee.nb_sessions


# ---------------------------------------------------------------------------
# Enregistrement et repost : ils suivent l'interet
# ---------------------------------------------------------------------------


def test_l_enregistrement_suit_l_interet(journees: list[JourSimule]) -> None:
    """Baptiste : on enregistre souvent un reel aime, OU dont on a regarde le profil.

    Chacun des deux signaux est verifie seul : un test sur leur union laisserait
    passer un reglage ou l'un des deux ne compte plus.
    """
    contenus = [c for j in journees if j.jour >= 3 for c in j.contenus]
    neutres = _taux([c for c in contenus if not c.interesse], "sauvegarde")
    aimes = _taux([c for c in contenus if c.aime and not c.profil_ouvert], "sauvegarde")
    profils = _taux([c for c in contenus if c.profil_ouvert and not c.aime], "sauvegarde")
    assert aimes > 3 * neutres, f"aime seul {aimes:.1%}, neutre {neutres:.1%}"
    assert profils > 3 * neutres, f"profil seul {profils:.1%}, neutre {neutres:.1%}"
    sauvegardes = [c for c in contenus if c.sauvegarde]
    part = sum(c.interesse for c in sauvegardes) / len(sauvegardes)
    assert part > 0.70, f"seulement {part:.0%} des enregistrements sur un contenu interessant"


def test_l_enregistrement_reste_occasionnel(journees: list[JourSimule]) -> None:
    """Un enregistrement est un geste rare : quelques-uns par jour, jamais une rafale."""
    apres = [j.actions["sauvegarder_contenu"] for j in journees if j.jour >= 3]
    assert max(apres) <= 5
    assert 0.3 <= st.mean(apres) <= 3.0, f"moyenne {st.mean(apres):.2f} par jour"


def test_le_repost_reste_rare(journees: list[JourSimule]) -> None:
    """Client : "Partager 1 a 2 reels grand max, de temps en temps et pas chaque jour".

    Le repost est le seul partage retenu depuis le 2026-09-15 : il porte la consigne.
    """
    apres = [j for j in journees if j.jour >= 4]
    assert max(j.actions["republier_contenu"] for j in apres) <= 2
    avec = sum(1 for j in apres if j.actions["republier_contenu"] > 0) / len(apres)
    assert avec < 0.30, f"repost {avec:.0%} des jours"


def test_le_repost_suit_l_interet(journees: list[JourSimule]) -> None:
    """Baptiste : meme biais que l'enregistrement, on republie ce qui nous a interesse."""
    republies = [c for j in journees if j.jour >= 4 for c in j.contenus if c.republie]
    assert republies, "aucun repost simule"
    part = sum(c.interesse for c in republies) / len(republies)
    assert part > 0.90, f"{part:.0%} des reposts sur un contenu interessant"


def test_le_repost_existe_dans_le_fil_comme_dans_l_onglet_reels(
    journees: list[JourSimule],
) -> None:
    """Instagram permet le repost des reels et des publications du fil."""
    surfaces = {c.surface for j in journees for c in j.contenus if c.republie}
    assert "fil" in surfaces, f"surfaces des reposts : {surfaces}"
    assert surfaces & {"reels", "recherche"}, f"surfaces des reposts : {surfaces}"


def test_au_plus_trois_likes_de_commentaire_par_semaine(journees: list[JourSimule]) -> None:
    """Client : "2 a 3 fois par semaine grand maximum"."""
    for compte, jours in _par_compte(journees, "aimer_commentaire").items():
        assert _max_sur_sept_jours(jours) <= 3, f"{compte} : trop de likes de commentaire"


# ---------------------------------------------------------------------------
# Notes
# ---------------------------------------------------------------------------


def test_deux_notes_sont_espacees_d_au_moins_24_heures(journees: list[JourSimule]) -> None:
    """Une note vit 24 heures : une seconde avant ce delai effacerait la premiere.

    Revue du 2026-09-15 : un quota par jour calendaire laissait passer une note du
    soir suivie d'une note le lendemain matin.
    """
    par_compte: dict[str, list[float]] = {}
    for journee in journees:
        par_compte.setdefault(journee.compte, []).extend(journee.instants_notes)
    for compte, instants in par_compte.items():
        instants.sort()
        for avant, apres in pairwise(instants):
            assert apres - avant >= _MINUTES_PAR_JOUR, (
                f"{compte} : notes a {apres - avant:.0f} min"
            )


def test_la_note_reste_rare(journees: list[JourSimule]) -> None:
    """Client : "une note Instagram a poster rarement".

    Au plus trois sur sept jours glissants, et une minorite de journees.
    """
    for compte, jours in _par_compte(journees, "partager_note").items():
        assert _max_sur_sept_jours(jours) <= 3, f"{compte} : trop de notes en 7 jours"
    apres = [j for j in journees if j.jour >= 4]
    avec = sum(1 for j in apres if j.actions["partager_note"] > 0) / len(apres)
    assert 0.02 < avec < 0.30, f"note publiee {avec:.0%} des jours"


def test_une_note_porte_toujours_une_musique_suggeree(journees: list[JourSimule]) -> None:
    """Client : note avec une musique prise dans les recommandations d'Instagram.

    L'ordre est verifie dans le journal : la musique est choisie apres l'ouverture
    de l'editeur et avant le partage. Comparer des totaux quotidiens ne l'aurait
    pas vu.
    """
    assert sum(j.actions["partager_note"] for j in journees) > 0, "aucune note simulee"
    for journee in journees:
        assert journee.notes_sans_musique == 0, f"jour {journee.jour} : note sans musique"


# ---------------------------------------------------------------------------
# Variabilite entre comptes
# ---------------------------------------------------------------------------


def test_deux_comptes_ne_vivent_pas_la_meme_journee(journees: list[JourSimule]) -> None:
    """Client : "jamais similaire entre les comptes et les jours"."""
    du_jour = [j for j in journees if j.jour == 5]
    minutes = {round(j.minutes, 3) for j in du_jour}
    assert len(minutes) > 0.8 * len(du_jour), "trop de comptes avec le meme budget"


def test_les_horaires_ne_sont_pas_tous_identiques(regles: ReglesWarmup) -> None:
    """Soixante comptes ne demarrent pas tous a la meme minute.

    Mesure le hasard du placement, pas l'ecart de 25 minutes entre comptes que
    declare `decorrelation_flotte` : cette contrainte de flotte n'est pas encore
    appliquee, elle suppose un registre partage entre comptes.
    """
    plan = regles.plans_journee["standard"]
    debuts = set()
    for index in range(60):
        graine = graine_compte(f"compte_us_{index:04d}")
        journee = planifier_journee(
            regles, plan, AjustementsJour.neutre(), Aleatoire(graine).derive("plan"), []
        )
        debuts.add(round(journee.sessions[0].debut_minutes))
    assert len(debuts) > 45
