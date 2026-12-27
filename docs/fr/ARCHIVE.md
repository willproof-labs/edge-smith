# Archive des résultats

*[English version](../en/ARCHIVE.md)*

## Pourquoi une archive

Les mesures restent sur la machine qui les a faites, dans `results/`, que git ignore : vous
pouvez mesurer aussi souvent que vous voulez, y compris des essais ratés ou bruités. Archiver
est un geste délibéré. `edge-smith results archive` copie les résultats qui méritent d'être
gardés vers une **archive**, un dossier hors du projet, typiquement un clone d'un dépôt privé
comme `edge-smith-results`. Le dépôt du code peut alors être public sans emporter l'historique
de vos machines.

Archiver n'est pas publier : l'archive garde, pour vous, tout ce qui mérite d'être gardé.
Partager une sélection de résultats avec d'autres est une autre étape, à concevoir le jour où
elle sera nécessaire.

## Où elle se trouve

| Source | Exemple | Priorité |
|---|---|---|
| variable d'environnement `EDGE_SMITH_RESULTS_ARCHIVE`, définie sur une machine | `~/lab/edge-smith-results` | utilisée quand elle est définie |
| `archive` dans `config/results.toml`, versionné | `../edge-smith-results` | la valeur par défaut |

Les chemins relatifs partent de la racine du projet edge-smith : par défaut, l'archive est un
dossier voisin du projet. L'archive doit exister : edge-smith ne la crée jamais, et une faute
de frappe ne disperse donc jamais de résultats dans un dossier égaré. Le
[guide](GUIDE.md) explique comment définir la variable.

## Organisation

```text
edge-smith-results/
  edge-smith-archive.json     format version, written by edge-smith
  REPORT.md                   rebuilt each time results are archived
  hardware/<alias>.json       public summary of each machine
  speed/<alias>.jsonl         one measurement per line
  fidelity/<alias>.jsonl
  program/<alias>.jsonl
```

Un fichier par machine et par type : plusieurs machines alimentent la même archive sans
conflit. L'archivage fusionne les fichiers JSON Lines ligne par ligne : archiver deux fois
n'ajoute rien.

## Enregistrements

Chaque ligne d'un fichier `.jsonl` est un objet JSON :

| Champ | Signification |
|---|---|
| `kind` | `speed`, `fidelity` ou `program` |
| `machine` | l'alias de la machine, jamais son vrai nom |
| `day` | jour ISO de la mesure ; l'heure n'est jamais publiée |
| `model` | référence du modèle (`gemma4-e2b:Q4_K_M`) ou nom du programme |
| `engine`, `engine_version` | backend et build de llama.cpp, ou type et empreinte du programme |
| `engine_version_source` | d'où vient `engine_version` : `build` (le binaire s'est nommé lui-même), `install-manifest` (la version enregistrée à l'installation, pour un build qui annonce le build 0), `fingerprint` (les fichiers d'un programme) ou `unknown` ; absent des enregistrements antérieurs au 6 novembre 2026 |
| `placement` | comment le travail a été placé (périphériques, répartitions, fils) ou quelles entrées ont servi |
| `metrics` | valeurs mesurées, `null` quand une valeur n'a pas pu être mesurée |
| `hardware` | résumé matériel public, ou `null` |
| `notes` | texte libre ; `failed: ...` signale une mesure qui a échoué |

Principales métriques par type :

| Type | Métriques |
|---|---|
| `speed` | `pp_tokens_per_s`, `tg_tokens_per_s`, `pp_stddev`, `tg_stddev`, `vram_peak_mb`, `vram_process_peak_mb`, `ram_peak_mb` |
| `fidelity` | `ppl`, `kld`, `same_top_p` (`placement` contient aussi `reference`, `dataset`, `context` et `chunks` ; les enregistrements antérieurs à #80 ne contiennent que ces quatre champs, sans les périphériques ni les couches) |
| `program` | `n_inputs`, `first_response_s`, `latency_p50_ms`, `latency_p95_ms`, `throughput_per_s`, `total_s`, `peak_rss_mb` |

`hardware/<alias>.json` contient l'`alias`, la famille d'`os` et, sauf si la politique de
confidentialité l'interdit, `cpu`, `ram` et `gpus`.

### Champs de mémoire

Les valeurs de mémoire sont en Mio. `vram_peak_mb` et `ram_peak_mb` sont des pics
d'**augmentation** : le plus haut niveau relevé pendant la mesure, toutes les
demi-secondes, moins le niveau mesuré juste avant. Les autres champs sont des pics de la
mémoire utilisée par les processus de la mesure elle-même, qui n'existaient pas avant. Un
pic plus court que l'intervalle de relevé peut échapper à la mesure.

| Champ | Ce qu'il mesure | `0` signifie | `null` signifie |
|---|---|---|---|
| `vram_peak_mb` | la mémoire utilisée sur **l'ensemble des GPU NVIDIA**, pour tout le système, lue avec `nvidia-smi` ; aucun autre GPU n'est couvert | aucune augmentation sur un GPU NVIDIA, comme pour une mesure sur le CPU ou sur un GPU intégré : c'est une mesure, pas « aucune mémoire vidéo » | `nvidia-smi` n'est pas disponible |
| `vram_process_peak_mb` | la mémoire utilisée sur les GPU NVIDIA par les **processus lancés par cette mesure** (le moteur), lue avec `nvidia-smi --query-compute-apps` ; les autres programmes ne comptent pas ; absent des enregistrements antérieurs à #12 | les processus de la mesure n'ont utilisé aucun GPU NVIDIA, comme pour une mesure sur le CPU ou sur un GPU intégré | `nvidia-smi` n'est pas disponible, ou le pilote a masqué la valeur au moins une fois : Windows peut afficher `[N/A]` pour les GPU de portables et grand public (mode WDDM) |
| `ram_peak_mb` | la RAM utilisée par **tout le système**, lue avec psutil ; elle comprend la mémoire qu'un GPU intégré emprunte à la RAM, et celle de tout autre programme | aucune augmentation | psutil n'est pas disponible |
| `peak_rss_mb` | la mémoire résidente des **processus du programme lui-même** (enregistrements de programmes seulement) | | non mesurable |

`vram_peak_mb` et `ram_peak_mb` décrivent tout le système : fermez les autres programmes
avant de mesurer. Leur sens fait partie du format 1 : mesurer autre chose passe par un
nouveau champ ou une nouvelle version du format, jamais par le même nom. C'est pourquoi la
VRAM des processus du moteur a son propre champ, `vram_process_peak_mb`.

## Version du format

`edge-smith-archive.json` nomme l'organisation de l'archive :

```json
{
  "format": 1,
  "producer": "edge-smith"
}
```

Le numéro ne change que si l'organisation ou le sens d'un champ change d'une façon qui
tromperait un lecteur ; ajouter un champ ne le change pas. edge-smith refuse d'ajouter des
résultats à une archive d'un autre format.

## Lire l'archive depuis un autre outil

Un outil qui analyse les résultats, par exemple pour recommander un modèle selon l'appareil,
n'a besoin que de l'archive, pas d'edge-smith :

1. trouver l'archive grâce à `EDGE_SMITH_RESULTS_ARCHIVE` ;
2. vérifier que `edge-smith-archive.json` annonce un format qu'il comprend ;
3. lire chaque fichier `*/*.jsonl` ligne par ligne, en ignorant les champs qu'il ne connaît
   pas.

Il doit considérer l'archive en lecture seule : edge-smith est son seul rédacteur.
