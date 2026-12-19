"""Choisir la source d'une publication, et la preparer pour le compte.

Une source est eligible pour un compte, un type et un jour si :

- le compte ne l'a jamais recue, tous types confondus ;
- aucun autre compte du meme modele ne l'a recue a moins de l'ecart minimal,
  un jour par defaut : jamais la meme source le meme jour ;
- sa legende n'a jamais ete publiee par ce compte, ni le meme jour par un autre
  compte du meme modele. Deux sources peuvent partager une legende, la regle
  porte sur le texte.

La premiere source d'un type est tiree parmi les eligibles, avec l'aleatoire du
compte et du jour. Ensuite le compte prend de preference la source qui suit, dans
la bibliotheque, la derniere qu'il a recue, et ne retire au hasard que si elle
n'est pas eligible : voir `_suivante`, qui explique pourquoi. Une bibliotheque
epuisee rend None ; la publication est alors journalisee sans source, jamais
rattrapee le lendemain.

Une source que la moulinette refuse (fichier abime, format refuse) est rendue au
registre et la suivante est essayee : un fichier casse n'arrete pas la journee d'un
telephone (2026-12-19).

Le choix et la reservation se font dans une transaction du registre, que les autres
organisateurs attendent ; la transformation, qui peut durer des minutes, se fait apres.
"""

from __future__ import annotations

from datetime import date
from typing import Any, Protocol

from insta_sender.comportement.aleatoire import Aleatoire, graine_compte, graine_session
from insta_sender.configuration.journalisation import journal
from insta_sender.contenu.bibliotheque import Bibliotheque, Source
from insta_sender.contenu.moulinette import (
    ErreurMoulinette,
    MediaPret,
    Moulinette,
    tirer_parametres,
)
from insta_sender.contenu.publicateur import ResultatPublication
from insta_sender.contenu.registre import EntreeRegistre, RegistreDerivation, ReleveStats
from insta_sender.scenario.schema import SourcesPublication, TypePublication

_journal = journal("contenu.source")

ESSAIS_MAX = 3
"""Sources essayees pour une publication. Au-dela, la panne ne vient plus d'un fichier
(ffmpeg absent, disque plein) : inutile d'y passer toute la bibliotheque."""


class SourceContenu(Protocol):
    """Ce que le deroulement d'une journee attend pour obtenir un media a publier."""

    def proposer(
        self, compte: str, modele: str, type_attendu: TypePublication, jour: date
    ) -> MediaPret | None:
        """Une source eligible, transformee par la moulinette, ou None si aucune ne l'est."""
        ...

    def marquer_publie(self, media: MediaPret, resultat: ResultatPublication) -> None:
        """Enregistre le resultat de la publication du media."""
        ...

    def liberer(self, media: MediaPret) -> None:
        """Rend la source d'une publication qui n'a jamais eu lieu."""
        ...

    def noter_releve(self, source: str, compte: str, releve: ReleveStats) -> None:
        """Enregistre les chiffres lus d'une publication, pour la remontee d'information."""
        ...


