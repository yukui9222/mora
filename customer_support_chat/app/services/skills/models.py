from dataclasses import dataclass
from pathlib import Path
from typing import Any, TypedDict
from typing_extensions import NotRequired


@dataclass(frozen=True)
class SkillMetadata:
    name: str
    description: str
    assistant: str
    keywords: tuple[str, ...]
    exclude_keywords: tuple[str, ...]
    default: bool
    path: Path


class SkillSnapshot(TypedDict):
    name: str
    description: str
    version: str
    body: str


class SkillSession(TypedDict):
    skills: list[SkillSnapshot]
    user_turn: str
    delegation_id: NotRequired[str | None]


class SkillDelegation(TypedDict):
    assistant: str
    args: dict[str, Any]
    tool_call_id: str
