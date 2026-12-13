from uuid import uuid4
from datetime import timedelta

from backend.app.core.time_utils import utc_now
from backend.app.db.session import SessionLocal
from backend.app.models.ai_chat_message import AIChatMessage
from backend.app.models.ai_conversation import AIConversation
from backend.app.models.ticket import Ticket
from backend.app.models.ticket_confirmation import TicketConfirmation
from backend.app.models.user import User
from backend.app.schemas.ticket import TicketCreate
from backend.app.services.ticket_confirmation_service import (
    prepare_ticket_confirmation,
    cancel_pending_ticket,
)


def add_user_message(db, conversation_id, content):
    db.add(
        AIChatMessage(
            conversation_id=conversation_id,
            role="user",
            content=content,
        )
    )
    db.commit()


def main():
    db = SessionLocal()
    conversation = None
    employee = None
    test_title = f"Cancellation test {uuid4().hex[:8]}"
    expired_title = None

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
            title="Temporary ticket cancellation test",
        )
        db.add(conversation)
        db.commit()
        db.refresh(conversation)

        ticket_data = TicketCreate(
            ticket_type="incident",
            title=test_title,
            description="Testing secure ticket cancellation.",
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
        print("PASS: Pending proposal created.")

        ticket_count_before = (
            db.query(Ticket)
            .filter(
                Ticket.created_by == employee.id,
                Ticket.title == test_title,
            )
            .count()
        )
        assert ticket_count_before == 0

        print("\n--- Test 2: Reject ambiguous response ---")

        add_user_message(db, conversation.id, "maybe")

        try:
            cancel_pending_ticket(db, employee, conversation.id)
            raise AssertionError("Ambiguous rejection was accepted.")
        except ValueError:
            pass

        db.refresh(confirmation)
        assert confirmation.status == "pending"

        print("PASS: Ambiguous response does not cancel proposal.")

        print("\n--- Test 3: Accept explicit rejection ---")

        add_user_message(
            db,
            conversation.id,
            "No, don't create it.",
        )

        cancelled = cancel_pending_ticket(
            db,
            employee,
            conversation.id,
        )

        assert cancelled.status == "cancelled"

        print("PASS: Explicit rejection cancels the proposal.")

        ticket_count_after = (
            db.query(Ticket)
            .filter(
                Ticket.created_by == employee.id,
                Ticket.title == test_title,
            )
            .count()
        )
        assert ticket_count_after == 0

        print("PASS: Cancellation did not create a ticket.")

        print("\n--- Test 4: Reject expired proposal ---")

        expired_title = f"Expired cancellation test {uuid4().hex[:8]}"

        expired_confirmation = prepare_ticket_confirmation(
            db,
            TicketCreate(
                ticket_type="incident",
                title=expired_title,
                description="Testing expired proposal cancellation.",
                priority="low",
            ),
            employee,
            conversation.id,
        )

        expired_confirmation.expires_at = (
            utc_now() - timedelta(minutes=1)
        )
        db.commit()

        add_user_message(
            db,
            conversation.id,
            "Cancel it.",
        )

        try:
            cancel_pending_ticket(db, employee, conversation.id)
            raise AssertionError("Expired proposal was cancelled as pending.")
        except ValueError as exc:
            assert "expired" in str(exc).lower()

        db.refresh(expired_confirmation)
        assert expired_confirmation.status == "expired"

        print("PASS: Expired proposal is marked expired, not cancelled.")

        print("\nSUCCESS: Ticket cancellation tests passed.")

    finally:
        if conversation is not None:
            db.rollback()

            db.query(AIChatMessage).filter(
                AIChatMessage.conversation_id == conversation.id
            ).delete(synchronize_session=False)

            db.query(TicketConfirmation).filter(
                TicketConfirmation.conversation_id == conversation.id
            ).delete(synchronize_session=False)

            if employee is not None:
                test_titles = [test_title]

                if expired_title is not None:
                    test_titles.append(expired_title)

                db.query(Ticket).filter(
                    Ticket.created_by == employee.id,
                    Ticket.title.in_(test_titles),
                ).delete(synchronize_session=False)

            db.query(AIConversation).filter(
                AIConversation.id == conversation.id
            ).delete(synchronize_session=False)

            db.commit()

        db.close()


if __name__ == "__main__":
    main()
