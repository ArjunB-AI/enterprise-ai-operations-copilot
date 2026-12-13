
from dataclasses import dataclass

import jwt
from sqlalchemy.orm import Session

from backend.app.core.config import settings
from backend.app.db.session import SessionLocal
from backend.app.models.user import User
from backend.app.models.ai_conversation import AIConversation


@dataclass(frozen=True)
class AuthenticatedUser:
    id: int
    email: str
    full_name: str
    role: str


def authenticate_mcp_token(token: str) -> AuthenticatedUser | None:
    """
    Validate an application JWT and retrieve the authenticated user.
    """

    try:
        payload = jwt.decode(
            token,
            settings.jwt_secret_key,
            algorithms=[settings.jwt_algorithm],
        )

        user_id = payload.get("sub")

        if user_id is None:
            return None

        user_id = int(user_id)

    except (jwt.InvalidTokenError, ValueError, TypeError):
        return None

    db: Session = SessionLocal()

    try:
        user = (
            db.query(User)
            .filter(User.id == user_id)
            .first()
        )

        if user is None or not user.is_active:
            return None

        return AuthenticatedUser(
            id=user.id,
            email=user.email,
            full_name=user.full_name,
            role=user.role,
        )

    finally:
        db.close()


def validate_employee_conversation(
    conversation_id: int,
    user_id: int,
) -> bool:
    """
    Verify that the conversation exists and belongs to the authenticated user.
    """

    if conversation_id <= 0:
        return False

    db: Session = SessionLocal()

    try:
        conversation = (
            db.query(AIConversation)
            .filter(
                AIConversation.id == conversation_id,
                AIConversation.user_id == user_id,
            )
            .first()
        )

        return conversation is not None

    finally:
        db.close()