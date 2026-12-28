"""Tests for the automation files: GitHub Actions workflows, Dependabot and Ansible.

These files are not Python, but a typo in them breaks CI or a deployment silently. The
tests below parse them and enforce the security rules of the project: read-only default
permissions, no third-party actions, no workflow triggered with secrets by forks, and a
self-hosted benchmark runner that can only run on a private repository.
"""

from __future__ import annotations

import re
import tomllib
from pathlib import Path
from typing import Any

import pytest

yaml = pytest.importorskip("yaml")

ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = ROOT / ".github" / "workflows"
ANSIBLE = ROOT / "deploy" / "ansible"
FIRST_PARTY_ACTIONS = re.compile(r"^(actions|github)/[\w.-]+@[0-9a-f]{40}$")
#: A reference pinned by SHA keeps its version in a comment, which Dependabot updates.
PINNED_LINE = re.compile(r"uses: [\w./-]+@[0-9a-f]{40} # v\d+\.\d+\.\d+$")
SHARED_WORKFLOW = re.compile(
    r"^willproof-labs/\.github/\.github/workflows/[\w-]+\.yml@[0-9a-f]{40}$"
)


def load(path: Path) -> Any:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def load_toml(path: Path) -> dict[str, Any]:
    return tomllib.loads(path.read_text(encoding="utf-8"))


def triggers(workflow: dict[Any, Any]) -> dict[str, Any]:
    # PyYAML reads the key "on" as the boolean True (YAML 1.1).
    value: Any = workflow.get("on", workflow.get(True))
    return value if isinstance(value, dict) else {name: None for name in value}


def steps(workflow: dict[str, Any]) -> list[dict[str, Any]]:
    return [step for job in workflow["jobs"].values() for step in job.get("steps", [])]


def workflow_files() -> list[Path]:
    return sorted(WORKFLOWS.glob("*.yml"))


# --- GitHub Actions --------------------------------------------------------------------
def test_expected_workflows_exist() -> None:
    assert {path.name for path in workflow_files()} >= {"ci.yml", "release.yml", "benchmark.yml"}


@pytest.mark.parametrize("path", workflow_files(), ids=lambda p: p.name)
def test_workflows_default_to_read_only_permissions(path: Path) -> None:
    assert load(path)["permissions"] == {"contents": "read"}


@pytest.mark.parametrize("path", workflow_files(), ids=lambda p: p.name)
def test_workflows_use_only_first_party_actions(path: Path) -> None:
    for step in steps(load(path)):
        if "uses" in step:
            assert FIRST_PARTY_ACTIONS.match(step["uses"]), step["uses"]


@pytest.mark.parametrize("path", workflow_files(), ids=lambda p: p.name)
def test_workflows_never_run_fork_code_with_secrets(path: Path) -> None:
    assert "pull_request_target" not in triggers(load(path))
    for step in steps(load(path)):
        if str(step.get("uses", "")).startswith("actions/checkout"):
            assert step.get("with", {}).get("persist-credentials") is False


def test_ci_checks_quality_on_every_os_and_python_version() -> None:
    ci = load(WORKFLOWS / "ci.yml")
    matrix = ci["jobs"]["tests"]["strategy"]["matrix"]
    commands = " ".join(str(step.get("run", "")) for step in steps(ci))

    assert set(matrix["os"]) == {"ubuntu-latest", "windows-latest", "macos-latest"}
    assert {"3.11", "3.12", "3.13"} <= set(matrix["python"])
    for command in (
        "poetry check --lock",
        "ruff check",
        "ruff format --check",
        "mypy",
        "pytest",
        "pip-audit",
        "ansible-playbook --syntax-check",
    ):
        assert command in commands, command


ORG_WORKFLOWS = "willproof-labs/.github/.github/workflows/"


def test_ci_calls_the_organization_shared_workflows() -> None:
    """CI calls the shared workflows by commit SHA, never by branch (#9).

    A branch such as main can change under the project; a SHA runs exactly the version that
    was reviewed, and Dependabot proposes each new tag of willproof-labs/.github.
    """
    jobs = load(WORKFLOWS / "ci.yml")["jobs"]
    called = sorted(job["uses"] for job in jobs.values() if "uses" in job)

    assert [name.split("@")[0] for name in called] == [
        f"{ORG_WORKFLOWS}commit-conventions.yml",
        f"{ORG_WORKFLOWS}gitleaks.yml",
    ]
    assert all(SHARED_WORKFLOW.match(name) for name in called), called


