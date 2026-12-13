
from backend.app.agents.nodes import classify_intent
from backend.app.agents.routing import route_by_intent


test_cases = [
    {
        "name": "General laptop question",
        "message": "How can I replace my laptop?",
        "history": [],
    },
    {
        "name": "Knowledge question",
        "message": "What is the company password policy?",
        "history": [],
    },
    {
        "name": "Explicit ticket creation",
        "message": "Create a ticket because my laptop is not working.",
        "history": [],
    },
    {
        "name": "Application access request",
        "message": "I need access to a new application.",
        "history": [],
    },
    {
        "name": "Approval with proposal",
        "message": "Yes, please proceed.",
        "history": [
            {
                "role": "assistant",
                "content": (
                    "Proposed ticket: Incident. "
                    "Title: Laptop not working. "
                    "Description: The laptop is not working. "
                    "Priority: Medium. "
                    "Would you like me to create this ticket?"
                ),
            }
        ],
    },
    {
        "name": "Rejection",
        "message": "No, don't create it.",
        "history": [
            {
                "role": "assistant",
                "content": (
                    "Proposed ticket: Incident. "
                    "Title: Laptop not working. "
                    "Description: The laptop is not working. "
                    "Priority: Medium. "
                    "Would you like me to create this ticket?"
                ),
            }
        ],
    },
    {
        "name": "Modification",
        "message": "Change the priority to high.",
        "history": [
            {
                "role": "assistant",
                "content": (
                    "Proposed ticket: Incident. "
                    "Title: Laptop not working. "
                    "Description: The laptop is not working. "
                    "Priority: Medium. "
                    "Would you like me to create this ticket?"
                ),
            }
        ],
    },
    {
        "name": "Question about proposal",
        "message": "What will happen after you create this ticket?",
        "history": [
            {
                "role": "assistant",
                "content": (
                    "Proposed ticket: Incident. "
                    "Title: Laptop not working. "
                    "Description: The laptop is not working. "
                    "Priority: Medium. "
                    "Would you like me to create this ticket?"
                ),
            }
        ],
    },
    {
        "name": "Ambiguous response",
        "message": "Maybe.",
        "history": [
            {
                "role": "assistant",
                "content": (
                    "Would you like me to create this ticket?"
                ),
            }
        ],
    },
]


for test in test_cases:
    state = {
        "user_message": test["message"],
        "conversation_history": test["history"],
        "conversation_summary": "",
        "intent": "",
        "ticket_intent": "",
        "response": "",
        "sources": [],
    }

    result = classify_intent(state)

    # Verify which graph node receives this intent.
    route = route_by_intent(result)

    print("\n" + "=" * 60)
    print(f"Test: {test['name']}")
    print(f"Message: {test['message']}")
    print(f"Intent: {result['intent']}")
    print(f"Ticket intent: {result['ticket_intent']}")
    print(f"Graph route: {route}")
    print("=" * 60)
