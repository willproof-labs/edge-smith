# edge-smith

*[English version](README.md)*

<!-- Badges : à décommenter quand le dépôt devient public (voir « Rendre public » dans DEVELOPMENT).
[![CI](https://github.com/willproof-labs/edge-smith/actions/workflows/ci.yml/badge.svg)](https://github.com/willproof-labs/edge-smith/actions/workflows/ci.yml)
![License](https://img.shields.io/github/license/willproof-labs/edge-smith)
![Python](https://img.shields.io/badge/python-3.11%20%7C%203.12%20%7C%203.13-blue)
-->

**Trouver le meilleur petit modèle d'IA que vos appareils peuvent vraiment faire tourner :
mesuré sur votre propre matériel, pas deviné.**

## Pourquoi edge-smith

Une application d'IA qui tourne à 100 % sur l'appareil doit choisir un modèle, une
quantification et une façon de répartir le travail entre le CPU, le GPU dédié et le GPU
intégré. Chaque choix échange de la qualité contre de la vitesse et de la mémoire, et la
bonne réponse dépend de la machine.

- **Pour** les développeurs d'applications d'IA embarquée sur PC, Mac, téléphones et
  tablettes.
- **Le problème** : les benchmarks publiés viennent d'autres machines, et disent rarement
  combien de qualité coûte réellement un modèle plus petit ou une quantification.
- **La réponse** : edge-smith mesure vitesse, mémoire et fidélité sur vos propres appareils,
  explore comment y répartir un modèle, et montre les meilleurs compromis sur un front de
  Pareto.
- **La différence** : les résultats sont reproductibles (moteurs vérifiés, modèles avec
  empreinte, configurations versionnées), le labo est sécurisé par défaut et les machines
  restent anonymes : les résultats de plusieurs appareils peuvent être partagés et comparés.

Les modèles de langage sont mesurés aujourd'hui avec llama.cpp ; d'autres familles de modèles
(voix, vision) ont vocation à s'y brancher comme nouveaux moteurs.

## Fonctionnalités

- **Moteurs vérifiés** : builds officielles de llama.cpp (CPU, CUDA, Vulkan, SYCL...)
  installées seulement si leur empreinte SHA-256 correspond à celle publiée par GitHub.
- **Vitesse et fidélité** : débit et pic mémoire avec `llama-bench` ; perplexité et
  divergence KL par rapport à une référence Q8_0 avec `llama-perplexity`.
- **Balayages de placement** : fichiers TOML déclaratifs qui explorent les répartitions
  GPU x iGPU x CPU, le déchargement de couches, les règles de tenseurs et le RPC.
- **Programmes locaux** : mesure n'importe quel exécutable ou fonction Python (un moteur à
  base de règles, une chaîne spaCy...) sur un lot d'entrées : première réponse, latence p50 /
  p95, débit et pic mémoire par processus.
- **Rapport de compromis** : rapport Markdown avec le front de Pareto vitesse / fidélité, par
  machine.
- **Sécurité** : éditeurs de modèles de confiance, GGUF uniquement, verrou d'empreintes,
  serveurs limités à l'adresse locale, règles de pare-feu, audit en lecture seule.
- **Confidentialité** : alias de machine aléatoire, nettoyage, inventaire privé, garde-fou de
  commit ; les résultats restent sur la machine jusqu'à leur publication dans une archive
  séparée.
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
| [Archive des résultats](docs/fr/ARCHIVE.md) | où les résultats sont publiés, et leur format |
| [Mises à niveau](docs/fr/UPGRADES.md) | ce qui demande plus de matériel, et lequel |
| [Contribuer](CONTRIBUTING.fr.md) | comment proposer un changement |

## État

La phase 1 (cœur natif) est implémentée et testée sans matériel ; son premier essai sur une
vraie machine avec GPU est la prochaine étape. La phase 2 a commencé avec le moteur de
programmes locaux ; les suites d'évaluation par tâche et l'énergie par lot suivent. Les
phases 3 à 5 (vue MLflow, évaluateurs de qualité en conteneurs, assistant de code et autres
appareils) viennent ensuite, sur le tableau du projet.

## Licence

Apache-2.0 (voir `pyproject.toml`).
