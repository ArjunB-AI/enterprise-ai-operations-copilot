from mcp.server import MCPServer

from mcp_server.tools.ticket_tools import register_ticket_tools


mcp = MCPServer(
    name="Enterprise AI Operations Copilot",
    instructions=(
        "MCP server for employee IT operations. "
        "Provides authenticated ticket management tools."
    ),
)


register_ticket_tools(mcp)
