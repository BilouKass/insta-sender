"""Le port `Executant` et la perception typee : ce que le moteur demande au monde reel.

Chantier du 2026-11-10. Le moteur de session decide ; un `Executant` joue l'action
et dit ce qui s'est passe ; une `Perception` dit ce que l'ecran montre. En
simulation, les deux sont simules et l'empreinte du simulateur ne bouge pas.
"""

from __future__ import annotations

import inspect
from dataclasses import fields
from datetime import date, timedelta

from insta_sender.action.executant import (
    DemandeAction,
    IssueAction,
    NatureInterruption,
    ResultatAction,
    SessionInterrompue,
)
from insta_sender.action.simule import ExecutantSimule
from insta_sender.comportement.aleatoire import Aleatoire
from insta_sender.compte.etat import EtatCompte, nouvel_etat
from insta_sender.perception.perception import CaracteristiquesContenu, Perception
from insta_sender.scenario.expressions import VARIABLES_CONNUES
from insta_sender.scenario.schema import ReglesWarmup
from insta_sender.session.fil import ISSUES_ENVOYEES, Issue
from insta_sender.session.parcours import JourneeSimulee, derouler_journee
from insta_sender.session.perception_simulee import PerceptionSimulee
from insta_sender.simulation.cout import estimer_cout

# -- le port ---------------------------------------------------------------------


def test_l_executant_simule_rend_la_duree_prevue_au_bit_pres() -> None:
    executant = ExecutantSimule()
    duree = 0.1 + 0.2  # un flottant qui ne s'ecrit pas exactement
    resultat = executant.executer(DemandeAction("aimer_contenu", duree, "tap"))
    assert resultat == ResultatAction(IssueAction.FAITE, duree)
    assert executant.attendre(duree) == duree


# -- le moteur passe par le port -------------------------------------------------

DEBUT = date(2026, 9, 12)


class FauxExecutant:
    """Un executant dont on choisit l'issue par action, et qui sait interrompre."""

    def __init__(
        self,
        issues: dict[str, IssueAction] | None = None,
        interrompre_au: int | None = None,
    ) -> None:
        self.issues = issues or {}
        self.interrompre_au = interrompre_au
        self.appels = 0

    def executer(self, demande: DemandeAction) -> ResultatAction:
        self.appels += 1
        if self.appels == self.interrompre_au:
            raise SessionInterrompue(
                "quelqu'un a pris la main", nature=NatureInterruption.CANAL
            )
        issue = self.issues.get(demande.nom, IssueAction.FAITE)
        return ResultatAction(issue, demande.duree_prevue_s)

    def attendre(self, secondes: float) -> float:
        return secondes


def _journee(
    regles: ReglesWarmup, numero: int, executant: FauxExecutant | None = None
) -> tuple[JourneeSimulee, EtatCompte]:
    etat = nouvel_etat(regles, "port_01")
    journee = derouler_journee(
        regles, etat, numero, DEBUT + timedelta(days=numero), executant=executant
    )
    return journee, etat


def _issues(journee: JourneeSimulee, libelle: str) -> list[Issue]:
    return [e.issue for e in journee.evenements() if e.libelle == libelle]


def test_une_action_echouee_ne_consomme_pas_son_quota(regles: ReglesWarmup) -> None:
    temoin, _ = _journee(regles, 7)
    assert Issue.FAITE in _issues(temoin, "aimer_contenu"), "le jour 7 doit aimer"
    journee, etat = _journee(regles, 7, FauxExecutant({"aimer_contenu": IssueAction.ECHOUEE}))
    envoyees = [i for i in _issues(journee, "aimer_contenu") if i in ISSUES_ENVOYEES]
    assert envoyees and set(envoyees) == {Issue.ECHOUEE}
    assert not etat.quotas.horodatages.get("likes_jour")


