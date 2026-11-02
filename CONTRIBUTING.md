# Contributing

*[Version française](CONTRIBUTING.fr.md)*

Thank you for helping. edge-smith stays small on purpose: it builds only what existing tools
do not already do, so the first question for any change is "which tool already does part of
this?".

## Languages

- Code, comments, docstrings, messages and commit messages: **English**.
- Documentation: **English and French**, changed together in the same pull request; a test
  fails when they drift apart.

## Workflow

1. Open an issue (bug, feature or experiment form) or pick one from the board.
2. Write the failing test first and commit it (`test: ...`).
3. Make it pass (`feat: ...` or `fix: ...`), then refactor.
4. Run the quality gate:

```powershell
poetry run ruff check .
poetry run ruff format --check .
poetry run mypy
poetry run pytest
poetry run edge-smith guard --all
```

5. Open the pull request and fill in its checklist.

Details: [docs/en/DEVELOPMENT.md](docs/en/DEVELOPMENT.md).

## Sharing results

Results are welcome: run a sweep, check `results/REPORT.md`, run `edge-smith guard --all`, and
commit only your own `results/<kind>/<alias>.jsonl` files.

## Security

Never report a vulnerability in a public issue: see [docs/en/SECURITY.md](docs/en/SECURITY.md).
