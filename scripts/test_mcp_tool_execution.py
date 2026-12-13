import os

from backend.app.services.mcp_client import call_mcp_tool


def main():
    token = os.getenv("EMPLOYEE_JWT")
    conversation_id = os.getenv("CONVERSATION_ID")

    if not token:
        raise RuntimeError("EMPLOYEE_JWT environment variable is missing.")

    if not conversation_id:
        raise RuntimeError("CONVERSATION_ID environment variable is missing.")

    conversation_id = int(conversation_id)

    print("\n--- Test 1: Retrieve own ticket (ID 10) ---")

    own_ticket = call_mcp_tool(
        access_token=token,
        tool_name="get_ticket_by_id",
        arguments={"ticket_id": 10},
        conversation_id=conversation_id,
    )

    print(own_ticket)

    print("\n--- Test 2: Retrieve another employee's ticket (ID 4) ---")

    other_ticket = call_mcp_tool(
        access_token=token,
        tool_name="get_ticket_by_id",
        arguments={"ticket_id": 4},
        conversation_id=conversation_id,
    )

    print(other_ticket)


if __name__ == "__main__":
    main()