import asyncio
import os

from mcp import ClientSession
from mcp.client.streamable_http import (
    streamable_http_client,
    httpx2,
)

MCP_SERVER_URL = "http://127.0.0.1:8001/mcp"


async def main():
    token = os.getenv("EMPLOYEE_JWT")

    if not token:
        raise RuntimeError("EMPLOYEE_JWT environment variable is missing.")

    async with httpx2.AsyncClient(
        headers={"Authorization": f"Bearer {token}"}
    ) as http_client:

        async with streamable_http_client(
            MCP_SERVER_URL,
            http_client=http_client,
        ) as (read_stream, write_stream):

            async with ClientSession(
                read_stream,
                write_stream,
            ) as session:

                await session.initialize()

                result = await session.list_tools()

                expected_tools = {
                    "get_employee_tickets",
                    "get_ticket_by_id",
                    "prepare_employee_ticket",
                    "confirm_employee_ticket",
                    "cancel_employee_ticket",
                }

                registered_tools = {
                    tool.name for tool in result.tools
                }

                missing_tools = expected_tools - registered_tools

                if missing_tools:
                    raise AssertionError(
                        f"Missing MCP tools: {sorted(missing_tools)}"
                    )

                print("\nPASS: All five expected ticket tools are registered.")

                prepare_tool = next(
                    tool for tool in result.tools
                    if tool.name == "prepare_employee_ticket"
                )

                schema_text = str(prepare_tool.input_schema).lower()

                assert "confirmation_token" not in schema_text

                print("PASS: Confirmation token is not an input to the preparation tool.")

                for tool in result.tools:
                    print(f"\nNAME: {tool.name}")
                    print(f"DESCRIPTION: {tool.description}")
                    print(f"INPUT SCHEMA: {tool.input_schema}")
                    print("-" * 60)


if __name__ == "__main__":
    asyncio.run(main())