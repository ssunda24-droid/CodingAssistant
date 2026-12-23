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


def test_allowed_command_runs_in_project_root(project_root):
    result = run_command("pwd")

    assert result["success"] is True
    assert result["stdout"].strip() == str(project_root)


def test_shell_operators_are_not_interpreted(project_root):
    # There is no shell, so "&&" and "echo" become extra arguments to pwd
    # rather than a second command. The output is still just the path.
    result = run_command("pwd && echo second")

    assert "second" not in result["stdout"]