class SourceBibliotheque:
    """Tire les sources dans une bibliotheque, sous le controle du registre.

    L'ecart entre comptes vient de `regles.publication.sources`, jamais d'un
    parametre a part : une surcharge de profil est donc toujours prise en compte.
    """

    def __init__(
        self,
        bibliotheque: Bibliotheque,
        registre: RegistreDerivation,
        moulinette: Moulinette,
        sources: SourcesPublication,
    ) -> None:
        self.bibliotheque = bibliotheque
        self.registre = registre
        self.moulinette = moulinette
        self.ecart_min_jours = sources.ecart_min_jours_entre_comptes_du_modele

    def eligibles(
        self, compte: str, modele: str, type_attendu: TypePublication, jour: date
    ) -> list[Source]:
        """Les sources que ce compte peut publier ce jour-la, par ordre de bibliotheque."""
        entrees = self.registre.entrees()
        du_compte = {e.source for e in entrees if e.compte == compte}
        trop_proches = {
            e.source
            for e in entrees
            if e.compte != compte and abs((jour - e.date).days) < self.ecart_min_jours
        }
        legendes_du_compte = {self._legende(e.source) for e in entrees if e.compte == compte}
        legendes_du_jour = {
            self._legende(e.source)
            for e in entrees
            if e.compte != compte and e.modele == modele and e.date == jour
        }
        legendes_prises = (legendes_du_compte | legendes_du_jour) - {None}
        return [
            source
            for source in self.bibliotheque.sources(modele, type_attendu)
            if source.identifiant not in du_compte
            and source.identifiant not in trop_proches
            and source.legende not in legendes_prises
        ]

    def proposer(
        self, compte: str, modele: str, type_attendu: TypePublication, jour: date
    ) -> MediaPret | None:
        """Reserve une source eligible, puis la passe a la moulinette, hors du verrou."""
        refusees: list[str] = []
        for _ in range(ESSAIS_MAX):
            reservee = self._reserver(compte, modele, type_attendu, jour, refusees)
            if reservee is None:
                return None
            source, parametres = reservee
            try:
                fichiers = self.moulinette.transformer(source, parametres)
            except ErreurMoulinette as erreur:
                self.registre.liberer(source.identifiant, compte)
                _journal.warning(
                    "contenu.source_refusee",
                    compte=compte,
                    source=source.identifiant,
                    erreur=str(erreur),
                )
                refusees.append(source.identifiant)
                continue
            return MediaPret(source, compte, parametres, fichiers)
        return None

    def _reserver(
        self,
        compte: str,
        modele: str,
        type_attendu: TypePublication,
        jour: date,
        refusees: list[str],
    ) -> tuple[Source, dict[str, Any]] | None:
        """Choisit une source et la reserve, d'un seul tenant pour tous les organisateurs.

        Lire les eligibles hors de la transaction laisserait deux organisateurs choisir
        la meme source le meme jour. None si aucune n'est eligible.
        """
        with self.registre.transaction():
            eligibles = [
                source
                for source in self.eligibles(compte, modele, type_attendu, jour)
                if source.identifiant not in refusees
            ]
            if not eligibles:
                return None
            # La rotation reprend apres la source refusee. Un nouveau tirage au hasard
            # la casserait : avec deux posts abimes, neuf comptes perdaient quatre posts.
            precedentes = refusees or [
                e.source
                for e in self.registre.entrees()
                if e.compte == compte and e.type is type_attendu
            ]
            precedente = precedentes[-1] if precedentes else None
            source = self._suivante(precedente, modele, type_attendu, eligibles)
            if source is None:
                alea = Aleatoire(graine_session(graine_compte(compte), jour.isoformat(), 0))
                source = alea.derive(f"source:{type_attendu.value}").choisir(eligibles)
            parametres = tirer_parametres(compte, source)
            self.registre.reserver(
                EntreeRegistre(
                    source=source.identifiant,
                    modele=source.modele,
                    compte=compte,
                    type=source.type,
                    date=jour,
                    parametres=parametres,
                )
            )
            return source, parametres

    def marquer_publie(self, media: MediaPret, resultat: ResultatPublication) -> None:
        """Conclut la variante reservee avec le resultat de la publication."""
        self.registre.conclure(media.source.identifiant, media.compte, resultat)

    def liberer(self, media: MediaPret) -> None:
        """Retire la variante reservee : la source redevient eligible."""
        self.registre.liberer(media.source.identifiant, media.compte)

    def noter_releve(self, source: str, compte: str, releve: ReleveStats) -> None:
        """Ajoute le releve a la variante publiee."""
        self.registre.noter_releve(source, compte, releve)

    def _suivante(
        self,
        precedente: str | None,
        modele: str,
        type_attendu: TypePublication,
        eligibles: list[Source],
    ) -> Source | None:
        """La source qui suit `precedente` dans la bibliotheque, la derniere recue d'ordinaire.

        Un tirage glouton au hasard affame des comptes : neuf comptes lances le meme
        jour sur neuf sources par type en laissaient plusieurs sans source vers la
        fin du warmup, et il fallait treize sources pour tenir. En tournant a partir
        d'un depart tire au hasard, des comptes lances le meme jour, qui partent de
        sources forcement differentes, ne se rencontrent plus jamais : c'est un carre
        latin. None au premier appel, ou si la suivante n'est pas eligible.
        """
        ordre = [s.identifiant for s in self.bibliotheque.sources(modele, type_attendu)]
        if precedente not in ordre:
            return None
        suivante = ordre[(ordre.index(precedente) + 1) % len(ordre)]
        return next((s for s in eligibles if s.identifiant == suivante), None)

    def _legende(self, identifiant: str) -> str | None:
        try:
            return self.bibliotheque.source(identifiant).legende
        except KeyError:
            return None
