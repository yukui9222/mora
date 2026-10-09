"""Parent/child document construction for the static FAQ knowledge base."""

from __future__ import annotations

import hashlib
import re
import uuid
from pathlib import Path
from typing import Iterable

from .chunkenizer import split_text_for_embedding


FAQ_SCHEMA_VERSION = 2
FAQ_CHILD_TYPE = "faq_child"
DEFAULT_PARENT_CHUNK_SIZE = 1800
DEFAULT_PARENT_CHUNK_OVERLAP = 100
DEFAULT_CHILD_CHUNK_SIZE = 600
DEFAULT_CHILD_CHUNK_OVERLAP = 80

_HEADING_PATTERN = re.compile(r"^(#{1,3})\s+(.+?)\s*$")


def _stable_digest(*parts: str) -> str:
    value = "\0".join(parts).encode("utf-8")
    return hashlib.sha256(value).hexdigest()


def _add_heading_context(text: str, heading_path: list[str]) -> str:
    """Ensure split fragments retain the Markdown headings needed for retrieval."""
    context = "\n".join(heading_path).strip()
    stripped = text.strip()
    if not context or stripped.startswith(context):
        return stripped
    if heading_path and stripped.startswith(heading_path[-1]):
        ancestors = "\n".join(heading_path[:-1]).strip()
        return f"{ancestors}\n{stripped}" if ancestors else stripped
    return f"{context}\n\n{stripped}"


def split_markdown_sections(content: str) -> list[dict]:
    """Split Markdown at H2/H3 boundaries while preserving heading ancestry.

    H3 sections become independent logical sections (for example, one attraction
    under a city H2). H2 documents without H3 headings remain one section. Text
    before the first H2 is retained as document-level context.
    """
    document_title = ""
    current_h2 = ""
    current_h3 = ""
    section_lines: list[str] = []
    sections: list[dict] = []

    def flush() -> None:
        nonlocal section_lines
        text = "\n".join(section_lines).strip()
        if not text:
            section_lines = []
            return

        # Do not create a parent containing only a heading when an H2 is merely
        # an ancestor of the H3 sections that follow it.
        body_lines = [
            line for line in section_lines
            if line.strip() and not _HEADING_PATTERN.match(line.strip())
        ]
        if not body_lines:
            section_lines = []
            return

        heading_path = [
            heading for heading in (document_title, current_h2, current_h3)
            if heading
        ]
        sections.append(
            {
                "content": _add_heading_context(text, heading_path),
                "heading_path": heading_path,
                "title": (current_h3 or current_h2 or document_title).lstrip("# "),
            }
        )
        section_lines = []

    for line in content.splitlines():
        match = _HEADING_PATTERN.match(line.strip())
        if match:
            level = len(match.group(1))
            normalized_heading = f"{'#' * level} {match.group(2).strip()}"
            if level == 1:
                if section_lines:
                    flush()
                document_title = normalized_heading
                current_h2 = ""
                current_h3 = ""
                section_lines = [normalized_heading]
            elif level == 2:
                flush()
                current_h2 = normalized_heading
                current_h3 = ""
                section_lines = [normalized_heading]
            else:
                flush()
                current_h3 = normalized_heading
                section_lines = [normalized_heading]
        else:
            section_lines.append(line)

    flush()
    return sections


def build_faq_parent_child_documents(
    sources: Iterable[tuple[str | Path, str]],
    *,
    parent_chunk_size: int = DEFAULT_PARENT_CHUNK_SIZE,
    parent_chunk_overlap: int = DEFAULT_PARENT_CHUNK_OVERLAP,
    child_chunk_size: int = DEFAULT_CHILD_CHUNK_SIZE,
    child_chunk_overlap: int = DEFAULT_CHILD_CHUNK_OVERLAP,
) -> list[dict]:
    """Build deterministic child records with a pointer to parent context.

    Each returned record is suitable for embedding and storage as a Qdrant
    point. The full parent is kept in the payload so query-time retrieval can
    return useful surrounding context without another database dependency.
    """
    records: list[dict] = []

    for source_value, content in sources:
        source = str(source_value)
        if not content or not content.strip():
            continue

        sections = split_markdown_sections(content)
        if not sections:
            sections = [{"content": content.strip(), "heading_path": [], "title": Path(source).stem}]

        for section_index, section in enumerate(sections):
            heading_path = section["heading_path"]
            parent_chunks = split_text_for_embedding(
                section["content"],
                chunk_size=parent_chunk_size,
                chunk_overlap=parent_chunk_overlap,
            )

            for parent_index, parent_chunk in enumerate(parent_chunks):
                parent_content = _add_heading_context(parent_chunk, heading_path)
                parent_id = _stable_digest(
                    source,
                    str(section_index),
                    str(parent_index),
                    parent_content,
                )
                child_chunks = split_text_for_embedding(
                    parent_content,
                    chunk_size=child_chunk_size,
                    chunk_overlap=child_chunk_overlap,
                )

                for child_index, child_chunk in enumerate(child_chunks):
                    child_content = _add_heading_context(child_chunk, heading_path)
                    child_id = str(
                        uuid.uuid5(
                            uuid.NAMESPACE_URL,
                            f"faq:{parent_id}:{child_index}:{child_content}",
                        )
                    )
                    records.append(
                        {
                            "id": child_id,
                            "content": child_content,
                            "type": FAQ_CHILD_TYPE,
                            "schema_version": FAQ_SCHEMA_VERSION,
                            "parent_id": parent_id,
                            "parent_content": parent_content,
                            "source": source,
                            "title": section["title"] or Path(source).stem,
                            "heading_path": heading_path,
                            "section_index": section_index,
                            "parent_index": parent_index,
                            "child_index": child_index,
                            "child_count": len(child_chunks),
                        }
                    )

    return records
