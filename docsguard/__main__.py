"""Command-line entry point for running a repository's documentation guard.

Each repository keeps its own guard at `scripts/check_docs.py`, because the table of positions
and the subject-specific checks belong to that repository. This entry point locates that script
and runs it with the active Python interpreter, forwarding any extra arguments and returning
the script's exit code.
"""

from __future__ import annotations

import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from . import __version__

#: Standard location of a repository's documentation guard script.
SCRIPT_RELATIVE = Path("scripts") / "check_docs.py"

USAGE = (
    "Usage: docsguard [check] [--root DIR] [--version] [-h] [-- ARGS...]\n"
    "\n"
    "Locate and run the repository's scripts/check_docs.py guard.\n"
    "\n"
    "Options:\n"
    "  check         Optional subcommand (default action)\n"
    "  --root DIR    Repository root containing scripts/check_docs.py\n"
    "  --version     Print the docsguard version and exit\n"
    "  -h, --help    Show this message and exit\n"
    "  -- ARGS...    Forward all remaining arguments to scripts/check_docs.py\n"
)


@dataclass(frozen=True)
class _ParsedArgs:
    action: str
    root: Path | None = None
    extra_args: tuple[str, ...] = ()
    message: str = ""


def _parse_args(argv: list[str]) -> _ParsedArgs:
    """Parse docsguard CLI flags and collect arguments to forward to the guard script."""
    root: Path | None = None
    extra: list[str] = []
    saw_check = False
    index = 0

    while index < len(argv):
        token = argv[index]
        if token == "--":
            extra.extend(argv[index + 1 :])
            break
        if token in ("-h", "--help"):
            return _ParsedArgs(action="help")
        if token == "--version":
            return _ParsedArgs(action="version")
        if token == "--root":
            if index + 1 >= len(argv) or not argv[index + 1]:
                return _ParsedArgs(
                    action="error",
                    message="docsguard: --root requires a directory path",
                )
            root = Path(argv[index + 1])
            index += 2
            continue
        if token.startswith("--root="):
            value = token.split("=", 1)[1]
            if not value:
                return _ParsedArgs(
                    action="error",
                    message="docsguard: --root requires a directory path",
                )
            root = Path(value)
            index += 1
            continue
        if token == "check" and not saw_check and not extra:
            saw_check = True
            index += 1
            continue
        extra.append(token)
        index += 1

    return _ParsedArgs(action="run", root=root, extra_args=tuple(extra))


def find_guard_script(root: Path | None = None, *, cwd: Path | None = None) -> Path | None:
    """Locate `scripts/check_docs.py` for the target repository.

    With an explicit `root`, only `<root>/scripts/check_docs.py` is checked. Otherwise the
    search starts from `cwd` (or `Path.cwd()`) and walks upward until the first directory
    containing `scripts/check_docs.py`, stopping at a repository boundary (`.git` or
    `pyproject.toml`) so it never escapes into an unrelated parent directory.
    """
    if root is not None:
        candidate = root.resolve() / SCRIPT_RELATIVE
        return candidate if candidate.is_file() else None

    start = (cwd if cwd is not None else Path.cwd()).resolve()
    for directory in (start, *start.parents):
        candidate = directory / SCRIPT_RELATIVE
        if candidate.is_file():
            return candidate
        if (directory / ".git").exists() or (directory / "pyproject.toml").is_file():
            return None
    return None


def main(argv: list[str] | None = None) -> int:
    """Entry point for `docsguard` and `python -m docsguard`."""
    tokens = list(sys.argv[1:] if argv is None else argv)
    parsed = _parse_args(tokens)

    if parsed.action == "help":
        print(USAGE, end="")
        return 0
    if parsed.action == "version":
        print(f"docsguard {__version__}")
        return 0
    if parsed.action == "error":
        print(parsed.message, file=sys.stderr)
        return 2

    script = find_guard_script(parsed.root)
    if script is None:
        if parsed.root is not None:
            location = str(parsed.root.resolve())
            detail = f"expected {SCRIPT_RELATIVE.as_posix()} under {location}"
        else:
            location = str(Path.cwd().resolve())
            detail = (
                f"expected {SCRIPT_RELATIVE.as_posix()} in {location} "
                "or a parent directory up to the repository root"
            )
        print(
            f"docsguard: {detail}, but none was found.\n"
            "Run from a repository that provides scripts/check_docs.py, "
            "or pass --root <dir>.",
            file=sys.stderr,
        )
        return 2

    completed = subprocess.run([sys.executable, str(script), *parsed.extra_args])
    return completed.returncode


if __name__ == "__main__":
    raise SystemExit(main())