@pytest.mark.parametrize("path", workflow_files(), ids=lambda p: p.name)
def test_pins_name_their_version(path: Path) -> None:
    """Every reference pinned by SHA names its version in a comment (#9).

    Dependabot reads and updates the comment; a reader sees which release runs.
    """
    for line in (line.strip() for line in path.read_text(encoding="utf-8").splitlines()):
        if line.startswith(("uses:", "- uses:")):
            assert PINNED_LINE.search(line), line


@pytest.mark.parametrize("path", workflow_files(), ids=lambda p: p.name)
def test_reusable_workflows_come_only_from_the_organization(path: Path) -> None:
    for job in load(path)["jobs"].values():
        if "uses" in job:
            assert job["uses"].startswith(ORG_WORKFLOWS), job["uses"]


def test_release_builds_checksums_and_provenance_from_tags_only() -> None:
    release = load(WORKFLOWS / "release.yml")
    commands = " ".join(str(step.get("run", "")) for step in steps(release))
    uses = [str(step.get("uses", "")) for step in steps(release)]

    assert triggers(release)["push"] == {"tags": ["v*"]}
    assert "poetry build" in commands
    assert "SHA256SUMS" in commands
    assert any(action.startswith("actions/attest-build-provenance") for action in uses)


def test_benchmark_workflow_is_manual_and_private_repositories_only() -> None:
    benchmark = load(WORKFLOWS / "benchmark.yml")
    job = next(iter(benchmark["jobs"].values()))

    assert set(triggers(benchmark)) == {"workflow_dispatch"}
    assert "self-hosted" in job["runs-on"]
    assert "github.event.repository.private" in job["if"]


@pytest.mark.parametrize("path", workflow_files(), ids=lambda p: p.name)
def test_workflows_install_only_locked_tools(path: Path) -> None:
    """Every tool comes from poetry.lock, except Poetry itself, which reads it.

    Given a tool installed any other way, a version already present on the runner or a site
    that is down decides what runs: pipx kept a preinstalled Ansible that our limit excluded,
    and Ansible Galaxy stopped every pull request when it went down.
    """
    commands = "\n".join(str(step.get("run", "")) for step in steps(load(path)))

    assert "ansible-galaxy" not in commands
    assert "pip install" not in commands
    for package in re.findall(r"pipx install (.+)", commands):
        assert package.startswith('"poetry=='), package


def test_ansible_is_locked_in_an_optional_group() -> None:
    """The ansible package brings ansible-core and the collections our roles use."""
    project = load_toml(ROOT / "pyproject.toml")
    locked = {package["name"] for package in load_toml(ROOT / "poetry.lock")["package"]}

    assert [name.split(">")[0] for name in project["dependency-groups"]["deploy"]] == ["ansible"]
    assert project["tool"]["poetry"]["group"]["deploy"]["optional"] is True
    assert {"ansible", "ansible-core"} <= locked


def test_dependabot_watches_actions_and_python_packages() -> None:
    config = load(ROOT / ".github" / "dependabot.yml")

    assert {update["package-ecosystem"] for update in config["updates"]} >= {
        "github-actions",
        "pip",
    }


# --- Ansible -----------------------------------------------------------------------------
def test_playbooks_reference_existing_roles() -> None:
    playbooks = sorted((ANSIBLE / "playbooks").glob("*.yml"))
    assert {path.name for path in playbooks} >= {"provision.yml", "update.yml", "collect.yml"}
    for path in playbooks:
        for play in load(path):
            for role in play.get("roles", []):
                name = role["role"] if isinstance(role, dict) else role
                assert (ANSIBLE / "roles" / name / "tasks" / "main.yml").is_file(), name


def test_every_role_has_valid_tasks_and_defaults() -> None:
    roles = sorted(p for p in (ANSIBLE / "roles").iterdir() if p.is_dir())
    assert {role.name for role in roles} >= {"common", "edge_smith", "docker", "windows_lab"}
    for role in roles:
        tasks = load(role / "tasks" / "main.yml")
        assert isinstance(tasks, list) and tasks, role.name
        assert all("name" in task for task in tasks), role.name


def test_ansible_files_contain_no_secrets_or_real_hosts() -> None:
    text = "\n".join(
        path.read_text(encoding="utf-8") for path in ANSIBLE.rglob("*") if path.is_file()
    )

    assert not re.search(r"(?i)(password|token|secret)\s*:\s*['\"]?[^\s'\"{]", text)
    assert "hosts.yml" in (ROOT / ".gitignore").read_text(encoding="utf-8")
    assert (ANSIBLE / "inventory" / "hosts.example.yml").is_file()
