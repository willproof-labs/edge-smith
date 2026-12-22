# Ce qu'un portable typique ne permet pas, et les mises à niveau qui le débloquent

*[English version](../en/UPGRADES.md)*

Machine de référence : un portable x86 avec 16 Go de RAM, un GPU NVIDIA de **4 Go** (bus
mémoire étroit) et un iGPU Intel. Le facteur limitant n'est pas la puissance de calcul mais
**la mémoire rapide** : 4 Go de VRAM, et une RAM système partagée entre le CPU, l'iGPU et le
système d'exploitation.

## Ce qui a été volontairement laissé de côté

| Test | Pourquoi pas maintenant | Ce qui le débloque |
|---|---|---|
| **Agent de code complet** (Aider Polyglot : 225 exercices, 6 langages, plusieurs tours avec retour des tests) | les modèles qui tiennent dans 4 Go sont trop petits pour suivre de façon fiable un format d'édition de fichiers sur plusieurs tours ; un 12B ne tourne qu'en déchargement partiel, et avec 10 à 30 k tokens de contexte par exercice la campagne prendrait des jours : elle mesurerait surtout la lenteur | 16 Go de VRAM ou plus, ou 32 Go de mémoire unifiée ou plus |
| **BFCL multi-tours** (`multi_turn_*`) | contextes longs : même problème de vitesse en déchargement partiel | idem |
| **Gemma 4 26B A4B et 31B** | trop gros pour 16 Go de RAM plus 4 Go de VRAM | 32 Go ou plus (26B A4B) ; 24 Go de VRAM ou 48 Go de mémoire unifiée (31B) |
| **Décodage spéculatif MTP de Gemma 4** | support encore instable dans llama.cpp, et gains publiés modestes (environ +1 à 2 tokens/s sur téléphone, autour de 13 % sur une RTX 4060 portable) ; à réévaluer à chaque mise à jour de llama.cpp | une version de llama.cpp qui le supporte proprement (pas de matériel) |
| **Backend ROCm (AMD) et NPU** | ni GPU AMD ni NPU sur cette machine | scénarios 2 et 3 |
| **Performances iOS / macOS** | Xcode, Core ML et Metal exigent un Mac | scénario 4 |
| **Performances Android réalistes** | un émulateur ne reflète pas un vrai téléphone (GPU, NPU, limites thermiques) | scénario 5 |

