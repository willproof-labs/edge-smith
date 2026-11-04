# Contribuer

*[English version](CONTRIBUTING.md)*

Merci de votre aide. edge-smith reste petit à dessein : il ne construit que ce que les outils
existants ne font pas déjà ; la première question pour tout changement est donc « quel outil
fait déjà une partie de cela ? ».

Les règles communes à tous les dépôts de WillProof Labs (issues, noms de commits et de
branches, développement piloté par les tests, fusion par rebase uniquement, définition de
« terminé ») sont dans le
[CONTRIBUTING de l'organisation](https://github.com/willproof-labs/.github/blob/main/CONTRIBUTING.fr.md).
Cette page ajoute ce qui est propre à edge-smith.

## Langues

- Code, commentaires, docstrings, messages et messages de commit : **anglais**.
- Documentation : **anglais et français**, modifiés ensemble dans la même pull request ; un
  test échoue quand ils divergent.

## Démarche

1. Ouvrez une issue (formulaire bug, fonctionnalité ou expérience) ou prenez-en une sur le
   tableau, puis créez une branche `type/<issue>-description`.
2. Installez une fois les hooks git : `poetry run edge-smith security install-hook`
   (garde-fou de confidentialité et conventions de commit).
3. Écrivez d'abord le test qui échoue et committez-le (`test: ...`, avec `Refs #<issue>`).
4. Faites-le passer (`feat: ...` ou `fix: ...`), puis remaniez.
5. Lancez le contrôle qualité :

```powershell
poetry run ruff check .
poetry run ruff format --check .
poetry run mypy
poetry run pytest
poetry run edge-smith guard --all
```

6. Ouvrez la pull request et remplissez sa checklist.

Détails : [docs/fr/DEVELOPMENT.md](docs/fr/DEVELOPMENT.md).

## Travailler avec des assistants IA

edge-smith est développé avec Claude (Anthropic). Les commits écrits avec un assistant le
disent par une ligne `Co-Authored-By`, et la checklist des pull requests demande ce qui a
été généré et comment cela a été vérifié. Un humain relit et assume chaque changement.

## Partager des résultats

Les résultats ne sont pas versionnés dans ce dépôt : `results/` reste sur chaque machine.
Pour les garder, lancez `edge-smith results publish`, qui vérifie qu'ils ne contiennent rien
de privé et les copie dans votre archive de résultats (voir
[docs/fr/ARCHIVE.md](docs/fr/ARCHIVE.md)). Pour partager des résultats avec le projet,
ouvrez une issue en décrivant la machine et les conditions.

## Sécurité

Ne signalez jamais une vulnérabilité dans une issue publique : voir
[docs/fr/SECURITY.md](docs/fr/SECURITY.md).
