# Architecture

*[English version](../en/ARCHITECTURE.md)*

## Principes

1. **Réutiliser avant de construire.** Les mesures viennent des outils de llama.cpp, les
   évaluations de qualité de harnais reconnus. edge-smith ne construit que ce qui n'existe pas :
   l'orchestration, les balayages de placement GPU x iGPU x CPU, la couche de sécurité et de
   confidentialité, et l'agrégation des résultats de plusieurs appareils.
2. **Une responsabilité par module et par classe.** Analyser, exécuter, mesurer, stocker et
   présenter sont séparés : chaque partie se teste et se remplace seule.
3. **Tout ce qui touche le monde extérieur est injecté** : commandes, système d'exploitation,
   Hugging Face, GitHub, horloge. Toute l'application tourne en test sans GPU ni réseau.
4. **Sûr et confidentiel par défaut.** Téléchargements vérifiés, serveurs limités à l'adresse
   locale, alias de machine aléatoire, nettoyage avant toute écriture dans `results/`.
5. **Les tests d'abord.** Chaque comportement commence par un test qui échoue
   ([DEVELOPMENT.md](DEVELOPMENT.md)).

## Ce qu'edge-smith construit et ce qu'il réutilise

| Besoin | Réutilisé | Construit par edge-smith |
|---|---|---|
| Vitesse | `llama-bench` | description du placement, sonde de pic mémoire, enregistrements |
| Fidélité | `llama-perplexity` (perplexité, divergence KL) | cache de référence, enregistrements |
| Périphériques et backends | builds officielles de llama.cpp | installateur vérifié, liste des périphériques |
| Téléchargements | `huggingface_hub` | éditeurs de confiance, GGUF seul, verrou d'empreintes |
| Expériences de placement | options de llama.cpp (`-dev`, `-ts`, `-ot`, `--rpc`...) | balayages TOML déclaratifs |
| Programmes locaux (phase 2) | le code du programme lui-même | protocole par lignes, hôte Python, mémoire par processus, empreintes |
| Évaluations de qualité (phase 4) | lm-evaluation-harness, EvalPlus, BFCL via EvalScope | conteneurs isolés, nettoyage |
| Consultation des résultats (phase 3) | MLflow | export en lecture seule |
| Déploiement | Ansible, GitHub Actions | rôles, playbooks, workflows |

## Carte des modules

```text
src/edge_smith/
  cli.py  app.py  paths.py  config.py  errors.py  integrity.py  process.py
  platforms/  base.py  windows.py  linux.py  macos.py
  hardware/   facts.py  nvidia.py  inventory.py
  engines/    release.py  archive.py  installer.py  llama_cpp.py  server.py
  models/     registry.py  lockfile.py  downloader.py
  benchmarks/ datasets.py  memory.py  speed.py  fidelity.py  placement.py  pareto.py
  results/    record.py  store.py  privacy.py  archive.py
  programs/   spec.py  session.py  host.py  lock.py  bench.py
  security/   audit.py  commit_guard.py  hooks.py
  report/     markdown.py
```

| Module | Responsabilité |
|---|---|
| `cli` | lire les arguments, afficher des erreurs d'une ligne ; aucune logique |
| `app` | racine de composition : construit les objets et implémente chaque commande |
| `paths`, `config` | où sont les fichiers ; fichiers TOML transformés en dataclasses validées |
| `process` | lancer des programmes sans shell ; le point que les tests remplacent |
| `platforms` | ce qui diffère entre Windows, Linux et macOS (droits, pare-feu, matériel) |
| `hardware` | inventaire privé et résumé public |
| `engines` | installer des builds vérifiées de llama.cpp ; lignes de commande et analyse des sorties |
| `models` | résoudre `nom:QUANT`, prendre l'empreinte des fichiers, télécharger chez des éditeurs de confiance |
| `benchmarks` | vitesse, fidélité, balayages, fronts de Pareto |
| `results` | enregistrements, stockage JSON Lines, nettoyage, copie dans l'archive |
| `programs` | programmes locaux : déclaration, protocole par lignes, hôte Python autonome, empreintes, vitesse et mémoire |
| `security` | audit en lecture seule, garde-fou de commit |
| `report` | rapport Markdown à partir des fichiers de résultats |

## Flux de données

```mermaid
flowchart LR
  config[config/*.toml] --> app
  app --> engines[llama.cpp tools]
  engines --> parsers[parsers]
  parsers --> records[RunRecord]
  records --> redactor[Redactor]
  redactor --> store[results/kind/alias.jsonl]
  store --> report[results/REPORT.md]
  store --> archive[archive, results archive]
  store --> mlflow[MLflow view, phase 3]
```

## Cœur natif et conteneurs

Le cœur tourne **en natif** : les expériences de placement ont besoin de tous les
périphériques, et sous Windows un conteneur n'accède pas au GPU intégré Intel. Les conteneurs
sont réservés à ce qui ne dépend pas du périphérique et gagne à être isolé (phase 4) :
évaluateurs de qualité, un llama-server CUDA pour eux, et la vue MLflow. Ils tournent sur un
réseau interne, la vue MLflow écoute sur 127.0.0.1, et aucun conteneur ne reçoit le socket
Docker.

## Fichiers de résultats

`results/<type>/<alias>.jsonl` contient un enregistrement JSON par ligne : type, alias de la
machine, jour, modèle, moteur et version, placement, métriques, notes. Un fichier par machine
et par type : les résultats mesurés sur un portable, un téléphone et un PC fixe se
rassemblent sans conflit et s'agrègent simplement en lisant tous les fichiers. Les fichiers
font foi ; `REPORT.md` et la vue MLflow sont reconstruits à partir d'eux. Ils restent sur la
machine jusqu'à ce que `edge-smith results archive` les copie dans l'archive
([ARCHIVE.md](ARCHIVE.md)).