def test_une_action_incertaine_compte_comme_faite_pour_le_quota(regles: ReglesWarmup) -> None:
    executant = FauxExecutant({"aimer_contenu": IssueAction.INCERTAINE})
    journee, etat = _journee(regles, 7, executant)
    incertaines = _issues(journee, "aimer_contenu").count(Issue.INCERTAINE)
    assert incertaines > 0
    assert len(etat.quotas.horodatages.get("likes_jour", [])) == incertaines


def test_une_interruption_arrete_la_session_et_le_dit(regles: ReglesWarmup) -> None:
    journee, _ = _journee(regles, 7, FauxExecutant(interrompre_au=5))
    interrompues = [
        s for s in journee.sessions if any(e.issue is Issue.INTERROMPUE for e in s.journal)
    ]
    assert len(interrompues) == 1
    apres = interrompues[0].journal[
        [e.issue for e in interrompues[0].journal].index(Issue.INTERROMPUE) + 1 :
    ]
    assert all(e.issue is Issue.NON_EMISE for e in apres)
    assert len(journee.sessions) > 1, "les sessions suivantes ont lieu"


def test_une_publication_echouee_n_est_pas_emise(regles: ReglesWarmup) -> None:
    temoin, _ = _journee(regles, 3)
    assert Issue.FAITE in _issues(temoin, "publier_post"), "le jour 3 publie un post"
    journee, _ = _journee(regles, 3, FauxExecutant({"publier_post": IssueAction.ECHOUEE}))
    envoyees = [i for i in _issues(journee, "publier_post") if i in ISSUES_ENVOYEES]
    assert envoyees and set(envoyees) == {Issue.ECHOUEE}


def test_une_entree_ratee_coupe_l_activite_et_sa_sortie(regles: ReglesWarmup) -> None:
    # Ouvrir le profil a echoue : on est reste sur le reel. Regarder ses stories,
    # s'abonner ou revenir en arriere se jouerait sur le mauvais ecran.
    temoin, _ = _journee(regles, 7)
    assert Issue.FAITE in _issues(temoin, "ouvrir_profil_auteur"), "le jour 7 ouvre un profil"
    assert Issue.FAITE in _issues(temoin, "revenir_en_arriere")
    executant = FauxExecutant({"ouvrir_profil_auteur": IssueAction.ECHOUEE})
    journee, _ = _journee(regles, 7, executant)
    evenements = list(journee.evenements())
    assert Issue.ECHOUEE in _issues(journee, "ouvrir_profil_auteur")
    profil = [e for e in evenements if e.activite == "explorer_profil"]
    assert not [e for e in profil if e.issue is Issue.FAITE]
    assert not _issues(journee, "revenir_en_arriere")
    coupures = [e for e in evenements if e.issue is Issue.ACTIVITE_COUPEE]
    assert coupures and all(e.libelle == "explorer_profil" for e in coupures)
    assert all(e.detail == "ouvrir_profil_auteur" for e in coupures)


def test_apres_une_entree_ratee_la_session_continue(regles: ReglesWarmup) -> None:
    executant = FauxExecutant({"aller_onglet_reels": IssueAction.ECHOUEE})
    journee, _ = _journee(regles, 7, executant)
    evenements = list(journee.evenements())
    rangs = [i for i, e in enumerate(evenements) if e.libelle == "aller_onglet_reels"]
    assert rangs, "le jour 7 passe par l'onglet Reels"
    for rang in rangs:
        assert evenements[rang].issue is Issue.ECHOUEE
        coupure = evenements[rang + 1]
        assert (coupure.libelle, coupure.issue) == ("parcourir_reels", Issue.ACTIVITE_COUPEE)
    # Les autres activites de la journee ont lieu.
    assert any(e.issue is Issue.FAITE and e.activite != "parcourir_reels" for e in evenements)


