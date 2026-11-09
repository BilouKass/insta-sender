# Percevoir l'interface par l'image : alternatives et comparatif des modèles

Recherche du 2026-10-15, à la demande de Baptiste, après la reconception des documents pour
iRemotech. Question posée : faut-il analyser un flux vidéo en direct, existe-t-il un autre moyen de
vérifier l'interface, et sinon, quel modèle d'analyse d'interface d'application tient plusieurs
appareils en parallèle avec un délai raisonnable. Sources : fiches de modèles sur Hugging Face,
dépôts GitHub, rapports techniques arXiv, documentation des éditeurs, et comparatifs tiers cités en
fin de document. Aucun modèle n'a été exécuté ici : tous les chiffres sont rapportés, et les
estimations propres à notre cas sont marquées **[estimation]**. Tout ce qui dépend de l'iPhone réel
est marqué **[à sonder]** et renvoie à la sonde d'un mois, section 9 de `plateforme_iremotech.md`.

## 1. Réponse courte

**Non, ce n'est pas de l'analyse vidéo.** iRemotech ne livre pas un flux vidéo encodé mais des images
JPEG fixes : une capture à la demande, ou des trames poussées sur un WebSocket **quand l'écran
change**, à débit limité, les trames périmées abandonnées (fiche, section 3). On analyse donc des
images une par une, et seulement aux moments où l'on décide ou l'on vérifie quelque chose. Entre
deux décisions, la seule chose à faire sur le flux est de savoir si l'image a changé, ce qui est une
soustraction de pixels, pas de l'intelligence artificielle.

**Le besoin réel se décompose en trois questions de difficulté croissante**, et un seul modèle ne
doit pas répondre aux trois :

| Question | Fréquence par appareil | Ce qui suffit |
|---|---|---|
| L'écran a-t-il changé ? Suis-je sur l'écran attendu ? Le bouton est-il là, et dans quel état ? | plusieurs fois par seconde en défilement, une fois par action | comparaison de gabarits et de couleurs sur des zones connues, sans modèle |
| Que dit ce texte ? (libellé d'un bouton, compteur, légende, bio) | une fois toutes les quelques actions | lecture de texte (reconnaissance optique de caractères) sur une zone |
| Où suis-je, quand aucun gabarit ne correspond ? Où est l'élément « Follow » sur un écran jamais vu ? | rare : interruption, écran inconnu, nouvelle version d'Instagram | modèle de localisation d'éléments d'interface (vision-langage), ou un service en nuage |

C'est ce découpage, déjà écrit dans `conception/boucle_perception.md`, section 2, qui rend le
problème tenable pour cinquante iPhones sur une seule machine : les deux premiers niveaux tournent
sur processeur en quelques millisecondes à quelques centaines de millisecondes, et seul le troisième
demande un modèle lourd, appelé rarement et partagé par toute la flotte.

## 2. Les autres moyens de vérifier l'interface, et ce qu'ils valent

| Moyen | Disponible sur iRemotech ? | Ce qu'il couvre | Verdict |
|---|---|---|---|
| Arbre d'accessibilité, hiérarchie de vues, journal système | **non**, rien de tout cela n'est exposé (fiche, section 3) | tout, sur Android | écarté par la plateforme |
| Automatisation `account_status` | oui, gratuite, deux fois par compte et par demi-heure | six drapeaux de santé du compte | à prendre, mais ce n'est pas de la perception d'écran |
| Automatisation `list_accounts` | oui, gratuite | les comptes connectés sur l'iPhone | inventaire, pas perception |
| Connaissance de la mise en page | oui : iOS et Instagram ont une mise en page fixe pour un modèle d'iPhone et une version d'application | positions des onglets, des boutons, des zones de texte | **le premier niveau** : un catalogue de zones et de gabarits par version et par taille de capture, vérifié sur l'image avant chaque geste |
| Différence entre deux trames | oui | l'écran a changé, un reel joue ou est figé (fiche, section 3 : plus de trame quand rien ne bouge) | gratuit, à exploiter |
| Vérification hors appareil, par exemple relire le profil visé depuis une autre session Instagram | techniquement oui | le résultat d'une action, après coup | **à écarter** : une seconde identité qui consulte les mêmes cibles les lie entre elles, et cela ne remplace pas la vérification immédiate de la post-condition |
| Frameworks de test par image (Airtest, SikuliX) | oui, ils ne dépendent d'aucune hiérarchie | ce que fait le premier niveau, avec de la comparaison de gabarits | la preuve que l'approche par pixels tient pour une application mobile ; on écrit la nôtre, plus petite, dans `perception/` |

Conclusion : il n'existe pas d'autre perception que l'image, mais l'image n'implique pas un modèle
lourd à chaque pas. Le gros du travail se fait par pixels et par lecture de texte.

## 3. Ordre de grandeur de la charge

Pour dimensionner, avec le protocole client et le fichier de règles actuels :

| Grandeur | Valeur | D'où elle vient |
|---|---|---|
| Activité par iPhone et par jour | 15 à 25 minutes, en 2 à 4 sessions | `decisions.md` |
| Balayages par session de cinq minutes | environ 37 | `conception/boucle_perception.md`, section 2 |
| Décisions par seconde, par appareil actif | une toutes les 8 secondes environ | déduit |
| Appareils actifs en même temps, flotte de cinquante | 10 à 20 aux heures de pointe **[estimation]** | sessions placées dans des créneaux communs |
| Vérifications par gabarit, flotte entière | quelques dizaines par seconde | une ou deux par balayage |
| Lectures de texte, flotte entière | une à trois par seconde | une toutes les quelques actions |
| Appels à un modèle de localisation, flotte entière | moins d'un par seconde, souvent zéro | écrans inconnus et récupération seulement |
| Trames reçues par appareil | 72 000 par jour au plus dans le forfait ; 3 000 pour 25 minutes à deux trames par seconde **[à sonder]** | fiche, section 4 |

À cette échelle, un seul processeur à huit cœurs absorbe les deux premiers niveaux, et un seul
processeur graphique grand public, ou un service en nuage, absorbe le troisième pour toute la flotte.
Le « temps réel » demandé se lit donc ainsi : moins de 50 millisecondes pour un gabarit, moins de
300 pour une lecture de texte, une à deux secondes tolérables pour un modèle de localisation, à
condition qu'aucun de ces délais ne soit placé régulièrement avant chaque geste (argument
comportemental de `conception/boucle_perception.md`).