## Journal des décisions

### D1. Python pur plutôt que des scripts PowerShell

Le prototype était un ensemble de scripts PowerShell. Python exécute le même code sous
Windows, Linux, macOS et Android (Termux), se teste et se type, et garde une seule
implémentation.

### D2. Poetry 2 plutôt qu'uv

uv est rapide mais encore en version 0.x ; Poetry 2 est mature, suit la table standard
`[project]` et son fichier de verrouillage fige les empreintes. Les mainteneurs le
connaissent déjà.

### D3. Mesurer avec les outils de llama.cpp

`llama-bench` et `llama-perplexity` sont ce qu'utilise et publie la communauté llama.cpp ; les
réutiliser garde des chiffres comparables et évite nos propres erreurs de mesure.

### D4. Cœur natif, conteneurs seulement pour isoler

Voir « Cœur natif et conteneurs » ci-dessus.

### D5. MLflow comme vue en lecture seule

Les fichiers JSON Lines versionnés font foi ; MLflow est un export qu'on peut supprimer et
reconstruire à tout moment, jamais une base à sauvegarder.

### D6. Pas de Portainer

Portainer a besoin du socket Docker, ce qui équivaut à un accès root sur la machine. Les
profils `docker compose` suffisent pour quelques conteneurs lancés à la demande.

### D7. Configuration TOML validée au chargement

TOML fait partie de la bibliothèque standard et se lit facilement. Chaque fichier devient une
dataclass figée et chaque erreur nomme le fichier et le champ, avant le début de tout
benchmark.

### D8. La divergence KL par rapport au Q8_0 comme mesure principale de fidélité

La divergence KL détecte des différences que la perplexité cache. Les logits de référence
sont volumineux : les mesures portent par défaut sur 20 blocs de 512 tokens.

### D9. Une description du placement, deux syntaxes

`llama-bench` écrit `CUDA0/Vulkan0` et `3/1` là où les autres outils écrivent
`CUDA0,Vulkan0` et `3,1`. Une seule dataclass `Placement` produit les deux : balayages et
enregistrements ne dépendent jamais de l'outil.

### D10. Confiance à la première utilisation pour les modèles

Hugging Face ne signe pas les fichiers. Le premier téléchargement enregistre l'empreinte
SHA-256 de chaque fichier avec le commit du dépôt ; tout changement ultérieur est détecté et
refusé.

### D11. Uniquement des GitHub Actions officielles

Les workflows n'utilisent que des actions `actions/*` ; les autres outils viennent de PyPI
(figés par `poetry.lock`) ou d'une image de conteneur épinglée par digest. Les actions sont
épinglées par SHA de commit complet, avec leur version en commentaire, mise à jour par
Dependabot : un tag peut être déplacé vers un autre code, un SHA ne le peut pas.

### D12. Build SYCL fp32 sous Linux

La build fp16 est plus rapide mais calcule en demi-précision. edge-smith privilégie la qualité :
la build fp32 est celle par défaut, la fp16 peut se mesurer comme un moteur à part.

### D13. Ansible pour plusieurs machines, résultats collectés par alias

Ansible n'a besoin d'aucun agent sur les machines. Chaque machine liste ses propres fichiers
de résultats (`edge-smith results mine`) : une copie périmée des résultats d'une autre machine
n'écrase jamais une plus récente.

### D14. Conventions de l'organisation, partagées plutôt que copiées

Les formulaires d'issues, la checklist des pull requests, les règles de commit et la
recherche de secrets viennent du dépôt `willproof-labs/.github` : chaque produit suit la
même façon de travailler. Ses workflows réutilisables sont la seule exception à D11 : ils
appartiennent à l'organisation et n'utilisent eux-mêmes que des actions officielles. Ils sont
appelés par le SHA de commit d'un tag de version de ce dépôt (`v1.0.0`), jamais par une
branche, pour que Dependabot propose chaque nouvelle version. Le
vérificateur de commits est le seul fichier copié, car le hook git local doit fonctionner
hors ligne.

### D15. Les programmes locaux échangent une ligne JSON par entrée

N'importe quel programme peut être mesuré s'il lit une valeur JSON par ligne et répond par
une valeur par ligne : pas d'API de plug-in, aucune dépendance à edge-smith, n'importe quel
langage. Le programme reste lancé pendant tout le lot : le démarrage n'est payé qu'une fois
et rapporté à part du régime établi. Une fonction Python est servie par un script hôte
autonome, limité à la bibliothèque standard, dans son propre processus : la mémoire est
mesurée par arbre de processus, un plantage n'arrête jamais edge-smith, et la fonction peut
vivre dans un autre environnement virtuel. Les fichiers des programmes reçoivent une
empreinte à la première utilisation, comme les modèles (D10) ; le verrou reste dans
`private/` car il nomme des chemins locaux.

### D16. Mesurer en local, archiver délibérément

Les résultats étaient d'abord versionnés avec le code, pour que plusieurs machines les
partagent. Mais le dépôt appartient à une personne nommée : un alias cache la machine, pas son
propriétaire, et un historique public exposerait chaque mesure et chaque changement de pilote.
Les résultats restent désormais dans `results/`, que git ignore ; `edge-smith results archive`
copie ce qui mérite d'être gardé vers une archive séparée, après un contrôle de
confidentialité. L'emplacement de l'archive est une valeur relative par défaut dans
`config/results.toml`, remplacée par machine par `EDGE_SMITH_RESULTS_ARCHIVE`, et l'archive
porte une version de format : c'est le contrat avec les autres outils qui analysent les
résultats. Archiver n'est pas publier : partager une sélection de résultats avec d'autres est
une autre étape.
