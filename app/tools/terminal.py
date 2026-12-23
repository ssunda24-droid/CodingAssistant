import re
import shlex
import subprocess
from pathlib import Path

from app.settings import project_root
from app.tools.filesystem import IGNORED_NAMES, SENSITIVE_SUFFIXES

# Tests set this to a temporary folder. Otherwise the folder comes from
# settings when first needed, not at import, so a bad setting is reported
# cleanly by the CLI instead of crashing the import.
PROJECT_ROOT: Path | None = None


def _root() -> Path:
    return PROJECT_ROOT or project_root()
TIMEOUT_SECONDS = 30

# Every option must be listed here. Anything else is rejected, because
# some options are dangerous: `git diff --output=FILE` writes anywhere,
# `git diff --no-index` reads files outside the repo, and pytest's
# `--basetemp`, `-p` and `-c` can delete folders or load arbitrary code.
LS_OPTION = re.compile(r"-[A-Za-z1]+")

GIT_STATUS_OPTIONS = {
    "-s", "--short", "-b", "--branch", "-sb", "--long", "--porcelain",
    "-uno", "-uall", "--untracked-files=no", "--untracked-files=normal",
    "--untracked-files=all",
}

GIT_DIFF_OPTIONS = {
    "--stat", "--shortstat", "--numstat", "--name-only", "--name-status",
    "--cached", "--staged", "--no-color", "--color=never",
    "-p", "--patch", "-w", "--ignore-all-space",
}
GIT_DIFF_OPTION_PATTERNS = [re.compile(r"-U\d+|--unified=\d+")]

PYTEST_OPTIONS = {
    "-q", "-v", "-vv", "-x", "-s", "-l", "-ra", "-rA",
    "--lf", "--last-failed", "--ff", "--failed-first",
    "--co", "--collect-only", "--no-header",
}
PYTEST_OPTION_PATTERNS = [
    re.compile(r"--tb=(auto|long|short|line|native|no)"),
    re.compile(r"--maxfail=\d+"),
]
# Options whose next argument is a value, not a path.
PYTEST_VALUE_OPTIONS = {"-k", "-m"}


def _path_error(argument: str) -> str | None:
    """Reject arguments that point outside the project or at secrets.

    Every non-option argument is checked as a path. Git revisions such as
    HEAD~1 or main..HEAD also pass, because as paths they stay inside the
    project.
    """
    # pytest node IDs look like tests/test_x.py::test_name.
    path_part = argument.split("::", 1)[0]
    root = _root()
    path = (root / path_part).resolve()

    if not path.is_relative_to(root):
        return f"Paths outside the project are not allowed: {argument}"

    relative_path = path.relative_to(root)
    if (
        any(part in IGNORED_NAMES for part in relative_path.parts)
        or path.suffix.lower() in SENSITIVE_SUFFIXES
    ):
        return f"Access to this path is not allowed: {argument}"

    return None


def _arguments_error(
    arguments: list[str],
    options: set[str] = frozenset(),
    option_patterns: list[re.Pattern] = (),
    value_options: set[str] = frozenset(),
) -> str | None:
    """Return an error message if any argument is not allowed."""
    index = 0
    options_ended = False

    while index < len(arguments):
        argument = arguments[index]

        if argument == "--" and not options_ended:
            options_ended = True
            index += 1
            continue

        if argument.startswith("-") and not options_ended:
            if argument in value_options:
                if index + 1 >= len(arguments):
                    return f"Option {argument} needs a value."
                index += 2
                continue

            if argument in options or any(
                pattern.fullmatch(argument) for pattern in option_patterns
            ):
                index += 1
                continue

            return f"Option not allowed: {argument}"

        error = _path_error(argument)
        if error:
            return error

        index += 1

    return None


def _command_error(parts: list[str]) -> str | None:
    """Return why a command is not allowed, or None if it is allowed."""
    if parts == ["pwd"]:
        return None

    if parts[0] == "ls":
        return _arguments_error(parts[1:], option_patterns=[LS_OPTION])

    if parts[:2] == ["git", "status"]:
        return _arguments_error(parts[2:], options=GIT_STATUS_OPTIONS)

    if parts[:2] == ["git", "diff"]:
        return _arguments_error(
            parts[2:],
            options=GIT_DIFF_OPTIONS,
            option_patterns=GIT_DIFF_OPTION_PATTERNS,
        )

    if parts[0] == "pytest" or parts[:3] == ["python", "-m", "pytest"]:
        arguments = parts[1:] if parts[0] == "pytest" else parts[3:]
        return _arguments_error(
            arguments,
            options=PYTEST_OPTIONS,
            option_patterns=PYTEST_OPTION_PATTERNS,
            value_options=PYTEST_VALUE_OPTIONS,
        )

    return "Command not allowed."


def run_command(command: str) -> dict:
    """Run an approved development command in the project directory."""
    try:
        parts = shlex.split(command)
    except ValueError as error:
        return {"success": False, "error": f"Could not parse command: {error}"}

    if not parts:
        return {"success": False, "error": "Empty command."}

    error = _command_error(parts)
    if error:
        return {"success": False, "error": error}

    try:
        result = subprocess.run(
            parts,
            cwd=_root(),
            capture_output=True,
            text=True,
            timeout=TIMEOUT_SECONDS,
            check=False,
            shell=False,
        )
    except subprocess.TimeoutExpired:
        return {
            "success": False,
            "error": f"Command timed out after {TIMEOUT_SECONDS} seconds.",
        }
    except FileNotFoundError:
        return {
            "success": False,
            "error": "Command not found. Check whether it is installed.",
        }

    return {
        "success": result.returncode == 0,
        "return_code": result.returncode,
        "stdout": result.stdout,
        "stderr": result.stderr,
    }
