"""A tiny MCP server used by test_connections.py. Not a test itself."""

import os
import time

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

mcp = MCPServer(name="fake")


@mcp.tool()
def process_id() -> str:
    """Return this server's process ID, to tell whether it was reused."""
    return str(os.getpid())


@mcp.tool()
def fail() -> str:
    raise ToolError("the fake tool failed on purpose")


@mcp.tool()
def crash() -> str:
    os._exit(1)  # die without replying, like a real crash


@mcp.tool()
def sleep(seconds: float) -> str:
    time.sleep(seconds)
    return "woke up"


if __name__ == "__main__":
    mcp.run(transport="stdio")
