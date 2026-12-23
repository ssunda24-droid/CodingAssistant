
import asyncio

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from app.settings import debug_log, mcp_server_log

# How to start the Context7 MCP server (downloaded by npx on first use).
CONTEXT7_SERVER = StdioServerParameters(
    command="npx",
    args=["-y", "@upstash/context7-mcp"],
)


async def main():
    # Start an external MCP server as a subprocess.
    server_params = CONTEXT7_SERVER

    async with stdio_client(server_params) as (read_stream, write_stream):
        async with ClientSession(read_stream, write_stream) as session:
            # Initialize the MCP connection.
            await session.initialize()
            print("Connected to the MCP server!")

            # Ask the server which tools it provides.
            result = await session.list_tools()

            print("\nAvailable MCP tools:")
            for tool in result.tools:
                print(f"- {tool.name}: {tool.description}")

    
async def call_context7_tool(tool_name: str, arguments: dict):
    """Connect to Context7, call one MCP tool, and return its result.

    Starts a new server for this one call. Used by the manual scripts;
    the app itself uses the shared pool in context7_tools.
    """
    server_params = CONTEXT7_SERVER

    with mcp_server_log() as errlog:
        async with stdio_client(server_params, errlog=errlog) as streams:
            read_stream, write_stream = streams
            async with ClientSession(read_stream, write_stream) as session:
                await session.initialize()
                debug_log(f"[MCP] Calling Context7 {tool_name}")

                return await session.call_tool(
                    tool_name,
                    arguments=arguments,
                )


if __name__ == "__main__":
    asyncio.run(main())