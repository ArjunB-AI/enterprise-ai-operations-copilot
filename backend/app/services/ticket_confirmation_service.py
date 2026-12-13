import re
from datetime import datetime, timedelta
from backend.app.core.time_utils import utc_now

from sqlalchemy.orm import Session

from backend.app.models.ai_conversation import AIConversation
from backend.app.models.ticket_confirmation import TicketConfirmation
from backend.app.models.user import User
from backend.app.schemas.ticket import TicketCreate
from backend.app.services.ticket_service import create_ticket
from backend.app.models.ai_chat_message import AIChatMessage


CONFIRMATION_EXPIRY_MINUTES = 10


def normalize_confirmation_text(value: str) -> str:
    """Normalize text for conservative confirmation matching."""
    value = value.casefold()
    value = re.sub(r"[^\w\s]", " ", value)
    return " ".join(value.split())


def is_explicit_approval(message: str) -> bool:
    """
    Accept only clear, unambiguous approval phrases.

    Unknown or mixed responses fail closed.
    """
    normalized = normalize_confirmation_text(message)

    approved_phrases = {
        "yes",
        "yes please",
        "yes create it",
        "yes please create it",
        "yes create the ticket",
        "yes please create the ticket",
        "go ahead",
        "go ahead and create it",
        "please go ahead",
        "please proceed",
        "proceed",
        "i approve",
        "approved",
        "create it",
        "create the ticket",
        "please create it",
        "please create the ticket",
        "submit it",
        "please submit it",
        "submit the ticket",
        "please submit the ticket",
        "do it",
        "confirm",
        "yes create the modified ticket",
        "yes please create the modified ticket",
    }

    return normalized in approved_phrases


def is_explicit_rejection(message: str) -> bool:
    """Accept only clear employee rejection or cancellation phrases."""

    normalized = normalize_confirmation_text(message)

    rejected_phrases = {
        "no",
        "no thanks",
        "no thank you",
        "no don t create it",
        "no do not create it",
        "do not create it",
        "don t create it",
        "do not create the ticket",
        "don t create the ticket",
        "cancel",
        "cancel it",
        "cancel the ticket",
        "i reject",
        "i reject this proposal",
        "i do not approve",
        "i don t approve",
        "do not proceed",
        "don t proceed",
        "stop",
    }

    return normalized in rejected_phrases



def assistant_requested_confirmation(message: str) -> bool:
    """Check that the preceding assistant message requested approval."""
    normalized = normalize_confirmation_text(message)

    approval_requests = (
        "reply confirm to create this ticket",
        "would you like me to create this ticket",
        "would you like me to create it",
        "shall i create this ticket",
        "shall i create it",
        "would you like to proceed",
        "please confirm to create this ticket",
    )

    return any(
        phrase in normalized
        for phrase in approval_requests
    )



def prepare_ticket_confirmation(
    db: Session,
    ticket_data: TicketCreate,
    current_user: User,
    conversation_id: int,
) -> TicketConfirmation:
    """
    Prepare a ticket proposal and wait for employee confirmation.
    """

    try:
        # Lock the conversation to prevent concurrent proposals.
        conversation = (
            db.query(AIConversation)
            .filter(
                AIConversation.id == conversation_id,
                AIConversation.user_id == current_user.id,
            )
            .with_for_update()
            .first()
        )

        if conversation is None:
            raise ValueError("Conversation not found or access denied.")

        now = utc_now()

        # Find any existing pending confirmation.
        existing_confirmation = (
            db.query(TicketConfirmation)
            .filter(
                TicketConfirmation.conversation_id == conversation_id,
                TicketConfirmation.status == "pending",
            )
            .with_for_update()
            .first()
        )

        if existing_confirmation is not None:
            if existing_confirmation.expires_at <= now:
                existing_confirmation.status = "expired"
            else:
                existing_confirmation.status = "cancelled"

        # Store only validated ticket details.
        confirmation = TicketConfirmation(
            user_id=current_user.id,
            conversation_id=conversation_id,
            ticket_payload=ticket_data.model_dump(),
            status="pending",
            expires_at=now + timedelta(
                minutes=CONFIRMATION_EXPIRY_MINUTES
            ),
        )

        db.add(confirmation)
        db.commit()
        db.refresh(confirmation)

        return confirmation

    except Exception:
        db.rollback()
        raise


