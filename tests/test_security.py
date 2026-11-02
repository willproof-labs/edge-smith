"""Tests for edge_smith.security: the audit and the commit guard."""

from __future__ import annotations

import json
from collections.abc import Sequence
from datetime import date
from pathlib import Path

from edge_smith.config import SecurityPolicy
from edge_smith.hardware.facts import HardwareFacts
from edge_smith.models.lockfile import ModelLock
from edge_smith.paths import ProjectPaths
from edge_smith.platforms.base import FirewallSupport, ListeningSocket, Platform
from edge_smith.process import CommandResult
from edge_smith.results.privacy import Redactor, SensitiveTerm, SensitiveTerms
from edge_smith.security.audit import SecurityAudit, Status
from edge_smith.security.commit_guard import HOOK_MARKER, CommitGuard
from tests.conftest import write_file
from tests.fakes import FakeRunner, ok

POLICY = SecurityPolicy(frozenset({"ggml-org"}), frozenset({".gguf"}), watched_ports=(8012, 11434))
REDACTOR = Redactor(SensitiveTerms([SensitiveTerm("ALICE-LAPTOP", "<host>")]))


class FakePlatform(Platform):
    name = "windows"
    executable_suffix = ".exe"
    firewall_support = FirewallSupport.FULL

    def __init__(self, sockets: list[ListeningSocket], rules: int = 0, private: bool = True):
        super().__init__(FakeRunner(), environ={}, socket_source=lambda: sockets)
        self.rules = rules
        self.private = private

    def probe_hardware(self) -> HardwareFacts:
        return HardwareFacts(os="Windows 11", cpu_name="cpu")

    def firewall_rule_count(self) -> int:
        return self.rules

    def is_owner_only(self, path: Path) -> bool:
        return self.private


def git_runner(project: ProjectPaths, staged: dict[str, str], email: str) -> FakeRunner:
    def git(args: Sequence[str]) -> CommandResult:
        command = list(args[3:]) if args[1] == "-C" else list(args[1:])
        if command[:2] == ["diff", "--cached"]:
            return ok("\0".join(staged))
        if command[0] == "show":
            return ok(staged[command[1].removeprefix(":")])
        if command[0] == "ls-files":
            return ok("\0".join(p.relative_to(project.root).as_posix() for p in tracked(project)))
        if command[:2] == ["config", "user.email"]:
            return ok(email + "\n")
        return ok()

    return FakeRunner({"git": git})


def tracked(project: ProjectPaths) -> list[Path]:
    return sorted(p for p in project.config_dir.rglob("*") if p.is_file())


def make_audit(
    project: ProjectPaths, platform: Platform, email: str = "1+a@users.noreply.github.com"
) -> SecurityAudit:
    runner = git_runner(project, {}, email)
    guard = CommitGuard(project.root, REDACTOR, runner)
    return SecurityAudit(project, POLICY, platform, guard, runner)


def statuses(findings: list) -> dict[str, Status]:  # type: ignore[type-arg]
    return {finding.check: finding.status for finding in findings}


# --- commit guard --------------------------------------------------------------------------
def test_guard_reports_staged_leaks_by_file_line_and_label(project: ProjectPaths) -> None:
    runner = git_runner(project, {"notes.md": "ok\nbuilt on alice-laptop\n", "a.gguf": "x"}, "")

    leaks = CommitGuard(project.root, REDACTOR, runner).scan_staged()

    assert [(leak.file, leak.line, leak.label) for leak in leaks] == [("notes.md", 2, "<host>")]


def test_guard_accepts_clean_files(project: ProjectPaths) -> None:
    runner = git_runner(project, {"README.md": "# edge-smith\n"}, "")

    assert CommitGuard(project.root, REDACTOR, runner).scan_staged() == []


def test_guard_installs_a_pre_commit_hook(project: ProjectPaths) -> None:
    (project.root / ".git" / "hooks").mkdir(parents=True)
    guard = CommitGuard(project.root, REDACTOR, FakeRunner())

    hook = guard.install_hook()

    assert HOOK_MARKER in hook.read_text(encoding="utf-8")
    assert guard.hook_installed()


