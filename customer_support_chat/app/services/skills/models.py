from dataclasses import dataclass
from pathlib import Path
from typing import TypedDict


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
