"""Demonstration executable des trois briques de la couche comportement.

Rejoue les onze jours du protocole client pour trois comptes et affiche ce que le
moteur produit vraiment. Aucun telephone, aucun compte GeeLark, aucun cout.

    python outils/demonstration_comportement.py

Ce que la sortie doit montrer :

- des minutes quotidiennes toujours dans 15 a 25, et jamais deux fois proches
  dans une fenetre de trois jours ;
- un decoupage en deux a quatre sessions par jour, de durees inegales ;
- trois comptes qui ne font pas la meme chose le meme jour, alors qu'ils
  partagent le meme fichier de regles.
"""

from __future__ import annotations

from datetime import date, timedelta

from pydantic import TypeAdapter

from insta_sender.comportement.aleatoire import Aleatoire, graine_compte, graine_session
from insta_sender.comportement.contraintes import ContrainteEcartMin, tirer_sous_contrainte
from insta_sender.comportement.distributions import Dirichlet, Loi

ADAPTATEUR = TypeAdapter(Loi)

# Extraits du fichier de regles, section distributions.
MINUTES_PAR_JOUR = ADAPTATEUR.validate_python(
    {
        "type": "normale_tronquee",
        "moyenne": 19.5,
        "ecart_type": 3.2,
        "min": 15,
        "max": 25,
    }
)
NB_SESSIONS_JOUR = ADAPTATEUR.validate_python(
    {"type": "categorielle", "valeurs": {2: 0.15, 3: 0.60, 4: 0.25}}
)
FOLLOWS_PAR_JOUR = ADAPTATEUR.validate_python(
    {"type": "categorielle", "valeurs": {1: 0.35, 2: 0.40, 3: 0.25}}
)
REPARTITION = Dirichlet(concentration=2.4)

# Fenetre ramenee de 4 a 3 jours apres mesure : a 4 jours la contrainte etait
# relachee dans 25 % des cas, faute de place dans une plage de 10 minutes.
CONTRAINTE_MINUTES = ContrainteEcartMin(cle="minutes_par_jour", fenetre_jours=3, ecart_min=2.0)

# Plancher par session, en minutes. Sans lui, 14.7 % des sessions tombaient sous
# 3 minutes et la plus courte faisait 21 secondes.
DUREE_MINIMALE_SESSION = 3.0

PREMIER_JOUR_ENGAGEMENT = 3
DERNIER_JOUR = 11


def derouler_compte(identifiant: str, debut: date) -> None:
    """Affiche les onze jours de protocole d'un compte."""
    graine = graine_compte(identifiant)
    print(f"\n=== {identifiant}  (graine {graine}) ===")
    print(f"{'jour':>4} {'date':>12} {'min':>6} {'sessions':>28} {'follows':>8}")

    historique_minutes: list[float] = []

    for jour in range(1, DERNIER_JOUR + 1):
        jour_calendaire = debut + timedelta(days=jour)
        alea_jour = Aleatoire(graine_session(graine, jour_calendaire.isoformat(), 0))

        resultat = tirer_sous_contrainte(
            MINUTES_PAR_JOUR,
            alea_jour.derive("minutes"),
            CONTRAINTE_MINUTES,
            historique_minutes,
        )
        historique_minutes.append(resultat.valeur)

        nombre = NB_SESSIONS_JOUR.tirer_entier(alea_jour.derive("plan"))
        parts = REPARTITION.tirer_parts(
            alea_jour.derive("plan"),
            nombre,
            part_minimale=DUREE_MINIMALE_SESSION / resultat.valeur,
        )
        durees = [resultat.valeur * part for part in parts]

        if jour >= PREMIER_JOUR_ENGAGEMENT:
            follows = str(FOLLOWS_PAR_JOUR.tirer_entier(alea_jour.derive("engagement")))
        else:
            follows = "-"  # capacite non debloquee avant le jour 3

        detail = " + ".join(f"{duree:4.1f}" for duree in durees)
        marque = "  (contrainte relachee)" if resultat.contrainte_relachee else ""
        print(
            f"{jour:>4} {jour_calendaire.isoformat():>12} {resultat.valeur:6.1f}"
            f" {detail:>28} {follows:>8}{marque}"
        )

    verifier_non_repetition(historique_minutes)


def verifier_non_repetition(minutes: list[float]) -> None:
    """Controle a posteriori que la contrainte du client est tenue."""
    violations = [
        (index, index - decalage)
        for index in range(len(minutes))
        for decalage in range(1, min(4, index + 1))
        if abs(minutes[index] - minutes[index - decalage]) < 2.0
    ]
    if violations:
        print(f"  ATTENTION : {len(violations)} rapprochements sous 2 minutes")
    else:
        print("  OK : aucune duree a moins de 2 minutes d'une des 3 precedentes")


def comparer_les_comptes(identifiants: list[str], debut: date) -> None:
    """Montre que trois comptes du meme fichier de regles divergent."""
    print("\n=== decorrelation entre comptes, minutes du jour 1 ===")
    for identifiant in identifiants:
        graine = graine_compte(identifiant)
        alea = Aleatoire(graine_session(graine, (debut + timedelta(days=1)).isoformat(), 0))
        valeur = MINUTES_PAR_JOUR.tirer(alea.derive("minutes"))
        print(f"  {identifiant:>12} : {valeur:5.1f} minutes")


def principal() -> None:
    """Point d'entree de la demonstration."""
    debut = date(2026, 9, 12)
    identifiants = ["compte_us_001", "compte_us_002", "compte_us_003"]
    for identifiant in identifiants:
        derouler_compte(identifiant, debut)
    comparer_les_comptes(identifiants, debut)


if __name__ == "__main__":
    principal()
