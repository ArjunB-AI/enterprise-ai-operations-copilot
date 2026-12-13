
import asyncio
import logging

from mcp import ClientSession
from mcp.client.streamable_http import httpx2, streamable_http_client

from backend.app.core.config import settings


logger = logging.getLogger(__name__)


async def _list_mcp_tools(access_token: str) -> list[dict]:
    headers = {"Authorization": f"Bearer {access_token}"}

    async with httpx2.AsyncClient(headers=headers) as http_client:
        async with streamable_http_client(
            settings.mcp_server_url,
            http_client=http_client,
        ) as (read_stream, write_stream):
            async with ClientSession(read_stream, write_stream) as session:
                await session.initialize()
                result = await session.list_tools()

                return [
                    {
                        "type": "function",
                        "function": {
                            "name": tool.name,
                            "description": tool.description or "",
                            "parameters": tool.input_schema,
                        },
                    }
                    for tool in result.tools
                ]



async def _call_mcp_tool(
    access_token: str,
    tool_name: str,
    arguments: dict,
    conversation_id: int | None = None,
) -> str:
    headers = {"Authorization": f"Bearer {access_token}"}

    if conversation_id is not None:
        headers["X-Conversation-ID"] = str(conversation_id)

    async with httpx2.AsyncClient(headers=headers) as http_client:
        async with streamable_http_client(
            settings.mcp_server_url,
            http_client=http_client,
        ) as (read_stream, write_stream):
            async with ClientSession(read_stream, write_stream) as session:
                await session.initialize()

                result = await session.call_tool(
                    tool_name,
                    arguments=arguments,
                )

                content = [
                    item.text
                    for item in result.content
                    if hasattr(item, "text")
                ]

                if result.is_error:
                    logger.warning(
                        "MCP tool '%s' returned an error: %s",
                        tool_name,
                        content,
                    )
                    return f"Tool execution failed: {' '.join(content)}"

                return "\n".join(content)



def get_mcp_tools(access_token: str) -> list[dict]:
    """Discover MCP tools for the authenticated employee."""
    return asyncio.run(_list_mcp_tools(access_token))



def call_mcp_tool(
    access_token: str,
    tool_name: str,
    arguments: dict,
    conversation_id: int | None = None,
) -> str:
    """Execute an MCP tool for the authenticated employee."""

    return asyncio.run(
        _call_mcp_tool(
            access_token=access_token,
            tool_name=tool_name,
            arguments=arguments,
            conversation_id=conversation_id,
        )
    )

