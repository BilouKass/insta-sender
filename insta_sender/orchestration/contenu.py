"""Les medias d'une vraie journee : deposes le matin, donnes a l'executant, retires le soir.

Chantier du 2026-12-01 (phase 2 de la publication). La simulation reserve deja les
sources du jour et les conclut a la cloture (`simulation.parcours`) ; il manquait,
pour un vrai telephone :

- **le depot** : a l'ouverture de la journee, chaque fichier de chaque publication
  reservee part dans la galerie du telephone (50 credits, des minutes). Le journal du
  jour note le fichier en cours de depot *avant* l'envoi, puis sa reference : un arret
  laisse de quoi tout retirer. Un depot rate libere la source ; la publication est
  journalisee sans source, comme une bibliotheque epuisee ;
- **l'executant** : il recoit, par rang, les octets des fichiers deposes (pour les
  reconnaitre dans la galerie) et la legende de la source ;
- **le retrait** : a la cloture, chaque reference deposee est retiree, publiee ou non ;
- **la reprise** : apres un arret, les medias se relisent dans le journal, sans rien
  reserver ni deposer une seconde fois.

Rien n'est depose si la journee ne peut rien publier : `publier` et l'essai a blanc
sont faux, ou le compte n'a pas de modele. Le depot coute, et l'executant refuserait
de toute facon d'ouvrir la creation.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

from insta_sender.configuration.journalisation import journal
from insta_sender.configuration.parametres import Parametres
from insta_sender.contenu.bibliotheque import lire_bibliotheque
from insta_sender.contenu.moulinette import MediaPret, tirer_parametres
from insta_sender.contenu.publicateur import Publicateur, PublicateurExecutant
from insta_sender.contenu.registre import RegistreFichier
from insta_sender.contenu.source import SourceBibliotheque, SourceContenu
from insta_sender.contenu.variantes import MoulinetteLocale
from insta_sender.orchestration.journee import JourneeOuverte
from insta_sender.persistance.journees import JournalJournee, RegistreJournees
from insta_sender.scenario.schema import ReglesWarmup
from insta_sender.session.parcours import ChaineContenu
from insta_sender.transport.erreurs import ErreurPlateforme

_journal = journal("orchestration.contenu")


@dataclass(frozen=True)
class ContenuDuJour:
    """De quoi publier sur un telephone : la source des medias et ce qui conclut.

    Les deux vont ensemble : une source sans publicateur reserverait des medias que
    personne ne marquerait publies (2026-12-05, auparavant deux champs optionnels).
    """

    source: SourceContenu
    publicateur: Publicateur


def contenu_du_jour(parametres: Parametres, regles: ReglesWarmup) -> ContenuDuJour | None:
    """La bibliotheque, son registre et la moulinette, si la journee peut publier.

    Rien sans `INSTA_BIBLIOTHEQUE` ni section `publication` dans les regles, ni sans
    `INSTA_PUBLIER` ou l'essai a blanc : un depot coute 50 credits, et l'executant
    refuserait d'ouvrir la creation.

    Raises:
        OSError, ErreurBibliotheque: la bibliotheque ne se lit pas.
    """
    if parametres.bibliotheque is None or regles.publication is None:
        return None
    if not (parametres.publier or parametres.publication_a_blanc):
        return None
    bibliotheque = lire_bibliotheque(parametres.bibliotheque, regles.publication.types)
    source = SourceBibliotheque(
        bibliotheque,
        RegistreFichier(parametres.dossier_donnees / "registre_derivation.json"),
        MoulinetteLocale(parametres.dossier_donnees / "medias"),
        regles.publication.sources,
    )
    return ContenuDuJour(source, PublicateurExecutant())


class Depositaire(Protocol):
    """Ce qui depose un fichier dans la galerie du telephone, et l'en retire."""

    def deposer_media(self, chemin: Path) -> str:
        """Depose le fichier et attend sa livraison ; rend sa reference."""
        ...

    def retirer_media(self, reference: str) -> None:
        """Retire de la galerie un fichier que nous y avons depose."""
        ...


