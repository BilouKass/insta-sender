"""Estimer ce qu'une journee simulee coute sur un iPhone ALI Remote, loue au mois.

Revise le 2026-11-10 pour ALI Remote (decision Q1). L'iPhone est loue au mois et
tout ce qu'on lui demande se paie en credits. Le cout d'une journee se lit donc en
trois grandeurs :

- la **part de loyer** du compte pour la journee, due qu'il ait tourne ou non,
  jour de repos compris ;
- l'**occupation** de l'iPhone en minutes, gardee par origine : le budget prevu
  par le plan de journee, les minutes ajoutees pour que les publications
  tiennent, et le depassement d'une action jamais coupee en son milieu. Elle ne
  coute rien en loyer, mais le flux se paie a la minute ;
- les **credits** de la journee, poste par poste : les actions envoyees (faites,
  echouees ou incertaines : elles sont parties), la perception (une minute de
  flux entamee par minute de session, ou une capture par action), les fichiers
  envoyes pour publier, et les deux requetes qui declarent puis rendent la
  session de controle. Compares a la part du compte dans les credits inclus du
  jour ; le reste se paie au millier.

Trois estimations a recaler par la sonde : un evenement envoye du journal vaut une
action, une publication sans media connu envoie un seul fichier, et le flux reste
ouvert de l'ouverture a la fin de la session.
"""

from __future__ import annotations

import math
from collections.abc import Iterable
from dataclasses import dataclass

from insta_sender.scenario.schema import Facturation
from insta_sender.simulation.moteur import ACTIVITE_PUBLICATION, ISSUES_ENVOYEES
from insta_sender.simulation.parcours import JourneeSimulee


@dataclass(frozen=True)
class CoutJournee:
    """L'occupation d'une journee par origine, ses credits par poste et sa part de loyer."""

    jours: int = 0
    """Nombre de journees cumulees : une ici, plusieurs apres `cumuler`."""
    sessions: int = 0
    minutes_prevues: float = 0.0
    """Le budget du plan de journee."""
    minutes_ajoutees_publication: float = 0.0
    """Ajoutees aux sessions pour que les publications tiennent."""
    minutes_depassement: float = 0.0
    """Au-dela de la fin prevue, une action en cours n'etant jamais coupee."""
    requetes: int = 0
    """Declarer puis rendre la session de controle : deux par session."""
    actions: int = 0
    """Actions envoyees a l'iPhone, une par evenement envoye du journal."""
    captures: int = 0
    """Captures a la demande, une par action en perception par capture."""
    minutes_flux: int = 0
    """Minutes de flux entamees, session par session, en perception par flux."""
    fichiers_envoyes: int = 0
    """Fichiers envoyes au telephone pour publier."""
    credits: int = 0
    """Tous les postes, au poids de la facturation."""
    credits_hors_forfait: float = 0.0
    """Au-dela de la part de credits inclus du compte, compte jour par jour."""
    prix_jour_usd: float = 0.0
    """La part de loyer d'un compte pour une journee."""
    prix_mille_credits_usd: float = 0.0
    """Le prix d'un millier de credits au-dela des credits inclus."""

    @property
    def minutes_occupation(self) -> float:
        """Tout le temps pendant lequel l'iPhone est tenu par la journee."""
        return (
            self.minutes_prevues + self.minutes_ajoutees_publication + self.minutes_depassement
        )

    @property
    def cout_loyer_usd(self) -> float:
        """Le loyer des journees cumulees, du quel que soit l'usage."""
        return self.jours * self.prix_jour_usd

    @property
    def cout_depassement_usd(self) -> float:
        """Les credits au-dela des credits inclus, au prix du millier."""
        return self.credits_hors_forfait / 1000.0 * self.prix_mille_credits_usd

    @property
    def cout_usd(self) -> float:
        """Le prix de revient : loyer plus depassement."""
        return self.cout_loyer_usd + self.cout_depassement_usd

    @property
    def forfait_depasse(self) -> bool:
        """Vrai si au moins une journee a consomme plus que sa part de credits inclus."""
        return self.credits_hors_forfait > 0


def estimer_cout(journee: JourneeSimulee, facturation: Facturation) -> CoutJournee:
    """Le cout d'une journee simulee. Un jour de repos paie son loyer sans rien occuper."""
    prix_jour = facturation.prix_jour_par_compte_usd
    prix_credits = facturation.prix_mille_credits_usd
    if journee.plan is None:
        return CoutJournee(
            jours=1, prix_jour_usd=prix_jour, prix_mille_credits_usd=prix_credits
        )
    depassement = 0.0
    actions = 0
    minutes_flux = 0
    publications = 0
    for simulee in journee.sessions:
        envoyees = [e for e in simulee.journal if e.issue in ISSUES_ENVOYEES]
        actions += len(envoyees)
        publications += sum(e.activite == ACTIVITE_PUBLICATION for e in envoyees)
        fin_prevue = simulee.session.fin_minutes
        fin_reelle = max(
            (e.minute + e.duree_s / 60.0 for e in envoyees if e.temps_consomme),
            default=fin_prevue,
        )
        depassement += max(0.0, fin_reelle - fin_prevue)
        # Le flux reste ouvert de l'ouverture a la fin de la session, et toute
        # minute entamee se paie.
        ouverte = max(fin_reelle, fin_prevue) - simulee.session.debut_minutes
        minutes_flux += math.ceil(ouverte) if ouverte > 0 else 0
    # Les medias choisis disent combien de fichiers part chaque publication ; sans
    # chaine de contenu, une publication envoie un fichier.
    fichiers = (
        sum(len(p.media.fichiers) for p in journee.publications)
        if journee.publications
        else publications
    )
    captures = 0
    if facturation.perception == "capture":
        captures, minutes_flux = actions, 0
    requetes = 2 * len(journee.sessions)
    credits = (
        requetes * facturation.credits_par_requete
        + actions * facturation.credits_par_action
        + captures * facturation.credits_par_capture
        + minutes_flux * facturation.credits_par_minute_flux
        + fichiers * facturation.credits_par_envoi
    )
    prevues = journee.plan.minutes_totales
    ajoutees = journee.placement.minutes_ajoutees
    return CoutJournee(
        jours=1,
        sessions=len(journee.sessions),
        minutes_prevues=prevues,
        minutes_ajoutees_publication=ajoutees,
        minutes_depassement=depassement,
        requetes=requetes,
        actions=actions,
        captures=captures,
        minutes_flux=minutes_flux,
        fichiers_envoyes=fichiers,
        credits=credits,
        credits_hors_forfait=max(0.0, credits - facturation.credits_inclus_par_compte),
        prix_jour_usd=prix_jour,
        prix_mille_credits_usd=prix_credits,
    )


_ADDITIFS = (
    "jours",
    "sessions",
    "minutes_prevues",
    "minutes_ajoutees_publication",
    "minutes_depassement",
    "requetes",
    "actions",
    "captures",
    "minutes_flux",
    "fichiers_envoyes",
    "credits",
    "credits_hors_forfait",
)
"""Les champs qui s'additionnent d'une journee a l'autre ; les prix sont ceux de la derniere."""


def cumuler(couts: Iterable[CoutJournee]) -> CoutJournee:
    """La somme de plusieurs journees, au loyer de la derniere."""
    total = CoutJournee()
    for cout in couts:
        valeurs = {nom: getattr(total, nom) + getattr(cout, nom) for nom in _ADDITIFS}
        total = CoutJournee(
            **valeurs,
            prix_jour_usd=cout.prix_jour_usd,
            prix_mille_credits_usd=cout.prix_mille_credits_usd,
        )
    return total
