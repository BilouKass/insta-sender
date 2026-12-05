"""L'etat d'un compte : tout ce qui doit survivre a la journee, et rien d'autre.

Un compte n'est pas une suite de journees independantes. Il a un profil, tire une
fois ; une humeur, qui vient de la veille ; un historique de budgets, pour ne pas
se repeter ; et une memoire de quotas, pour que "trois notes par semaine" tienne
d'un jour sur l'autre. Cet objet rassemble ces quatre choses, plus la repartition
des publications de la veille, que le jour suivant ne doit pas reproduire.

Il se convertit en dictionnaire JSON et se relit tel quel, ce qui permet de
l'enregistrer entre deux journees. Un compte repris depuis la base deroule
exactement la meme suite qu'un compte simule d'une traite : tout l'aleatoire des
jours suivants derive de la graine et de la date, jamais d'un generateur dont
l'etat aurait ete perdu.

Ce que l'etat ne contient PAS : les regles. Elles sont chargees a part, et
`version_regles` dit seulement avec lesquelles le profil a ete tire.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from insta_sender.comportement.aleatoire import Aleatoire, graine_compte
from insta_sender.scenario.actions_uniques import faites_d_office
from insta_sender.scenario.personnalite import ProfilCompte, humeur_initiale, tirer_profil
from insta_sender.scenario.placement_publications import PublicationAConsulter
from insta_sender.scenario.schema import ReglesWarmup

JOURS_HISTORIQUE_MINUTES = 14
JOURS_RECHERCHES = 30
"""Au-dela, un terme tape sort de l'historique des recherches du compte."""
"""Budgets conserves : assez pour toute fenetre de non-repetition raisonnable."""


@dataclass
class HistoriqueQuotas:
    """Memoire des quotas et des delais d'un compte, d'un jour sur l'autre.

    Un quota sur plusieurs jours ne peut pas vivre dans un compteur recree chaque
    matin : il repartirait de zero tous les jours, et "trois notes par semaine"
    deviendrait silencieusement "trois notes par jour". Cet objet appartient au
    COMPTE, pas a la journee, et se passe a chaque `CompteurQuotas` du compte.

    Il porte aussi l'aleatoire des plafonds de fenetre. Tire avec l'aleatoire du
    jour, le plafond d'une semaine dependait du premier jour qui le demandait : un
    simple affichage des plafonds suffisait a changer le comportement simule.
    Chaque plafond est le premier tirage d'un sous-flux nomme par quota et par
    tranche, donc il ne depend que de la graine : l'aleatoire n'a pas besoin
    d'etre enregistre, seuls les plafonds deja tires le sont.

    Il retient enfin, pour chaque action soumise a un delai minimal, l'instant
    avant lequel elle ne peut pas se reproduire. Le client demande d'espacer les
    abonnements, et la session suivante ne doit pas l'oublier.
    """

    alea: Aleatoire
    horodatages: dict[str, list[float]] = field(default_factory=dict)
    """Pour chaque quota, l'instant de chaque consommation, en minutes depuis le jour 0."""
    plafonds: dict[tuple[str, int], int] = field(default_factory=dict)
    """Plafond tire, par quota et par tranche de fenetre."""
    reprises: dict[str, float] = field(default_factory=dict)
    """Pour chaque action a delai, l'instant avant lequel elle reste bloquee."""

    def vers_dict(self) -> dict[str, Any]:
        """Forme JSON. Les cles de plafond, des couples, deviennent "quota:tranche"."""
        return {
            "horodatages": {nom: list(instants) for nom, instants in self.horodatages.items()},
            "plafonds": {f"{nom}:{tranche}": v for (nom, tranche), v in self.plafonds.items()},
            "reprises": dict(self.reprises),
        }

    @classmethod
    def depuis_dict(cls, alea: Aleatoire, donnees: dict[str, Any]) -> HistoriqueQuotas:
        """Relit la forme JSON. `alea` est le sous-flux des quotas, derive de la graine."""
        plafonds: dict[tuple[str, int], int] = {}
        for cle, valeur in donnees.get("plafonds", {}).items():
            nom, _, tranche = cle.rpartition(":")
            plafonds[(nom, int(tranche))] = int(valeur)
        return cls(
            alea=alea,
            horodatages={
                nom: [float(t) for t in instants]
                for nom, instants in donnees.get("horodatages", {}).items()
            },
            plafonds=plafonds,
            reprises={nom: float(t) for nom, t in donnees.get("reprises", {}).items()},
        )