Quand l'un de ces tests deviendra possible, edge-smith appellera l'outil existant (le harnais
officiel d'Aider, les sous-ensembles multi-tours de BFCL dans EvalScope...) plutôt que d'en
écrire un.

## Vérifier sa propre machine (gratuit)

`edge-smith hardware` relève dans `private/hardware-full.json` (jamais versionné) le modèle de la
machine et les barrettes installées. Deux questions décident des scénarios accessibles :

1. **La RAM est-elle extensible ?** La documentation du constructeur donne un maximum
   « validé », souvent inférieur à ce que le processeur accepte réellement.
2. **Y a-t-il un port Thunderbolt 4 / USB4 ?** C'est la condition du scénario 1.

### Scénario 0 : plus de RAM

- **Ce que ça débloque** : les modèles « mixture of experts » plus gros (par exemple Gemma 4
  26B A4B, environ 4 B de paramètres actifs par token) en Q4, avec les experts en RAM
  (`--n-cpu-moe`) et le reste sur le GPU ; plus de marge pour le déchargement partiel.
- **Ce que ça ne change pas** : la vitesse. La bande passante mémoire et la VRAM restent les
  mêmes : les gros modèles tourneront, lentement. C'est un banc de qualité, pas une
  expérience fluide.
- **Prix** : la mémoire a flambé en 2026. Comparez neuf et occasion ; deux barrettes
  identiques pour garder le double canal ; refusez les barrettes ECC ou RDIMM ; testez avec
  MemTest86 dès réception.
- **Verdict** : utile seulement pour évaluer des modèles plus gros. Un GPU externe ou une
  machine dédiée débloquent davantage pour le même budget.
- **Mesuré** (novembre 2026, de 16 à 64 Go de DDR4-3200, deux barrettes identiques, #54) :
  avec les mêmes modèles, la vitesse n'a pas bougé au-delà du bruit (Gemma 4 E2B sur le GPU
  NVIDIA : 51,0 puis 50,5 tokens/s en génération ; E4B : 26,1 puis 26,0), et la fidélité est
  identique au chiffre près. Le GPU intégré voit désormais 32 Go de mémoire partagée. Les
  modèles plus gros que cela ouvre restent à mesurer.

## Les scénarios

Les prix de la mémoire et des cartes graphiques sont très instables en 2026 (forte demande
liée à l'IA) : les chiffres ci-dessous sont des ordres de grandeur, **à revérifier au moment
de l'achat**.

### 1. GPU externe (Thunderbolt) : débloque les agents de code

Un boîtier eGPU et une carte de bureau 16 Go. Pour l'inférence, le lien Thunderbolt ne
pénalise que le chargement du modèle, pas la génération, puisque tout reste ensuite dans la
VRAM de la carte.

| Carte | VRAM / bande passante | Intérêt |
|---|---|---|
| **AMD RX 9060 XT 16 Go** | 16 Go, environ 320 Go/s | ajoute la cible **AMD** (Vulkan et ROCm) au banc, pour un prix plus bas : deux cases cochées d'un coup |
| **NVIDIA RTX 5060 Ti 16 Go** | 16 Go, environ 448 Go/s | plus rapide, écosystème CUDA ; prix de rue gonflé (environ 820-840 € fin août 2026, pour un prix de lancement de 449 €) |

Débloque : un 12B entièrement sur GPU avec un long contexte, Aider Polyglot et BFCL
multi-tours sur 12B, E4B en Q8.

### 2. Mini-PC AMD Ryzen AI Max+ 395 (« Strix Halo ») : débloque les gros modèles et les iGPU AMD

Jusqu'à 128 Go de mémoire unifiée partagée avec un GPU intégré Radeon puissant, plus un NPU
AMD. Exemple relevé : GMKtec EVO-X2 128 Go à 2 249 € en août 2025, sans doute plus cher
aujourd'hui. Débloque : 26B A4B et 31B, campagnes d'agents de code, et un banc AMD
représentatif des « PC IA » récents.

### 3. Portable Intel Core Ultra récent : débloque le NPU Intel

Un GPU Arc intégré bien plus capable que les anciens iGPU Intel, plus un NPU, via OpenVINO
(déjà listé, désactivé, dans `config/engines.toml`). Priorité plus faible : intéressant
seulement si une bonne partie de vos utilisateurs cibles a ce type de machine.

### 4. Un Mac (indispensable pour les cibles Apple)

Sans Mac, impossible de compiler ou de tester une appli iPhone/iPad, et Metal, MLX ou Core ML
ne sont pas mesurés. Mac mini M6 de base (16 Go) à 1 050 € en août 2026. Si le budget le
permet, visez 24 à 32 Go de mémoire unifiée : c'est elle qui fixe la taille des modèles, comme
la VRAM sur PC.

### 5. Un vrai téléphone Android récent (indispensable pour la cible Android)

Idéalement un SoC Snapdragon haut de gamme récent : llama.cpp publie une build qui exploite son
CPU, son GPU Adreno et son NPU Hexagon. Un milieu de gamme en complément vérifie que l'appli
reste utilisable chez la majorité des utilisateurs.

## Ordre recommandé pour un objectif multiplateforme

1. **Vérifications gratuites** (RAM extensible, Thunderbolt) : voir ci-dessus.
2. **Mac** (scénario 4) et **téléphone Android** (scénario 5) : sans eux, deux de vos cibles ne
   sont pas testables du tout.
3. **eGPU AMD 16 Go** (scénario 1) pour des agents de code locaux : il ajoute aussi la cible
   AMD.
4. **Strix Halo** (scénario 2) seulement pour des modèles de plus de 12B.

Sources des prix : [tech-insider.org (RTX 5060 Ti / RX 9060 XT, août 2026)](https://tech-insider.org/fr/rtx-5060-ti-vs-rx-9060-xt-2026/),
[overclocking.com (Ryzen AI Max+ 395, août 2025)](https://overclocking.com/?p=222654),
[MacG (Mac mini, août 2026)](https://www.macg.co/mac/2026/08/de-700-eu-1-050-eu-en-moins-de-deux-ans-le-tarif-du-mac-mini-nen-finit-plus-de-bouger-310595).
Décodage spéculatif : [aiweekly.co](https://aiweekly.co/alerts/llamacpp-adds-gemma-4-e2be4b-mtp-assistant-support),
[point.free](https://point.free/blog/gemma-4-mtp/).
