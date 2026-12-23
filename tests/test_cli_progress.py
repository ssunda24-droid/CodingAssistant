import pytest

from app.cli import (
    describe_outcome,
    describe_tool_call,
    show_tool_end,
    show_tool_start,
)


@pytest.mark.parametrize(
    "tool_name, arguments, expected",
    [
        ("read_file", {"path": "app/cli.py"}, "read_file(path=app/cli.py)"),
        ("list_files", {}, "list_files()"),
        ("run_command", '{"command": "pytest -q"}', "run_command(command=pytest -q)"),
        ("add", {"a": 1, "b": 2}, "add(a=1, b=2)"),
        ("odd", "not json", "odd(...)"),
    ],
)
def test_describe_tool_call(tool_name, arguments, expected):
    assert describe_tool_call(tool_name, arguments) == expected


def test_long_or_multiline_values_are_summarised():
    text = describe_tool_call(
        "write_file", {"path": "a.py", "content": "line\n" * 300}
    )

    assert text == "write_file(path=a.py, content=<1,500 chars>)"


@pytest.mark.parametrize(
    "tool_result, expected",
    [
        ({"success": True, "result": "file text"}, "✓"),
        ({"success": False, "error": "File not found: x.py\nmore"}, "✗ File not found: x.py"),
        # A command that ran but failed, such as failing tests.
        ({"success": True, "result": {"success": False, "return_code": 1}}, "✗ exit code 1"),
        # A command the allowlist refused.
        (
            {"success": True, "result": {"success": False, "error": "Command not allowed."}},
            "✗ Command not allowed.",
        ),
        ({"success": True, "result": {"success": True, "return_code": 0}}, "✓"),
    ],
)
def test_describe_outcome(tool_result, expected):
    assert describe_outcome(tool_result) == expected


def test_long_error_is_cut_to_one_short_line():
    outcome = describe_outcome({"success": False, "error": "E" * 500})

    assert outcome.startswith("✗ EEE")
    assert outcome.endswith("…")
    assert len(outcome) <= 102


def test_progress_line_printed_in_two_parts(capsys):
    show_tool_start("read_file", {"path": "a.py"})
    show_tool_end("read_file", {"success": True, "result": "x"})

    assert capsys.readouterr().out == "  → read_file(path=a.py)  ✓\n"
