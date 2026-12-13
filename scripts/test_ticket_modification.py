
import json
import uuid

from backend.app.db.session import SessionLocal
from backend.app.db.vector_session import VectorSessionLocal

from backend.app.models.ai_conversation import AIConversation
from backend.app.models.ai_chat_message import AIChatMessage
from backend.app.models.ticket import Ticket
from backend.app.models.ticket_confirmation import TicketConfirmation

from backend.app.agents.graph import build_agent_graph
from mcp_server.auth import authenticate_mcp_token


def parse_result(result):
    if isinstance(result, dict):
        return result

    if isinstance(result, str):
        return json.loads(result)

    raise RuntimeError(f"Unexpected result: {result!r}")


def run_agent_message(
    agent,
    db,
    vector_db,
    current_user,
    token,
    conversation_id,
    message,
):
    # Save employee message.
    employee_message = AIChatMessage(
        conversation_id=conversation_id,
        role="user",
        content=message,
    )

    db.add(employee_message)
    db.commit()

    # Load the previous 10 messages.
    previous_messages = (
        db.query(AIChatMessage)
        .filter(
            AIChatMessage.conversation_id == conversation_id,
            AIChatMessage.id != employee_message.id,
        )
        .order_by(AIChatMessage.created_at.desc(), AIChatMessage.id.desc())
        .limit(10)
        .all()
    )

    previous_messages.reverse()

    conversation_history = [
        {
            "role": item.role,
            "content": item.content,
        }
        for item in previous_messages
    ]

    # Invoke the actual LangGraph agent.
    result = agent.invoke(
        {
            "user_message": message,
            "conversation_summary": "",
            "conversation_history": conversation_history,
            "intent": "",
            "ticket_intent": "",
            "response": "",
            "sources": [],
        },
        context={
            "db": db,
            "vector_db": vector_db,
            "current_user": current_user,
            "mcp_access_token": token,
            "conversation_id": conversation_id,
        },
    )

    #print(
    #"DEBUG classification:",
    #    "intent =", result.get("intent"),
    #    "| ticket_intent =", result.get("ticket_intent"),
    #)

    assistant_response = result.get("response", "")

    if not assistant_response:
        raise RuntimeError("Agent returned an empty response.")

    # Save assistant response for the next agent invocation.
    assistant_message = AIChatMessage(
        conversation_id=conversation_id,
        role="assistant",
        content=assistant_response,
    )

    db.add(assistant_message)
    db.commit()

    return assistant_response


