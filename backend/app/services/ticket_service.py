
from sqlalchemy.orm import Session

from backend.app.models.ticket import Ticket
from backend.app.models.user import User
from backend.app.schemas.ticket import TicketCreate


def create_ticket(
    db: Session,
    ticket_data: TicketCreate,
    current_user: User,
    commit: bool = True,
) -> Ticket:
    """
    Create a ticket for the authenticated user.
    """

    ticket = Ticket(
        ticket_type=ticket_data.ticket_type,
        title=ticket_data.title,
        description=ticket_data.description,
        priority=ticket_data.priority,
        created_by=current_user.id,
        status="open",
    )

    try:
        db.add(ticket)
        db.flush()

        if commit:
            db.commit()
            db.refresh(ticket)

        return ticket

    except Exception:
        if commit:
            db.rollback()
        raise


def get_my_tickets(
    db: Session,
    current_user: User,
) -> list[Ticket]:
    """
    Retrieve tickets created by the authenticated user.
    """

    tickets = (
        db.query(Ticket)
        .filter(Ticket.created_by == current_user.id)
        .order_by(Ticket.created_at.desc())
        .all()
    )

    return tickets


def get_ticket_by_id(
    db: Session,
    ticket_id: int,
    current_user: User,
) -> Ticket | None:
    """
    Retrieve a specific ticket belonging to the authenticated employee.

    Returns None if the ticket does not exist or does not belong
    to the authenticated employee.
    """

    ticket = (
        db.query(Ticket)
        .filter(
            Ticket.id == ticket_id,
            Ticket.created_by == current_user.id,
        )
        .first()
    )

    return ticket

