"""Tests for the `docsguard` / `python -m docsguard` command-line entry point."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from docsguard import __version__
from docsguard.__main__ import find_guard_script, main

REPO_ROOT = Path(__file__).resolve().parents[1]


def _write_guard(repo: Path, body: str) -> Path:
    script = repo / "scripts" / "check_docs.py"
    script.parent.mkdir(parents=True, exist_ok=True)
    script.write_text(body, encoding="utf-8", newline="")
    return script


def _echo_guard(repo: Path, exit_code: int = 0, output: str = "") -> tuple[Path, Path]:
    """Create a guard script that records its argv as JSON and exits with `exit_code`."""
    record = repo / "argv.json"
    print_line = f"print({output!r})\n" if output else ""
    body = (
        "import json, sys\n"
        "from pathlib import Path\n"
        f"Path({str(record)!r}).write_text(json.dumps(sys.argv[1:]), encoding='utf-8')\n"
        f"{print_line}"
        f"raise SystemExit({exit_code})\n"
    )
    return _write_guard(repo, body), record


def test_main_runs_guard_script_without_subcommand(tmp_path, monkeypatch):
    _, record = _echo_guard(tmp_path)
    monkeypatch.chdir(tmp_path)

    assert main([]) == 0
    assert json.loads(record.read_text(encoding="utf-8")) == []


def test_main_accepts_optional_check_subcommand(tmp_path, monkeypatch):
    _, record = _echo_guard(tmp_path)
    monkeypatch.chdir(tmp_path)

    assert main(["check"]) == 0
    assert json.loads(record.read_text(encoding="utf-8")) == []


def test_main_forwards_unknown_flags_and_exit_code(tmp_path, monkeypatch):
    _, record = _echo_guard(tmp_path, exit_code=7)
    monkeypatch.chdir(tmp_path)

    assert main(["check", "--quiet", "--limit=3"]) == 7
    assert json.loads(record.read_text(encoding="utf-8")) == ["--quiet", "--limit=3"]


def test_main_forwards_everything_after_double_dash_verbatim(tmp_path, monkeypatch):
    _, record = _echo_guard(tmp_path, exit_code=1)
    monkeypatch.chdir(tmp_path)

    assert main(["--", "--help", "--version", "check", "--root", "ignored"]) == 1
    assert json.loads(record.read_text(encoding="utf-8")) == [
        "--help",
        "--version",
        "check",
        "--root",
        "ignored",
    ]


@pytest.mark.parametrize("form", ["separate", "equals"])
def test_main_supports_explicit_root_option(tmp_path, monkeypatch, form):
    repo = tmp_path / "project"
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    _, record = _echo_guard(repo)
    monkeypatch.chdir(elsewhere)

    argv = ["check", "--root", str(repo)] if form == "separate" else [f"--root={repo}", "check"]
    assert main(argv) == 0
    assert json.loads(record.read_text(encoding="utf-8")) == []


def test_main_with_explicit_root_does_not_walk_up(tmp_path, capsys):
    _echo_guard(tmp_path)
    child = tmp_path / "nested"
    child.mkdir()

    assert main(["--root", str(child)]) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "scripts/check_docs.py" in captured.err
    assert "--root" in captured.err


def test_main_finds_guard_from_nested_subdirectory(tmp_path, monkeypatch):
    _, record = _echo_guard(tmp_path)
    nested = tmp_path / "packages" / "core" / "src"
    nested.mkdir(parents=True)
    monkeypatch.chdir(nested)

    assert main(["check"]) == 0
    assert json.loads(record.read_text(encoding="utf-8")) == []


@pytest.mark.parametrize("boundary", ["git-dir", "git-file", "pyproject"])
def test_find_guard_stops_at_repository_boundary(tmp_path, boundary):
    _echo_guard(tmp_path)
    inner = tmp_path / "inner"
    nested = inner / "src" / "pkg"
    nested.mkdir(parents=True)

    if boundary == "git-dir":
        (inner / ".git").mkdir()
    elif boundary == "git-file":
        (inner / ".git").write_text("gitdir: ../.git/worktrees/inner\n", encoding="utf-8")
    else:
        (inner / "pyproject.toml").write_text("[project]\nname = 'inner'\n", encoding="utf-8")

    assert find_guard_script(cwd=nested) is None


def test_main_reports_missing_guard_to_stderr(tmp_path, monkeypatch, capsys):
    (tmp_path / ".git").mkdir()
    monkeypatch.chdir(tmp_path)

    assert main([]) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "scripts/check_docs.py" in captured.err
    assert "--root" in captured.err


@pytest.mark.parametrize("argv", [["--root"], ["--root="], ["--root", ""]])
def test_main_rejects_missing_root_value(argv, capsys):
    assert main(argv) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "--root" in captured.err


def test_main_version_prints_package_version(capsys):
    assert main(["--version"]) == 0
    captured = capsys.readouterr()
    assert captured.out.strip() == f"docsguard {__version__}"
    assert captured.err == ""


@pytest.mark.parametrize("argv", [["-h"], ["--help"], ["check", "--help"]])
def test_main_help_prints_usage(argv, capsys):
    assert main(argv) == 0
    captured = capsys.readouterr()
    assert "scripts/check_docs.py" in captured.out
    assert "--root" in captured.out
    assert captured.err == ""


def test_python_m_docsguard_end_to_end(tmp_path):
    _, record = _echo_guard(tmp_path, exit_code=3, output="guard-ran")
    env = dict(os.environ)
    existing = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = f"{REPO_ROOT}{os.pathsep}{existing}" if existing else str(REPO_ROOT)

    completed = subprocess.run(
        [
            sys.executable,
            "-m",
            "docsguard",
            "check",
            "--root",
            str(tmp_path),
            "--",
            "--tag",
            "ok",
        ],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=env,
    )

    assert completed.returncode == 3
    assert "guard-ran" in completed.stdout
    assert json.loads(record.read_text(encoding="utf-8")) == ["--tag", "ok"]


def test_python_m_docsguard_version_and_missing_script(tmp_path):
    env = dict(os.environ)
    existing = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = f"{REPO_ROOT}{os.pathsep}{existing}" if existing else str(REPO_ROOT)

    version_run = subprocess.run(
        [sys.executable, "-m", "docsguard", "--version"],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=env,
    )
    assert version_run.returncode == 0
    assert version_run.stdout.strip() == f"docsguard {__version__}"

    missing_run = subprocess.run(
        [sys.executable, "-m", "docsguard", "--root", str(tmp_path)],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=env,
    )
    assert missing_run.returncode == 2
    assert "scripts/check_docs.py" in missing_run.stderr