## 4. Comparatif des modèles de localisation d'éléments d'interface

Ce sont les modèles « spécialisés interface d'application » de la question. Ils prennent une capture
et une consigne (« le bouton Follow ») et rendent une coordonnée, ou une liste d'éléments. Le
repère commun est le banc ScreenSpot-v2 (écrans mobiles, web et bureau, facile) et ScreenSpot-Pro
(écrans de bureau haute résolution, difficile). Pour nous, c'est le mobile qui compte, donc
ScreenSpot-v2 et AndroidWorld sont plus parlants que ScreenSpot-Pro. Les scores sont ceux rapportés
par les fiches ou par des rapports tiers, avec des protocoles qui diffèrent : on compare des ordres
de grandeur, pas des centièmes.

### 4.1 Poids ouverts, exécutables chez nous

| Modèle | Éditeur, date | Taille | Licence | ScreenSpot-v2 | ScreenSpot-Pro | Latence rapportée | Multi-instance | Verdict pour nous |
|---|---|---|---|---|---|---|---|---|
| **Holo2-8B** | H Company, novembre 2025 | 8 B, base Qwen3-VL-8B | Apache 2.0 | 93,2 | 58,9 | aucune publiée ; servi par vLLM, API compatible OpenAI | oui, vLLM met les requêtes en lot | **premier choix** : meilleur score ouvert vérifié à cette taille, licence libre, fait pour la localisation, 60,4 sur AndroidWorld |
| **Holo2-4B** | H Company, novembre 2025 | 4 B | Apache 2.0 | non relevé ici | non relevé ici | idem | oui | le même en plus léger, à mesurer face au 8B |
| Holo2-30B-A3B | H Company | 30 B, 3 B actifs | recherche seulement | 75,2 (agentique) | — | — | — | écarté : non commercial |
| Holo3 | H Company, 2026 | 35B-A3B et 122B-A10B | annoncés « poids ouverts », licence non vérifiée | — | — | par leur API, palier gratuit | — | à vérifier sur Hugging Face avant d'y compter |
| **UI-TARS-1.5-7B** | ByteDance, 2025 | 7 B, base Qwen2.5-VL | Apache 2.0 | 94,2 (version 1.5 complète, non publiée) | 49,6 (7B publié) | 186 ms rapportés pour le 2B de la version 1 (rapport Phi-Ground) | oui, vLLM | bon second ; la version 1.5-7B est orientée bureau. UI-TARS-2 n'a pas de poids publics |
| **GUI-Actor-7B** | Microsoft, juin 2025 | 2 B, 3 B, 7 B, base Qwen2.5-VL | MIT | 92,1 | 44,6 | une seule passe avant, « 5 % du calcul » d'Aguvis avec échantillonnage | oui | intéressant pour le coût par appel ; en retrait sur la précision |
| **Qwen3-VL-4B / 8B** | Alibaba, 2025 | 2, 4, 8, 32 B denses ; 30B-A3B, 235B-A22B | Apache 2.0 | 85,6 (2B), 92,1 (8B), mesures tierces | 40,6 (2B), 52,7 (8B) | aucune publiée ; vLLM | oui | généraliste solide, lecture de texte en 32 langues ; les modèles spécialisés ci-dessus en dérivent et font mieux en localisation |
| KV-Ground-4B | tiers, 2026 | 4 B, affiné de Qwen3-VL-4B | à vérifier | 94,6 | 63,2 | — | — | montre ce qu'un affinage de 4B donne ; licence et sérieux à vérifier |
| UI-Venus-1.5-30B-A3B, MAI-UI-8B, Step-GUI-8B | divers, 2026 | 8 à 30 B | non vérifiées | — | 62 à 70 | — | — | têtes du classement ouvert début 2026 ; à vérifier un par un, licences comprises |
| **OmniParser V2** | Microsoft, 2025, mis à jour 2026 | détecteur YOLOv9 + légendeur Florence-2 | détecteur v3 MIT, légendeur MIT ; dépôt annoncé MIT et CC-BY-4.0 selon l'endroit | n'est pas un localisateur : il rend **la liste de tous les éléments** avec boîtes et descriptions | — | 0,6 s par image sur A100, 0,8 s sur RTX 4090 (éditeur) ; environ 6 s sur T4 (hébergeur tiers) | pipeline classique, parallélisable | **outil de constitution du catalogue**, hors ligne : inventorier les éléments d'un écran une fois par version d'Instagram |
| GoClick | avril 2026 | 230 M | non précisée, poids non confirmés | « au niveau de modèles de plus de 2,5 B » | — | « rapide », pas de chiffre | — | à suivre : la taille permettrait le processeur seul |

