"""Capacites et couts de reference de chaque plateforme, sources par les fiches.

Ces valeurs servent au rejeu, aux tests et aux simulations de cout. Un adaptateur
reel lit les siennes sur l'appareil quand il le peut (taille de la capture,
disponibilite du canal temps reel) et part d'ici pour le reste. Toute valeur
marquee [a sonder] est une attente, pas une mesure.

Sources : `plateforme_iremotech.md` sections 2 a 4, `plateforme_aliremote.md`
sections 2 a 4, `sonde_aliremote.md` sections 1 a 3, et l'OpenAPI d'ALI Remote
v1 fournie par Baptiste le 2026-11-09.
"""

from __future__ import annotations

from insta_sender.transport.capacites import Artefact, CapacitesAppareil
from insta_sender.transport.consommation import Debit, ModeleCout, Poste

CAPACITES_IREMOTECH = CapacitesAppareil(
    # [a sonder] : l'editeur ne publie ni le modele ni la taille de la capture.
    largeur=886,
    hauteur=1920,
    chemin_max_points=200,
    pointeur_hz=120,
    # [a sonder] : flux pousse au changement d'ecran, cadence non publiee.
    flux_ips=2.0,
    appui_tap_reglable=True,
    appui_tap_ms=(20, 500),
    # [a sonder] : au-dela de 500 ms iOS lit un appui long ; plafond non publie.
    appui_long_ms=(500, 5_000),
    defilement=True,
    # [a sonder] : longueur maximale de l'action `text` non publiee.
    texte_max=1_000,
    applications=frozenset(
        {"instagram", "reglages", "photos", "notes", "telephone", "messages", "telegram"}
    ),
)
"""iRemotech : chemin `path` de 200 points, canal `control` a 120 messages/s."""

MODELE_COUT_IREMOTECH = ModeleCout(
    debits={
        Poste.ACTION: Debit("actions", 1),
        # Les captures et les trames du flux tombent sur le meme compteur
        # `snapshots` de GET /usage [a sonder].
        Poste.CAPTURE: Debit("trames", 1),
        Poste.TRAME: Debit("trames", 1),
        Poste.MEGAOCTET_ENVOYE: Debit("megaoctets", 1),
    },
    inclus_par_appareil={"actions": 500, "trames": 72_000, "megaoctets": 100},
    prix_depassement={"actions": 0.10 / 1_000, "trames": None, "megaoctets": None},
)
"""500 actions, 72 000 trames et 100 Mo par iPhone et par jour ; 0,10 $ les 1 000 actions."""

CAPACITES_ALIREMOTE = CapacitesAppareil(
    # Mesure de la sonde du 2026-11-09 : definition native de l'iPhone SE.
    largeur=750,
    hauteur=1334,
    # Pas de `path` : `swipe`, `drag` et `swipe_direction` marchent en 8 pas et
    # 0,33 s, rythme non reglable.
    chemin_max_points=0,
    duree_balayage_fixe_ms=330,
    # Le canal `control` d'une session live (POST /devices/{id}/live) accepte des
    # trames `mouse` bouton tenu, mais sa cadence n'est pas publiee et certains
    # telephones repondent `live_unavailable` : 0 tant que l'adaptateur ne l'a pas
    # ouvert sur l'appareil [a sonder].
    pointeur_hz=0,
    flux_ips=2.0,
    # `tap` ne prend que x et y ; `long_press` de 0 a 10 000 ms.
    appui_tap_reglable=False,
    appui_long_ms=(0, 10_000),
    defilement=True,
    texte_max=4_096,
    # `app_launch` vers `instagram://` est la seule ouverture documentee.
    applications=frozenset({"instagram"}),
    # `app_close` : le selecteur d'apps et un lancer de la carte, au pointeur, sans
    # l'application d'aide ; il ferme l'application au premier plan.
    fermeture_application=True,
    variation_serveur=True,
    artefacts=(
        # Disque gris d'environ 38 px, visible juste apres un geste, masque au repos.
        Artefact("curseur", largeur=40, hauteur=40, permanent=False),
        # Bouton flottant d'AssistiveTouch vers (685, 355), taille estimee.
        Artefact("assistive_touch", largeur=120, hauteur=120, x=625, y=295),
    ),
    # `open_url` et `app_launch` passent par l'application d'aide « ALI Remote »,
    # qu'Instagram voit comme application source.
    signaux_a_eviter=frozenset({"ouverture_par_application_tierce"}),
)
"""ALI Remote V2 : REST seul pour les gestes, marche fixe, application d'aide."""

MODELE_COUT_ALIREMOTE = ModeleCout(
    debits={
        Poste.REQUETE: Debit("credits", 1),
        Poste.ACTION: Debit("credits", 2),
        Poste.CAPTURE: Debit("credits", 10),
        Poste.ENVOI: Debit("credits", 50),
        Poste.MINUTE_FLUX: Debit("credits", 20),
    },
    inclus_par_appareil={"credits": 6_000},
    inclus_par_agence={"credits": 2_500},
    prix_depassement={"credits": 27 / 60_000},
)
"""6 000 credits par telephone plus 2 500 par agence ; 27 $ les 60 000 au-dela."""
