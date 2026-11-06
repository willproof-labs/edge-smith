"""Tests for edge_smith.programs: measuring any local executable or Python function."""

from __future__ import annotations

import io
import json
import sys
import textwrap
from datetime import date
from pathlib import Path

import pytest

from edge_smith.errors import ConfigError, IntegrityError, ProgramError
from edge_smith.programs import host
from edge_smith.programs.bench import ProgramBenchmark, read_inputs, summarize
from edge_smith.programs.lock import UNFINGERPRINTED, ProgramLock
from edge_smith.programs.session import ProgramProcess, minimal_environment
from edge_smith.programs.spec import ProgramKind, load_program_catalog
from edge_smith.results.privacy import Redactor, SensitiveTerms
from edge_smith.results.store import ResultStore
from tests.conftest import REPO_ROOT, write_file

PYTHON = sys.executable

# A tiny program that follows the line protocol: one JSON value in, one JSON value out.
ECHO_PROGRAM = textwrap.dedent(
    """
    import json, sys
    for line in sys.stdin:
        value = json.loads(line)
        print(json.dumps({"echo": value}), flush=True)
    """
)

MODULE = textwrap.dedent(
    """
    def analyse(text):
        print("noise that must not reach the protocol")
        return {"words": len(text.split())}

    def explode(text):
        raise ValueError("cannot analyse " + text)
    """
)


def catalog_file(tmp_path: Path, body: str) -> Path:
    return write_file(tmp_path / "programs.toml", textwrap.dedent(body))


# --- configuration ----------------------------------------------------------------------
def test_programs_of_both_kinds_are_loaded(tmp_path: Path) -> None:
    path = catalog_file(
        tmp_path,
        """
        [[programs]]
        name = "word-stats"
        kind = "python"
        target = "word_stats:analyse"
        path = "examples/programs"
        fingerprint = ["examples/programs/word_stats.py"]
        description = "Count words"

        [[programs]]
        name = "tagger"
        kind = "executable"
        command = ["tools/tagger", "--json"]
        timeout_s = 5
        env = { TAGGER_MODE = "fast" }
        """,
    )

    catalog = load_program_catalog(path)

    python, executable = catalog.get("word-stats"), catalog.get("tagger")
    assert python.kind is ProgramKind.PYTHON
    assert python.target == "word_stats:analyse"
    assert python.fingerprint == ("examples/programs/word_stats.py",)
    assert executable.kind is ProgramKind.EXECUTABLE
    assert executable.command == ("tools/tagger", "--json")
    assert executable.timeout_s == 5
    assert executable.env == {"TAGGER_MODE": "fast"}
    assert [spec.name for spec in catalog.programs] == ["word-stats", "tagger"]


def test_a_missing_catalog_is_empty(tmp_path: Path) -> None:
    assert load_program_catalog(tmp_path / "programs.toml").programs == ()


@pytest.mark.parametrize(
    ("body", "fragment"),
    [
        ('name = "x"\nkind = "shell"\ncommand = ["a"]', "kind"),
        ('name = "x"\nkind = "executable"', "command"),
        ('name = "x"\nkind = "python"\ntarget = "no_colon"', "module:function"),
        ('name = "../x"\nkind = "executable"\ncommand = ["a"]', "name"),
        ('name = "x"\nkind = "executable"\ncommand = ["a"]\ntimeout_s = 0', "timeout_s"),
    ],
)
def test_invalid_programs_are_refused_with_the_field_at_fault(
    tmp_path: Path, body: str, fragment: str
) -> None:
    path = catalog_file(tmp_path, "[[programs]]\n" + body + "\n")

    with pytest.raises(ConfigError, match=fragment):
        load_program_catalog(path)


def test_duplicate_names_are_refused(tmp_path: Path) -> None:
    program = '[[programs]]\nname = "x"\nkind = "executable"\ncommand = ["a"]\n'
    path = catalog_file(tmp_path, program + program)

    with pytest.raises(ConfigError, match="twice"):
        load_program_catalog(path)


def test_an_unknown_program_lists_the_known_ones(tmp_path: Path) -> None:
    path = catalog_file(tmp_path, '[[programs]]\nname = "a"\nkind = "executable"\ncommand = ["a"]')

    with pytest.raises(ConfigError, match="known programs: a"):
        load_program_catalog(path).get("b")


def test_executable_command_uses_the_project_and_the_python_placeholder(tmp_path: Path) -> None:
    path = catalog_file(
        tmp_path,
        """
        [[programs]]
        name = "a"
        kind = "executable"
        command = ["{python}", "scripts/run.py", "--fast"]

        [[programs]]
        name = "b"
        kind = "executable"
        command = ["bin/tagger"]
        """,
    )
    catalog = load_program_catalog(path)

    assert catalog.get("a").argv(tmp_path, PYTHON) == [PYTHON, "scripts/run.py", "--fast"]
    assert catalog.get("b").argv(tmp_path, PYTHON) == [str(tmp_path / "bin" / "tagger")]


