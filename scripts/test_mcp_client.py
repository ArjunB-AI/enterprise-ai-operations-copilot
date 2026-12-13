
import os
from pprint import pprint

from backend.app.services.mcp_client import get_mcp_tools


def main():
    token = os.getenv("EMPLOYEE_JWT")

    if not token:
        raise RuntimeError("EMPLOYEE_JWT environment variable is missing.")

    tools = get_mcp_tools(token)

    print(f"\nDiscovered {len(tools)} MCP tools:\n")
    pprint(tools)


if __name__ == "__main__":
    main()
