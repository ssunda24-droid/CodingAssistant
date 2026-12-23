import pytest

from app.tools.terminal import run_command


# Only harmless commands here: if the allowlist ever broke, a test must
# not be able to damage anything by accidentally running one.
@pytest.mark.parametrize(
    "command",
    ["", "   ", "echo hi", "python script.py", "git push", "git log", "whoami"],
)
def test_disallowed_commands_are_rejected(project_root, command):
    result = run_command(command)

    assert result["success"] is False
    assert "return_code" not in result  # nothing was executed


@pytest.mark.parametrize(
    "command",
    [
        # Options that write files, read outside the repo, or load code.
        "git diff --output=../escaped.txt",
        "git diff --no-index ../a ../b",
        "git status --porcelain --ignored -c x",
        "pytest --basetemp=../tmp",
        "pytest -p some_plugin",
        "pytest -c ../other.ini",
        "python -m pytest --junitxml=../report.xml",
        # Paths outside the project or to secrets.
        "ls /",
        "ls -la ..",
        "ls .git",
        "git diff -- .env",
        "pytest ../elsewhere/test_x.py",
        # pwd takes no arguments, so shell-like extras are refused.
        "pwd && echo second",
        # A value option at the end with no value.
        "pytest -k",
        # Unbalanced quotes.
        "pytest -k 'oops",
    ],
)
def test_dangerous_arguments_are_rejected(project_root, command):
    result = run_command(command)

    assert result["success"] is False
    assert "return_code" not in result  # nothing was executed
    assert not (project_root.parent / "escaped.txt").exists()


@pytest.fixture
def fake_subprocess(monkeypatch):
    """Record the commands that would run instead of running them."""
    executed = []

    class Finished:
        returncode = 0
        stdout = ""
        stderr = ""

    def fake_run(parts, **kwargs):
        executed.append(parts)
        return Finished()

    monkeypatch.setattr("app.tools.terminal.subprocess.run", fake_run)
    return executed


@pytest.mark.parametrize(
    "command",
    [
        "pwd",
        "ls",
        "ls -la src",
        "git status --short",
        "git diff --stat HEAD~1 -- src/app.py",
        "git diff main..HEAD",
        "pytest -q -x --tb=short tests/test_x.py::test_one",
        "python -m pytest -k 'add and not slow' --maxfail=1",
    ],
)
def test_safe_commands_pass_validation(project_root, fake_subprocess, command):
    result = run_command(command)

    assert result["success"] is True, result
    assert len(fake_subprocess) == 1


def test_quoted_values_are_kept_together(project_root, fake_subprocess):
    run_command("pytest -k 'add and not slow'")

    assert fake_subprocess == [["pytest", "-k", "add and not slow"]]


def test_allowed_command_runs_in_project_root(project_root):
    result = run_command("pwd")

    assert result["success"] is True
    assert result["stdout"].strip() == str(project_root)
