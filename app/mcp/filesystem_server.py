
from functools import wraps

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from app.tools.filesystem import (
    edit_file,
    list_files,
    read_file,
    search_in_files,
    write_file,
)

# Errors caused by a bad request (wrong path, text not found, blocked file).
# The model needs their message to correct itself.
EXPECTED_ERRORS = (
    ValueError,
    PermissionError,
    FileNotFoundError,
    NotADirectoryError,
)


def report_errors_to_model(function):
    """Pass expected errors to the model with their message.

    MCP treats any other exception as a crash and replaces its message
    with a generic "Error executing tool", which hides the reason the
    model needs. Raising ToolError keeps the message.
    """

    @wraps(function)
    def wrapper(*args, **kwargs):
        try:
            return function(*args, **kwargs)
        except EXPECTED_ERRORS as error:
            raise ToolError(str(error)) from error

    return wrapper


mcp = MCPServer(
    name="filesystem",
    instructions="Read, search, list, and edit files within the project directory.",
)


@mcp.tool(
    name="read_file",
    description="Read a text file inside the project directory.",
)
@report_errors_to_model
def mcp_read_file(path: str) -> str:
    return read_file(path)


@mcp.tool(
    name="write_file",
    description="Create or overwrite a text file inside the project directory.",
)
@report_errors_to_model
def mcp_write_file(path: str, content: str) -> str:
    return write_file(path, content)


@mcp.tool(
    name="list_files",
    description="List files and directories inside a project folder.",
)
@report_errors_to_model
def mcp_list_files(path: str = ".") -> list[str]:
    return list_files(path)


@mcp.tool(
    name="search_in_files",
    description="Search for text within project files.",
)
@report_errors_to_model
def mcp_search_in_files(path: str, query: str) -> list[str]:
    return search_in_files(path, query)


@mcp.tool(
    name="edit_file",
    description="Replace one unique occurrence of text in a project file.",
)
@report_errors_to_model
def mcp_edit_file(path: str, old_text: str, new_text: str) -> str:
    return edit_file(path, old_text, new_text)


if __name__ == "__main__":
    mcp.run(transport="stdio")
