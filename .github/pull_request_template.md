## What / Quoi

<!-- One or two sentences. Link the issue: Closes #123 -->

## Checklist

- [ ] Tests written first, and failing before the change (TDD) / tests écrits d'abord
- [ ] `poetry run ruff check . && poetry run ruff format --check . && poetry run mypy`
- [ ] `poetry run pytest`
- [ ] Docs updated in **both** `docs/en/` and `docs/fr/` (the sync test checks it)
- [ ] `poetry run edge-smith guard --all` finds no private information
- [ ] No new dependency, or the reason is given here (edge-smith reuses before it builds)
