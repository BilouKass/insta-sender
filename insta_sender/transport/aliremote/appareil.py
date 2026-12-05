"""`PlateformeAli` et `AppareilAli` : le contrat `Appareil` sur l'API ALI Remote v1.

Une session se declare (`POST control-session`, sous une etiquette lisible par
l'equipe) et se relache a `fermer`, avec le flux et le canal live s'ils sont
ouverts. Une personne qui prend la main fait repondre `device_in_use` a l'appel
suivant : l'adaptateur leve `ControleRepris`, et l'executeur s'arrete.

**Le plafond de session.** Le plafond d'ALI est par cle (35 000 credits par
telephone atteint) et le forfait inclus est celui de toute l'agence : un test qui
boucle mangerait le forfait des assistantes. `plafond_credits` refuse donc toute
operation dont le cout, ajoute a l'estimation locale de la session, le
depasserait, avant de l'envoyer. `consommation()` lit, elle, les vrais credits
du telephone dans `GET /usage`, qui est gratuit.
"""

from __future__ import annotations

import mimetypes
import time
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Any

import httpx
import structlog

from insta_sender.transport.aliremote.client import ClientAli, reponse_lisible
from insta_sender.transport.aliremote.flux import FabriqueWS, FluxAli, connexion_websockets
from insta_sender.transport.aliremote.instagram import SuiviInstagram
from insta_sender.transport.aliremote.live import CADENCE_LIVE_HZ, CanalLiveAli
from insta_sender.transport.aliremote.traduction import accuse_depuis, vers_action
from insta_sender.transport.capacites import CapacitesAppareil
from insta_sender.transport.consommation import (
    Consommation,
    ConsommationAgence,
    Debit,
    ModeleCout,
    Poste,
)
from insta_sender.transport.erreurs import (
    AppareilSansReponse,
    ErreurPlateforme,
    ForfaitEpuise,
    LimiteDebit,
    PlateformeInjoignable,
)
from insta_sender.transport.modeles import (
    Accuse,
    Capture,
    Controle,
    DescriptionAppareil,
    EtatAppareil,
    MediaEnvoye,
    MediaSurAppareil,
    Primitive,
)
from insta_sender.transport.profils import CAPACITES_ALIREMOTE, MODELE_COUT_ALIREMOTE

_journal = structlog.get_logger(sous_systeme="transport.aliremote")

CONTROLES = {
    "free": Controle.LIBRE,
    "person": Controle.PERSONNE,
    "automation": Controle.AUTOMATE,
}
LIVE_ABSENT = {"live_unavailable", "limit_reached"}

DELAIS_LIBERATION_S = (2.0, 5.0, 10.0)
"""Les attentes entre deux tentatives de rendre le telephone, quand le reseau manque."""
"""Les refus d'une session live qui font retomber sur le pilote REST, sans erreur."""