def deposer_medias(
    journees: RegistreJournees,
    ouverte: JourneeOuverte,
    depositaire: Depositaire,
    contenu: ChaineContenu,
) -> list[str]:
    """Depose les fichiers des publications reservees ; rend les rangs rates.

    Reprend la ou un arret l'a laisse : un fichier deja depose ne repart pas.
    """
    en_cours = ouverte.en_cours
    notes = ouverte.journal.medias
    rates: list[str] = []
    for rang, media in sorted(en_cours.medias.items()):
        entree = notes.setdefault(str(rang), _entree(media))
        if entree.get("echec") or len(entree["references"]) >= len(media.fichiers):
            continue
        try:
            for fichier in media.fichiers[len(entree["references"]) :]:
                entree["en_depot"] = str(fichier)
                journees.enregistrer(ouverte.journal)
                entree["references"].append(depositaire.deposer_media(fichier))
                entree.pop("en_depot", None)
                journees.enregistrer(ouverte.journal)
        except (ErreurPlateforme, OSError) as erreur:
            # La plateforme refuse ou ne livre pas, ou le fichier ne se lit pas.
            entree["echec"] = f"{type(erreur).__name__} : {erreur}"[:300]
            _retirer_entree(entree, depositaire)
            journees.enregistrer(ouverte.journal)
            contenu.source.liberer(en_cours.medias.pop(rang))
            en_cours.sans_source = en_cours.sans_source | {rang}
            rates.append(str(rang))
            _journal.warning(
                "contenu.depot_rate",
                compte=ouverte.journal.compte,
                rang=rang,
                erreur=entree["echec"],
            )
    return rates


def medias_pour_executant(
    ouverte: JourneeOuverte,
) -> tuple[dict[int, tuple[bytes, ...]], dict[int, str]]:
    """Les fichiers deposes et les legendes, par rang, pour l'executant reel."""
    notes = ouverte.journal.medias
    fichiers: dict[int, tuple[bytes, ...]] = {}
    legendes: dict[int, str] = {}
    for rang, media in ouverte.en_cours.medias.items():
        entree = notes.get(str(rang))
        if entree is None or entree.get("echec"):
            continue
        if len(entree["references"]) < len(media.fichiers):
            continue  # pas encore depose en entier : l'executant le chercherait en vain
        fichiers[rang] = tuple(Path(f).read_bytes() for f in media.fichiers)
        if media.source.legende:
            legendes[rang] = media.source.legende
    return fichiers, legendes


def retirer_medias(
    journees: RegistreJournees, ouverte: JourneeOuverte, depositaire: Depositaire
) -> None:
    """Retire de la galerie tout ce que la journee y a depose, publie ou non."""
    retirer_medias_du_journal(journees, ouverte.journal, depositaire)


def retirer_medias_du_journal(
    journees: RegistreJournees, journal: JournalJournee, depositaire: Depositaire
) -> int:
    """Retire ce que ce journal a depose et pas encore retire ; rend le nombre de medias.

    Sert aussi au menage d'une journee passee qu'un arret brutal n'a pas close.
    """
    restants = [e for e in journal.medias.values() if not e.get("retire")]
    for entree in restants:
        _retirer_entree(entree, depositaire)
    journees.enregistrer(journal)
    return len(restants)


def restaurer_medias(ouverte: JourneeOuverte, contenu: ChaineContenu) -> None:
    """Apres un arret : les medias reserves se relisent dans le journal, sans rien tirer."""
    if not isinstance(contenu.source, SourceBibliotheque):
        return
    bibliotheque = contenu.source.bibliotheque
    compte = ouverte.journal.compte
    for cle, entree in ouverte.journal.medias.items():
        rang = int(cle)
        if entree.get("echec"):
            ouverte.en_cours.sans_source = ouverte.en_cours.sans_source | {rang}
            continue
        source = bibliotheque.source(str(entree["source"]))
        ouverte.en_cours.medias[rang] = MediaPret(
            source=source,
            compte=compte,
            parametres=tirer_parametres(compte, source),
            fichiers=tuple(Path(f) for f in entree["fichiers"]),
        )


def _entree(media: MediaPret) -> dict[str, Any]:
    return {
        "source": media.source.identifiant,
        "fichiers": [str(f) for f in media.fichiers],
        "references": [],
        "retire": False,
        "echec": None,
    }


def _retirer_entree(entree: dict[str, Any], depositaire: Depositaire) -> None:
    """Retire chaque reference deposee ; un retrait rate est journalise, pas leve."""
    restantes = []
    for reference in entree["references"]:
        try:
            depositaire.retirer_media(reference)
        except ErreurPlateforme as erreur:
            restantes.append(reference)
            _journal.warning("contenu.retrait_rate", reference=reference, erreur=str(erreur))
    entree["retire"] = not restantes
    if restantes:
        entree["non_retires"] = restantes
    if entree.get("en_depot"):
        # Un depot interrompu peut avoir livre quand meme (2026-11-30) : a signaler.
        _journal.warning("contenu.depot_interrompu", fichier=entree["en_depot"])