### 4.2 Recherche publiée sans poids, ou en nuage seulement

| Modèle | Éditeur | État | Verdict |
|---|---|---|---|
| Ferret-UI 2, Ferret-UI Lite (3 B : 91,6 ScreenSpot-v2, 53,3 Pro) | Apple | articles ICLR 2025 et septembre 2025, aucun poids public trouvé | écarté |
| ScreenAI | Google | article 2024, aucun poids public | écarté |
| UI-TARS-2 | ByteDance | rapport septembre 2025, poids non publiés | écarté, surveiller |
| Claude, outil « computer use » | Anthropic | API ; 72,7 % OSWorld avec Sonnet 4.6 (février 2026) | voir 4.3 |
| Gemini 2.5 Computer Use | Google | API en aperçu depuis octobre 2025, réglé pour le navigateur et le mobile | voir 4.3 |
| computer-use-preview | OpenAI | API ; 38,1 % OSWorld | voir 4.3 |

### 4.3 Le nuage pour le troisième niveau seulement

Aucun éditeur ne publie de latence par pas ni de prix par capture. Ordre de grandeur **[estimation]**,
à partir de la règle de comptage d'Anthropic (un jeton pour environ 750 pixels, image ramenée à
1 568 pixels au plus sur le grand côté) : une capture d'iPhone vaut 1 500 à 2 000 jetons d'entrée,
soit un demi-centime de dollar à 3 $ le million, plus quelques dizaines de jetons de sortie ; une
réponse prend une à plusieurs secondes. À moins d'un appel par seconde pour la flotte, le coût
mensuel reste de l'ordre de la dizaine de dollars. Deux réserves : la capture, qui montre le compte,
part chez un tiers ; et la latence du nuage interdit de s'en servir à chaque pas. C'est l'alternative
sans processeur graphique pour les écrans inconnus et la récupération, pas pour la boucle.

## 5. Comparatif des moteurs de lecture de texte

Le deuxième niveau. Les chiffres viennent d'un test tiers de mars 2026 sur une facture de 800 × 600
pixels, processeur seul, qui n'est pas une capture d'écran : les captures sont plus propres (polices
rendues, pas de bruit de numérisation), sauf le texte posé sur de la vidéo, qui est notre cas
difficile. À remesurer sur les captures de la sonde **[à sonder]**.