def main():
    import os

    token = os.getenv("EMPLOYEE_JWT")

    if not token:
        raise RuntimeError(
            "EMPLOYEE_JWT environment variable is missing."
        )

    current_user = authenticate_mcp_token(token)

    if current_user is None:
        raise RuntimeError("Invalid employee JWT.")

    if current_user.role != "employee":
        raise RuntimeError("This test requires an employee account.")

    db = SessionLocal()
    vector_db = VectorSessionLocal()

    conversation_id = None
    created_ticket_id = None

    try:
        # Create an isolated temporary conversation.
        conversation = AIConversation(
            user_id=current_user.id,
            title=f"Ticket modification test {uuid.uuid4().hex[:8]}",
        )

        db.add(conversation)
        db.commit()
        db.refresh(conversation)

        conversation_id = conversation.id

        agent = build_agent_graph()

        tickets_before = (
            db.query(Ticket)
            .filter(Ticket.created_by == current_user.id)
            .count()
        )

        original_title = (
            f"Test laptop issue {uuid.uuid4().hex[:6]}"
        )

        revised_title = (
            f"Urgent laptop failure {uuid.uuid4().hex[:6]}"
        )

        description = (
            "My company laptop keeps shutting down unexpectedly "
            "during work."
        )

        print("\n--- Test 1: Create initial ticket proposal ---")

        response = run_agent_message(
            agent,
            db,
            vector_db,
            current_user,
            token,
            conversation_id,
            (
                "Create an incident ticket with these details: "
                f"title: {original_title}; "
                f"description: {description}; "
                "priority: medium."
            ),
        )

        print("Agent response:", response)

        db.expire_all()

        pending = (
            db.query(TicketConfirmation)
            .filter(
                TicketConfirmation.user_id == current_user.id,
                TicketConfirmation.conversation_id == conversation_id,
                TicketConfirmation.status == "pending",
            )
            .first()
        )

        assert pending is not None, (
            "The agent did not prepare a pending ticket proposal."
        )

        assert pending.ticket_payload["title"] == original_title

        tickets_after_prepare = (
            db.query(Ticket)
            .filter(Ticket.created_by == current_user.id)
            .count()
        )

        assert tickets_after_prepare == tickets_before, (
            "A ticket was created before employee approval."
        )

        print("PASS: Initial proposal prepared.")
        print("PASS: No ticket created before approval.")

        print("\n--- Test 2: Modify the proposed ticket ---")

        response = run_agent_message(
            agent,
            db,
            vector_db,
            current_user,
            token,
            conversation_id,
            (
                "Please modify the pending ticket: "
                f"change the title to '{revised_title}' "
                "and change the priority to critical. "
                "Keep the description and ticket type unchanged."
            ),
        )

        print("Agent response:", response)

        db.expire_all()

        revised_pending = (
            db.query(TicketConfirmation)
            .filter(
                TicketConfirmation.user_id == current_user.id,
                TicketConfirmation.conversation_id == conversation_id,
                TicketConfirmation.status == "pending",
            )
            .first()
        )

        assert revised_pending is not None, (
            "The modified proposal is not pending."
        )

        revised_payload = revised_pending.ticket_payload

        assert revised_payload["title"] == revised_title, (
            f"Unexpected revised title: {revised_payload['title']}"
        )

        assert revised_payload["priority"] == "critical", (
            f"Unexpected revised priority: {revised_payload['priority']}"
        )

        assert revised_payload["description"] == description, (
            "The description changed unexpectedly."
        )

        assert revised_payload["ticket_type"] == "incident", (
            "The ticket type changed unexpectedly."
        )

        tickets_after_modify = (
            db.query(Ticket)
            .filter(Ticket.created_by == current_user.id)
            .count()
        )

        assert tickets_after_modify == tickets_before, (
            "A ticket was created during modification."
        )

        print("PASS: Ticket title modified.")
        print("PASS: Priority changed to critical.")
        print("PASS: Description and ticket type preserved.")
        print("PASS: Modified proposal still requires approval.")

        print("\n--- Test 3: Approve the modified proposal ---")

        response = run_agent_message(
            agent,
            db,
            vector_db,
            current_user,
            token,
            conversation_id,
            "Yes, please create the modified ticket.",
        )

        print("Agent response:", response)

        db.expire_all()

        created_ticket = (
            db.query(Ticket)
            .filter(
                Ticket.created_by == current_user.id,
                Ticket.title == revised_title,
            )
            .first()
        )

        assert created_ticket is not None, (
            "The modified ticket was not created."
        )

        created_ticket_id = created_ticket.id

        assert created_ticket.priority == "critical"
        assert created_ticket.description == description
        assert created_ticket.ticket_type == "incident"

        print(f"PASS: Modified ticket #{created_ticket_id} created.")
        print("PASS: Created ticket contains the revised details.")

        print(
            "\nSUCCESS: Actual agent graph modification workflow verified."
        )

    finally:
        print("\n--- Cleanup: Remove temporary test records ---")

        try:
            db.rollback()
            db.expire_all()

            if conversation_id is not None:
                confirmations = (
                    db.query(TicketConfirmation)
                    .filter(
                        TicketConfirmation.user_id == current_user.id,
                        TicketConfirmation.conversation_id == conversation_id,
                    )
                    .all()
                )

                ticket_ids = {
                    item.ticket_id
                    for item in confirmations
                    if item.ticket_id is not None
                }

                # Delete confirmation records first.
                (
                    db.query(TicketConfirmation)
                    .filter(
                        TicketConfirmation.user_id == current_user.id,
                        TicketConfirmation.conversation_id == conversation_id,
                    )
                    .delete(synchronize_session=False)
                )

                db.commit()

                # Delete only tickets linked to this test.
                if created_ticket_id is not None:
                    ticket_ids.add(created_ticket_id)

                for ticket_id in ticket_ids:
                    (
                        db.query(Ticket)
                        .filter(
                            Ticket.id == ticket_id,
                            Ticket.created_by == current_user.id,
                        )
                        .delete(synchronize_session=False)
                    )

                db.commit()

                # Delete messages belonging to this test conversation.
                (
                    db.query(AIChatMessage)
                    .filter(
                        AIChatMessage.conversation_id == conversation_id
                    )
                    .delete(synchronize_session=False)
                )

                db.commit()

                # Delete the temporary conversation.
                (
                    db.query(AIConversation)
                    .filter(
                        AIConversation.id == conversation_id,
                        AIConversation.user_id == current_user.id,
                    )
                    .delete(synchronize_session=False)
                )

                db.commit()

                print("PASS: Temporary test records cleaned up.")

        except Exception as cleanup_error:
            db.rollback()
            print("WARNING: Cleanup failed:", str(cleanup_error))

        finally:
            vector_db.close()
            db.close()


if __name__ == "__main__":
    main()
