
import logging

from backend.app.agents.state import AgentState


logger = logging.getLogger(__name__)


def route_by_intent(state: AgentState) -> str:

    intent = state["intent"]
    ticket_intent = state.get("ticket_intent", "none")

    logger.info(
        "Agent routing started | intent=%s | ticket_intent=%s",
        intent,
        ticket_intent,
    )

    # Ticket-related operations take priority.
    if ticket_intent in {
        "create",
        "approve",
        "reject",
        "modify",
        "question",
    }:
        logger.info("Agent route selected | destination=ticket_agent")
        return "ticket_agent"

    if intent == "knowledge":
        logger.info("Agent route selected | destination=knowledge")
        return "knowledge"

    if intent == "action":
        logger.info("Agent route selected | destination=action")
        return "action"

    if intent == "conversation":
        logger.info("Agent route selected | destination=conversation")
        return "conversation"

    logger.error(
        "Agent routing failed | unsupported_intent=%s",
        intent,
    )

    raise ValueError(f"Unsupported intent: {intent}")
