from typing import Any

from mcp.server import MCPServer
from mcp.server.context import CallNext, HandlerResult, ServerRequestContext
from mcp_types import CallToolResult, TextContent

INSTRUCTIONS = (
    "Tools for Health Canada's Canada Vigilance Adverse Reaction Online Database: report counts and trends for "
    "health products and active ingredients, the reaction terms reported with them, and single reports. "
    "Counts are numbers of spontaneous reports of suspected reactions. They are not incidence or risk and must not "
    "be used to compare products. Every result carries a `source` block with the extract date, citation, licence "
    "and Health Canada's caveat; quote it when you report numbers."
)


async def refuse_unknown_arguments(ctx: ServerRequestContext[Any, Any], call_next: CallNext) -> HandlerResult:
    """Answer a tool call that carries an argument the tool does not have with an error.

    The SDK drops arguments that a tool does not declare, so `summarize_reports(brand_names=["GRAVOL"], year=2019)`
    came back with the count for all years and no hint that `year` had been ignored.
    """
    params = ctx.params if isinstance(ctx.params, dict) else {}
    arguments = params.get("arguments")
    if ctx.method == "tools/call" and isinstance(arguments, dict):
        for tool in await mcp.list_tools():
            known = list(tool.input_schema.get("properties", {}))
            unknown = [name for name in arguments if name not in known]
            if tool.name == params.get("name") and unknown:
                text = (
                    f"Error executing tool {tool.name}: it has no argument named {' or '.join(map(repr, unknown))}, "
                    f"and nothing was counted. Its arguments are {', '.join(known)}."
                )
                return CallToolResult(content=[TextContent(type="text", text=text)], is_error=True)
    return await call_next(ctx)


mcp: MCPServer = MCPServer(
    name="canada-vigilance-mcp", instructions=INSTRUCTIONS, middleware=[refuse_unknown_arguments]
)
