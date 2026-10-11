"""Mandatory shared preparation node between domain handoff and execution."""

from langchain_core.messages import AIMessage
from langchain_core.runnables import RunnableConfig

from customer_support_chat.app.core.state import State
from .runtime import SkillPreparationError, get_skill_runtime


def create_skill_preparation_node(selector, completion_tools: dict[str, set[str]], runtime=None):
    def prepare_skill(state: State, config: RunnableConfig):
        assistant = (state.get("skill_delegation") or {}).get("assistant")
        try:
            if assistant not in completion_tools:
                raise SkillPreparationError("暂时无法确定处理范围，本次尚未执行操作，请重新说明您的需求。")
            prepared = (runtime or get_skill_runtime()).prepare(
                assistant, state, completion_tools[assistant], selector=selector, config=config,
            )
            # Bodies live in task snapshots. The rendered prompt never enters shared messages/State.
            return {key: prepared[key] for key in (
                "skill_sessions", "active_skill_assistant", "skill_preparation_error",
            )}
        except SkillPreparationError as error:
            return {
                "skill_sessions": {}, "active_skill_assistant": None,
                "skill_preparation_error": str(error),
                "messages": [AIMessage(content=str(error))],
            }

    return prepare_skill


def route_prepared_skill(state: State) -> str:
    if state.get("skill_preparation_error"):
        return "skill_preparation_failed"
    assistant = state.get("active_skill_assistant")
    if not assistant or not (state.get("skill_sessions") or {}).get(assistant, {}).get("skills"):
        raise SkillPreparationError("Prepared workflow is missing; refusing to enter a business assistant")
    return assistant
