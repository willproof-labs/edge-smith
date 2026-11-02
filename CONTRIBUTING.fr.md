# Contribuer

*[English version](CONTRIBUTING.md)*

Merci de votre aide. edge-smith reste petit à dessein : il ne construit que ce que les outils
existants ne font pas déjà ; la première question pour tout changement est donc « quel outil
fait déjà une partie de cela ? ».

## Langues

- Code, commentaires, docstrings, messages et messages de commit : **anglais**.
- Documentation : **anglais et français**, modifiés ensemble dans la même pull request ; un
  test échoue quand ils divergent.

## Démarche

1. Ouvrez une issue (formulaire bug, fonctionnalité ou expérience) ou prenez-en une sur le
   tableau.
2. Écrivez d'abord le test qui échoue et committez-le (`test: ...`).
3. Faites-le passer (`feat: ...` ou `fix: ...`), puis remaniez.
4. Lancez le contrôle qualité :

```powershell
poetry run ruff check .
poetry run ruff format --check .
poetry run mypy
poetry run pytest
poetry run edge-smith guard --all
```

5. Ouvrez la pull request et remplissez sa checklist.

Détails : [docs/fr/DEVELOPMENT.md](docs/fr/DEVELOPMENT.md).

## Partager des résultats

Les résultats sont bienvenus : lancez un balayage, vérifiez `results/REPORT.md`, lancez
`edge-smith guard --all`, et ne committez que vos propres fichiers `results/<type>/<alias>.jsonl`.

## Sécurité

Ne signalez jamais une vulnérabilité dans une issue publique : voir
[docs/fr/SECURITY.md](docs/fr/SECURITY.md).
