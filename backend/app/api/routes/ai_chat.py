import logging
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from backend.app.api.dependencies import require_role, oauth2_scheme
from backend.app.db.dependencies import get_db, get_vector_db
from backend.app.models.ai_chat_message import AIChatMessage
from backend.app.models.ai_conversation import AIConversation
from backend.app.models.user import User
from backend.app.schemas.ai_chat import (
    AIChatMessageCreate,
    AIChatMessageResponse,
    AIConversationCreate,
    AIConversationResponse,
    AIChatTurnResponse,
)

from backend.app.agents.graph import build_agent_graph
from backend.app.services.memory_service import update_conversation_memory


logger = logging.getLogger(__name__)


router = APIRouter(
    prefix="/ai-chat",
    tags=["AI Chat"],
)

agent = build_agent_graph()


@router.post(
    "/conversations",
    response_model=AIConversationResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_conversation(
    conversation_data: AIConversationCreate,
    current_user: User = Depends(require_role("employee")),
    db: Session = Depends(get_db),
):
    logger.info(
        "Creating AI conversation | user_id=%s",
        current_user.id,
    )

    conversation = AIConversation(
        user_id=current_user.id,
        title=conversation_data.title,
    )

    db.add(conversation)
    db.commit()
    db.refresh(conversation)

    logger.info(
        "AI conversation created | conversation_id=%s | user_id=%s",
        conversation.id,
        current_user.id,
    )

    return conversation


@router.get(
    "/conversations",
    response_model=list[AIConversationResponse],
)
def get_my_conversations(
    current_user: User = Depends(require_role("employee")),
    db: Session = Depends(get_db),
):
    conversations = (
        db.query(AIConversation)
        .filter(AIConversation.user_id == current_user.id)
        .order_by(AIConversation.updated_at.desc())
        .all()
    )

    logger.info(
        "AI conversations retrieved | user_id=%s | count=%s",
        current_user.id,
        len(conversations),
    )

    return conversations


@router.post(
    "/conversations/{conversation_id}/messages",
    response_model=AIChatTurnResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_user_message(
    conversation_id: int,
    message_data: AIChatMessageCreate,
    current_user: User = Depends(require_role("employee")),
    db: Session = Depends(get_db),
    vector_db: Session = Depends(get_vector_db),
    token: str = Depends(oauth2_scheme),
):
    logger.info(
        "AI chat request started | conversation_id=%s | user_id=%s",
        conversation_id,
        current_user.id,
    )

    # Step 1: Verify conversation ownership.
    conversation = (
        db.query(AIConversation)
        .filter(
            AIConversation.id == conversation_id,
            AIConversation.user_id == current_user.id,
        )
        .first()
    )

    if conversation is None:
        logger.warning(
            "AI chat conversation not found or access denied | conversation_id=%s | user_id=%s",
            conversation_id,
            current_user.id,
        )

        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Conversation not found",
        )

    logger.info(
        "Conversation ownership verified | conversation_id=%s | user_id=%s",
        conversation_id,
        current_user.id,
    )

    # Step 2: Save the employee's message.
    user_message = AIChatMessage(
        conversation_id=conversation.id,
        role="user",
        content=message_data.content,
    )

    conversation.updated_at = datetime.utcnow()
    db.add(user_message)
    db.commit()
    db.refresh(user_message)

    # Step 2.1: Retrieve the previous 10 messages from this conversation.
    previous_messages = (
        db.query(AIChatMessage)
        .filter(
            AIChatMessage.conversation_id == conversation_id,
            AIChatMessage.id != user_message.id,
        )
        .order_by(AIChatMessage.id.desc())
        .limit(10)
        .all()
    )

    # Restore chronological order.
    previous_messages.reverse()

    conversation_history = [
        {
            "role": message.role,
            "content": message.content,
        }
        for message in previous_messages
    ]

    logger.info(
        "Employee message saved | message_id=%s | conversation_id=%s",
        user_message.id,
        conversation_id,
    )

    # Step 3: Execute the LangGraph AI agent.
    try:
        logger.info(
            "Invoking AI agent | conversation_id=%s",
            conversation_id,
        )

        agent_result = agent.invoke(
            {
                "user_message": message_data.content,
                "conversation_summary": conversation.summary or "",
                "conversation_history": conversation_history,
                "intent": "",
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

        logger.info(
            "AI agent completed | conversation_id=%s | source_count=%s",
            conversation_id,
            len(agent_result["sources"]),
        )

    except Exception:
        logger.exception(
            "AI response generation failed | conversation_id=%s | user_id=%s",
            conversation_id,
            current_user.id,
        )

        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Failed to generate an AI response. Please try again.",
        )

    # Step 4: Save the assistant's response.
    assistant_message = AIChatMessage(
        conversation_id=conversation.id,
        role="assistant",
        content=agent_result["response"],
    )

    db.add(assistant_message)
    db.commit()
    db.refresh(assistant_message)

    logger.info(
        "Assistant message saved | message_id=%s | conversation_id=%s",
        assistant_message.id,
        conversation_id,
    )

    # Step 4.1: Update conversation memory.
    try:
        update_conversation_memory(
            db=db,
            conversation_id=conversation_id,
        )

    except Exception:
        db.rollback()

        logger.exception(
            "Conversation memory update failed | conversation_id=%s",
            conversation_id,
        )

    # Step 5: Return both messages and document sources.
    logger.info(
        "AI chat request completed | conversation_id=%s",
        conversation_id,
    )

    return {
        "user_message": user_message,
        "assistant_message": assistant_message,
        "sources": agent_result["sources"],
    }


@router.get(
    "/conversations/{conversation_id}/messages",
    response_model=list[AIChatMessageResponse],
)
def get_conversation_messages(
    conversation_id: int,
    current_user: User = Depends(require_role("employee")),
    db: Session = Depends(get_db),
):
    conversation = (
        db.query(AIConversation)
        .filter(
            AIConversation.id == conversation_id,
            AIConversation.user_id == current_user.id,
        )
        .first()
    )

    if conversation is None:
        logger.warning(
            "Message history access denied | conversation_id=%s | user_id=%s",
            conversation_id,
            current_user.id,
        )

        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Conversation not found",
        )

    messages = (
        db.query(AIChatMessage)
        .filter(AIChatMessage.conversation_id == conversation_id)
        .order_by(AIChatMessage.created_at.asc())
        .all()
    )

    logger.info(
        "Conversation messages retrieved | conversation_id=%s | count=%s",
        conversation_id,
        len(messages),
    )

    return messages