class AppareilAli:
    """Un iPhone du parc ALI, vu a travers le contrat `Appareil`."""

    def __init__(
        self,
        client: ClientAli,
        identifiant: str,
        *,
        capacites: CapacitesAppareil = CAPACITES_ALIREMOTE,
        modele_cout: ModeleCout = MODELE_COUT_ALIREMOTE,
        plafond_credits: float | None = None,
        temps_reel: bool = False,
        fabrique_ws: FabriqueWS = connexion_websockets,
        horloge: Callable[[], float] = time.monotonic,
        ips_flux: int = 2,
    ) -> None:
        self._client = client
        self.modele_cout = modele_cout
        self.plafond_credits = plafond_credits
        self.temps_reel = temps_reel
        self._fabrique_ws = fabrique_ws
        self._horloge = horloge
        self.ips_flux = ips_flux
        """Images par seconde du flux, 1 a 5 ; la minute coute le meme prix a 2 ou a 5."""
        self.estimation = Consommation()
        """Ce que cette instance a depense selon nos propres comptes."""
        description = self._appeler(Poste.REQUETE, "GET", f"/devices/{identifiant}").json()
        self._identifiant = str(description["public_id"])
        ecran = description.get("screen") or {}
        if ecran.get("width") and ecran.get("height"):
            capacites = replace(
                capacites, largeur=int(ecran["width"]), hauteur=int(ecran["height"])
            )
        self._base = capacites
        self._capacites = capacites
        self._flux: FluxAli | None = None
        self._canal: CanalLiveAli | None = None
        self.etiquette: str | None = None

    @property
    def identifiant(self) -> str:
        """Le `public_id` du telephone, meme s'il a ete designe par son autocollant."""
        return self._identifiant

    @property
    def capacites(self) -> CapacitesAppareil:
        """Le profil ALI a la taille de capture de ce telephone, canal live compris."""
        return self._capacites

    # -- comptes et plafond ----------------------------------------------------

    def _debiter(self, poste: Poste, quantite: float = 1.0) -> None:
        self.estimation.ajouter(self.modele_cout.charge(poste, quantite))

    def _garder(self, poste: Poste, quantite: float = 1.0) -> None:
        if self.plafond_credits is None:
            return
        deja = sum(self.estimation.compteurs.values())
        cout = sum(self.modele_cout.charge(poste, quantite).values())
        if deja + cout > self.plafond_credits:
            raise ForfaitEpuise(
                f"plafond de session de {self.plafond_credits:g} credits : {deja:g} deja "
                f"depenses, {cout:g} de plus refuses ; rien n'a ete envoye"
            )

    def _appeler(
        self, poste: Poste, methode: str, chemin: str, **options: Any
    ) -> httpx.Response:
        self._garder(poste)
        reponse = self._client.requete(methode, chemin, **options)
        self._debiter(poste)
        return reponse

    # -- le contrat ------------------------------------------------------------

    def etat(self) -> EtatAppareil:
        """`status`, `casting`, et qui tient le telephone selon `control-session`."""
        description = self._appeler(
            Poste.REQUETE, "GET", f"/devices/{self._identifiant}"
        ).json()
        session = self._appeler(
            Poste.REQUETE, "GET", f"/devices/{self._identifiant}/control-session"
        ).json()
        if session.get("yours"):
            controle = Controle.NOUS
        else:
            controle = CONTROLES.get(str(session.get("held_by")), Controle.AUTOMATE)
        return EtatAppareil(
            en_ligne=description.get("status") == "online",
            diffuse=bool(description.get("casting")),
            controle=controle,
        )

    def ouvrir(self, etiquette: str) -> None:
        """Declare la session sous `etiquette`, puis ouvre le canal live si demande."""
        self._appeler(
            Poste.REQUETE,
            "POST",
            f"/devices/{self._identifiant}/control-session",
            json={"label": etiquette[:64]},
        )
        self.etiquette = etiquette
        if not self.temps_reel:
            return
        canal = CanalLiveAli(
            self._client, self._identifiant, etiquette, self._debiter, self._fabrique_ws
        )
        self._garder(Poste.MINUTE_FLUX)
        try:
            canal.ouvrir()
        except ErreurPlateforme as erreur:
            if erreur.code_plateforme in LIVE_ABSENT:
                return
            raise
        self._canal = canal
        self._capacites = replace(self._base, pointeur_hz=CADENCE_LIVE_HZ)

    def fermer(self) -> None:
        """Ferme flux et canal, relache la session. Ne leve pas : on ferme tout.

        Un echec est journalise, jamais tu : un telephone que l'on croit rendu et
        qui reste tenu chez ALI se voit au prochain `device_in_use`, loin de sa cause.
        """
        if self._flux is not None:
            self._fermer_sans_lever("flux", self._flux.fermer)
        if self._canal is not None:
            self._fermer_sans_lever("canal_live", self._canal.fermer)
            self._canal = None
        self._capacites = self._base
        if self.etiquette is not None:
            self._fermer_sans_lever("session_controle", self._relacher_le_controle)
            self.etiquette = None

    def _relacher_le_controle(self) -> None:
        """`DELETE control-session`, repris apres `DELAIS_LIBERATION_S` si le reseau
        manque : au reveil d'une veille, il revient en quelques secondes (essai du
        2026-11-12, l'unique DELETE parti dans le vide)."""
        chemin = f"/devices/{self._identifiant}/control-session"
        for delai in DELAIS_LIBERATION_S:
            try:
                self._client.requete("DELETE", chemin)
                return
            except PlateformeInjoignable:
                _journal.warning(
                    "aliremote.liberation_reprise", appareil=self._identifiant, dans_s=delai
                )
                self._client.attendre(delai)
        self._client.requete("DELETE", chemin)

    def _fermer_sans_lever(self, quoi: str, fermer: Callable[[], object]) -> None:
        try:
            fermer()
        except Exception:
            _journal.warning(
                "aliremote.liberation_echouee",
                appareil=self._identifiant,
                quoi=quoi,
                etiquette=self.etiquette,
                exc_info=True,
            )

    def capture(self) -> Capture:
        """`GET snapshot`, 10 credits."""
        reponse = self._appeler(Poste.CAPTURE, "GET", f"/devices/{self._identifiant}/snapshot")
        return Capture(
            reponse.content, self._capacites.largeur, self._capacites.hauteur, self._horloge()
        )

    def executer(self, primitive: Primitive) -> Accuse:
        """Verifie, traduit, envoie avec une cle d'idempotence ; 2 credits."""
        self._capacites.verifier(primitive)
        corps = vers_action(primitive)
        reponse = self._appeler(
            Poste.ACTION,
            "POST",
            f"/devices/{self._identifiant}/actions",
            json=corps,
            idempotent=True,
        )
        return accuse_depuis(primitive, reponse)

    def envoyer_media(
        self,
        chemin: Path,
        delai_livraison_s: float = 300.0,
        intervalle_s: float = 5.0,
        grace_echec_s: float = 90.0,
    ) -> MediaEnvoye:
        """Reserve, depose au stockage, termine, puis attend la livraison au telephone.

        Un `failed` n'est pas cru tout de suite : le 2026-11-30, deux envois de suite sont
        revenus `failed` (« we could not confirm the result on the phone yet. We recheck
        the phone automatically »), et ALI dit qu'un envoi en echec a pu arriver. On
        sonde encore `grace_echec_s` ; l'echec ne remonte que s'il dure. L'erreur porte
        la reference, pour que l'appelant puisse retirer un fichier arrive quand meme.
        """
        donnees = chemin.read_bytes()
        type_mime = mimetypes.guess_type(chemin.name)[0] or "application/octet-stream"
        base = f"/devices/{self._identifiant}/media"
        ticket = self._appeler(
            Poste.ENVOI,
            "POST",
            base,
            json={"filename": chemin.name, "mime": type_mime, "size_bytes": len(donnees)},
            idempotent=True,
        ).json()
        reference = str(ticket["asset_id"])
        self._client.deposer(ticket["upload_url"], donnees, type_mime)
        self._appeler(Poste.REQUETE, "POST", f"{base}/{reference}/complete")
        echeance = self._horloge() + delai_livraison_s
        echec_depuis: float | None = None
        while True:
            livraison = self._appeler(Poste.REQUETE, "GET", f"{base}/{reference}").json()
            statut = livraison.get("status")
            if statut == "delivered":
                return MediaEnvoye(reference, chemin.name, len(donnees))
            if statut == "failed":
                if echec_depuis is None:
                    echec_depuis = self._horloge()
                if self._horloge() - echec_depuis >= grace_echec_s:
                    raise ErreurPlateforme(
                        f"livraison de {reference} echouee : {livraison.get('error') or '?'}",
                        code_plateforme=livraison.get("error_code") or "media_failed",
                    )
            else:
                echec_depuis = None
            if self._horloge() >= echeance:
                raise AppareilSansReponse(
                    f"media {reference} non livre en {delai_livraison_s:g} s"
                )
            self._client.attendre(intervalle_s)

    def retirer_media(
        self, reference: str, delai_s: float = 300.0, intervalle_s: float = 5.0
    ) -> None:
        """`DELETE …/media/{asset_id}`, puis attend `removed` ; sans effet si deja parti.

        ALI confirme un retrait en relisant l'album du telephone, jamais sur parole :
        un retrait non confirme revient `delivered` avec une erreur (ou `failed`), et
        le fichier est alors tenu pour present. Le premier retrait sur un telephone
        reste en `removing` tant que personne n'a repondu a la fenetre d'iOS
        « Delete Always » : l'attente finit en `AppareilSansReponse`, que l'appelant
        traite en allant voir l'ecran.
        """
        chemin = f"/devices/{self._identifiant}/media/{reference}"
        try:
            self._appeler(Poste.REQUETE, "DELETE", chemin, idempotent=True)
        except ErreurPlateforme as erreur:
            if erreur.code_plateforme == "not_found":
                return
            raise
        echeance = self._horloge() + delai_s
        while True:
            etat = self._appeler(Poste.REQUETE, "GET", chemin).json()
            statut = etat.get("status")
            if statut == "removed":
                return
            if statut in ("delivered", "failed"):
                raise ErreurPlateforme(
                    f"retrait de {reference} non confirme : {etat.get('error') or statut}",
                    code_plateforme=etat.get("error_code") or "media_removal_unconfirmed",
                )
            if self._horloge() >= echeance:
                raise AppareilSansReponse(
                    f"media {reference} toujours {statut} apres {delai_s:g} s "
                    "(fenetre « Delete Always » d'iOS en attente ?)"
                )
            self._client.attendre(intervalle_s)

    def lister_medias(self) -> list[MediaSurAppareil]:
        """`GET …/media` : ce que nous avons envoye au telephone, page par page."""
        medias: list[MediaSurAppareil] = []
        curseur: str | None = None
        while True:
            params: dict[str, Any] = {"limit": 60}
            if curseur:
                params["cursor"] = curseur
            page = self._appeler(
                Poste.REQUETE, "GET", f"/devices/{self._identifiant}/media", params=params
            ).json()
            for element in page.get("items", []):
                # Releve du 2026-11-30 sur le 1953 : chaque element est
                # `{"asset": {...}, "delivery": {"asset_id", "status", "error", ...}}`,
                # et non une `MediaDelivery` a plat comme le laisse lire la doc.
                livraison = element.get("delivery") or element
                medias.append(
                    MediaSurAppareil(
                        str(livraison["asset_id"]),
                        str(livraison.get("status")),
                        livraison.get("error"),
                    )
                )
            curseur = page.get("next_cursor")
            if not curseur:
                return medias

    def flux(self) -> FluxAli:
        """Le flux d'images ; cree a la premiere demande, ouvert par l'appelant."""
        if self._flux is None:
            self._flux = FluxAli(
                self._client,
                self._identifiant,
                self._capacites.largeur,
                self._capacites.hauteur,
                self._debiter,
                ips=self.ips_flux,
                fabrique_ws=self._fabrique_ws,
                horloge=self._horloge,
            )
        return self._flux

    def pointeur_temps_reel(self) -> CanalLiveAli | None:
        """Le canal live, s'il a ete ouvert avec la session."""
        return self._canal

    def consommation(self) -> Consommation:
        """Les credits reellement depenses aujourd'hui sur ce telephone, selon `GET /usage`."""
        with reponse_lisible("GET /usage"):
            usage = self._client.lire("/usage")
            par_type = (usage.get("devices") or {}).get(self._identifiant) or {}
            credits = sum(
                float(depense.get("credits", 0))
                for depense in par_type.values()
                if isinstance(depense, dict)
            )
            return Consommation({"credits": credits}, usage.get("resets_at"))

    def consommation_agence(self) -> ConsommationAgence:
        """Les credits de toute l'agence aujourd'hui et son forfait inclus (`GET /usage`)."""
        with reponse_lisible("GET /usage"):
            usage = self._client.lire("/usage")
            utilises = usage.get("agency_credits_used")
            if utilises is None:
                utilises = (usage.get("credits") or {}).get("used", 0)
            return ConsommationAgence(
                float(utilises),
                float(usage.get("included_credits") or 0),
                usage.get("resets_at"),
            )


