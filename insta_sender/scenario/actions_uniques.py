"""Les actions uniques du programme : lesquelles sont dues, et ou elles tombent.

Le programme du client date des gestes qui n'arrivent qu'une fois dans la vie d'un
compte : le pseudo et le nom d'utilisateur au jour 1, le passage en compte
professionnel au jour 2, la bio au jour 6 (`regles/warmup_client.yaml`). Decide avec
Baptiste le 2026-11-30 :

- `enregistrer_compte` (jour 0) est fait hors de l'outil : un compte du depot existe
  deja. Il est note fait a la creation de l'etat (`hors_outil`), jamais emis ;
- une action due tombe au hasard parmi les sessions du jour, jamais au tout debut ni a
  la toute fin d'une session : au moins `consommation_avant_min` de consommation avant
  elle, au moins `consommation_apres_min` apres ;
- ratee, elle reste due : elle est retentee le lendemain, et le ratage est journalise.

Une action est due si son jour est passe ou est aujourd'hui, et qu'elle n'est pas faite.
Tout est tire ici, avant l'execution, depuis l'aleatoire du jour : la meme journee
preparee deux fois place les memes actions aux memes minutes.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass

from insta_sender.comportement.aleatoire import Aleatoire
from insta_sender.scenario.plan_journee import JourPlanifie
from insta_sender.scenario.programme import JourEffectif
from insta_sender.scenario.schema import ReglesWarmup, resoudre_loi


@dataclass(frozen=True)
class ActionUniquePrevue:
    """Une action unique placee dans une session du jour."""

    action: str
    session: int
    minute_visee: float
    """Minute du jour a partir de laquelle elle peut partir, comme une publication."""
    avant_min: float
    """Consommation exigee avant elle, depuis le debut de la session ou l'element d'avant."""
    apres_min: float
    """Consommation garantie apres elle : la session s'allonge s'il le faut."""
    duree_s: float


def faites_d_office(regles: ReglesWarmup) -> list[str]:
    """Ce qu'un compte neuf a deja fait : les actions faites hors de l'outil."""
    return list(regles.actions_uniques.hors_outil) if regles.actions_uniques else []


def faites_avant(
    regles: ReglesWarmup, resolus: Mapping[int, JourEffectif], numero: int
) -> list[str]:
    """Pour un compte enregistre avant le 2026-11-30, qui n'a pas de liste des faites.

    Ce qui etait du avant le jour `numero` est repute fait, a la main : un compte deja
    au jour 37, comme avacamroll7, ne doit jamais se voir redonner un pseudo.
    """
    faites = faites_d_office(regles)
    for jour in sorted(resolus.values(), key=lambda j: j.jour):
        if jour.jour < numero:
            faites += [a for a in jour.actions_uniques if a not in faites]
    return faites


def dues(
    regles: ReglesWarmup,
    resolus: Mapping[int, JourEffectif],
    numero: int,
    faites: Collection[str],
) -> list[str]:
    """Les actions uniques a emettre le jour `numero`, dans l'ordre du programme.

    Rien sans section `actions_uniques` ; jamais une action faite hors de l'outil.
    """
    if regles.actions_uniques is None:
        return []
    hors_outil = set(regles.actions_uniques.hors_outil)
    resultat: list[str] = []
    for jour in sorted(resolus.values(), key=lambda j: j.jour):
        if jour.jour > numero:
            break
        for action in jour.actions_uniques:
            if action not in faites and action not in hors_outil and action not in resultat:
                resultat.append(action)
    return resultat


def placer_actions_uniques(
    regles: ReglesWarmup,
    plan: JourPlanifie,
    actions: Sequence[str],
    alea: Aleatoire,
) -> tuple[ActionUniquePrevue, ...]:
    """Place chaque action due dans une session tiree au hasard, loin de ses bords.

    La session est tiree uniformement parmi celles ou l'action tient, avant et apres
    compris ; si aucune ne la tient, la plus longue la recoit, au plus tot, et le
    moteur l'allonge pour garantir la consommation d'apres. Dans sa session, la minute
    est tiree uniformement dans l'intervalle ou elle tient.
    """
    section = regles.actions_uniques
    if section is None or not actions or not plan.sessions:
        return ()
    placees: list[ActionUniquePrevue] = []
    for action in actions:
        alea_action = alea.derive(action)
        duree_s = resoudre_loi(regles, section.duree_s[action]).tirer(alea_action)
        avant = resoudre_loi(regles, section.consommation_avant_min).tirer(alea_action)
        apres = resoudre_loi(regles, section.consommation_apres_min).tirer(alea_action)
        besoin = avant + duree_s / 60.0 + apres
        tiennent = [s for s in plan.sessions if s.duree_minutes >= besoin]
        if tiennent:
            session = alea_action.choisir(tiennent)
            plus_tot = session.debut_minutes + avant
            plus_tard = session.fin_minutes - apres - duree_s / 60.0
            minute = alea_action.uniforme(plus_tot, plus_tard)
        else:
            session = max(plan.sessions, key=lambda s: s.duree_minutes)
            minute = session.debut_minutes + avant
        placees.append(ActionUniquePrevue(action, session.index, minute, avant, apres, duree_s))
    return tuple(placees)
