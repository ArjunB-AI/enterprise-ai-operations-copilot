
from uuid import uuid4

from backend.app.db.session import SessionLocal
from backend.app.models.ai_chat_message import AIChatMessage
from backend.app.models.ai_conversation import AIConversation
from backend.app.models.ticket import Ticket
from backend.app.models.ticket_confirmation import TicketConfirmation
from backend.app.models.user import User
from backend.app.schemas.ticket import TicketCreate
from backend.app.services.ticket_confirmation_service import (
    prepare_ticket_confirmation,
    confirm_pending_ticket,
)


def main():
    db = SessionLocal()

    conversation = None
    test_title = f"Secure confirmation test {uuid4().hex[:8]}"
    created_ticket_id = None

    try:
        employee = (
            db.query(User)
            .filter(User.role == "employee")
            .first()
        )

        if employee is None:
            raise RuntimeError("No employee account found.")

        conversation = AIConversation(
            user_id=employee.id,
            title="Temporary secure confirmation test",
        )

        db.add(conversation)
        db.commit()
        db.refresh(conversation)

        ticket_data = TicketCreate(
            ticket_type="incident",
            title=test_title,
            description="Testing secure chat-based confirmation.",
            priority="low",
        )

        print("\n--- Test 1: Prepare proposal ---")

        confirmation = prepare_ticket_confirmation(
            db,
            ticket_data,
            employee,
            conversation.id,
        )

        assert confirmation.status == "pending"

        ticket_count_before = (
            db.query(Ticket)
            .filter(
                Ticket.created_by == employee.id,
                Ticket.title == test_title,
            )
            .count()
        )

        assert ticket_count_before == 0

        print("PASS: Proposal prepared without creating a ticket.")

        # Simulate the assistant displaying the exact proposal.
        assistant_message = AIChatMessage(
            conversation_id=conversation.id,
            role="assistant",
            content=(
                f"Ticket proposal\n"
                f"Type: {ticket_data.ticket_type}\n"
                f"Title: {ticket_data.title}\n"
                f"Description: {ticket_data.description}\n"
                f"Priority: {ticket_data.priority}\n"
                f"Reply CONFIRM to create this ticket."
            ),
        )

        db.add(assistant_message)
        db.commit()

        print("\n--- Test 2: Reject ambiguous approval ---")

        db.add(
            AIChatMessage(
                conversation_id=conversation.id,
                role="user",
                content="maybe",
            )
        )
        db.commit()

        try:
            confirm_pending_ticket(
                db,
                employee,
                conversation.id,
            )
            raise AssertionError("Ambiguous approval was accepted.")
        except ValueError:
            pass

        db.refresh(confirmation)
        assert confirmation.status == "pending"

        print("PASS: 'maybe' is rejected; confirmation remains pending.")

        print("\n--- Test 3: Reject negative response ---")

        db.add(
            AIChatMessage(
                conversation_id=conversation.id,
                role="user",
                content="No, don't create it.",
            )
        )
        db.commit()

        try:
            confirm_pending_ticket(
                db,
                employee,
                conversation.id,
            )
            raise AssertionError("Negative response was accepted.")
        except ValueError:
            pass

        db.refresh(confirmation)
        assert confirmation.status == "pending"

        print("PASS: Negative response rejected; proposal remains pending.")

        print("\n--- Test 3: Accept explicit CONFIRM ---")

        db.add(
            AIChatMessage(
                conversation_id=conversation.id,
                role="user",
                content="CONFIRM",
            )
        )
        db.commit()

        ticket = confirm_pending_ticket(
            db,
            employee,
            conversation.id,
        )

        created_ticket_id = ticket.id

        db.refresh(confirmation)

        assert ticket.title == test_title
        assert confirmation.status == "consumed"
        assert confirmation.ticket_id == ticket.id

        print("PASS: Explicit confirmation creates exactly one ticket.")
        print("Created ticket ID:", ticket.id)

        print("\n--- Test 4: Prevent replay ---")

        try:
            confirm_pending_ticket(
                db,
                employee,
                conversation.id,
            )
            raise AssertionError("Confirmation replay was accepted.")
        except ValueError:
            pass

        db.expire_all()

        ticket_count_after_replay = (
            db.query(Ticket)
            .filter(
                Ticket.created_by == employee.id,
                Ticket.title == test_title,
            )
            .count()
        )

        assert ticket_count_after_replay == 1

        print("PASS: Replay rejected; no duplicate ticket created.")

        print("\nSUCCESS: Secure chat confirmation tests passed.")

    finally:
        if conversation is not None:
            db.rollback()

            db.query(AIChatMessage).filter(
                AIChatMessage.conversation_id == conversation.id
            ).delete(synchronize_session=False)

            db.query(TicketConfirmation).filter(
                TicketConfirmation.conversation_id == conversation.id
            ).delete(synchronize_session=False)

            if created_ticket_id is not None:
                db.query(Ticket).filter(
                    Ticket.id == created_ticket_id
                ).delete(synchronize_session=False)

            db.query(AIConversation).filter(
                AIConversation.id == conversation.id
            ).delete(synchronize_session=False)

            db.commit()

        db.close()


if __name__ == "__main__":
    main()