| Moteur | Licence | Temps par image, processeur | Justesse sur le test | Installation | Verdict |
|---|---|---|---|---|---|
| Tesseract 5.5 (`pytesseract`) | Apache 2.0 | 0,16 s | 87,5 % | binaire à installer à côté de Python | le plus rapide et le plus léger ; faible sur fond chargé sans prétraitement |
| RapidOCR 1.2 (PP-OCR en onnxruntime) | Apache 2.0 | 0,21 s | 75 % | `uv` seul, modèles embarqués | **premier choix** à mesurer : rapide, sans binaire externe, modèles PP-OCRv5 mobiles convertibles |
| EasyOCR 1.7 | Apache 2.0 | 0,66 s | 62,5 % | `uv` seul, PyTorch | lent et le moins juste sur ce test |
| PaddleOCR 3.4 (PP-OCRv5) | Apache 2.0 | 4,85 s ; la documentation Paddle donne 2 s par image pour le modèle mobile, avec dix cœurs | 100 % | lourd (PaddlePaddle) | le plus juste sur document, trop lent par image sur processeur pour la boucle ; acceptable sur processeur graphique |
| Florence-2 base, tâche `OCR_WITH_REGION` | MIT | environ 1 s sur T4 ; processeur « très lent » selon Roboflow | non chiffrée | PyTorch | repli sur processeur graphique si les fonds vidéo mettent RapidOCR en échec ; rend aussi les boîtes |
| Lecture de texte par un modèle vision-langage (Qwen3-VL, Holo2) | Apache 2.0 | une à deux secondes **[estimation]** | bonne, 32 langues pour Qwen3-VL | déjà servi pour le niveau 3 | pas pour la boucle, mais utile en secours : « que dit la légende ? » quand le moteur léger échoue |

## 6. Tenir plusieurs instances et un délai raisonnable

