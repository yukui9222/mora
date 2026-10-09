"""Shared JSONL, validation, and reporting helpers."""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any, Iterable


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DATA_DIR = PROJECT_ROOT / "evaluation" / "datasets"
DEFAULT_REPORT_DIR = PROJECT_ROOT / "evaluation" / "reports"


class EvaluationDataError(ValueError):
    """Raised when an evaluation record is incomplete or malformed."""


def load_jsonl(path: str | Path) -> list[dict[str, Any]]:
    source = Path(path)
    records: list[dict[str, Any]] = []
    with source.open(encoding="utf-8") as handle:
        for line_number, raw_line in enumerate(handle, start=1):
            line = raw_line.strip()
            if not line or line.startswith("#"):
                continue
            try:
                record = json.loads(line)
            except json.JSONDecodeError as exc:
                raise EvaluationDataError(
                    f"{source}:{line_number}: invalid JSON: {exc.msg}"
                ) from exc
            if not isinstance(record, dict):
                raise EvaluationDataError(
                    f"{source}:{line_number}: each line must be a JSON object"
                )
            record.setdefault("_line", line_number)
            records.append(record)
    if not records:
        raise EvaluationDataError(f"{source}: no evaluation records found")
    return records


def require_fields(record: dict[str, Any], fields: Iterable[str], *, dataset: str) -> None:
    missing = [field for field in fields if field not in record]
    if missing:
        location = f"line {record.get('_line', '?')}"
        raise EvaluationDataError(
            f"{dataset} {location}: missing required fields {missing}"
        )


def safe_ratio(numerator: int | float, denominator: int | float) -> float:
    if not denominator:
        return 0.0
    return numerator / denominator


def mean(values: Iterable[float]) -> float:
    materialized = list(values)
    return sum(materialized) / len(materialized) if materialized else 0.0


def normalize_scalar(value: Any) -> Any:
    """Normalize values returned by SQLite/tools without hiding type mistakes."""
    if isinstance(value, bool):
        return int(value)
    if value is None or isinstance(value, (int, float, str)):
        return value
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return str(value)


def write_report(report: dict[str, Any], output: str | Path | None) -> None:
    serialized = json.dumps(report, ensure_ascii=False, indent=2)
    if output is None:
        print(serialized)
        return
    destination = Path(output)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(serialized + "\n", encoding="utf-8")
    print(f"Report written to {destination}")


def round_metrics(value: Any, digits: int = 6) -> Any:
    if isinstance(value, float):
        if math.isnan(value) or math.isinf(value):
            return value
        return round(value, digits)
    if isinstance(value, list):
        return [round_metrics(item, digits) for item in value]
    if isinstance(value, dict):
        return {key: round_metrics(item, digits) for key, item in value.items()}
    return value
