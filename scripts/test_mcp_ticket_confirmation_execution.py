
import os
import json
import uuid

from backend.app.db.session import SessionLocal
from backend.app.models.ticket import Ticket
from backend.app.models.ticket_confirmation import TicketConfirmation
from backend.app.models.ai_chat_message import AIChatMessage
from backend.app.services.mcp_client import call_mcp_tool

from mcp_server.auth import authenticate_mcp_token


def parse_result(result):
    if isinstance(result, dict):
        return result

    if isinstance(result, str):
        try:
            return json.loads(result)
        except json.JSONDecodeError:
            raise RuntimeError(
                f"MCP returned a non-JSON response: {result}"
            )

    raise RuntimeError(f"Unexpected MCP response: {result!r}")


def main():
    token = os.getenv("EMPLOYEE_JWT")
    conversation_id = os.getenv("CONVERSATION_ID")

    if not token:
        raise RuntimeError("EMPLOYEE_JWT environment variable is missing.")

    if not conversation_id:
        raise RuntimeError("CONVERSATION_ID environment variable is missing.")

    conversation_id = int(conversation_id)

    authenticated_user = authenticate_mcp_token(token)

    if authenticated_user is None:
        raise RuntimeError("Invalid employee JWT.")

    user_id = authenticated_user.id

    # Unique title prevents confusion with existing test records.
    title = f"MCP confirmation test {uuid.uuid4().hex[:8]}"

    description = (
        "Testing the complete MCP ticket confirmation workflow."
    )

    ticket_type = "incident"
    priority = "high"

    db = SessionLocal()

    confirmation_token_for_cleanup = None
    test_message_ids = []
    created_ticket_id = None

    try:
        tickets_before = (
            db.query(Ticket)
            .filter(Ticket.created_by == user_id)
            .count()
        )

        print("\n--- Test 1: Prepare ticket proposal ---")

        result = call_mcp_tool(
            access_token=token,
            tool_name="prepare_employee_ticket",
            arguments={
                "ticket_type": ticket_type,
                "title": title,
                "description": description,
                "priority": priority,
            },
            conversation_id=conversation_id,
        )

        proposal = parse_result(result)

        assert proposal["status"] == "pending_confirmation"
        assert proposal["ticket_proposal"]["title"] == title

        print("PASS: Proposal prepared through MCP.")

        db.expire_all()

        confirmation = (
            db.query(TicketConfirmation)
            .filter(
                TicketConfirmation.user_id == user_id,
                TicketConfirmation.conversation_id == conversation_id,
                TicketConfirmation.status == "pending",
            )
            .all()
        )

        confirmation = next(
            (
                item for item in confirmation
                if item.ticket_payload.get("title") == title
            ),
            None,
        )

        assert confirmation is not None

        # Internal database reference only.
        # Never passed to an MCP tool.
        confirmation_token_for_cleanup = confirmation.confirmation_token

        assert confirmation.status == "pending"

        tickets_after_prepare = (
            db.query(Ticket)
            .filter(Ticket.created_by == user_id)
            .count()
        )

        assert tickets_before == tickets_after_prepare

        print("PASS: Pending confirmation exists.")
        print("PASS: No ticket was created during preparation.")

        print("\n--- Test 2: Add proposal and approval messages ---")

        assistant_message = AIChatMessage(
            conversation_id=conversation_id,
            role="assistant",
            content=(
                "Would you like me to create this ticket?\n"
                f"Ticket type: {ticket_type}\n"
                f"Title: {title}\n"
                f"Description: {description}\n"
                f"Priority: {priority}"
            ),
        )

        employee_message = AIChatMessage(
            conversation_id=conversation_id,
            role="user",
            content="Yes",
        )

        db.add_all([assistant_message, employee_message])
        db.commit()

        test_message_ids = [
            assistant_message.id,
            employee_message.id,
        ]

        print("PASS: Test proposal and approval messages inserted.")

        print("\n--- Test 3: Confirm ticket through MCP ---")

        result = call_mcp_tool(
            access_token=token,
            tool_name="confirm_employee_ticket",
            arguments={},
            conversation_id=conversation_id,
        )

        confirmation_result = parse_result(result)

        assert confirmation_result["status"] == "created"

        created_ticket_id = confirmation_result["ticket"]["id"]

        db.expire_all()

        confirmation = (
            db.query(TicketConfirmation)
            .filter(
                TicketConfirmation.confirmation_token
                == confirmation_token_for_cleanup
            )
            .first()
        )

        ticket = (
            db.query(Ticket)
            .filter(
                Ticket.id == created_ticket_id,
                Ticket.created_by == user_id,
            )
            .first()
        )

        assert confirmation is not None
        assert confirmation.status == "consumed"
        assert ticket is not None
        assert ticket.title == title

        print(f"PASS: Ticket {created_ticket_id} created.")
        print("PASS: Confirmation marked as consumed.")

        print("\n--- Test 4: Reject confirmation replay ---")

        tickets_before_replay = (
            db.query(Ticket)
            .filter(Ticket.created_by == user_id)
            .count()
        )

        replay_rejected = False

        try:
            replay_result = call_mcp_tool(
                access_token=token,
                tool_name="confirm_employee_ticket",
                arguments={},
                conversation_id=conversation_id,
            )

            replay_data = parse_result(replay_result)

            if replay_data.get("status") != "created":
                replay_rejected = True

        except Exception as exc:
            replay_rejected = True
            print("Replay rejected:", str(exc))

        assert replay_rejected, "Confirmation replay was not rejected."

        db.expire_all()

        tickets_after_replay = (
            db.query(Ticket)
            .filter(Ticket.created_by == user_id)
            .count()
        )

        assert tickets_before_replay == tickets_after_replay

        print("PASS: Confirmation replay rejected.")
        print("PASS: Replay did not create another ticket.")

        print("\nSUCCESS: Complete MCP confirmation workflow verified.")

    
    finally:
        print("\n--- Cleanup: Remove temporary test records ---")

        try:
            db.rollback()
            db.expire_all()

            # Step 1: Delete confirmation first.
            if confirmation_token_for_cleanup:
                (
                    db.query(TicketConfirmation)
                    .filter(
                        TicketConfirmation.confirmation_token
                        == confirmation_token_for_cleanup,
                        TicketConfirmation.user_id == user_id,
                        TicketConfirmation.conversation_id == conversation_id,
                    )
                    .delete(synchronize_session=False)
                )

                db.commit()

            # Step 2: Delete only the ticket created by this test.
            if created_ticket_id:
                (
                    db.query(Ticket)
                    .filter(
                        Ticket.id == created_ticket_id,
                        Ticket.created_by == user_id,
                        Ticket.title == title,
                    )
                    .delete(synchronize_session=False)
                )

                db.commit()

            # Step 3: Delete only messages inserted by this test.
            if test_message_ids:
                (
                    db.query(AIChatMessage)
                    .filter(
                        AIChatMessage.id.in_(test_message_ids),
                        AIChatMessage.conversation_id == conversation_id,
                    )
                    .delete(synchronize_session=False)
                )

                db.commit()

            print("PASS: Temporary test records cleaned up.")

        except Exception as cleanup_error:
            db.rollback()
            print("WARNING: Cleanup failed:", str(cleanup_error))

        finally:
            db.close()


if __name__ == "__main__":
    main()
