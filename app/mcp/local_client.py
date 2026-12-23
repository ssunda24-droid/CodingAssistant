import sys

from mcp import StdioServerParameters

from app.mcp.connections import pool, tool_result_text
from app.settings import REPOSITORY_ROOT, project_root


def call_local_mcp_tool(
    module: str,
    tool_name: str,
    arguments: dict,
) -> str:
    """Call a tool on one of this project's MCP servers.

    The server is started on the first call and reused afterwards.
    """
    root = project_root()
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", module],
        cwd=str(root),
        # Servers only inherit a few basic variables (HOME, PATH, ...), so
        # pass the sandbox folder explicitly, and let Python find the app
        # package even when the project being edited is somewhere else.
        env={
            "CODING_ASSISTANT_ROOT": str(root),
            "PYTHONPATH": str(REPOSITORY_ROOT),
        },
    )

    result = pool.call_tool(module, params, tool_name, arguments)

    return tool_result_text(result, tool_name) or "The MCP server returned no text."