@dataclass
class EtatCompte:
    """Un compte entre deux journees. Mis a jour en place par `derouler_journee`.

    `dernier_jour` et `derniere_date` disent ou le compte en est du protocole et
    du calendrier ; leur difference donne la date du jour 0. Les dates sont en
    heure locale du compte, comme les graines de session. Un compte neuf n'a
    encore rien vecu : tous deux valent None.
    """

    identifiant: str
    graine: int
    profil: ProfilCompte
    humeur: dict[str, float]
    historique_minutes: list[float]
    quotas: HistoriqueQuotas
    dernier_jour: int | None = None
    derniere_date: date | None = None
    signature_publications: str | None = None
    """Repartition des publications du dernier jour qui en avait : le placement
    du lendemain ne doit pas la reproduire."""
    stats_a_consulter: list[PublicationAConsulter] = field(default_factory=list)
    """Publications de la derniere session d'un jour : leurs stats se lisent dans la
    premiere session du jour suivant."""

    historique_sessions: list[int] = field(default_factory=list)
    """Nombre de sessions des derniers jours, pour la contrainte `nb_sessions_jour`."""
    historique_repartition_follows: list[list[float]] = field(default_factory=list)
    """Part des abonnements par creneau, un vecteur par jour qui en a eu, pour la
    contrainte `repartition_follows_par_creneau`."""
    style_geste: dict[str, Any] | None = None
    """Le style de la main du compte, sous la forme de `StyleMoteur.vers_dict` : tire une
    fois depuis la graine a la premiere session reelle, puis persiste comme le profil,
    pour qu'un changement de `gestes_humains.yaml` ne change pas la main de toute la
    flotte le meme jour. None tant que le compte n'a pas joue de session reelle."""
    recherches_recentes: dict[str, str] = field(default_factory=dict)
    """Le dernier jour (ISO) ou chaque terme de la niche a ete tape dans la recherche :
    un terme ne revient pas avant `delai_reprise_jours` (2026-11-14)."""
    actions_uniques_faites: list[str] | None = None
    """Les actions uniques du programme deja faites (pseudo, bio...), hors de l'outil
    comprises (2026-11-30). None pour un etat enregistre avant : la preparation du
    jour suivant repute faites celles des jours passes, sans jamais les rejouer."""

    def noter_recherches(self, termes: Iterable[str], jour: date) -> None:
        """Retient les termes tapes ce jour-la, en oubliant ceux d'il y a plus d'un mois."""
        for terme in termes:
            self.recherches_recentes[terme] = jour.isoformat()
        limite = date.fromordinal(jour.toordinal() - JOURS_RECHERCHES).isoformat()
        for terme in [t for t, d in self.recherches_recentes.items() if d < limite]:
            del self.recherches_recentes[terme]

    def termes_recents(self, jour: date, delai_jours: int) -> frozenset[str]:
        """Les termes tapes depuis moins de `delai_jours` jours avant `jour`."""
        limite = date.fromordinal(jour.toordinal() - delai_jours).isoformat()
        return frozenset(t for t, d in self.recherches_recentes.items() if d > limite)

    def noter_budget(self, minutes: float, sessions: int | None = None) -> None:
        """Retient le budget du jour et son nombre de sessions, en oubliant les plus anciens."""
        self.historique_minutes.append(minutes)
        del self.historique_minutes[:-JOURS_HISTORIQUE_MINUTES]
        if sessions is not None:
            self.historique_sessions.append(sessions)
            del self.historique_sessions[:-JOURS_HISTORIQUE_MINUTES]

    def noter_repartition_follows(self, parts: list[float]) -> None:
        """Retient la repartition des abonnements du jour par creneau, s'il y en a eu."""
        if parts and sum(parts) > 0:
            self.historique_repartition_follows.append(parts)
            del self.historique_repartition_follows[:-JOURS_HISTORIQUE_MINUTES]

    def vers_dict(self) -> dict[str, Any]:
        """Forme JSON complete, relue par `depuis_dict`."""
        return {
            "identifiant": self.identifiant,
            "graine": self.graine,
            "profil": {
                "facteurs": dict(self.profil.facteurs),
                "bruits": dict(self.profil.bruits),
                "jour_rupture": list(self.profil.jour_rupture),
                "version_regles": self.profil.version_regles,
            },
            "humeur": dict(self.humeur),
            "historique_minutes": list(self.historique_minutes),
            "quotas": self.quotas.vers_dict(),
            "dernier_jour": self.dernier_jour,
            "derniere_date": self.derniere_date.isoformat() if self.derniere_date else None,
            "signature_publications": self.signature_publications,
            "stats_a_consulter": [p.vers_dict() for p in self.stats_a_consulter],
            "historique_sessions": list(self.historique_sessions),
            "historique_repartition_follows": [
                list(parts) for parts in self.historique_repartition_follows
            ],
            "style_geste": dict(self.style_geste) if self.style_geste is not None else None,
            "recherches_recentes": dict(self.recherches_recentes),
            "actions_uniques_faites": None
            if self.actions_uniques_faites is None
            else list(self.actions_uniques_faites),
        }

    @classmethod
    def depuis_dict(cls, donnees: dict[str, Any]) -> EtatCompte:
        """Relit la forme JSON. L'aleatoire des quotas est reconstruit depuis la graine."""
        graine = int(donnees["graine"])
        profil = donnees["profil"]
        derniere_date = donnees.get("derniere_date")
        return cls(
            identifiant=str(donnees["identifiant"]),
            graine=graine,
            profil=ProfilCompte(
                facteurs={k: float(v) for k, v in profil["facteurs"].items()},
                bruits={k: float(v) for k, v in profil["bruits"].items()},
                jour_rupture=tuple(int(j) for j in profil["jour_rupture"]),
                version_regles=str(profil["version_regles"]),
            ),
            humeur={k: float(v) for k, v in donnees["humeur"].items()},
            historique_minutes=[float(m) for m in donnees["historique_minutes"]],
            quotas=HistoriqueQuotas.depuis_dict(_alea_quotas(graine), donnees["quotas"]),
            dernier_jour=None
            if donnees.get("dernier_jour") is None
            else int(donnees["dernier_jour"]),
            derniere_date=date.fromisoformat(derniere_date) if derniere_date else None,
            # Absente des etats enregistres avant la publication.
            signature_publications=donnees.get("signature_publications"),
            # Absent des etats enregistres avant le 2026-09-22.
            stats_a_consulter=[
                PublicationAConsulter.depuis_dict(p)
                for p in donnees.get("stats_a_consulter", [])
            ],
            # Absents des etats enregistres avant le 2026-10-20.
            historique_sessions=[int(n) for n in donnees.get("historique_sessions", [])],
            historique_repartition_follows=[
                [float(part) for part in parts]
                for parts in donnees.get("historique_repartition_follows", [])
            ],
            # Absent des etats enregistres avant le 2026-11-12.
            style_geste=donnees.get("style_geste"),
            # Absent des etats enregistres avant le 2026-11-14.
            recherches_recentes={
                str(t): str(d) for t, d in (donnees.get("recherches_recentes") or {}).items()
            },
            # Absent des etats enregistres avant le 2026-11-30 : None, voir le champ.
            actions_uniques_faites=None
            if donnees.get("actions_uniques_faites") is None
            else [str(a) for a in donnees["actions_uniques_faites"]],
        )


def nouvel_etat(regles: ReglesWarmup, identifiant: str) -> EtatCompte:
    """L'etat d'un compte qui n'a rien vecu : profil tire, humeur initiale, memoire vide."""
    graine = graine_compte(identifiant)
    return EtatCompte(
        identifiant=identifiant,
        graine=graine,
        profil=tirer_profil(regles, graine),
        humeur=humeur_initiale(regles, graine),
        historique_minutes=[],
        quotas=HistoriqueQuotas(_alea_quotas(graine)),
        actions_uniques_faites=faites_d_office(regles),
    )


def _alea_quotas(graine: int) -> Aleatoire:
    return Aleatoire(graine).derive("quotas")