def cancel_ticket_confirmation(
    db: Session,
    confirmation_token: str,
    current_user: User,
    conversation_id: int,
) -> TicketConfirmation:
    """
    Cancel a pending ticket confirmation.
    """

    try:
        confirmation = (
            db.query(TicketConfirmation)
            .filter(
                TicketConfirmation.confirmation_token == confirmation_token,
                TicketConfirmation.user_id == current_user.id,
                TicketConfirmation.conversation_id == conversation_id,
            )
            .with_for_update()
            .first()
        )

        if confirmation is None:
            raise ValueError(
                "Confirmation not found or access denied."
            )

        if confirmation.status != "pending":
            raise ValueError(
                "This confirmation is no longer pending."
            )

        if confirmation.expires_at <= utc_now():
            confirmation.status = "expired"
            db.commit()

            raise ValueError(
                "This confirmation has expired."
            )

        confirmation.status = "cancelled"

        db.commit()
        db.refresh(confirmation)

        return confirmation

    except Exception:
        db.rollback()
        raise


def confirm_and_create_ticket(
    db: Session,
    confirmation_token: str,
    current_user: User,
    conversation_id: int,
):
    """
    Confirm a pending proposal and create its ticket
    in the same database transaction.
    """

    try:
        confirmation = (
            db.query(TicketConfirmation)
            .filter(
                TicketConfirmation.confirmation_token == confirmation_token,
                TicketConfirmation.user_id == current_user.id,
                TicketConfirmation.conversation_id == conversation_id,
            )
            .with_for_update()
            .first()
        )

        if confirmation is None:
            raise ValueError(
                "Confirmation not found or access denied."
            )

        if confirmation.status != "pending":
            raise ValueError(
                "This confirmation is no longer pending or has already been used."
            )

        now = utc_now()

        if confirmation.expires_at <= now:
            confirmation.status = "expired"
            db.commit()

            raise ValueError(
                "This confirmation has expired. Please prepare a new ticket proposal."
            )

        # Revalidate the exact proposal stored in the database.
        ticket_data = TicketCreate.model_validate(
            confirmation.ticket_payload
        )

        # Create the ticket without committing independently.
        ticket = create_ticket(
            db=db,
            ticket_data=ticket_data,
            current_user=current_user,
            commit=False,
        )

        # Mark the confirmation as consumed.
        confirmation.status = "consumed"
        confirmation.confirmed_at = now
        confirmation.consumed_at = now
        confirmation.ticket_id = ticket.id

        # Commit ticket creation and confirmation consumption together.
        db.commit()
        db.refresh(ticket)
        db.refresh(confirmation)

        return ticket

    except Exception:
        db.rollback()
        raise



