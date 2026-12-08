from mcp.server import MCPServer

INSTRUCTIONS = (
    "Tools for Health Canada's Canada Vigilance Adverse Reaction Online Database: report counts and trends for "
    "health products and active ingredients, the reaction terms reported with them, and single reports. "
    "Counts are numbers of spontaneous reports of suspected reactions. They are not incidence or risk and must not "
    "be used to compare products. Every result carries a `source` block with the extract date, citation, licence "
    "and Health Canada's caveat; quote it when you report numbers."
)

mcp: MCPServer = MCPServer(name="canada-vigilance-mcp", instructions=INSTRUCTIONS)
