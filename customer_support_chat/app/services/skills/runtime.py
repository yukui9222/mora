"""Select workflows with a model and keep per-task snapshots in graph state."""

import hashlib
import json
import logging
import os
from functools import lru_cache
from typing import Any

import yaml
from langchain_core.exceptions import OutputParserException

from .catalog import DEFAULT_SKILLS_DIR, SkillRegistry
from .selection import SkillSelection


logger = logging.getLogger(__name__)


def _field(message: Any, name: str, default=None):
    if isinstance(message, dict):
        return message.get(name, default)
    return getattr(message, name, default)


def _text(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return " ".join(
            block.get("text", "") for block in content if isinstance(block, dict)
        )
    return ""


def _user_turn(messages: list) -> tuple[str, str, int]:
    for index in range(len(messages) - 1, -1, -1):
        message = messages[index]
        if isinstance(message, tuple) and message[0] in ("user", "human"):
            text = _text(message[1])
        elif _field(message, "type", _field(message, "role")) in ("human", "user"):
            text = _text(_field(message, "content", ""))
        else:
            continue
        digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
        key = str(_field(message, "id") or f"{index}:{digest}")
        return text, key, index
    return "", "no-user-turn", -1


def _has_completion_response(messages: list, completion_tools: set[str]) -> bool:
    completion_ids = {
        call["id"]
        for message in messages
        for call in (_field(message, "tool_calls", []) or [])
        if call.get("name") in completion_tools and "id" in call
    }
    return any(
        _field(message, "tool_call_id") in completion_ids for message in messages
    )


class SkillPreparationError(ValueError):
    """No business model/tool may run when workflow preparation fails."""


class SkillRuntime:
    def __init__(self, registry: SkillRegistry, max_skills: int = 2, selector=None):
        self.registry = registry
        self.max_skills = max_skills
        self.selector = selector

    @staticmethod
    def _delegation(state: dict, assistant: str, user_index: int) -> dict:
        """Resolve only the current turn's handoff, including its paired ToolMessage."""
        delegation = state.get("skill_delegation") or {}
        if delegation.get("assistant") != assistant:
            return {}
        identifier = delegation.get("tool_call_id")
        if not identifier:
            return {}
        current_messages = state.get("messages", [])[user_index + 1:]
        if any(call.get("id") == identifier
               for message in current_messages
               for call in (_field(message, "tool_calls", []) or [])):
            return delegation
        return {}

    @staticmethod
    def _prepared(assistant: str, sessions: dict, snapshots: list, user_turn: str, delegation: dict) -> dict:
        sessions = dict(sessions)
        sessions[assistant] = {
            "skills": snapshots, "user_turn": user_turn,
            "delegation_id": delegation.get("tool_call_id"),
        }
        return {
            "skill_context": "\n\n".join(
                f"## {skill['name']}\n{skill['body']}" for skill in snapshots
            ),
            "skill_sessions": sessions,
            "active_skill_assistant": assistant,
            "skill_preparation_error": None,
        }

    def context(self, assistant: str, state: dict) -> dict:
        """Read a prepared snapshot; never select or read mutable skill files here."""
        _, user_turn, user_index = _user_turn(state.get("messages", []))
        session = (state.get("skill_sessions") or {}).get(assistant)
        delegation = self._delegation(state, assistant, user_index)
        if (state.get("skill_preparation_error")
                or state.get("active_skill_assistant") != assistant
                or not session or not session.get("skills")
                or session.get("user_turn") != user_turn
                or session.get("delegation_id") != delegation.get("tool_call_id")
                or not all(skill.get("body") and skill.get("version") for skill in session["skills"])):
            raise SkillPreparationError("当前任务的处理流程尚未准备好，本次尚未执行操作，请重新说明您的需求。")
        return self._prepared(assistant, state["skill_sessions"], session["skills"], user_turn, delegation)

    def prepare(
        self, assistant: str, state: dict, completion_tools: set[str] | None = None,
        *, selector=None, config=None,
    ) -> dict:
        if assistant == "primary_assistant":
            raise ValueError("The primary assistant uses a fixed prompt, not dynamic skills.")
        messages = state.get("messages", [])
        text, user_turn, user_index = _user_turn(messages)
        sessions = dict(state.get("skill_sessions") or {})
        if state.get("active_skill_assistant") != assistant:
            # Entering another domain closes the previous domain's task scope.
            sessions = {}
        previous = sessions.get(assistant)
        delegation = self._delegation(state, assistant, user_index)
        if previous and previous["user_turn"] != user_turn and completion_tools:
            # Web approval executes tools outside the assistant loop. A new
            # user turn after a terminal tool response/approval acknowledgment
            # starts a new task. Resume within the same turn stays pinned.
            earlier_messages = messages[:user_index]
            _, _, earlier_user_index = _user_turn(earlier_messages)
            if _has_completion_response(
                earlier_messages[earlier_user_index + 1:], completion_tools,
            ):
                previous = None
        if (previous and previous.get("skills") and previous["user_turn"] == user_turn
                and previous.get("delegation_id") == delegation.get("tool_call_id")):
            return self._prepared(assistant, sessions, previous["skills"], user_turn, delegation)

        selector = selector or self.selector
        if selector is None:
            raise SkillPreparationError("暂时无法准备处理流程，本次尚未执行操作，请稍后重试。")
        # Give the selector bounded conversation data, never skill bodies or other domains' catalogs.
        recent_context = []
        for message in messages[-8:]:
            if isinstance(message, tuple):
                role, content = message
                calls = []
            else:
                role = _field(message, "type", _field(message, "role", ""))
                content = _field(message, "content", "")
                calls = _field(message, "tool_calls", []) or []
            recent_context.append({
                "role": role, "content": _text(content)[:2000],
                "tool_calls": json.dumps(calls, ensure_ascii=False)[:2000],
            })
        payload = {
            "assistant": assistant, "user_request": text,
            "delegation": delegation.get("args", {}), "max_skills": self.max_skills,
            "active_skills": [
                {"name": skill["name"], "description": skill["description"]}
                for skill in (previous or {}).get("skills", [])
            ],
            "recent_context": recent_context, "summary": str(state.get("summary", ""))[:4000],
        }
        # Retry invalid selections or concurrent file changes once, without executing business tools.
        selection_error = ""
        for attempt in range(2):
            catalog = {skill.name: skill for skill in self.registry.discover() if skill.assistant == assistant}
            payload["available_skills"] = [
                {"name": skill.name, "description": skill.description} for skill in catalog.values()
            ]
            payload["selection_error"] = selection_error
            try:
                raw = selector.invoke({"selection_context": json.dumps(payload, ensure_ascii=False)}, config)
                selection = raw if isinstance(raw, SkillSelection) else SkillSelection.model_validate(raw)
                names = selection.skill_names
                if selection.action == "clarify":
                    if names or not selection.clarification.strip():
                        raise ValueError("clarify requires a question and no selected skills")
                    raise SkillPreparationError(selection.clarification.strip())
                if selection.clarification:
                    raise ValueError("load/reuse cannot include a clarification")
                if selection.action == "reuse":
                    if names or not previous or not previous.get("skills"):
                        raise ValueError("reuse requires an active unfinished task and no selected names")
                    snapshots = previous["skills"]
                else:
                    if not 1 <= len(names) <= self.max_skills or len(set(names)) != len(names):
                        raise ValueError(f"select 1-{self.max_skills} distinct skill names")
                    if any(name not in catalog for name in names):
                        raise ValueError("choose only names from available_skills in this domain")
                    # All requested bodies must load; a partial load must never unlock the agent.
                    snapshots = [self.registry.load(catalog[name]) for name in names]
                logger.debug("Assistant %s %s skills %s", assistant, selection.action, [s["name"] for s in snapshots])
                return self._prepared(assistant, sessions, snapshots, user_turn, delegation)
            except SkillPreparationError:
                raise
            except (ValueError, OSError, yaml.YAMLError, OutputParserException) as error:
                logger.warning("Skill preparation for %s failed (attempt %s): %s", assistant, attempt + 1, error)
                selection_error = "Selection or loading failed. Choose valid domain skill names and a valid action."
        raise SkillPreparationError("暂时无法准备处理流程，本次尚未执行操作，请重新说明您的需求或稍后重试。")

    @staticmethod
    def finish(
        assistant: str, state: dict, prepared: dict, result: Any,
        completion_tools: set[str],
    ) -> dict:
        """Return checkpoint fields only; injected prompts never enter messages."""
        sessions = dict(prepared["skill_sessions"])
        active_assistant = prepared["active_skill_assistant"]
        calls = _field(result, "tool_calls", []) or []
        completed = any(call.get("name") == "CompleteOrEscalate" for call in calls)
        if not calls and completion_tools:
            messages = state.get("messages", [])
            _, _, user_index = _user_turn(messages)
            completed = completed or _has_completion_response(
                messages[user_index + 1:], completion_tools,
            )
        if completed:
            sessions.pop(assistant, None)
            if active_assistant == assistant:
                active_assistant = None
        return {"skill_sessions": sessions, "active_skill_assistant": active_assistant}


@lru_cache(maxsize=1)
def get_skill_runtime() -> SkillRuntime:
    return SkillRuntime(SkillRegistry(os.environ.get("SKILLS_DIR", DEFAULT_SKILLS_DIR)))
