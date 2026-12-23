
import asyncio
import os
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from app.settings import debug_log, mcp_server_log


PROJECT_ROOT = os.getcwd()


async def _call_server(
    module: str,
    tool_name: str,
    arguments: dict,
):
    """Start a local MCP server, call one tool, and return its result."""
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", module],
        cwd=PROJECT_ROOT,
    )

    with mcp_server_log() as errlog:
        async with stdio_client(params, errlog=errlog) as streams:
            read_stream, write_stream = streams
            async with ClientSession(read_stream, write_stream) as session:
                await session.initialize()

                debug_log(f"[MCP] Connected to {module}")
                debug_log(f"[MCP] Calling {tool_name}")

                result = await session.call_tool(
                    tool_name,
                    arguments=arguments,
                )

    text_parts = [
        item.text
        for item in result.content
        if hasattr(item, "text")
    ]

    output = "\n".join(text_parts)

    # Raise only after the session has closed. Raising inside it gets the
    # error wrapped in an ExceptionGroup whose message hides this one.
    if result.is_error:
        raise RuntimeError(output or f"{tool_name} failed")

    return output or "The MCP server returned no text."


def call_local_mcp_tool(
    module: str,
    tool_name: str,
    arguments: dict,
) -> str:
    """Call a local MCP server from the synchronous agent."""
    return asyncio.run(
        _call_server(module, tool_name, arguments)
    )