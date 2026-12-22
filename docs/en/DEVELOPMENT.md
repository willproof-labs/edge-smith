# Development

*[Version française](../fr/DEVELOPMENT.md)*

## Set-up

```powershell
poetry install
poetry run edge-smith security install-hook
poetry run pytest
```

`security install-hook` installs two git hooks: the privacy guard (pre-commit) and the
commit conventions of the organization (commit-msg).

## Conventions

edge-smith follows the rules of WillProof Labs, described in the organization's
[CONTRIBUTING](https://github.com/willproof-labs/.github/blob/main/CONTRIBUTING.md):

- every change starts from an issue; branches are named `type/<issue>-description`;
- commits follow Conventional Commits and reference their issue (`Refs #12`);
- pull requests are merged with rebase only, so the test-first history stays visible;
- AI assistants are declared: this project is developed with Claude (Anthropic), and
  the commits it co-wrote carry a `Co-Authored-By` trailer. Older commits also carry a
  `Claude-Session` link to the conversation that wrote them: those conversations stay
  private, and new commits no longer add the link.

`scripts/commit_conventions.py` is a copy of the organization's checker, used by the
commit-msg hook; the CI checks the same rules on every pull request.

GitHub's *Rebase and merge* rewrites the commits on `main`: same content, new identifiers.
`git branch -d` then refuses to delete the local branch, which looks unmerged. Check that
nothing differs, then delete it:

```powershell
git switch main
git pull --prune
git diff main type/12-description
git branch -D type/12-description
```

Delete with `-D` only when `git diff` prints nothing.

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

## Names and docstrings

Code is read by people and by AI assistants, including small local models with little
context. Each part must say at once **what** it does, **why** it exists, and what it does
**not** do. Names stay short; the explanation goes in docstrings with fixed sections, always
in the same place, so that a reader can follow a clear path through the code.

**Names** describe behaviour in 5 words or fewer, 10 at most (`test_` not counted):
`test_old_records_still_load`, not
`test_records_archived_before_the_version_source_existed_still_load`.

**Docstrings** take the structure of agile work items, after Dan North's
[Introducing BDD](https://dannorth.net/blog/introducing-bdd/) (2006), which proposed test
names written as sentences, user stories (*As a / I want / so that*) and *Given / When /
Then* scenarios:

| Level | Agile item | Docstring |
|---|---|---|
| Module | Epic | summary line (the behaviour), then `Why:`, `Role:` and `Not here:` |
| Public class or function | Story | summary line, then `Why:` when the reason is not obvious, then the Google-style sections (`Args:`, `Returns:`, `Raises:`) |
| Private function | Task | one line |
| Test | Acceptance criterion | the name states the behaviour; the docstring gives the context (*Given / When / Then* when it helps) and the issue |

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

`Not here:` tells where to look instead, which saves a reader from searching in the wrong
place. Do not write what a tool can compute, such as the list of modules that import this
one: it goes stale. The rule applies to new code; existing code follows it when it is
changed.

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
- `pip-audit` (known vulnerabilities);
- the organization's shared workflows: commit conventions and gitleaks (secrets in the
  whole history);
- `ansible-playbook --syntax-check` on every playbook.

Workflows have a read-only token, use only first-party actions and the organization's
reusable workflows, all pinned by commit SHA with their version in a comment, and never check
out credentials. `tests/test_automation.py` enforces these rules.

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

That guard protects this workflow only. A pull request can change any workflow, and the
`pull_request` event runs the pull request's own version, so a fork could send a job to a
registered runner. Before a repository goes public, unregister its self-hosted runners and
delete the variable.

## GitHub project

The backlog is the issues of the `edge-smith` board. The board was created from a
seed with the organization's `tools.bootstrap_project`, then the seed was deleted (#53), as
the organization's rule asks: there is one source of truth.

The labels specific to edge-smith stay versioned in `.github/labels.toml`. The
organization's tool applies them, from a clone of `willproof-labs/.github`; it prints the
plan and changes nothing until `--apply`:

```bash
python -m tools.setup_repository --repo willproof-labs/edge-smith --product --labels ../edge-smith/.github/labels.toml --apply
```

Issue forms and the pull request checklist come from the organization.

## Going public

edge-smith goes public once a first version runs on real hardware and results can no
longer enter the repository (#36). The checklist (#26), valid for any repository of the
organization:

Before
- [ ] no result or private file was ever committed: `git log --all -- results/ private/`
  prints nothing
- [ ] every dependency's licence is compatible with the project's: Insights → Dependency
  graph → Export SBOM
- [ ] a `LICENSE` file matches the licence declared in `pyproject.toml`
- [ ] badges shown, documentation clones the organization's repository, no backlog seed left
- [ ] no self-hosted runner is registered (Settings → Actions → Runners) and the
  `EDGE_SMITH_SELF_HOSTED` variable is deleted
- [ ] workflow runs whose logs or artifacts must not become public are deleted: the
  benchmark runs and their artifacts first, then a skim of the other logs
- [ ] issues, pull requests and their comments are read again: they become public with the
  repository (the board keeps its own visibility)
- [ ] the `Claude-Session` links of older commits lead to private conversations, which stay
  private
- [ ] an independent review: a fresh assistant session that has not seen the work audits a
  bundle of every branch, tag and pull request
  (`git fetch origin "+refs/pull/*/head:refs/remotes/pr/*"`, then
  `git bundle create … --all`) against this list, changes nothing and reports its findings
  on the issue

At the switch
- [ ] right after it, `main` is protected by a ruleset: pull requests only (rebase),
  required checks, no force push, no deletion (GitHub Free has no rulesets for private
  repositories)
- [ ] workflows from fork pull requests need approval for all outside contributors
  (Settings → Actions → General)
- [ ] private vulnerability reporting enabled, as `SECURITY.md` promises
- [ ] code scanning (CodeQL default setup) and secret scanning with push protection enabled
- [ ] the organization's home page lists the repository, in both languages

After
- [ ] the first release: its build provenance attestations need a public repository on our
  plan
