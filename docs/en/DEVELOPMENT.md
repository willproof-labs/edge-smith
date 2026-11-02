# Development

*[Version française](../fr/DEVELOPMENT.md)*

## Set-up

```powershell
poetry install
poetry run edge-smith security install-hook
poetry run pytest
```

## Test-driven development

Every change follows the same cycle:

1. **Red**: write the test that describes the new behaviour, run it, see it fail. Commit it
   alone, with a message starting with `test:`.
2. **Green**: write the simplest code that makes it pass. Commit with `feat:` or `fix:`.
3. **Refactor**: improve names and structure while the tests stay green.

The git history shows this rhythm: each `feat:` commit follows the `test:` commit that
specified it. Tests never need a GPU, a network or a particular operating system: external
programs go through a `CommandRunner` that tests replace with `tests/fakes.py`, and every
other outside dependency is injected the same way. Tests that need real hardware are marked
`hardware` and never run in CI.

## Quality gate

```powershell
poetry run ruff check .
poetry run ruff format --check .
poetry run mypy
poetry run pytest --cov=edge_smith
```

CI runs exactly these commands. Ruff checks PEP 8, import order, docstrings (Google style),
common bugs, security rules and complexity (at most 10 branches per function, against
spaghetti code). The formatter decides the layout: no discussion about style in reviews.

## Code conventions

- Code, comments, docstrings, messages and commit messages in **English**; documentation in
  **English and French**.
- One responsibility per module and per class; small functions with explicit names.
- Every public function, class and module has a docstring that explains why, not only what.
- Expected problems raise a subclass of `EdgeSmithError` with a message that says what to do;
  the command line prints it on one line.
- External programs are always run with an argument list, never through a shell.

## What mypy does

Python does not check types before running. mypy reads the type annotations
(`def resolve(self, reference: str) -> Path`) and reports, without running anything, every
place where a value of the wrong type could arrive: a `None` used as a path, a forgotten
argument, a misspelt attribute. The project uses the strict mode: every function is
annotated, so these mistakes are caught before the tests even run.

## Documentation in two languages

Every page exists in `docs/en/` and `docs/fr/`, and `README.md` and `CONTRIBUTING.md` have
`.fr.md` counterparts. `tests/test_docs.py` fails when the two versions drift apart: same
pages, same headings, same commands, same links, and every CLI command documented in both
guides. Change both languages in the same pull request.

## Continuous integration

`.github/workflows/ci.yml` runs on every push to `main` and every pull request:

- lint and strict types;
- tests on Linux, Windows and macOS, with Python 3.11, 3.12 and 3.13;
- `pip-audit` (known vulnerabilities) and gitleaks (secrets in the whole history);
- `ansible-playbook --syntax-check` on every playbook.

Workflows have a read-only token, use only first-party actions and never check out
credentials. `tests/test_automation.py` enforces these rules.

## Releases

```powershell
git tag v0.1.0
git push origin v0.1.0
```

The release workflow runs the tests, builds the package, publishes `SHA256SUMS` and a signed
build provenance attestation, then creates the GitHub release. Nothing goes to PyPI.

## Dependency updates

Dependabot opens weekly pull requests for GitHub Actions and Python packages. CI runs on
each; review the changelog, then merge. After merging, run `poetry install` locally.

## Self-hosted benchmark runner

`.github/workflows/benchmark.yml` runs a sweep on your own machine through a self-hosted
runner labelled `edge-smith`. It is refused on public repositories, because anyone could then
run code on your machine through a pull request, and it stays off until you set the
repository variable `EDGE_SMITH_SELF_HOSTED` to `true`.

## GitHub project

The backlog (labels, milestones per phase, issues) is versioned in
`.github/project/backlog.toml`. The bootstrap script creates it on GitHub with `gh`; it
prints the plan by default and changes nothing until `--apply`:

```powershell
gh auth login
gh auth refresh -s project
poetry run python scripts/bootstrap_github_project.py --repo YOUR-ACCOUNT/edge-smith
poetry run python scripts/bootstrap_github_project.py --repo YOUR-ACCOUNT/edge-smith --apply
```

It is idempotent: labels are updated, existing milestones and issues (same title) are left
alone. Issue forms and the pull request checklist live in `.github/`.
