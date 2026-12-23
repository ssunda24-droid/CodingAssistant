import os
import sys

from mcp import StdioServerParameters

from app.mcp.connections import pool, tool_result_text

PROJECT_ROOT = os.getcwd()


def call_local_mcp_tool(
    module: str,
    tool_name: str,
    arguments: dict,
) -> str:
    """Call a tool on one of this project's MCP servers.

    The server is started on the first call and reused afterwards.
    """
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", module],
        cwd=PROJECT_ROOT,
    )

    result = pool.call_tool(module, params, tool_name, arguments)

    return tool_result_text(result, tool_name) or "The MCP server returned no text."
