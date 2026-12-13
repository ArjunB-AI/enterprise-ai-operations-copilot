from mcp.server.mcpserver.exceptions import ToolError
from mcp.server import MCPServer
from mcp.server.mcpserver import Context
from sqlalchemy.orm import Session
from contextlib import contextmanager
from collections.abc import Iterator

from backend.app.db.session import SessionLocal
from backend.app.models.user import User
from backend.app.services.ticket_service import (
    get_my_tickets,
    get_ticket_by_id as get_ticket_by_id_service,
)

from mcp_server.auth import (
    authenticate_mcp_token,
    validate_employee_conversation,
)

from pydantic import ValidationError

from backend.app.schemas.ticket import TicketCreate

from backend.app.services.ticket_confirmation_service import (
    prepare_ticket_confirmation,
    confirm_pending_ticket,
    cancel_pending_ticket
)

@contextmanager
def authenticated_employee_context(
    ctx: Context,
) -> Iterator[tuple[Session, User, int]]:
    """
    Authenticate the employee and validate conversation ownership.
    Manage the database session for the calling tool.
    """

    headers = ctx.headers or {}
    authorization = headers.get("authorization")

    if not authorization:
        raise ToolError("Authentication required.")

    parts = authorization.split()

    if len(parts) != 2 or parts[0].lower() != "bearer":
        raise ToolError("Invalid Authorization header.")

    authenticated_user = authenticate_mcp_token(parts[1])

    if authenticated_user is None:
        raise ToolError("Invalid or expired access token.")

    conversation_id_header = headers.get("x-conversation-id")

    if not conversation_id_header:
        raise ToolError("Conversation ID is required.")

    try:
        conversation_id = int(conversation_id_header)
    except (ValueError, TypeError):
        raise ToolError("Invalid conversation ID.")

    if not validate_employee_conversation(
        conversation_id=conversation_id,
        user_id=authenticated_user.id,
    ):
        raise ToolError(
            "Conversation not found or you do not have permission to access it."
        )

    db: Session = SessionLocal()

    try:
        current_user = (
            db.query(User)
            .filter(User.id == authenticated_user.id)
            .first()
        )

        if current_user is None or not current_user.is_active:
            raise ToolError("Authenticated user is unavailable.")

        if current_user.role != "employee":
            raise ToolError("Only employees can use this tool.")

        yield db, current_user, conversation_id

    finally:
        db.close()

def register_ticket_tools(mcp: MCPServer) -> None:
    """
    Register ticket management tools with the MCP server.
    """

    
    @mcp.tool()
    def get_employee_tickets(ctx: Context) -> list[dict]:
        """
        Retrieve all tickets belonging to the authenticated employee.

        Authentication is performed using the existing application JWT.
        Employee identity is never supplied by the LLM.
        """

        with authenticated_employee_context(ctx) as (
            db,
            current_user,
            conversation_id,
        ):
            tickets = get_my_tickets(
                db=db,
                current_user=current_user,
            )

            return [
                {
                    "id": ticket.id,
                    "ticket_type": ticket.ticket_type,
                    "title": ticket.title,
                    "description": ticket.description,
                    "status": ticket.status,
                    "priority": ticket.priority,
                    "created_at": ticket.created_at.isoformat(),
                    "updated_at": ticket.updated_at.isoformat(),
                }
                for ticket in tickets
            ]

    
    @mcp.tool()
    def get_ticket_by_id(
        ticket_id: int,
        ctx: Context,
    ) -> dict:
        """
        Retrieve a specific ticket belonging to the authenticated employee.

        The employee identity comes from the validated application JWT.
        The requested ticket must belong to that employee.
        """

        with authenticated_employee_context(ctx) as (
            db,
            current_user,
            conversation_id,
        ):
            ticket = get_ticket_by_id_service(
                db=db,
                ticket_id=ticket_id,
                current_user=current_user,
            )

            if ticket is None:
                return {
                    "error": "Ticket not found or you do not have permission to access it."
                }

            return {
                "id": ticket.id,
                "ticket_type": ticket.ticket_type,
                "title": ticket.title,
                "description": ticket.description,
                "status": ticket.status,
                "priority": ticket.priority,
                "created_at": ticket.created_at.isoformat(),
                "updated_at": ticket.updated_at.isoformat(),
            }

    
    @mcp.tool()
    def prepare_employee_ticket(
        ticket_type: str,
        title: str,
        description: str,
        priority: str,
        ctx: Context,
    ) -> dict:
        """
        Prepare a ticket proposal and request explicit employee confirmation.
        This tool never creates a ticket.
        The confirmation token remains internal to the backend.
        """

        try:
            ticket_data = TicketCreate(
                ticket_type=ticket_type,
                title=title,
                description=description,
                priority=priority,
            )
        except ValidationError as exc:
            raise ToolError(f"Invalid ticket details: {exc}")

        with authenticated_employee_context(ctx) as (
            db,
            current_user,
            conversation_id,
        ):
            confirmation = prepare_ticket_confirmation(
                db=db,
                ticket_data=ticket_data,
                current_user=current_user,
                conversation_id=conversation_id,
            )

            return {
                "status": "pending_confirmation",
                "expires_at": confirmation.expires_at.isoformat(),
                "ticket_proposal": ticket_data.model_dump(),
                "message": (
                    "A ticket proposal has been prepared. No ticket has been created. "
                    "Display every proposal field exactly as provided to the employee. "
                    "Ask the employee to clearly approve or reject this proposal. "
                    "If the employee requests changes, prepare a revised proposal and "
                    "display it again. A revised proposal requires fresh approval."
                ),
            }

    @mcp.tool()
    def confirm_employee_ticket(ctx: Context) -> dict:
        """
        Confirm a pending ticket proposal using the authenticated
        employee's latest chat message.

        No confirmation token or ticket details are accepted from the LLM.
        """

        with authenticated_employee_context(ctx) as (
            db,
            current_user,
            conversation_id,
        ):
            try:
                ticket = confirm_pending_ticket(
                    db=db,
                    current_user=current_user,
                    conversation_id=conversation_id,
                )
            except ValueError as exc:
                raise ToolError(str(exc))

            return {
                "status": "created",
                "ticket": {
                    "id": ticket.id,
                    "ticket_type": ticket.ticket_type,
                    "title": ticket.title,
                    "description": ticket.description,
                    "priority": ticket.priority,
                    "status": ticket.status,
                },
                "message": (
                    "The employee-confirmed ticket was created successfully."
                ),
            }

    @mcp.tool()
    def cancel_employee_ticket(ctx: Context) -> dict:
        """
        Cancel a pending ticket proposal only when the authenticated
        employee's latest chat message explicitly rejects it.

        No confirmation token or approval flag is accepted from the LLM.
        """

        with authenticated_employee_context(ctx) as (
            db,
            current_user,
            conversation_id,
        ):
            try:
                confirmation = cancel_pending_ticket(
                    db=db,
                    current_user=current_user,
                    conversation_id=conversation_id,
                )
            except ValueError as exc:
                raise ToolError(str(exc))

            return {
                "status": "cancelled",
                "message": (
                    "The ticket proposal has been cancelled. "
                    "No ticket was created."
                ),
            }


