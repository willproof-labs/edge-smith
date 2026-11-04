# Contributing

*[Version française](CONTRIBUTING.fr.md)*

Thank you for helping. edge-smith stays small on purpose: it builds only what existing tools
do not already do, so the first question for any change is "which tool already does part of
this?".

The rules shared by every WillProof Labs repository (issues, commit and branch names,
test-driven development, rebase-only merges, Definition of Done) are in the
[organization's CONTRIBUTING](https://github.com/willproof-labs/.github/blob/main/CONTRIBUTING.md).
This page adds what is specific to edge-smith.

## Languages

- Code, comments, docstrings, messages and commit messages: **English**.
- Documentation: **English and French**, changed together in the same pull request; a test
  fails when they drift apart.

## Workflow

1. Open an issue (bug, feature or experiment form) or pick one from the board, then
   create a branch `type/<issue>-description`.
2. Install the git hooks once: `poetry run edge-smith security install-hook` (privacy guard
   and commit conventions).
3. Write the failing test first and commit it (`test: ...`, with `Refs #<issue>`).
4. Make it pass (`feat: ...` or `fix: ...`), then refactor.
5. Run the quality gate:

```powershell
poetry run ruff check .
poetry run ruff format --check .
poetry run mypy
poetry run pytest
poetry run edge-smith guard --all
```

6. Open the pull request and fill in its checklist.

Details: [docs/en/DEVELOPMENT.md](docs/en/DEVELOPMENT.md).

## Working with AI assistants

edge-smith is developed with Claude (Anthropic). Commits written with an assistant say so
with a `Co-Authored-By` line, and the pull request checklist asks what was generated and
how it was checked. A human reviews and owns every change.

## Sharing results

Results are not versioned in this repository: `results/` stays on each machine. To keep
them, run `edge-smith results archive`, which checks them for private information and copies
them to your results archive (see [docs/en/ARCHIVE.md](docs/en/ARCHIVE.md)). To share
results with the project, open an issue and describe the machine and the conditions.

## Security

Never report a vulnerability in a public issue: see [docs/en/SECURITY.md](docs/en/SECURITY.md).