def test_a_python_function_runs_in_the_standalone_host(tmp_path: Path) -> None:
    path = catalog_file(
        tmp_path,
        '[[programs]]\nname = "a"\nkind = "python"\ntarget = "m:f"\npath = "lib"\n',
    )

    argv = load_program_catalog(path).get("a").argv(tmp_path, PYTHON)

    assert argv == [PYTHON, host.__file__, "m:f", "--path", str(tmp_path / "lib")]


def test_the_example_catalog_of_the_repository_is_valid() -> None:
    catalog = load_program_catalog(REPO_ROOT / "config" / "programs.toml")

    for spec in catalog.programs:
        for name in spec.fingerprint:
            assert (REPO_ROOT / name).is_file(), f"{spec.name}: missing {name}"


# --- the Python host --------------------------------------------------------------------
def test_the_host_serves_a_function_and_keeps_its_prints_off_the_protocol(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    write_file(tmp_path / "words.py", MODULE)
    stdin = io.StringIO('"one two three"\n\n"four"\n')
    stdout = io.StringIO()

    code = host.main(["words:analyse", "--path", str(tmp_path)], stdin, stdout)

    assert code == 0
    assert [json.loads(line) for line in stdout.getvalue().splitlines()] == [
        {"words": 3},
        {"words": 1},
    ]
    assert "noise" in capsys.readouterr().err


def test_the_host_stops_with_a_clear_error_when_the_function_fails(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    write_file(tmp_path / "words.py", MODULE)

    code = host.main(
        ["words:explode", "--path", str(tmp_path)], io.StringIO('"x"\n'), io.StringIO()
    )

    assert code == 1
    assert "cannot analyse x" in capsys.readouterr().err


def test_the_host_needs_nothing_but_the_standard_library() -> None:
    source = Path(host.__file__).read_text(encoding="utf-8")

    assert "edge_smith" not in source.replace("edge-smith", "")


# --- running a program ------------------------------------------------------------------
def test_a_program_answers_one_line_per_input(tmp_path: Path) -> None:
    script = write_file(tmp_path / "echo.py", ECHO_PROGRAM)

    with ProgramProcess([PYTHON, str(script)], tmp_path, minimal_environment({})) as program:
        assert program.pid > 0
        assert json.loads(program.ask('"hi"', timeout=10)) == {"echo": "hi"}
        assert json.loads(program.ask("[1, 2]", timeout=10)) == {"echo": [1, 2]}


def test_a_program_that_exits_early_reports_its_error(tmp_path: Path) -> None:
    script = write_file(tmp_path / "crash.py", "import sys\nsys.exit('model file missing')\n")

    with (
        ProgramProcess([PYTHON, str(script)], tmp_path, minimal_environment({})) as program,
        pytest.raises(ProgramError, match="model file missing"),
    ):
        program.ask('"x"', timeout=10)


def test_a_silent_program_times_out(tmp_path: Path) -> None:
    script = write_file(tmp_path / "slow.py", "import time\ntime.sleep(30)\n")

    with (
        ProgramProcess([PYTHON, str(script)], tmp_path, minimal_environment({})) as program,
        pytest.raises(ProgramError, match="did not answer within"),
    ):
        program.ask('"x"', timeout=0.3)


def test_a_missing_program_is_an_expected_error(tmp_path: Path) -> None:
    with pytest.raises(ProgramError, match="cannot start"):
        ProgramProcess([str(tmp_path / "missing-program")], tmp_path, {}).start()


def test_programs_get_a_minimal_environment_without_secrets() -> None:
    parent = {"PATH": "/usr/bin", "HF_TOKEN": "hf_secret", "SystemRoot": "C:\\Windows"}

    env = minimal_environment(parent, {"TAGGER_MODE": "fast"})

    assert env["PATH"] == "/usr/bin"
    assert env["SystemRoot"] == "C:\\Windows"
    assert env["TAGGER_MODE"] == "fast"
    assert env["PYTHONUTF8"] == "1"
    assert "HF_TOKEN" not in env


# --- fingerprints (trust on first use) --------------------------------------------------
def test_fingerprints_are_recorded_on_first_use_then_checked(tmp_path: Path) -> None:
    program = write_file(tmp_path / "tagger.py", "print('v1')\n")
    lock = ProgramLock(tmp_path / "private" / "programs.lock.json")

    assert not lock.is_recorded("tagger")
    first = lock.check("tagger", [program])
    assert lock.is_recorded("tagger")
    assert lock.check("tagger", [program]) == first
    assert len(first) == 12

    program.write_text("print('v2')\n", encoding="utf-8")
    with pytest.raises(IntegrityError, match="edge-smith programs trust tagger"):
        lock.check("tagger", [program])

    second = lock.trust("tagger", [program])
    assert second != first
    assert lock.check("tagger", [program]) == second


def test_a_program_without_fingerprint_is_marked_as_such(tmp_path: Path) -> None:
    lock = ProgramLock(tmp_path / "programs.lock.json")

    assert lock.check("tagger", []) == "unfingerprinted"


# --- measuring --------------------------------------------------------------------------
def test_inputs_are_read_as_json_lines(tmp_path: Path) -> None:
    path = write_file(tmp_path / "inputs.jsonl", '"a b"\n\n{"text": "c"}\n[1,  2]\n')

    assert read_inputs(path) == ['"a b"', '{"text": "c"}', "[1, 2]"]
    assert read_inputs(path, limit=2) == ['"a b"', '{"text": "c"}']


def test_an_invalid_input_line_is_reported_with_its_number(tmp_path: Path) -> None:
    path = write_file(tmp_path / "inputs.jsonl", '"ok"\nnot json\n')

    with pytest.raises(ConfigError, match="line 2"):
        read_inputs(path)


def test_summary_separates_the_first_answer_from_the_steady_state() -> None:
    metrics = summarize(
        first_s=2.0, latencies_s=[0.010, 0.020, 0.030, 0.040], total_s=2.1, peak_rss_mb=150
    )

    assert metrics["n_inputs"] == 5
    assert metrics["first_response_s"] == 2.0
    assert metrics["latency_p50_ms"] == pytest.approx(20.0)
    assert metrics["latency_p95_ms"] == pytest.approx(40.0)
    assert metrics["throughput_per_s"] == pytest.approx(4 / 0.1)
    assert metrics["total_s"] == 2.1
    assert metrics["peak_rss_mb"] == 150


def test_a_single_input_has_no_steady_state() -> None:
    metrics = summarize(first_s=1.0, latencies_s=[], total_s=1.0, peak_rss_mb=None)

    assert metrics["latency_p50_ms"] is None
    assert metrics["throughput_per_s"] is None


def store_for(tmp_path: Path) -> ResultStore:
    return ResultStore(tmp_path / "results", Redactor(SensitiveTerms([])))


def test_a_measured_program_is_published_as_a_run_record(tmp_path: Path) -> None:
    script = write_file(tmp_path / "echo.py", ECHO_PROGRAM)
    path = catalog_file(
        tmp_path, '[[programs]]\nname = "echo"\nkind = "executable"\ncommand = ["a"]\n'
    )
    spec = load_program_catalog(path).get("echo")
    benchmark = ProgramBenchmark(store_for(tmp_path), "machine-test", lambda: date(2026, 11, 3))

    run = benchmark.run(
        spec,
        [PYTHON, str(script)],
        tmp_path,
        minimal_environment({}),
        inputs=['"a"', '"b"', '"c"'],
        inputs_label={"inputs": "inputs.jsonl", "inputs_sha256": "abc"},
        fingerprint="0123456789ab",
    )

    assert run.outputs == [{"echo": "a"}, {"echo": "b"}, {"echo": "c"}]
    record = run.record
    assert (record.kind, record.model, record.engine) == ("program", "echo", "executable")
    assert record.engine_version == "0123456789ab"
    assert record.engine_version_source == "fingerprint"
    assert record.placement["inputs"] == "inputs.jsonl"
    assert record.metrics["n_inputs"] == 3
    assert record.metrics["first_response_s"] is not None
    assert record.metrics["peak_rss_mb"] is None or record.metrics["peak_rss_mb"] > 0
    assert record.notes == ""
    stored = (tmp_path / "results" / "program" / "machine-test.jsonl").read_text()
    assert '"model": "echo"' in stored


def test_an_answer_that_is_not_json_is_a_failed_run(tmp_path: Path) -> None:
    script = write_file(
        tmp_path / "bad.py", "import sys\nfor _ in sys.stdin: print('oops', flush=True)\n"
    )
    path = catalog_file(
        tmp_path, '[[programs]]\nname = "bad"\nkind = "executable"\ncommand = ["a"]\n'
    )
    benchmark = ProgramBenchmark(store_for(tmp_path), "machine-test", lambda: date(2026, 11, 3))

    run = benchmark.run(
        load_program_catalog(path).get("bad"),
        [PYTHON, str(script)],
        tmp_path,
        minimal_environment({}),
        inputs=['"a"'],
        inputs_label={},
        fingerprint="unfingerprinted",
    )

    assert "failed:" in run.record.notes
    assert "not JSON" in run.record.notes
    assert run.record.metrics["first_response_s"] is None


def test_a_program_without_fingerprint_has_no_known_version_source(tmp_path: Path) -> None:
    script = write_file(tmp_path / "echo.py", ECHO_PROGRAM)
    path = catalog_file(
        tmp_path, '[[programs]]\nname = "echo"\nkind = "executable"\ncommand = ["a"]\n'
    )
    spec = load_program_catalog(path).get("echo")
    benchmark = ProgramBenchmark(store_for(tmp_path), "machine-test", lambda: date(2026, 11, 3))

    run = benchmark.run(
        spec,
        [PYTHON, str(script)],
        tmp_path,
        minimal_environment({}),
        inputs=['"a"'],
        inputs_label={"inputs": "inputs.jsonl", "inputs_sha256": "abc"},
        fingerprint=UNFINGERPRINTED,
    )

    assert run.record.engine_version == UNFINGERPRINTED
    assert run.record.engine_version_source == "unknown"
