# edge-smith

*[English version](README.md)*

[![CI](https://github.com/willproof-labs/edge-smith/actions/workflows/ci.yml/badge.svg)](https://github.com/willproof-labs/edge-smith/actions/workflows/ci.yml)
![License](https://img.shields.io/github/license/willproof-labs/edge-smith)
![Python](https://img.shields.io/badge/python-3.11%20%7C%203.12%20%7C%203.13-blue)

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

## Pourquoi « smith »

En anglais, un *smith* est un artisan du métal. Ici, c'est plutôt un mécanicien.

Il y a longtemps, un de mes managers m'a dit : « Tu ne fonctionnes pas comme un chercheur ou
un ingénieur, mais plutôt comme un mécanicien : c'est quand tu as les mains dans le moteur
que tu comprends comment il fonctionne, pas en lisant les avis ou la notice. » J'ai intégré
cette philosophie dans mon travail : toujours vérifier, toujours tester, toujours challenger,
sur mes données, dans mon contexte. Oui, c'est plus long. Oui, ça a déjà été fait. Mais ça
m'a toujours apporté une vraie compétence, et un œil critique qui influence toute ma
carrière.

edge-smith, c'est moi qui me méfie de la confiance aveugle dans les grands modèles.
edge-smith, c'est moi qui veux mettre les mains dedans, et savoir comment fonctionnent
réellement les LLM et à quoi ils servent. edge-smith, c'est moi qui n'ai pas les moyens
d'acheter des machines hors de prix, ou de payer des abonnements que je ne suis pas sûr de
rentabiliser. edge-smith, c'est moi qui veux donner des conseils éclairés, et pas juste un
« Trust me, bro ». edge-smith, c'est moi qui cherche à savoir jusqu'où on peut aller, avec
trois bouts de ficelle, sans compromettre ma sécurité, ma vie privée et ma crédibilité.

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
  commit ; les résultats restent sur la machine jusqu'à ce que vous les archiviez à
  part.
- **Automatisation** : CI/CD GitHub Actions, déploiement et collecte des résultats avec
  Ansible, un tableau de projet GitHub dont les issues sont le backlog.

## Démarrage rapide

Il faut Python 3.11 à 3.13, [Poetry](https://python-poetry.org/) 2 et git, sous Windows,
Linux ou macOS ([Guide, section 1](docs/fr/GUIDE.md#1-ce-quil-faut)). edge-smith n'est pas
sur PyPI : installez-le depuis ce dépôt, ou depuis les fichiers d'une
[release vérifiable](https://github.com/willproof-labs/edge-smith/releases).

```powershell
git clone https://github.com/willproof-labs/edge-smith.git
cd edge-smith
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
| [Archive des résultats](docs/fr/ARCHIVE.md) | où les résultats sont archivés, et leur format |
| [Mises à niveau](docs/fr/UPGRADES.md) | ce qui demande plus de matériel, et lequel |
| [Contribuer](CONTRIBUTING.fr.md) | comment proposer un changement |

## État et feuille de route

**v0.1.0**, la première version publique, [publiée](https://github.com/willproof-labs/edge-smith/releases/tag/v0.1.0) le 22 décembre 2026
([#15](https://github.com/willproof-labs/edge-smith/issues/15)) : le cœur natif, mesuré sur un vrai portable avec un CPU,
un GPU NVIDIA et un GPU intégré Intel. Chaque fichier de la release porte une attestation de
provenance signée : `gh attestation verify <fichier> --repo willproof-labs/edge-smith`
vérifie qu'il a été construit par le workflow de release de ce dépôt.

- Moteurs llama.cpp vérifiés et modèles à empreinte, épinglés sur des versions exactes.
- Vitesse et pic de mémoire (pour tout le système, et par processus quand le pilote le
  fournit), fidélité par rapport à une référence Q8_0, balayages de placement et rapport de
  compromis.
- Programmes locaux, mesurés comme les moteurs.
- Une archive des résultats séparée, dans un format documenté.
- Contrôles de sécurité et de confidentialité, avec un audit en lecture seule.

**v0.2.0** ([#51](https://github.com/willproof-labs/edge-smith/issues/51)) : choisir un modèle pour du travail de code en local.

- D'abord, llama.cpp b13549 mesuré face à b11960, avant de changer la build épinglée
  ([#76](https://github.com/willproof-labs/edge-smith/issues/76)).
- Gemma 4 QAT et de petits modèles de code dans le catalogue ([#48](https://github.com/willproof-labs/edge-smith/issues/48)).
- HumanEval+ dans un bac à sable isolé, sans réseau et sans repli sur l'hôte
  ([#19](https://github.com/willproof-labs/edge-smith/issues/19)).
- La mémoire GPU par processus sous Windows, et la mémoire qu'un GPU intégré emprunte à la
  RAM ([#50](https://github.com/willproof-labs/edge-smith/issues/50)).

**v0.3.0** ([jalon](https://github.com/willproof-labs/edge-smith/milestone/7)) : qualité des tâches et campagnes répétables.

- Suites d'évaluation par tâche avec un seuil de qualité, à commencer par l'analyse de
  sentiment ([#28](https://github.com/willproof-labs/edge-smith/issues/28)).
- Un spike limité dans le temps pour choisir comment conserver et relancer les campagnes de
  test : MLflow ou un outil plus léger ([#77](https://github.com/willproof-labs/edge-smith/issues/77)).
- Des mesures marquées comme exclues, avec leur raison, tenues à l'écart des conclusions
  ([#78](https://github.com/willproof-labs/edge-smith/issues/78)).
- L'énergie par lot ([#29](https://github.com/willproof-labs/edge-smith/issues/29)) et la fidélité sur un corpus français
  ([#31](https://github.com/willproof-labs/edge-smith/issues/31)).

**Plus tard** ([jalon](https://github.com/willproof-labs/edge-smith/milestone/8)) : d'autres évaluateurs de qualité en conteneurs, un
assistant de code local et d'autres appareils : Mac, Android, iPhone. Chaque version a son
propre [jalon](https://github.com/willproof-labs/edge-smith/milestones).

## Licence

Apache-2.0 : voir [LICENSE](LICENSE).
