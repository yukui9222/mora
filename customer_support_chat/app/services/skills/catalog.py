"""Discover YAML metadata, then read only selected skill bodies.

Metadata is refreshed when a file's timestamp/size changes. Task snapshots carry
the body and its content hash, so checkpoints do not depend on a mutable file.
"""

import hashlib
import logging
from io import StringIO
from pathlib import Path
from threading import RLock

import yaml

from .models import SkillMetadata, SkillSnapshot


logger = logging.getLogger(__name__)
DEFAULT_SKILLS_DIR = Path(__file__).resolve().parents[4] / "skills"


class SkillRegistry:
    def __init__(self, directory: str | Path = DEFAULT_SKILLS_DIR):
        self.directory = Path(directory).resolve()
        self._cache: dict[Path, tuple[tuple[int, int], SkillMetadata | None]] = {}
        self._lock = RLock()

    @staticmethod
    def _read_header(stream) -> dict:
        if stream.readline().strip() != "---":
            raise ValueError("SKILL.md must start with YAML frontmatter")
        lines = []
        for line in stream:
            if line.strip() == "---":
                header = yaml.safe_load("".join(lines))
                if not isinstance(header, dict):
                    raise ValueError("skill metadata must be a mapping")
                return header
            lines.append(line)
        raise ValueError("missing closing frontmatter separator")

    @staticmethod
    def _metadata(path: Path, header: dict) -> SkillMetadata:
        for key in ("name", "description", "assistant"):
            if not isinstance(header.get(key), str) or not header[key].strip():
                raise ValueError(f"{key} must be a nonempty string")
        keyword_lists = {}
        for key in ("keywords", "exclude_keywords"):
            value = header.get(key, [])
            if not isinstance(value, list) or any(
                not isinstance(item, str) or not item.strip() for item in value
            ):
                raise ValueError(f"{key} must be a list of nonempty strings")
            keyword_lists[key] = tuple(value)
        default = header.get("default", False)
        if not isinstance(default, bool):
            raise ValueError("default must be a boolean")
        return SkillMetadata(
            name=header["name"], description=header["description"],
            assistant=header["assistant"], default=default, path=path,
            **keyword_lists,
        )

    def discover(self) -> list[SkillMetadata]:
        with self._lock:
            paths = sorted(self.directory.glob("*/SKILL.md"))
            self._cache = {p: entry for p, entry in self._cache.items() if p in paths}
            skills = []
            names = set()
            for path in paths:
                fingerprint = None
                try:
                    stat = path.stat()
                    fingerprint = (stat.st_mtime_ns, stat.st_size)
                    cached = self._cache.get(path)
                    if cached is not None and cached[0] == fingerprint:
                        metadata = cached[1]
                    else:
                        with path.open(encoding="utf-8") as stream:
                            metadata = self._metadata(path, self._read_header(stream))
                        self._cache[path] = (fingerprint, metadata)
                    if metadata is None:
                        continue
                    if metadata.name in names:
                        logger.warning("Ignoring duplicate skill name %s in %s", metadata.name, path)
                        continue
                    names.add(metadata.name)
                    skills.append(metadata)
                except (OSError, ValueError, yaml.YAMLError) as error:
                    logger.warning("Ignoring invalid skill %s: %s", path, error)
                    if fingerprint is not None:
                        self._cache[path] = (fingerprint, None)
            return skills

    def load(self, metadata: SkillMetadata) -> SkillSnapshot:
        # Re-read the header together with the body, rather than pairing a new
        # body with stale metadata during a concurrent file update.
        content = metadata.path.read_text(encoding="utf-8")
        stream = StringIO(content)
        header = self._read_header(stream)
        current = self._metadata(metadata.path, header)
        body = stream.read().strip()
        if current != metadata:
            raise ValueError("skill metadata changed during selection; retry next turn")
        if not body:
            raise ValueError("skill body cannot be empty")
        version = hashlib.sha256(content.encode("utf-8")).hexdigest()
        return {
            "name": current.name, "description": current.description,
            "version": version, "body": body,
        }
