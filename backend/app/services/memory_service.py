
import logging

from sqlalchemy.orm import Session

from backend.app.models.ai_chat_message import AIChatMessage
from backend.app.models.ai_conversation import AIConversation
from backend.app.services.llm_service import generate_conversation_summary


logger = logging.getLogger(__name__)


RECENT_MESSAGE_COUNT = 10


def update_conversation_memory(
    db: Session,
    conversation_id: int,
) -> None:

    # Step 1: Retrieve the conversation.
    conversation = (
        db.query(AIConversation)
        .filter(AIConversation.id == conversation_id)
        .with_for_update()
        .first()
    )

    if conversation is None:
        logger.warning(
            "Conversation memory update skipped | conversation_id=%s",
            conversation_id,
        )
        return

    # Step 2: Find the oldest message among the latest 10 messages.
    recent_boundary = (
        db.query(AIChatMessage)
        .filter(
            AIChatMessage.conversation_id == conversation_id,
        )
        .order_by(AIChatMessage.id.desc())
        .offset(RECENT_MESSAGE_COUNT - 1)
        .first()
    )

    # Not enough messages to generate a summary.
    if recent_boundary is None:
        return

    # Step 3: Retrieve older messages that have not been summarized.
    message_query = db.query(AIChatMessage).filter(
        AIChatMessage.conversation_id == conversation_id,
        AIChatMessage.id < recent_boundary.id,
    )

    if conversation.summary_up_to_message_id is not None:
        message_query = message_query.filter(
            AIChatMessage.id > conversation.summary_up_to_message_id,
        )

    messages = (
        message_query
        .order_by(AIChatMessage.id.asc())
        .all()
    )

    if not messages:
        logger.info(
            "No new messages to summarize | conversation_id=%s",
            conversation_id,
        )
        return

    # Step 4: Prepare messages for summarization.
    messages_to_summarize = [
        {
            "role": message.role,
            "content": message.content,
        }
        for message in messages
    ]

    logger.info(
        "Updating conversation memory | conversation_id=%s | message_count=%s",
        conversation_id,
        len(messages),
    )

    # Step 5: Generate an updated summary.
    updated_summary = generate_conversation_summary(
        existing_summary=conversation.summary,
        messages=messages_to_summarize,
    )

    if not updated_summary or not updated_summary.strip():
        logger.error(
            "Conversation summary generation returned an empty result | "
            "conversation_id=%s",
            conversation_id,
        )
        return

    # Step 6: Update summary and tracking ID together.
    conversation.summary = updated_summary
    conversation.summary_up_to_message_id = messages[-1].id

    db.commit()

    logger.info(
        "Conversation memory updated | conversation_id=%s | summarized_up_to_message_id=%s",
        conversation_id,
        conversation.summary_up_to_message_id,
    )
