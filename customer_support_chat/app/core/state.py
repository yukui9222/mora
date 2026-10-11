from typing import Annotated, Literal, Optional
from typing_extensions import NotRequired, TypedDict
from langgraph.graph.message import AnyMessage, add_messages
from customer_support_chat.app.services.skills.models import SkillDelegation, SkillSession

def update_dialog_stack(left: list[str], right: Optional[str]) -> list[str]:
    """Push or pop the dialog state stack."""
    if right is None:
        return left
    if right == "pop":
        return left[:-1]
    return left + [right]

class State(TypedDict):
    messages: Annotated[list[AnyMessage], add_messages]
    summary: NotRequired[str]
    memory_context: NotRequired[str]
    memory_user_id: NotRequired[str]
    memory_last_finalized_id: NotRequired[str]
    skill_sessions: NotRequired[dict[str, SkillSession]]
    active_skill_assistant: NotRequired[Optional[str]]
    skill_delegation: NotRequired[SkillDelegation]
    skill_preparation_error: NotRequired[Optional[str]]
    dialog_state: Annotated[
        list[
            Literal[
                "assistant",
                "update_flight",
                "book_car_rental",
                "book_hotel",
                "book_excursion",
            ]
        ],
        update_dialog_stack,
    ]
