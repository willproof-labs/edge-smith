# Guide d'edge-smith

*[English version](../en/GUIDE.md)*

Ce guide vous mène d'une machine vierge à un rapport qui compare la vitesse et la fidélité
de petits modèles de langage sur votre CPU, votre GPU dédié et votre GPU intégré. Toutes les
commandes se lancent depuis la racine du dépôt. Rien ne quitte votre machine, à part les
téléchargements de llama.cpp et des modèles, tous deux vérifiés.

## 1. Ce qu'il faut

- Windows 10/11, Linux (ou WSL) ou macOS.
- Python 3.11 à 3.13 (3.12 recommandé), [Poetry](https://python-poetry.org/) 2.x et git.
- Des pilotes graphiques à jour. NVIDIA : le pilote suffit, llama.cpp fournit son runtime
  CUDA. Intel et AMD : le pilote graphique du constructeur (il fournit Vulkan).
- Environ 30 Go d'espace disque libre pour commencer, 80 Go pour être à l'aise (section 15).

## 2. Installation

```powershell
git clone https://github.com/willproof-labs/edge-smith.git
cd edge-smith
poetry install
poetry run edge-smith --version
```

`poetry.lock` est versionné : chaque machine et la CI installent exactement les mêmes versions.

## 3. Première configuration

```powershell
poetry run edge-smith init
```

`edge-smith init` fait quatre choses :

1. crée un **alias de machine** aléatoire (`private/machine.toml`), publié à la place du vrai
   nom de la machine ; vous pouvez le renommer, par exemple `portable-lab` ;
2. crée une **clé d'API** pour les serveurs locaux (`private/api.key`), lisible par vous seul ;
3. installe le **garde-fou de commit**, un hook git qui refuse tout commit contenant une
   information privée (nom de machine, nom d'utilisateur, chemins, numéros de série...) ;
4. lance `edge-smith hardware` : l'inventaire complet va dans `private/hardware-full.json`
   (jamais versionné), un résumé limité par `config/privacy.toml` va dans
   `results/hardware/<alias>.json`.

Relancez `edge-smith hardware` après avoir changé un composant ou un pilote.

## 4. Moteurs

Un moteur est une build officielle de llama.cpp pour un backend. Chacun voit des
périphériques différents :

| Moteur | Voit | Usage typique |
|---|---|---|
| `cpu` | le processeur | référence, et machines sans GPU utilisable |
| `cuda` | les GPU NVIDIA | le plus rapide sur une carte NVIDIA |
| `vulkan` | tous les GPU, dédiés et intégrés, de toute marque | combiner un GPU dédié et un iGPU |
| `sycl` | les GPU Intel | l'iGPU Intel avec la pile d'Intel |
| `openvino`, `rocm` | GPU/NPU Intel, GPU AMD | désactivés par défaut |

```powershell
poetry run edge-smith engines list
poetry run edge-smith engines install
poetry run edge-smith engines devices vulkan
```

`engines install` télécharge les builds listées dans `config/engines.toml` pour votre
système, vérifie chaque archive avec l'empreinte SHA-256 publiée par GitHub et ne l'installe
que si tout correspond. `engines devices` affiche les noms que llama.cpp donne à vos
périphériques (`CUDA0`, `Vulkan0`, `Vulkan1`...) : ils servent à placer les modèles. La
numérotation dépend de la machine : le GPU dédié n'est pas toujours le numéro 0. Sur un
portable avec un GPU intégré Intel et un GPU NVIDIA, Vulkan peut lister le GPU intégré en
premier (`Vulkan0`) et le GPU NVIDIA en second (`Vulkan1`), alors que CUDA appelle le GPU
NVIDIA `CUDA0` : vérifiez avant de placer, et confirmez par une courte mesure de vitesse sur
chaque périphérique.

Le `tag` de `engines.toml` fige une build de llama.cpp (par exemple `b11960`) : toutes les
mesures d'une série utilisent les mêmes moteurs. Changez-le volontairement, puis lancez
`edge-smith engines install --force` ; `security audit` signale un `latest` flottant.

Sous Windows, bloquez ensuite les moteurs dans le pare-feu, depuis un terminal
**administrateur** :

```powershell
poetry run edge-smith security harden-firewall
```

## 5. Modèles et données

```powershell
poetry run edge-smith models download gemma4-e2b
poetry run edge-smith models list
poetry run edge-smith models verify
poetry run edge-smith datasets prepare
```

Les modèles sont listés dans `config/models.toml` et désignés par `nom:QUANTIFICATION`, par
exemple `gemma4-e2b:Q4_K_M`. Seuls les fichiers GGUF d'éditeurs de confiance
(`config/security.toml`) sont acceptés ; l'empreinte de chaque fichier est enregistrée dans
`config/models.lock.json` et vérifiée avant chaque benchmark. `datasets prepare` télécharge
WikiText-2, le texte qu'utilise llama.cpp pour ses propres mesures de perplexité.

`models verify` recalcule chaque empreinte et affiche une ligne par fichier : `OK` s'il est
inchangé, `FAIL` s'il a été modifié ou s'il manque, `WARN` s'il n'a pas d'empreinte dans
`config/models.lock.json`, le plus souvent parce qu'edge-smith ne l'a pas téléchargé.
Les métadonnées que Hugging Face garde dans `.cache/huggingface/` ne sont pas signalées.

Chaque modèle activé nomme ses fichiers exactement et fige une `revision`, le commit Hugging
Face à télécharger : un dépôt peut remplacer ses fichiers sous les mêmes noms. Après un
premier téléchargement, la révision figure dans le verrou
(`"source": "éditeur/dépôt@<révision>"`). Pour comparer des quantifications, prenez les
candidates et la référence Q8_0 chez le même éditeur : la fidélité mesure alors la
quantification, et non deux conversions différentes.

## 6. Démarrage rapide

```powershell
poetry run edge-smith quickstart --dry-run
poetry run edge-smith quickstart
```

Le démarrage rapide enchaîne les étapes précédentes, mesure la vitesse de
`gemma4-e2b:Q4_K_M` avec chaque moteur installé, compare sa fidélité à `gemma4-e2b:Q8_0` et
écrit le rapport. Si une étape échoue, corrigez puis relancez la commande affichée.

## 7. Mesurer la vitesse

```powershell
poetry run edge-smith bench speed gemma4-e2b:Q4_K_M --engine cuda
poetry run edge-smith bench speed gemma4-e2b:Q4_K_M --engine vulkan --devices Vulkan0,Vulkan1 --tensor-split 3,1
poetry run edge-smith bench speed gemma4-e2b:Q4_K_M --cpu-only --threads 8
```

`bench speed` lance `llama-bench` et enregistre la vitesse de traitement du prompt (tokens lus
par seconde), la vitesse de génération (tokens écrits par seconde) et le pic de mémoire. Les
options de placement décident où tourne le modèle :

| Option | Signification |
|---|---|
| `--devices CUDA0,Vulkan0` | périphériques utilisés ; `none` signifie CPU seul |
| `--ngl 20` | nombre de couches sur les GPU (par défaut : toutes) |
| `--tensor-split 3,1` | part du modèle par périphérique |
| `--split-mode layer` | découpe par couches (`layer`), par lignes (`row`) ou aucune (`none`) |
| `--override-tensor 'ffn_.*=CPU'` | garder certains tenseurs sur un périphérique donné (répétable) |
| `--n-cpu-moe 8` | couches « mixture of experts » dont les experts restent en RAM |
| `--threads 8` | threads CPU |
| `--flash-attn on` | flash attention activée ou non |
| `--rpc 127.0.0.1:50052` | périphériques exposés par un `rpc-server` |
| `--cpu-only` | tout sur le CPU |

Une mesure qui échoue, par exemple parce que le modèle ne tient pas en VRAM, est aussi
enregistrée : savoir ce qui ne tient pas est un résultat.

## 8. Mesurer la fidélité

```powershell
poetry run edge-smith bench fidelity gemma4-e2b:Q4_K_M --reference gemma4-e2b:Q8_0
```

La quantification rend un modèle plus petit et plus rapide, et un peu différent.
`bench fidelity` mesure à quel point, avec `llama-perplexity` :

- **PPL** (perplexité) : à quel point WikiText-2 surprend le modèle ; plus bas est mieux, mais
  deux modèles peuvent avoir la même perplexité et répondre différemment ;
- **KLD moyenne** (divergence de Kullback-Leibler) : l'écart, token après token, entre les
  probabilités du modèle et celles de la référence ; 0 signifie identique, c'est la mesure la
  plus sensible ;
- **même token en tête** : la fréquence à laquelle les deux modèles choisiraient le même
  token suivant.

Les logits de référence sont calculés une fois par moteur, build et placement, et mis en
cache dans `datasets/kld/` : un enregistrement compare toujours un candidat et une référence
calculés de la même façon. Ils sont volumineux (environ la taille du vocabulaire fois
2 octets par token évalué) : la valeur par défaut de 20 blocs de 512 tokens les limite à
environ 3 Go pour un vocabulaire de 262 000 tokens. Augmentez `--chunks` pour des marges
d'erreur plus serrées. Les fichiers mis en cache avant qu'edge-smith ne tienne compte du
moteur (#58) ne sont jamais réutilisés : supprimez-les de `datasets/kld/` pour libérer la
place.

La fidélité dépend peu du périphérique, mais les moteurs ne calculent pas exactement les
mêmes nombres : comparez des enregistrements de fidélité d'un même moteur, et mesurez la
fidélité avec le moteur et les périphériques dont vous voulez juger la vitesse.
`bench fidelity` accepte les mêmes options de placement que `bench speed`, et ses
enregistrements les gardent.

## 9. Balayages de placement

```powershell
poetry run edge-smith sweep vulkan-gpu-igpu-cpu
```

Un balayage mesure de nombreux placements d'un coup. C'est un fichier TOML dans
`config/sweeps/` ; toute option donnée sous forme de liste de valeurs produit une mesure
par valeur :

```toml
name = "vulkan-gpu-igpu-cpu"
engines = ["vulkan"]
models = ["gemma4-e2b:Q4_K_M"]

[[placements]]
label = "split"
devices = ["Vulkan0", "Vulkan1"]
tensor_split = [[3, 1], [2, 1], [1, 1]]
```

Trois balayages sont fournis : `vulkan-gpu-igpu-cpu` (GPU dédié, iGPU, CPU et répartitions),
`cuda-partial-offload` (combien de couches doivent être sur le GPU NVIDIA) et `cuda-rpc-igpu`
(expérimental, section suivante). Adaptez les noms de périphériques à la sortie de
`edge-smith engines devices`.

### Combiner deux backends (CUDA et l'iGPU)

Aucune build officielle ne contient à la fois CUDA et un backend Intel. Le backend RPC de
llama.cpp fait le pont : un `rpc-server` de la build Vulkan expose l'iGPU, et la build CUDA
l'utilise comme périphérique supplémentaire. Lancez le serveur sur l'adresse locale
uniquement, dans un second terminal :

```powershell
engines/vulkan/rpc-server -H 127.0.0.1 -p 50052
poetry run edge-smith sweep cuda-rpc-igpu
```

Cette voie est expérimentale : vérifiez la liste des périphériques affichée par la build
CUDA, et gardez en tête que le lien RPC ajoute de la latence.

## 10. Mesurer des programmes locaux

```powershell
poetry run edge-smith programs list
poetry run edge-smith bench program word-stats --inputs examples/programs/sentences.jsonl
poetry run edge-smith programs trust word-stats
```

N'importe quel programme local peut être mesuré comme un moteur : un moteur à base de
règles, une chaîne spaCy, un petit classifieur ONNX... Déclarez-le dans
`config/programs.toml`, comme exécutable ou comme fonction Python :

```toml
[[programs]]
name = "word-stats"
kind = "python"
target = "word_stats:analyse"
path = "examples/programs"
fingerprint = ["examples/programs/word_stats.py"]
```

Le programme lit **une valeur JSON par ligne** sur son entrée standard et répond par **une
valeur JSON par ligne**, en vidant le tampon après chaque réponse. Une fonction Python reçoit
la valeur décodée et renvoie une valeur sérialisable en JSON ; edge-smith la sert dans un
processus séparé : un plantage n'arrête jamais edge-smith, et sa mémoire est mesurée à part.
`python = "..."` la lance avec un autre interpréteur, par exemple l'environnement virtuel du
programme.

`bench program` envoie chaque ligne du fichier d'entrées (`--limit N` garde les N premières)
et mesure :

- la **première réponse**, démarrage compris (chargement d'un modèle, d'un dictionnaire...) ;
- la **latence** des réponses suivantes (p50 et p95) et leur **débit** ;
- le **pic de mémoire** des processus du programme lui-même, pas de tout le système.

Le programme tourne sans shell, avec un environnement minimal (ni jetons ni clés) et un
délai maximal (`startup_timeout_s`, `timeout_s`). Les fichiers listés dans `fingerprint`
sont enregistrés à la première utilisation ; s'ils changent, le programme est refusé jusqu'à
ce que `edge-smith programs trust <nom>` accepte la nouvelle version : les résultats de deux
versions ne se mélangent jamais en silence. Gardez des chemins relatifs dans ce fichier
versionné : un chemin absolu peut vous nommer, vous ou votre machine.

## 11. Rapports et résultats

```powershell
poetry run edge-smith report
poetry run edge-smith results mine
poetry run edge-smith results archive --dry-run
poetry run edge-smith results archive
```

Les résultats sont rangés dans `results/<type>/<alias>.jsonl`, une ligne par mesure et un
fichier par machine. Ce dossier reste sur la machine : git l'ignore, vous pouvez donc mesurer
aussi souvent que vous voulez. `edge-smith report` reconstruit `results/REPORT.md` : vitesse,
fidélité, programmes locaux, et le **compromis vitesse / fidélité**, où les lignes marquées ★
forment le front de Pareto de leur machine (rien d'autre n'est à la fois plus rapide et plus
proche de la référence). `results mine` liste les fichiers mesurés par cette machine ; le
playbook Ansible `collect` s'en sert ([DEPLOYMENT.md](DEPLOYMENT.md)).

Le rapport montre la dernière mesure de chaque configuration, et les fichiers de résultats
les gardent toutes. Il ne fusionne deux enregistrements que si tout ceci est identique :

- **vitesse** : machine, modèle, moteur, version du moteur et placement complet
  (périphériques, couches, toutes les autres options, label du balayage, tokens du prompt et
  tokens générés) ;
- **fidélité** : machine, modèle, référence, moteur, version du moteur, placement, jeu de
  données, contexte et nombre de blocs ;
- **programmes locaux** : machine, programme et fichier d'entrées.

Les builds dont la version est `unknown` ne sont jamais fusionnés : ils peuvent différer.

La colonne « placement » nomme les périphériques, puis les options sous leur nom llama.cpp :
`Vulkan1, ngl 99`, ou `ts 3/1` pour `--tensor-split 3,1`. `default devices` signifie
que la commande n'en nommait aucun : llama.cpp a choisi.

Le compromis associe chaque vitesse à la fidélité mesurée sur la même machine, avec le même
moteur, la même version du moteur et les mêmes périphériques. Une vitesse qui n'en a pas
affiche `–` et reste hors du front de Pareto : mesurez sa fidélité pour l'y placer. Les
enregistrements de fidélité antérieurs à #80 ne disent pas quels périphériques ont servi :
leur placement affiche `–`, et ils sont associés par machine, moteur et version du moteur
seulement.

`edge-smith results archive` copie les résultats qui méritent d'être gardés vers
l'**archive**, un dossier hors du projet, typiquement un clone d'un dépôt privé comme
`edge-smith-results`. Elle vérifie d'abord chaque fichier et s'arrête si une information
privée apparaît, n'ajoute que les enregistrements que l'archive n'a pas encore, et reconstruit
le `REPORT.md` de l'archive. Elle ne committe et ne pousse jamais rien : relisez l'archive,
puis committez-la. `--dry-run` compte seulement ce qui serait ajouté. L'organisation de
l'archive, sur laquelle d'autres outils peuvent s'appuyer, est décrite dans
[ARCHIVE.md](ARCHIVE.md).

### Où se trouve l'archive

Par défaut, l'archive est `../edge-smith-results`, un dossier voisin du projet, comme
l'indique `config/results.toml`. Créez-le une fois, par exemple en y clonant votre dépôt de
résultats. Pour utiliser un autre emplacement sur une machine, définissez la variable
d'environnement `EDGE_SMITH_RESULTS_ARCHIVE`, prioritaire sur le fichier :

```powershell
$env:EDGE_SMITH_RESULTS_ARCHIVE = "$HOME\lab\edge-smith-results"
[Environment]::SetEnvironmentVariable("EDGE_SMITH_RESULTS_ARCHIVE", "$HOME\lab\edge-smith-results", "User")
```

La première ligne la définit pour la session PowerShell en cours seulement ; la seconde pour
votre compte (ouvrez ensuite un nouveau terminal). Windows propose aussi *Modifier les
variables d'environnement pour votre compte* dans le menu Démarrer. Sous Linux et macOS,
ajoutez la ligne ci-dessous à `~/.profile` ou `~/.zshrc` :

```bash
export EDGE_SMITH_RESULTS_ARCHIVE="$HOME/lab/edge-smith-results"
```

La variable vit dans votre compte, jamais dans le dépôt : un chemin absolu contient souvent
votre nom d'utilisateur. C'est aussi le contrat avec d'autres outils : un programme qui
analyse les résultats, par exemple pour recommander un modèle selon l'appareil, lit l'archive
par la même variable et n'a pas besoin d'edge-smith.

## 12. Contrôles de sécurité

```powershell
poetry run edge-smith security audit
poetry run edge-smith security audit --deep
poetry run edge-smith guard --all
poetry run edge-smith security install-hook
```

L'audit ne modifie rien ; chaque ligne dit quoi corriger. `--deep` recalcule aussi
l'empreinte de chaque modèle. `guard --all` cherche des informations privées dans tous les
fichiers versionnés. Voir [SECURITY.md](SECURITY.md) pour ce que protège chaque contrôle.

## 13. Bien mesurer

- Branchez le chargeur, choisissez le mode d'alimentation « meilleures performances » et
  gardez le même mode pour toutes les mesures d'une série.
- Libérez la mémoire : visez au moins la moitié de la RAM libre avant de mesurer, davantage
  pour un GPU intégré, qui emprunte la RAM du système. Fermez les applications lourdes ;
  Docker Desktop garde une machine virtuelle WSL en marche : quittez-le, puis lancez
  `wsl --shutdown`. La mémoire des moteurs est mesurée pour tout le système, plus la VRAM
  des processus du moteur sur les GPU NVIDIA quand le pilote la fournit (celle des
  programmes locaux, processus par processus).
- Désactivez les « optimiseurs » et « boosters » automatiques des outils du constructeur :
  ils changent priorités et réglages d'énergie sans le dire, et deux mesures ne seraient
  plus comparables.
- N'utilisez pas la machine pendant qu'elle mesure.
- Notez les conditions (mode d'alimentation, versions des pilotes, ce qui a été fermé) dans
  `private/NOTES.md`.
- Répétez chaque mesure au moins trois fois (`-r 3`, 5 par défaut) et regardez l'écart-type
  dans le fichier de résultats.
- Un portable ralentit quand il chauffe : laissez-le refroidir entre deux longs balayages.
- N'alimentez rien par les ports USB du portable pendant une mesure, pas même un ventilateur
  de refroidissement : sur certains portables, cette consommation déclenche un frein de
  puissance matériel qui ramène le GPU à sa fréquence minimale pendant la génération (#54).
  Alimentez un tel accessoire par une autre source. Sur les GPU NVIDIA,
  `nvidia-smi --query-gpu=clocks.sm,power.draw,clocks_event_reasons.hw_power_brake_slowdown --format=csv -l 2`
  montre le frein pendant une mesure.

## 14. Dépannage

| Symptôme | Cause probable et solution |
|---|---|
| `error: ... is not downloaded` | lancez `edge-smith models download <nom>` |
| `no fingerprint in models.lock.json` | le fichier a été copié à la main : téléchargez-le avec edge-smith |
| `the release publishes no SHA-256 digest` | ancienne release : choisissez un `tag` récent dans `engines.toml` |
| `failed: ... out of memory` | baissez `--ngl`, utilisez `--override-tensor` ou une quantification plus petite |
| un GPU manque dans `engines devices` | mettez à jour le pilote graphique ; essayez le moteur `vulkan` |
| `exit code 3221225477 (0xC0000005, access violation...)` | le moteur plante au démarrage : avec `sycl`, mettez à jour le pilote graphique Intel |
| `exit code 3221225781 (0xC0000135, a DLL is missing...)` | réinstallez le moteur : `edge-smith engines install --force <nom>` |
| `no asset of release ... matches` | le `tag` désigne une release sans binaires : figez une build `bNNNNN` |
| le commit est refusé | le garde-fou a trouvé une information privée : corrigez le fichier, ne le contournez pas |
| un enregistrement indique `engine_version` `b0` | le build a été compilé sans son numéro ; edge-smith enregistre désormais le tag de version de `engines/manifest.json`. Les enregistrements antérieurs au correctif gardent `b0` : corrigez-les à l'identique dans `results/` et dans l'archive, sinon l'archivage les ajoute deux fois |

## 15. Espace disque

| Quoi | Taille |
|---|---|
| Moteurs (quatre backends) | environ 2 Go |
| Un petit modèle en deux quantifications | 5 à 8 Go |
| WikiText-2 | 1 Mo |
| Logits de référence par modèle de référence | environ 3 Go avec les blocs par défaut |

Les modèles peuvent être sur un SSD externe : `models/` peut être un lien (lien symbolique ou
jonction) vers un dossier de ce disque.
