# Contribuer

Comment travailler sur ce dépôt : l'environnement, les commandes, la façon d'écrire un test et le
style attendu. Pour Baptiste aujourd'hui, et pour qui reprendrait le code demain.

Les sections encadrées par `AUTO-GENERATED` sont produites par `uv run python outils/maj_doc.py`
depuis le code ; ne les éditez pas à la main.

---

## 1. Environnement

- **Python 3.12 ou plus**, et **uv**, qui gère l'environnement, le verrou et la version de Python.
- `uv sync` installe tout ce qu'il faut pour travailler, `adbutils` compris : il embarque son
  propre binaire `adb`, donc rien à mettre dans le PATH. Depuis le 2026-10-02 il est une dépendance
  principale, parce qu'`insta telephone` ne fait rien sans lui et qu'un `uv sync` nu le retirait
  tant qu'il vivait dans un extra. `uv sync --extra appareil` ajoute `uiautomator2`, qui ne servira
  qu'à l'injection de gestes, en V2.
- Le développement se fait sous Windows, en PowerShell ou en Git Bash. Rien ne dépend de Windows
  sauf la lecture de l'état d'un processus dans `persistance/baux.py`, qui a aussi sa branche Linux.
- Aucun secret dans le dépôt : le jeton GeeLark vit dans le `.env` de la racine, que git ignore, comme
  `donnees/`. La mise en route d'un téléphone est dans `exploitation.md`, section 1.

## 2. Commandes de travail

| Commande | Rôle |
|---|---|
| `uv run pytest` | toute la suite, variabilité comprise, qui est lente |
| `uv run pytest --ignore=tests/test_variabilite.py` | la boucle rapide, pendant le travail |
| `uv run ruff format .` | le formatage, lignes de 96 caractères |
| `uv run ruff check .` | le lint |
| `uv run mypy` | les types : strict partout, assoupli pour `transport`, `perception` et `interface` |
| `uv run python outils/maj_schema.py --verifier` | le schéma JSON du fichier de règles suit-il le code |
| `uv run python outils/maj_doc.py --verifier` | les sections générées de la doc suivent-elles le code |

Les scripts de `outils/` :

<!-- AUTO-GENERATED:outils -->
| Script | Lancer | Role |
|---|---|---|
| `demonstration_journee.py` | `uv run python outils/demonstration_journee.py` | Demonstrateur : ce qu'un compte fait reellement, jour par jour et session par session. |
| `maj_doc.py` | `uv run python outils/maj_doc.py` | Regenere les sections generees de la documentation depuis le code. |
| `maj_schema.py` | `uv run python outils/maj_schema.py` | Regenere regles/schema_regles.json depuis le schema pydantic du projet. |
| `mesure_variabilite.py` | `uv run python outils/mesure_variabilite.py` | Mesure : chaque compte se distingue-t-il des autres, et ses journees se suivent-elles ? |
| `sonde_appareil.sh` | `bash outils/sonde_appareil.sh <ip:port>` | Diagnostic d'un telephone cloud GeeLark (ou de tout appareil Android joignable en ADB) avant de decider de l'architecture d'injection de gestes. |
<!-- /AUTO-GENERATED:outils -->

## 3. Écrire un test

- **Où** : `tests/test_<module>.py`, un fichier par module ou par sujet. `tests/conftest.py` charge le
  fichier de règles une fois pour toute la session.
- **Le nom dit la propriété**, en phrase française : `test_un_blocage_de_deux_heures_ne_se_retente_jamais`.
  La docstring dit pourquoi la propriété compte, souvent avec la date et l'incident qui l'ont motivée.
- **Aucun réseau, aucun téléphone, aucun sommeil réel.** Le client GeeLark se teste avec
  `httpx.MockTransport`, qui rejoue les formes de la documentation officielle ; l'appareil, avec les faux
  de `tests/test_appareil_geelark.py` ; le temps, avec une horloge injectée que le sommeil fait avancer.
- **Jamais `random` ni `np.random`.** Tout l'aléatoire passe par `Aleatoire`, injecté :
  `tests/test_architecture.py` fait échouer la suite sinon.
- **Une dette connue s'épingle, elle ne rougit pas.** Quand un défaut est connu et sa correction
  remise à plus tard, le test fixe la liste exacte des cas : elle doit maigrir, jamais grossir. Voir
  `tests/test_ecrans.py`.
- **Un test qui garde un défaut doit rougir quand on le réintroduit.** C'est ainsi qu'ont été vérifiés,
  le 2026-10-02, les dix tests de la revue de la phase 1 : chaque défaut remis en place, un test rouge,
  le fichier restauré.

## 4. Style

- **Identifiants en français sans accents, documentation avec accents.** Les constantes de protocole
  gardent leur nom anglais, `ABS_MT_SLOT`.
- **Une docstring sur chaque module, chaque classe et chaque fonction publique**, qui dit pourquoi plus
  que quoi. `tests/test_architecture.py` les exige.
- **Une interface est un `Protocol`**, documenté ; ses implémentations portent le nom de ce qu'elles
  font : `ConnexionGeelark`, `ConnexionMaison`.
- **Une erreur nomme ce qui a échoué** : le chemin d'API, le téléphone, le champ. Côté ligne de
  commande, elle sort avec un code stable, jamais en texte libre seul.
- **Un secret ne passe jamais** en argument, dans un journal, dans un message d'erreur ni dans un `repr`.
- **La documentation date ce qu'elle affirme** : « Révisé le 2026-10-02 », jamais « récemment ».
  Pas de tiret cadratin. Une décision qui change se reporte dans `decisions.md`.
- **`documentation/reponde_client.md` ne se modifie jamais** : c'est la parole du client.

## 5. Avant de commiter

Baptiste commite lui-même ; il n'y a pas de demande de fusion. Avant chaque commit :

- [ ] `uv run ruff format .` puis `uv run ruff check .`
- [ ] `uv run mypy`
- [ ] `uv run pytest`
- [ ] `uv run python outils/maj_schema.py --verifier`
- [ ] `uv run python outils/maj_doc.py --verifier`
- [ ] `decisions.md` à jour si une décision a changé, et la doc concernée datée
- [ ] aucun `.env`, aucun `donnees/`, aucun secret dans le diff
