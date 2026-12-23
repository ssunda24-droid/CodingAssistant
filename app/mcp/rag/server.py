from mcp.server.mcpserver import MCPServer

from app.mcp.rag.tools import search_coding_standards as search_with_poml


mcp = MCPServer(
    name="coding-standards",
    instructions="Search project coding standards and return relevant guidance.",
)


@mcp.tool(
    name="search_coding_standards",
    description="Search the project's coding standards for guidance relevant to a question.",
)
def search_coding_standards(question: str) -> str:
    """Retrieve relevant standards, wrapped in the POML prompt template."""
    return search_with_poml(question)


if __name__ == "__main__":
    mcp.run(transport="stdio")
