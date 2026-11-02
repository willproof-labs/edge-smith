# edge-smith

*[English version](README.md)*

Un laboratoire de benchmark reproductible et axé sécurité pour petits modèles de langage
(SLM) exécutés entièrement sur votre propre matériel : CPU, GPU dédié et GPU intégré, seuls ou
combinés.

edge-smith répond à des questions concrètes avant de construire une application d'IA embarquée :
quel modèle et quelle quantification gardent assez de qualité, à quelle vitesse ils tournent
sur chaque périphérique, et si répartir un modèle entre le GPU dédié, l'iGPU et le CPU vaut le
coup. Il mesure avec les outils de llama.cpp, garde les résultats exempts de tout ce qui
identifie votre machine, et agrège les résultats de plusieurs appareils.

## Fonctionnalités

- **Moteurs vérifiés** : builds officielles de llama.cpp (CPU, CUDA, Vulkan, SYCL...)
  installées seulement si leur empreinte SHA-256 correspond à celle publiée par GitHub.
- **Vitesse et fidélité** : débit et pic mémoire avec `llama-bench` ; perplexité et
  divergence KL par rapport à une référence Q8_0 avec `llama-perplexity`.
- **Balayages de placement** : fichiers TOML déclaratifs qui explorent les répartitions
  GPU x iGPU x CPU, le déchargement de couches, les règles de tenseurs et le RPC.
- **Rapport de compromis** : rapport Markdown avec le front de Pareto vitesse / fidélité, par
  machine.
- **Sécurité** : éditeurs de modèles de confiance, GGUF uniquement, verrou d'empreintes,
  serveurs limités à l'adresse locale, règles de pare-feu, audit en lecture seule.
- **Confidentialité** : alias de machine aléatoire, nettoyage, inventaire privé, garde-fou de
  commit.
- **Automatisation** : CI/CD GitHub Actions, déploiement et collecte des résultats avec
  Ansible, backlog de projet GitHub versionné.

## Démarrage rapide

```powershell
git clone https://github.com/YOUR-ACCOUNT/edge-smith.git
cd edge-smith
poetry lock
poetry install
poetry run edge-smith init
poetry run edge-smith quickstart
```

## Documentation

| Page | Contenu |
|---|---|
| [Guide](docs/fr/GUIDE.md) | pas à pas, chaque commande |
| [Architecture](docs/fr/ARCHITECTURE.md) | modules, flux de données, journal des décisions |
| [Sécurité](docs/fr/SECURITY.md) | menaces, parades, confidentialité, l'audit |
| [Développement](docs/fr/DEVELOPMENT.md) | TDD, contrôle qualité, CI/CD, projet GitHub |
| [Déploiement](docs/fr/DEPLOYMENT.md) | Ansible sur plusieurs machines |
| [Mises à niveau](docs/fr/UPGRADES.md) | ce qui demande plus de matériel, et lequel |
| [Contribuer](CONTRIBUTING.fr.md) | comment proposer un changement |

## État

La phase 1 (cœur natif) est implémentée et testée sans matériel ; son premier essai sur une
vraie machine avec GPU est la prochaine étape. Les phases 2 à 4 (vue MLflow, évaluateurs de
qualité en conteneurs, assistant de code et autres appareils) sont planifiées dans
`.github/project/backlog.toml`.

## Licence

Apache-2.0 (voir `pyproject.toml`).
