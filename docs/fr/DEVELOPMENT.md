# Développement

*[English version](../en/DEVELOPMENT.md)*

## Mise en place

```powershell
poetry install
poetry run edge-smith security install-hook
poetry run pytest
```

## Développement piloté par les tests (TDD)

Chaque changement suit le même cycle :

1. **Rouge** : écrire le test qui décrit le nouveau comportement, le lancer, le voir échouer.
   Le committer seul, avec un message qui commence par `test:`.
2. **Vert** : écrire le code le plus simple qui le fait passer. Committer avec `feat:` ou
   `fix:`.
3. **Remanier** : améliorer noms et structure pendant que les tests restent verts.

L'historique git montre ce rythme : chaque commit `feat:` suit le commit `test:` qui l'a
spécifié. Les tests n'ont jamais besoin d'un GPU, du réseau ou d'un système d'exploitation
particulier : les programmes externes passent par un `CommandRunner` que les tests remplacent
par `tests/fakes.py`, et toutes les autres dépendances extérieures sont injectées de la même
façon. Les tests qui ont besoin du vrai matériel sont marqués `hardware` et ne tournent
jamais en CI.

## Contrôle qualité

```powershell
poetry run ruff check .
poetry run ruff format --check .
poetry run mypy
poetry run pytest --cov=edge_smith
```

La CI lance exactement ces commandes. Ruff vérifie la PEP 8, l'ordre des imports, les
docstrings (style Google), les bugs courants, les règles de sécurité et la complexité (au plus
10 branches par fonction, contre le code spaghetti). Le formateur décide de la mise en page :
pas de débat de style en revue.

## Conventions de code

- Code, commentaires, docstrings, messages et messages de commit en **anglais** ;
  documentation en **anglais et en français**.
- Une responsabilité par module et par classe ; de petites fonctions aux noms explicites.
- Chaque fonction, classe et module public a une docstring qui explique pourquoi, pas
  seulement quoi.
- Les problèmes attendus lèvent une sous-classe d'`EdgeSmithError` avec un message qui dit quoi
  faire ; la ligne de commande l'affiche sur une ligne.
- Les programmes externes sont toujours lancés avec une liste d'arguments, jamais par un shell.

## Ce que fait mypy

Python ne vérifie pas les types avant l'exécution. mypy lit les annotations de type
(`def resolve(self, reference: str) -> Path`) et signale, sans rien exécuter, chaque endroit
où une valeur du mauvais type pourrait arriver : un `None` utilisé comme chemin, un argument
oublié, un attribut mal orthographié. Le projet utilise le mode strict : chaque fonction est
annotée, ces erreurs sont donc attrapées avant même les tests.

## Documentation en deux langues

Chaque page existe dans `docs/en/` et `docs/fr/`, et `README.md` et `CONTRIBUTING.md` ont leurs
équivalents `.fr.md`. `tests/test_docs.py` échoue quand les deux versions divergent : mêmes
pages, mêmes titres, mêmes commandes, mêmes liens, et chaque commande de la CLI documentée
dans les deux guides. Modifiez les deux langues dans la même pull request.

## Intégration continue

`.github/workflows/ci.yml` tourne à chaque push sur `main` et à chaque pull request :

- lint et types stricts ;
- tests sous Linux, Windows et macOS, avec Python 3.11, 3.12 et 3.13 ;
- `pip-audit` (vulnérabilités connues) et gitleaks (secrets dans tout l'historique) ;
- `ansible-playbook --syntax-check` sur chaque playbook.

Les workflows ont un jeton en lecture seule, n'utilisent que des actions officielles et ne
conservent jamais d'identifiants après le checkout. `tests/test_automation.py` impose ces
règles.

## Versions publiées

```powershell
git tag v0.1.0
git push origin v0.1.0
```

Le workflow de release lance les tests, construit le paquet, publie `SHA256SUMS` et une
attestation de provenance signée, puis crée la release GitHub. Rien ne part sur PyPI.

## Mises à jour des dépendances

Dependabot ouvre chaque semaine des pull requests pour les GitHub Actions et les paquets
Python. La CI tourne sur chacune ; lisez le changelog, puis fusionnez. Ensuite, lancez
`poetry install` en local.

## Runner auto-hébergé pour les benchmarks

`.github/workflows/benchmark.yml` lance un balayage sur votre propre machine via un runner
auto-hébergé portant l'étiquette `edge-smith`. Il est refusé sur les dépôts publics, car
n'importe qui pourrait alors exécuter du code sur votre machine via une pull request, et il
reste éteint tant que la variable de dépôt `EDGE_SMITH_SELF_HOSTED` ne vaut pas `true`.

## Projet GitHub

Le backlog (étiquettes, jalons par phase, issues) est versionné dans
`.github/project/backlog.toml`. Le script d'amorçage le crée sur GitHub avec `gh` ; par défaut
il affiche le plan et ne change rien sans `--apply` :

```powershell
gh auth login
gh auth refresh -s project
poetry run python scripts/bootstrap_github_project.py --repo YOUR-ACCOUNT/edge-smith
poetry run python scripts/bootstrap_github_project.py --repo YOUR-ACCOUNT/edge-smith --apply
```

Il est idempotent : les étiquettes sont mises à jour, les jalons et issues existants (même
titre) ne sont pas touchés. Les formulaires d'issues et la checklist des pull requests sont
dans `.github/`.
