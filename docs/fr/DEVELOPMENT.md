# Développement

*[English version](../en/DEVELOPMENT.md)*

## Mise en place

```powershell
poetry install
poetry run edge-smith security install-hook
poetry run pytest
```

`security install-hook` installe deux hooks git : le garde-fou de confidentialité
(pre-commit) et les conventions de commit de l'organisation (commit-msg).

## Conventions

edge-smith suit les règles de WillProof Labs, décrites dans le
[CONTRIBUTING](https://github.com/willproof-labs/.github/blob/main/CONTRIBUTING.fr.md) de
l'organisation :

- toute modification part d'une issue ; les branches s'appellent
  `type/<numéro>-description` ;
- les commits suivent Conventional Commits et référencent leur issue (`Refs #12`) ;
- les pull requests sont fusionnées par rebase uniquement, pour que l'historique « test
  d'abord » reste visible ;
- les assistants IA sont déclarés : ce projet est développé avec Claude (Anthropic), et
  les commits qu'il a co-écrits portent une ligne `Co-Authored-By`.

`scripts/commit_conventions.py` est une copie du vérificateur de l'organisation, utilisée
par le hook commit-msg ; la CI vérifie les mêmes règles sur chaque pull request.

Le *Rebase and merge* de GitHub réécrit les commits sur `main` : même contenu, nouveaux
identifiants. `git branch -d` refuse alors de supprimer la branche locale, qui semble non
fusionnée. Vérifiez que rien ne diffère, puis supprimez-la :

```powershell
git switch main
git pull --prune
git diff main type/12-description
git branch -D type/12-description
```

Ne supprimez avec `-D` que si `git diff` n'affiche rien.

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

## Noms et docstrings

Le code est lu par des humains et par des assistants IA, y compris de petits modèles locaux
au contexte réduit. Chaque partie doit dire tout de suite **ce qu'elle fait**, **pourquoi**
elle existe, et ce qu'elle **ne fait pas**. Les noms restent courts ; l'explication va dans
des docstrings aux sections fixes, toujours au même endroit, pour qu'un lecteur suive un
chemin clair dans le code.

**Les noms** décrivent un comportement en 5 mots au plus, 10 au maximum (sans compter
`test_`) : `test_old_records_still_load`, et non
`test_records_archived_before_the_version_source_existed_still_load`.

**Les docstrings** reprennent la structure des éléments de travail agiles, d'après l'article
[Introducing BDD](https://dannorth.net/blog/introducing-bdd/) de Dan North (2006), qui
proposait des noms de tests écrits comme des phrases, des user stories (*As a / I want /
so that*) et des scénarios *Given / When / Then* :

| Niveau | Élément agile | Docstring |
|---|---|---|
| Module | Epic | ligne de résumé (le comportement), puis `Why:`, `Role:` et `Not here:` |
| Classe ou fonction publique | Story | ligne de résumé, puis `Why:` quand la raison n'est pas évidente, puis les sections du style Google (`Args:`, `Returns:`, `Raises:`) |
| Fonction privée | Task | une ligne |
| Test | Critère d'acceptation | le nom donne le comportement ; la docstring donne le contexte (*Given / When / Then* quand c'est utile) et l'issue |

```python
"""Measure peak memory while a benchmark runs.

Why: llama-bench reports speed, not memory.
Role: samples NVIDIA VRAM and system RAM and reports the peak increase; samples the VRAM of
the run's own processes and reports its peak (#12).
Not here: GPUs other than NVIDIA.
"""
```

```python
def test_old_records_still_load() -> None:
    """Records archived before #40 have no engine_version_source.

    Given a line written before the field existed, when it is loaded,
    then the source reads as None and the record round-trips unchanged.
    """
```

`Not here:` indique où chercher à la place, ce qui évite à un lecteur de chercher au mauvais
endroit. N'écrivez pas ce qu'un outil sait calculer, comme la liste des modules qui importent
celui-ci : elle se périmerait. La règle s'applique au nouveau code ; le code existant la suit
quand on le modifie. Les docstrings restent en anglais, comme tout le code.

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
- `pip-audit` (vulnérabilités connues) ;
- les workflows partagés de l'organisation : conventions de commit et gitleaks (secrets
  dans tout l'historique) ;
- `ansible-playbook --syntax-check` sur chaque playbook.

Les workflows ont un jeton en lecture seule, n'utilisent que des actions officielles et les
workflows réutilisables de l'organisation, tous épinglés par SHA de commit avec leur version
en commentaire, et ne conservent jamais d'identifiants après le
checkout. `tests/test_automation.py` impose ces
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

La graine du backlog (jalons par phase, issues) est versionnée dans
`.github/project/backlog.toml`, et les étiquettes propres à edge-smith dans
`.github/labels.toml`. Les outils de l'organisation les créent sur GitHub, depuis un clone
de `willproof-labs/.github` ; ils affichent le plan et ne changent rien sans `--apply` :

```bash
gh auth refresh -s project
python -m tools.setup_repository --repo willproof-labs/edge-smith --product --labels ../edge-smith/.github/labels.toml --apply
python -m tools.bootstrap_project --repo willproof-labs/edge-smith --title edge-smith --backlog ../edge-smith/.github/project/backlog.toml --apply
```

Une fois le tableau créé, supprimez la graine dans un commit qui référence l'issue
d'amorçage : à partir de là, le backlog, ce sont les issues. Les formulaires d'issues et la
checklist des pull requests viennent de l'organisation.

## Rendre public

edge-smith reste privé jusqu'à une première version qui tourne sur du vrai matériel, et tant
que des résultats peuvent entrer dans le dépôt (#36). Ensuite :

- [ ] vérifier qu'aucun fichier de résultats n'a jamais été committé :
  `git log --all -- results/` n'affiche rien
- [ ] choisir la licence (Apache-2.0 est proposée) et ajouter le fichier `LICENSE`
- [ ] protéger `main` : pull requests seulement, vérifications obligatoires
- [ ] décommenter le bloc de badges des deux README
- [ ] ajouter edge-smith à la page d'accueil de l'organisation, dans les deux langues
