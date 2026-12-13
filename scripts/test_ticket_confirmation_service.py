from datetime import timedelta
from backend.app.core.time_utils import utc_now
from uuid import uuid4

from backend.app.db.session import SessionLocal
from backend.app.models.user import User
from backend.app.models.ai_conversation import AIConversation
from backend.app.models.ticket import Ticket
from backend.app.models.ticket_confirmation import TicketConfirmation
from backend.app.schemas.ticket import TicketCreate
from backend.app.services.ticket_confirmation_service import (
    prepare_ticket_confirmation,
    cancel_ticket_confirmation,
    confirm_and_create_ticket,
)


def main():
    db = SessionLocal()

    conversation = None
    other_conversation = None
    employee = None
    other_employee = None

    test_title = f"Confirmation test {uuid4().hex[:8]}"

    try:
        employee = (
            db.query(User)
            .filter(User.role == "employee")
            .first()
        )

        if employee is None:
            raise RuntimeError("No employee account found.")

        other_employee = (
            db.query(User)
            .filter(
                User.role == "employee",
                User.id != employee.id,
            )
            .first()
        )

        if other_employee is None:
            raise RuntimeError(
                "A second employee account is required for the ownership test."
            )

        conversation = AIConversation(
            user_id=employee.id,
            title="Temporary confirmation service test",
        )

        other_conversation = AIConversation(
            user_id=other_employee.id,
            title="Temporary ownership test",
        )

        db.add_all([conversation, other_conversation])
        db.commit()
        db.refresh(conversation)
        db.refresh(other_conversation)

        ticket_data = TicketCreate(
            ticket_type="incident",
            title=test_title,
            description="Temporary ticket for confirmation testing.",
            priority="low",
        )

        # Test 1: Prepare and cancel.
        confirmation = prepare_ticket_confirmation(
            db, ticket_data, employee, conversation.id
        )

        assert confirmation.status == "pending"

        cancelled = cancel_ticket_confirmation(
            db,
            confirmation.confirmation_token,
            employee,
            conversation.id,
        )

        assert cancelled.status == "cancelled"
        print("PASS: Pending confirmation can be cancelled.")

        # Test 2: Expired confirmation cannot create a ticket.
        expired = prepare_ticket_confirmation(
            db, ticket_data, employee, conversation.id
        )

        expired.expires_at = utc_now() - timedelta(seconds=1)
        db.commit()

        try:
            confirm_and_create_ticket(
                db,
                expired.confirmation_token,
                employee,
                conversation.id,
            )
            raise AssertionError("Expired confirmation was accepted.")
        except ValueError:
            db.refresh(expired)
            assert expired.status == "expired"

        print("PASS: Expired confirmation is rejected.")

        # Test 3: Preparing confirmation must not create a ticket.
        pending = prepare_ticket_confirmation(
            db, ticket_data, employee, conversation.id
        )

        ticket_count_before_confirmation = (
            db.query(Ticket)
            .filter(
                Ticket.created_by == employee.id,
                Ticket.title == test_title,
            )
            .count()
        )

        assert ticket_count_before_confirmation == 0

        print("PASS: No ticket is created before employee confirmation.")

        # Test 4: Another employee cannot use this confirmation.
        try:
            confirm_and_create_ticket(
                db,
                pending.confirmation_token,
                other_employee,
                conversation.id,
            )
            raise AssertionError(
                "Another employee was allowed to use this confirmation."
            )
        except ValueError:
            pass

        db.refresh(pending)
        assert pending.status == "pending"

        print("PASS: Another employee cannot use this confirmation.")

        # Test 5: Another conversation cannot use this confirmation.
        try:
            confirm_and_create_ticket(
                db,
                pending.confirmation_token,
                employee,
                other_conversation.id,
            )
            raise AssertionError(
                "Another conversation was allowed to use this confirmation."
            )
        except ValueError:
            pass

        db.refresh(pending)
        assert pending.status == "pending"

        print("PASS: Another conversation cannot use this confirmation.")

        # Test 6: Valid confirmation creates exactly one ticket.
        ticket = confirm_and_create_ticket(
            db,
            pending.confirmation_token,
            employee,
            conversation.id,
        )

        db.refresh(pending)

        assert ticket.title == test_title
        assert pending.status == "consumed"
        assert pending.ticket_id == ticket.id

        print("PASS: Confirmation creates and consumes one ticket.")

        # Test 7: Replaying the same confirmation is rejected.
        try:
            confirm_and_create_ticket(
                db,
                pending.confirmation_token,
                employee,
                conversation.id,
            )
            raise AssertionError("Confirmation replay was accepted.")
        except ValueError:
            pass

        ticket_count = (
            db.query(Ticket)
            .filter(
                Ticket.created_by == employee.id,
                Ticket.title == test_title,
            )
            .count()
        )

        assert ticket_count == 1

        print("PASS: Confirmation replay does not create another ticket.")

    finally:
        if conversation is not None and employee is not None:
            db.rollback()

            db.query(TicketConfirmation).filter(
                TicketConfirmation.conversation_id == conversation.id
            ).delete(synchronize_session=False)

            db.query(Ticket).filter(
                Ticket.created_by == employee.id,
                Ticket.title == test_title,
            ).delete(synchronize_session=False)

            if other_conversation is not None:
                db.query(TicketConfirmation).filter(
                    TicketConfirmation.conversation_id == other_conversation.id
                ).delete(synchronize_session=False)

                db.query(AIConversation).filter(
                    AIConversation.id == other_conversation.id
                ).delete(synchronize_session=False)

            db.query(AIConversation).filter(
                AIConversation.id == conversation.id
            ).delete(synchronize_session=False)

            db.commit()

        db.close()


if __name__ == "__main__":
    main()