| Niveau | Où ça tourne | Coût unitaire | Débit pour la flotte | Délai vu par une session |
|---|---|---|---|---|
| Gabarits, couleurs, différence d'images (numpy, OpenCV au besoin) | processeur, dans le processus de chaque iPhone | quelques millisecondes | des centaines par seconde | négligeable |
| Lecture de texte (RapidOCR ou Tesseract) | processeur, réserve de processus partagée | 100 à 300 ms **[à sonder]** | 5 à 10 par seconde sur huit cœurs **[estimation]** | une fraction de seconde, à ne jamais placer avant chaque geste |
| Localisation (Holo2-8B par vLLM) | un processeur graphique de 24 Go, un seul serveur pour toute la flotte, API compatible OpenAI | 0,5 à 1,5 s par capture non groupée **[estimation]**, 2 à 5 captures par seconde en lot **[estimation]** | largement au-dessus du besoin (moins d'une par seconde) | une à deux secondes, acceptable parce que rare |
| Localisation sans processeur graphique | API Claude ou Gemini | un demi-centime par capture **[estimation]** | illimité en pratique | une à plusieurs secondes |

Deux points de conception en découlent.

**Un serveur de perception unique, pas un modèle par iPhone.** Les modèles vision-langage se servent
une fois, par vLLM, et reçoivent les requêtes de tous les processus d'iPhone, qui restent synchrones
(`conception/stack.md`, section 2) : un processus appelle le serveur par HTTP et attend, ce qui ne
change rien à la règle « pas d'asyncio ». La mise en lot se fait côté serveur.

**Les coûts graphiques n'entrent pas dans la boucle.** Le niveau 3 n'est appelé que sur
`Ecran.INCONNU` et pendant la récupération, et hors ligne pour construire le catalogue. Si la mesure
montrait qu'il faut l'appeler à chaque action, c'est le catalogue de gabarits qui est insuffisant,
pas le modèle qui est trop lent.

## 7. Recommandation

1. **Niveau 1, sans modèle.** Catalogue de gabarits et de zones par version d'Instagram et par taille
   de capture, comparaison en numpy, état des boutons par couleur et gabarit, changement d'écran par
   différence de trames. C'est 90 % des vérifications et c'est ce que les frameworks de test par
   image font depuis dix ans sur mobile.
2. **Niveau 2, RapidOCR** avec les modèles PP-OCRv5 mobiles en onnxruntime, Tesseract en
   comparaison, mesurés sur les captures de la sonde : une bio (cas facile), une légende de reel sur
   vidéo (cas difficile). Florence-2 base sur processeur graphique si le cas difficile l'exige.
3. **Niveau 3, Holo2-8B** (Apache 2.0, base Qwen3-VL) servi par vLLM sur un seul processeur
   graphique, partagé par la flotte, appelé sur écran inconnu et en récupération ; Holo2-4B si la
   mesure le permet ; API Claude ou Gemini en repli sans matériel. **OmniParser V2** hors ligne pour
   inventorier les éléments de chaque écran et accélérer la constitution du catalogue.
4. **Ce que la sonde doit mesurer avant de figer ces choix** : dimensions réelles de la capture ;
   lisibilité d'une légende et d'une bio par RapidOCR, avec le taux de lectures justes et le temps par
   zone ; temps et justesse de Holo2-4B et 8B pour trouver « Follow », « Save », l'onglet Reels sur
   une dizaine de captures ; présence du curseur iOS dans l'image, qui peut gêner les gabarits.

## 8. Sources

- ScreenSpot-Pro, article et classements : [arXiv 2504.07981](https://arxiv.org/html/2504.07981v1),
  [Papers with Code](https://paperswithcode.co/benchmark/screenspot-pro?eval=5370),
  [BenchmarkList](https://benchmarklist.com/benchmarks/screenspot_pro/),
  [llm-stats](https://llm-stats.com/benchmarks/screenspot-pro),
  [BenchLM](https://benchlm.ai/benchmarks/screenspot-pro),
  [revue 2026 des modèles de localisation](https://www.perea.ai/research/gui-grounding-models-2026).
- Holo2-8B : [fiche Hugging Face](https://huggingface.co/Hcompany/Holo2-8B) ; Holo1.5 :
  [MarkTechPost, 2025-09-18](https://www.marktechpost.com/2025/09/18/h-company-releases-holo1-5-an-open-weight-computer-use-vlms-focused-on-gui-localization-and-ui-vqa/),
  [collection Hugging Face](https://huggingface.co/collections/Hcompany/holo1).
- UI-TARS-1.5-7B : [fiche Hugging Face](https://huggingface.co/ByteDance-Seed/UI-TARS-1.5-7B) ;
  UI-TARS-2 : [rapport arXiv 2509.02544](https://huggingface.co/papers/2509.02544).
- GUI-Actor : [fiche Hugging Face](https://huggingface.co/microsoft/GUI-Actor-7B-Qwen2.5-VL),
  [article arXiv 2506.03143](https://arxiv.org/pdf/2506.03143) ; comparaison de latences dans
  [Phi-Ground](https://arxiv.org/pdf/2507.23779) et compilation de scores dans
  [GUI-AIMA](https://arxiv.org/pdf/2511.00810).
- Qwen3-VL : [fiche Hugging Face 4B](https://huggingface.co/Qwen/Qwen3-VL-4B-Instruct) ; scores
  tiers dans [UI-Venus-1.5](https://arxiv.org/pdf/2602.09082) et
  [VenusBench-GD](https://arxiv.org/pdf/2512.16501) ; KV-Ground-4B sur
  [Featherless](https://featherless.ai/models/vocaela/KV-Ground-4B-BaseQw3vl).
- OmniParser V2 : [dépôt GitHub](https://github.com/microsoft/OmniParser),
  [Microsoft Research](https://www.microsoft.com/en-us/research/lab/ai-frontiers/tools/?pg=2),
  [déploiement Replicate sur T4](https://replicate.com/lucataco/omniparser-v2).
- GoClick : [arXiv 2604.23941](https://arxiv.org/abs/2604.23941). Ferret-UI Lite :
  [arXiv 2509.26539](https://arxiv.org/abs/2509.26539). Ferret-UI 2 :
  [Apple ML Research](https://machinelearning.apple.com/research/ferret-ui-2).
- Lecture de texte : [Codesota, comparatif mars 2026](https://codesota.com/ocr/best-for-python),
  [DEV Community](https://dev.to/felipe_anyformat/best-python-ocr-libraries-179),
  [documentation PP-OCRv5](https://www.paddleocr.ai/latest/version3.x/algorithm/PP-OCRv5/PP-OCRv5.html),
  [Florence-2 OCR, Roboflow](https://blog.roboflow.com/florence-2-ocr/).
- API en nuage : [comparatif 2026 des modèles « computer use »](https://ecorpit.com/gemini-vs-claude-vs-openai-computer-use-browser-agent-2026/).
- Frameworks de test par image : [Airtest](https://airtest.readthedocs.io/en/latest/_sources/README_MORE.rst.txt).
- Débit de vLLM sur RTX 4090 (texte seul, non transposable aux images) :
  [DatabaseMart](https://www.databasemart.com/blog/vllm-gpu-benchmark-dual-rtx4090).
