import pytest
from mcp.server.mcpserver.exceptions import ToolError

from app.mcp.filesystem_server import mcp_edit_file, mcp_read_file


def test_expected_errors_reach_the_model_with_their_message(project_root):
    # MCP hides the message of ordinary exceptions. These must become
    # ToolError so the model learns *why* its request failed.
    (project_root / "g.py").write_text("x\n")

    with pytest.raises(ToolError, match="not found in the file"):
        mcp_edit_file("g.py", "missing", "y")

    with pytest.raises(ToolError, match="outside the project"):
        mcp_read_file("../secret.txt")

    with pytest.raises(ToolError, match="File not found"):
        mcp_read_file("nope.py")


def test_successful_calls_are_unchanged(project_root):
    (project_root / "g.py").write_text("hello\n")

    assert mcp_read_file("g.py") == "hello\n"
