"""Select task instructions and keep per-task snapshots in graph state."""

import hashlib
import json
import logging
import os
import re
from functools import lru_cache
from typing import Any

import yaml

from .catalog import DEFAULT_SKILLS_DIR, SkillRegistry
from .models import SkillMetadata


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


def _matches(keyword: str, text: str) -> bool:
    keyword = keyword.casefold()
    text = text.casefold()
    if keyword.isascii() and any(character.isalpha() for character in keyword):
        # "book" must not match "booking status" or "notebook".
        pattern = r"(?<![a-z0-9_])" + re.escape(keyword) + r"(?![a-z0-9_])"
        return re.search(pattern, text) is not None
    return keyword in text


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


class SkillRuntime:
    def __init__(self, registry: SkillRegistry, max_skills: int = 2):
        self.registry = registry
        self.max_skills = max_skills

    def _select(
        self, catalog: list[SkillMetadata], assistant: str, text: str,
    ) -> list[SkillMetadata]:
        candidates = [skill for skill in catalog if skill.assistant == assistant]
        ranked = []
        for skill in candidates:
            if any(_matches(word, text) for word in skill.exclude_keywords):
                continue
            score = sum(_matches(word, text) for word in skill.keywords)
            if score:
                ranked.append((score, skill.name, skill))
        ranked.sort(key=lambda item: (-item[0], item[1]))
        return [item[2] for item in ranked[:self.max_skills]]

    def prepare(
        self, assistant: str, state: dict, completion_tools: set[str] | None = None,
    ) -> dict:
        if assistant == "primary_assistant":
            raise ValueError("The primary assistant uses a fixed prompt, not dynamic skills.")
        messages = state.get("messages", [])
        text, user_turn, user_index = _user_turn(messages)
        catalog = self.registry.discover()
        sessions = dict(state.get("skill_sessions") or {})
        active_assistant = state.get("active_skill_assistant")
        if active_assistant != assistant:
            # Entering another domain closes the previous domain's task scope.
            sessions = {}
            active_assistant = assistant
        previous = sessions.get(assistant)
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
        selected = self._select(catalog, assistant, text)
        if not selected:
            # A short reply (dates, "yes", an email) often needs the current
            # delegation's request to identify the task. Do not scan old turns.
            delegation_text = " ".join(
                json.dumps(call.get("args", {}), ensure_ascii=False)
                for message in messages[user_index + 1:]
                for call in (_field(message, "tool_calls", []) or [])
                if call.get("name", "").startswith("To")
            )
            selected = self._select(catalog, assistant, delegation_text)
        same_turn = previous and previous["user_turn"] == user_turn
        same_task = previous and (
            not selected
            or {skill.name for skill in selected}
            == {skill["name"] for skill in previous["skills"]}
        )
        reuse = previous and previous["skills"] and (same_turn or same_task)
        if reuse:
            snapshots = previous["skills"]
        else:
            if not selected:
                selected = [
                    skill for skill in catalog
                    if skill.assistant == assistant and skill.default
                    and not any(_matches(word, text) for word in skill.exclude_keywords)
                ][:self.max_skills]
            snapshots = []
            for skill in selected:
                try:
                    snapshots.append(self.registry.load(skill))
                except (OSError, ValueError, yaml.YAMLError) as error:
                    logger.warning("Could not load skill %s: %s", skill.name, error)
        sessions[assistant] = {"skills": snapshots, "user_turn": user_turn}
        logger.debug("Assistant %s uses skills %s", assistant, [s["name"] for s in snapshots])
        return {
            "skill_context": "\n\n".join(
                f"## {skill['name']}\n{skill['body']}" for skill in snapshots
            ) or "No task workflow matched. Clarify the request and use the existing tool descriptions.",
            "skill_sessions": sessions,
            "active_skill_assistant": active_assistant,
        }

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