class PlateformeAli:
    """Le parc ALI qu'une cle atteint."""

    nom = "aliremote"

    def __init__(
        self,
        client: ClientAli,
        *,
        plafond_credits: float | None = None,
        temps_reel: bool = False,
        fabrique_ws: FabriqueWS = connexion_websockets,
        ips_flux: int = 2,
    ) -> None:
        self.client = client
        self.plafond_credits = plafond_credits
        self.temps_reel = temps_reel
        self._fabrique_ws = fabrique_ws
        self.ips_flux = ips_flux
        self._modele_cout: ModeleCout | None = None

    @property
    def modele_cout(self) -> ModeleCout:
        """Les prix du compte lus dans `GET /usage` (gratuit), le profil a defaut."""
        if self._modele_cout is not None:
            return self._modele_cout
        try:
            prix = self.client.lire("/usage").get("price") or {}
        except (PlateformeInjoignable, LimiteDebit) as panne:
            # Panne passagere : le profil de reference sert cette fois, sans etre
            # retenu, pour que les vrais prix soient relus au prochain appel. Une
            # cle refusee, elle, remonte : toutes les autres requetes echoueraient.
            _journal.warning(
                "aliremote.tarifs_par_defaut", cause=panne.code, detail=panne.message
            )
            return MODELE_COUT_ALIREMOTE
        self._modele_cout = self._modele_depuis_prix(prix)
        return self._modele_cout

    @staticmethod
    def _modele_depuis_prix(prix: dict[str, Any]) -> ModeleCout:
        noms = {
            Poste.REQUETE: "requests",
            Poste.ACTION: "actions",
            Poste.CAPTURE: "snapshots",
            Poste.ENVOI: "uploads",
            Poste.MINUTE_FLUX: "stream_minutes",
        }
        debits = dict(MODELE_COUT_ALIREMOTE.debits)
        for poste, nom in noms.items():
            if nom in prix:
                debits[poste] = Debit("credits", float(prix[nom]))
        return replace(MODELE_COUT_ALIREMOTE, debits=debits)

    def lister_appareils(self) -> list[DescriptionAppareil]:
        """Tous les telephones de la cle, page par page."""
        appareils: list[DescriptionAppareil] = []
        curseur: str | None = None
        while True:
            params: dict[str, Any] = {"limit": 200}
            if curseur:
                params["cursor"] = curseur
            page = self.client.lire("/devices", params)
            for appareil in page.get("devices", []):
                appareils.append(
                    DescriptionAppareil(
                        identifiant=str(appareil["public_id"]),
                        nom=str(appareil.get("name") or appareil["public_id"]),
                        plateforme=self.nom,
                        etat=EtatAppareil(
                            en_ligne=appareil.get("status") == "online",
                            diffuse=bool(appareil.get("casting")),
                        ),
                        version_ios=appareil.get("ios_version"),
                    )
                )
            curseur = page.get("next_cursor")
            if not curseur:
                return appareils

    def appareil(self, identifiant: str) -> AppareilAli:
        """Le telephone designe par son `public_id` ou son autocollant."""
        return AppareilAli(
            self.client,
            identifiant,
            modele_cout=self.modele_cout,
            plafond_credits=self.plafond_credits,
            temps_reel=self.temps_reel,
            fabrique_ws=self._fabrique_ws,
            ips_flux=self.ips_flux,
        )

    def suivi_instagram(self) -> SuiviInstagram:
        """Les stats des comptes Instagram suivis par ALI, en lecture (gratuites)."""
        return SuiviInstagram(self.client)

    def fermer(self) -> None:
        """Ferme les connexions HTTP du client."""
        self.client.fermer()