def test_une_remontee_ratee_ne_laisse_rien_aimer_par_erreur(regles: ReglesWarmup) -> None:
    # Sans remontee, on est toujours sur le reel courant : le regarder, l'aimer ou
    # le « repasser » viserait le mauvais reel. Le retour arriere est coupe.
    temoin, _ = _journee(regles, 7)
    assert Issue.FAITE in _issues(temoin, "scroller_reel_precedent"), "le jour 7 remonte"
    executant = FauxExecutant({"scroller_reel_precedent": IssueAction.ECHOUEE})
    journee, _ = _journee(regles, 7, executant)
    evenements = list(journee.evenements())
    rangs = [i for i, e in enumerate(evenements) if e.libelle == "scroller_reel_precedent"]
    assert rangs
    for rang in rangs:
        coupure = evenements[rang + 1]
        assert (coupure.libelle, coupure.issue) == ("retour_arriere", Issue.ACTIVITE_COUPEE)
    retour = [e for e in evenements if e.activite == "retour_arriere"]
    assert not [e for e in retour if e.issue is Issue.FAITE]
    assert not _issues(journee, "repasser_reel_deja_vu")


def test_une_entree_incertaine_ne_coupe_pas_l_activite(regles: ReglesWarmup) -> None:
    executant = FauxExecutant({"ouvrir_profil_auteur": IssueAction.INCERTAINE})
    journee, _ = _journee(regles, 7, executant)
    assert not [e for e in journee.evenements() if e.issue is Issue.ACTIVITE_COUPEE]
    assert Issue.FAITE in _issues(journee, "revenir_en_arriere")


def test_une_action_echouee_est_quand_meme_facturee(regles: ReglesWarmup) -> None:
    journee, _ = _journee(regles, 7, FauxExecutant({"aimer_contenu": IssueAction.ECHOUEE}))
    envoyees = sum(e.issue in ISSUES_ENVOYEES for s in journee.sessions for e in s.journal)
    assert estimer_cout(journee, regles.facturation).actions == envoyees


# -- perception typee ------------------------------------------------------------


def test_le_contrat_de_perception_ne_recoit_aucun_aleatoire() -> None:
    parametres = list(inspect.signature(Perception.nouveau_contenu).parameters)
    assert parametres == ["self", "orientation"]


def test_chaque_caracteristique_est_une_variable_des_gardes() -> None:
    noms = {champ.name for champ in fields(CaracteristiquesContenu)}
    assert noms <= VARIABLES_CONNUES, noms - VARIABLES_CONNUES


def test_la_perception_simulee_tire_dans_son_propre_flux() -> None:
    premiere = PerceptionSimulee(Aleatoire(7).derive("perception"))
    seconde = PerceptionSimulee(Aleatoire(7).derive("perception"))
    vues = [premiere.nouveau_contenu("niche_modele") for _ in range(20)]
    assert vues == [seconde.nouveau_contenu("niche_modele") for _ in range(20)]
    assert all(isinstance(vue, CaracteristiquesContenu) for vue in vues)
    assert list(vues[0].vers_contexte()) == [champ.name for champ in fields(vues[0])]


def test_le_moteur_donne_vitesse_et_rang_en_champs_types(regles: ReglesWarmup) -> None:
    """L'executant ne relit pas `detail` : la vitesse et le rang arrivent types."""
    recues: list[DemandeAction] = []

    class Espion(FauxExecutant):
        def executer(self, demande: DemandeAction) -> ResultatAction:
            recues.append(demande)
            return super().executer(demande)

    for numero in range(12):
        _journee(regles, numero, Espion())
    gestes = [d for d in recues if " / " in d.detail]
    assert gestes
    assert all(d.vitesse == d.detail.rsplit(" / ", 1)[1] for d in gestes)
    assert all(d.vitesse is None for d in recues if " / " not in d.detail)
    publications = [d for d in recues if d.nom.startswith("publier_")]
    assert all(d.rang is not None and f"rang {d.rang}" in d.detail for d in publications)
