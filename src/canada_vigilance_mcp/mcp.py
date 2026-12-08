from fastmcp import FastMCP

mcp: FastMCP = FastMCP(
    name="canada-vigilance-mcp",
    instructions="MCP server for product-level report counts and trends from Health Canada's Canada Vigilance adverse reaction database",
    on_duplicate_tools="error",
)