# --- audit ---------------------------------------------------------------------------------
def test_audit_fails_when_a_watched_port_listens_on_the_network(project: ProjectPaths) -> None:
    platform = FakePlatform([ListeningSocket("0.0.0.0", 8012, "llama-server.exe")])

    findings = statuses(make_audit(project, platform).run())

    assert findings["network exposure"] is Status.FAIL


def test_audit_accepts_loopback_servers(project: ProjectPaths) -> None:
    platform = FakePlatform([ListeningSocket("127.0.0.1", 8012, "llama-server.exe")])

    assert statuses(make_audit(project, platform).run())["network exposure"] is Status.OK


def test_audit_flags_the_plaintext_docker_api(project: ProjectPaths) -> None:
    platform = FakePlatform([ListeningSocket("127.0.0.1", 2375, "dockerd")])

    assert statuses(make_audit(project, platform).run())["network exposure"] is Status.FAIL


def test_audit_checks_engine_firewall_rules(project: ProjectPaths) -> None:
    write_file(project.engines_dir / "cuda" / "llama-server.exe", b"MZ")
    write_file(project.engines_dir / "cuda" / "llama-bench.exe", b"MZ")

    blocked = statuses(make_audit(project, FakePlatform([], rules=4)).run())
    open_ = statuses(make_audit(project, FakePlatform([], rules=0)).run())

    assert blocked["engine firewall"] is Status.OK
    assert open_["engine firewall"] is Status.FAIL


def test_audit_flags_forbidden_and_unrecorded_model_files(project: ProjectPaths) -> None:
    write_file(project.models_dir / "m" / "pytorch_model.bin")
    write_file(project.models_dir / "m" / "m.gguf")

    findings = statuses(make_audit(project, FakePlatform([])).run())

    assert findings["model formats"] is Status.FAIL
    assert findings["model lock"] is Status.WARN


def test_deep_audit_detects_modified_models(project: ProjectPaths) -> None:
    model = write_file(project.models_dir / "m" / "m.gguf", b"weights")
    ModelLock(
        project.model_lock_file, project.models_dir, frozenset({".gguf"}), lambda: date(2026, 1, 1)
    ).record(model, "ggml-org/m")
    model.write_bytes(b"changed")

    findings = statuses(make_audit(project, FakePlatform([])).run(deep=True))

    assert findings["model fingerprints"] is Status.FAIL


def test_audit_checks_api_key_permissions(project: ProjectPaths) -> None:
    write_file(project.private_dir / "api.key", "secret")

    shared = statuses(make_audit(project, FakePlatform([], private=False)).run())
    private = statuses(make_audit(project, FakePlatform([], private=True)).run())

    assert shared["API key"] is Status.FAIL
    assert private["API key"] is Status.OK


def test_audit_finds_private_terms_in_tracked_files(project: ProjectPaths) -> None:
    write_file(project.config_dir / "notes.toml", "# measured on ALICE-LAPTOP\n")

    assert statuses(make_audit(project, FakePlatform([])).run())["tracked files"] is Status.FAIL


def test_audit_warns_about_a_personal_commit_email(project: ProjectPaths) -> None:
    findings = statuses(make_audit(project, FakePlatform([]), email="alice@example.com").run())

    assert findings["git identity"] is Status.WARN


def test_audit_flags_a_hardware_summary_named_after_the_host(project: ProjectPaths) -> None:
    write_file(project.results_dir / "hardware" / "ALICE-LAPTOP.json", json.dumps({}))

    findings = statuses(make_audit(project, FakePlatform([])).run())

    assert findings["published hardware"] is Status.FAIL


def test_audit_flags_a_missing_commit_hook(project: ProjectPaths) -> None:
    assert statuses(make_audit(project, FakePlatform([])).run())["commit guard"] is Status.FAIL