def confirm_pending_ticket(
    db: Session,
    current_user: User,
    conversation_id: int,
):
    """
    Create a ticket only when the latest employee message contains
    an explicit approval of the exact pending proposal.
    """

    try:
        # Lock the employee's conversation first.
        conversation = (
            db.query(AIConversation)
            .filter(
                AIConversation.id == conversation_id,
                AIConversation.user_id == current_user.id,
            )
            .with_for_update()
            .first()
        )

        if conversation is None:
            raise ValueError("Conversation not found or access denied.")

        # Lock the pending proposal.
        confirmation = (
            db.query(TicketConfirmation)
            .filter(
                TicketConfirmation.user_id == current_user.id,
                TicketConfirmation.conversation_id == conversation_id,
                TicketConfirmation.status == "pending",
            )
            .with_for_update()
            .first()
        )

        if confirmation is None:
            raise ValueError(
                "There is no pending ticket proposal to confirm."
            )

        now = utc_now()

        if confirmation.expires_at <= now:
            confirmation.status = "expired"
            db.commit()
            raise ValueError(
                "This proposal has expired. Please prepare a new ticket proposal."
            )

        # Retrieve the latest employee message.
        latest_user_message = (
            db.query(AIChatMessage)
            .filter(
                AIChatMessage.conversation_id == conversation_id,
                AIChatMessage.role == "user",
            )
            .order_by(AIChatMessage.id.desc())
            .first()
        )

        if latest_user_message is None:
            raise ValueError("No employee approval message was found.")

        # Accept only a clear approval phrase.
        if not is_explicit_approval(latest_user_message.content):
            raise ValueError(
                "The response does not contain an unambiguous approval. "
                "Please clearly approve or decline the displayed proposal."
            )

        # Find the assistant message immediately preceding this employee turn.
        previous_assistant_message = (
            db.query(AIChatMessage)
            .filter(
                AIChatMessage.conversation_id == conversation_id,
                AIChatMessage.role == "assistant",
                AIChatMessage.id < latest_user_message.id,
            )
            .order_by(AIChatMessage.id.desc())
            .first()
        )

        if previous_assistant_message is None:
            raise ValueError(
                "The preceding ticket proposal could not be verified."
            )

        assistant_text = normalize_confirmation_text(
            previous_assistant_message.content
        )

        if not assistant_requested_confirmation(
            previous_assistant_message.content
        ):
            raise ValueError(
                "The preceding assistant message did not request "
                "approval for a ticket proposal."
            )

        # Revalidate the exact proposal stored in the database.
        ticket_data = TicketCreate.model_validate(
            confirmation.ticket_payload
        )

        # Verify that every proposal value was displayed to the employee.
        for value in ticket_data.model_dump().values():
            if value is None or str(value).strip() == "":
                continue

            displayed_value = normalize_confirmation_text(str(value))

            if displayed_value not in assistant_text:
                raise ValueError(
                    "The displayed proposal does not match the "
                    "pending ticket proposal."
                )

        # Create the ticket without committing independently.
        ticket = create_ticket(
            db=db,
            ticket_data=ticket_data,
            current_user=current_user,
            commit=False,
        )

        # Consume the proposal in the same database transaction.
        confirmation.status = "consumed"
        confirmation.confirmed_at = now
        confirmation.consumed_at = now
        confirmation.ticket_id = ticket.id

        db.commit()
        db.refresh(ticket)
        db.refresh(confirmation)

        return ticket

    except Exception:
        db.rollback()
        raise


def cancel_pending_ticket(
    db: Session,
    current_user: User,
    conversation_id: int,
) -> TicketConfirmation:
    """
    Cancel a pending ticket proposal only when the latest employee
    message explicitly rejects or cancels it.
    """

    try:
        conversation = (
            db.query(AIConversation)
            .filter(
                AIConversation.id == conversation_id,
                AIConversation.user_id == current_user.id,
            )
            .with_for_update()
            .first()
        )

        if conversation is None:
            raise ValueError("Conversation not found or access denied.")

        confirmation = (
            db.query(TicketConfirmation)
            .filter(
                TicketConfirmation.user_id == current_user.id,
                TicketConfirmation.conversation_id == conversation_id,
                TicketConfirmation.status == "pending",
            )
            .with_for_update()
            .first()
        )

        if confirmation is None:
            raise ValueError("There is no pending ticket proposal to cancel.")

        now = utc_now()

        if confirmation.expires_at <= now:
            confirmation.status = "expired"
            db.commit()
            raise ValueError(
                "This ticket proposal has expired."
            )

        latest_user_message = (
            db.query(AIChatMessage)
            .filter(
                AIChatMessage.conversation_id == conversation_id,
                AIChatMessage.role == "user",
            )
            .order_by(AIChatMessage.id.desc())
            .first()
        )

        if latest_user_message is None:
            raise ValueError("No employee response was found.")

        if not is_explicit_rejection(latest_user_message.content):
            raise ValueError(
                "The latest employee message does not contain "
                "an explicit rejection or cancellation."
            )

        confirmation.status = "cancelled"

        db.commit()
        db.refresh(confirmation)

        return confirmation

    except Exception:
        db.rollback()
        raise

