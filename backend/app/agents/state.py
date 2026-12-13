from typing import TypedDict

from sqlalchemy.orm import Session

from backend.app.models.user import User


class AgentState(TypedDict):
    user_message: str
    conversation_history: list[dict]
    conversation_summary: str
    intent: str
    ticket_intent: str
    response: str
    sources: list[dict]
    
class AgentContext(TypedDict):
    db: Session
    vector_db: Session
    current_user: User
    mcp_access_token: str
    conversation_id: int
