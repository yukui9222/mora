"""Evaluate whether structured or vector-assisted tools expose fresh SQL state."""

from __future__ import annotations

import importlib
import os
import re
import shutil
import sqlite3
import tempfile
from pathlib import Path
from typing import Any

from .common import load_jsonl, normalize_scalar, require_fields, round_metrics, safe_ratio


DOMAIN_CONFIG = {
    "hotel": {
        "module": "customer_support_chat.app.services.tools.hotels",
        "tool": "search_hotels",
        "table": "hotels",
        "id_column": "id",
    },
    "car_rental": {
        "module": "customer_support_chat.app.services.tools.cars",
        "tool": "search_car_rentals",
        "table": "car_rentals",
        "id_column": "id",
    },
    "excursion": {
        "module": "customer_support_chat.app.services.tools.excursions",
        "tool": "search_trip_recommendations",
        "table": "trip_recommendations",
        "id_column": "id",
    },
    "flight": {
        "module": "customer_support_chat.app.services.tools.flights",
        "tool": "search_flights",
        "table": "flights",
        "id_column": "flight_id",
    },
}

_IDENTIFIER = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def _identifier(value: str) -> str:
    if not _IDENTIFIER.fullmatch(value):
        raise ValueError(f"unsafe SQL identifier in evaluation data: {value!r}")
    return value


def _apply_updates(
    db_path: Path,
    *,
    table: str,
    id_column: str,
    entity_id: Any,
    updates: dict[str, Any],
) -> None:
    if not updates:
        raise ValueError("dynamic-state case must change at least one field")
    table = _identifier(table)
    id_column = _identifier(id_column)
    fields = [_identifier(field) for field in updates]
    assignments = ", ".join(f"{field} = ?" for field in fields)
    values = [updates[field] for field in fields]
    with sqlite3.connect(db_path) as connection:
        cursor = connection.execute(
            f"UPDATE {table} SET {assignments} WHERE {id_column} = ?",
            [*values, entity_id],
        )
        if cursor.rowcount != 1:
            raise ValueError(
                f"expected one {table} row for {id_column}={entity_id!r}, "
                f"updated {cursor.rowcount}"
            )


def _read_expected_row(
    db_path: Path,
    *,
    table: str,
    id_column: str,
    entity_id: Any,
    fields: list[str],
) -> dict[str, Any]:
    table = _identifier(table)
    id_column = _identifier(id_column)
    fields = [_identifier(field) for field in fields]
    with sqlite3.connect(db_path) as connection:
        connection.row_factory = sqlite3.Row
        row = connection.execute(
            f"SELECT {', '.join(fields)} FROM {table} WHERE {id_column} = ?",
            (entity_id,),
        ).fetchone()
    if row is None:
        raise ValueError(f"missing {table} row for {id_column}={entity_id!r}")
    return {field: normalize_scalar(row[field]) for field in fields}


def _patch_tool_databases(db_path: Path) -> dict[str, Any]:
    modules: dict[str, Any] = {}
    for domain, config in DOMAIN_CONFIG.items():
        module = importlib.import_module(config["module"])
        module.db = str(db_path)
        modules[domain] = module
    return modules


def evaluate_dynamic_state(
    dataset_path: str,
    *,
    source_db: str,
) -> dict[str, Any]:
    cases = load_jsonl(dataset_path)
    for case in cases:
        require_fields(
            case,
            ("id", "domain", "query", "entity_id", "updates", "assert_fields"),
            dataset="dynamic-state dataset",
        )
        if case["domain"] not in DOMAIN_CONFIG:
            raise ValueError(
                f"dynamic case {case['id']}: unsupported domain {case['domain']!r}"
            )
        if not case["assert_fields"]:
            raise ValueError(f"dynamic case {case['id']}: assert_fields is empty")

    source_path = Path(source_db).resolve()
    if not source_path.is_file():
        raise FileNotFoundError(f"SQLite source database not found: {source_path}")

    case_reports: list[dict[str, Any]] = []
    correct_fields = 0
    total_fields = 0
    with tempfile.TemporaryDirectory(prefix="rag-dynamic-eval-") as tmpdir:
        evaluation_db = Path(tmpdir) / "travel2.sqlite"
        shutil.copy2(source_path, evaluation_db)
        # Set the environment before lazy imports and patch globals afterwards.
        os.environ["SQLITE_DB_PATH"] = str(evaluation_db)
        tool_modules = _patch_tool_databases(evaluation_db)

        for case in cases:
            # Every case starts from the exact same database snapshot.
            shutil.copy2(source_path, evaluation_db)
            config = DOMAIN_CONFIG[case["domain"]]
            table = config["table"]
            id_column = config["id_column"]
            _apply_updates(
                evaluation_db,
                table=table,
                id_column=id_column,
                entity_id=case["entity_id"],
                updates=case["updates"],
            )
            expected = _read_expected_row(
                evaluation_db,
                table=table,
                id_column=id_column,
                entity_id=case["entity_id"],
                fields=case["assert_fields"],
            )

            module = tool_modules[case["domain"]]
            tool = getattr(module, config["tool"])
            if case["domain"] in {"hotel", "flight"}:
                key = "hotel_id" if case["domain"] == "hotel" else "flight_id"
                arguments = case.get("tool_args", {key: case["entity_id"]})
            else:
                arguments = {"query": case["query"]}
            results = tool.invoke({**arguments, "limit": int(case.get("limit", 5))})
            matched_result = next(
                (
                    result
                    for result in results
                    if str(result.get(id_column)) == str(case["entity_id"])
                ),
                None,
            )
            field_checks: dict[str, bool] = {}
            actual: dict[str, Any] = {}
            for field in case["assert_fields"]:
                value = (
                    normalize_scalar(matched_result.get(field))
                    if matched_result is not None
                    else None
                )
                actual[field] = value
                field_checks[field] = matched_result is not None and value == expected[field]

            case_correct = sum(field_checks.values())
            correct_fields += case_correct
            total_fields += len(field_checks)
            case_reports.append(
                {
                    "id": case["id"],
                    "domain": case["domain"],
                    "query": case["query"],
                    "entity_id": case["entity_id"],
                    "retrieved": matched_result is not None,
                    "expected": expected,
                    "actual": actual,
                    "field_checks": field_checks,
                    "passed": bool(field_checks) and all(field_checks.values()),
                }
            )

    passed_cases = sum(case["passed"] for case in case_reports)
    return round_metrics(
        {
            "evaluation": "dynamic_state_consistency",
            "dataset": str(dataset_path),
            "source_db": str(source_path),
            "case_count": len(cases),
            "metrics": {
                # A case is consistent only when every requested dynamic field
                # exactly matches SQLite. This avoids inflating the headline
                # metric with several easy fields from a partially wrong row.
                "dynamic_state_consistency": safe_ratio(passed_cases, len(cases)),
                "field_accuracy": safe_ratio(correct_fields, total_fields),
                "retrieval_coverage": safe_ratio(
                    sum(case["retrieved"] for case in case_reports), len(cases)
                ),
                "correct_fields": correct_fields,
                "total_fields": total_fields,
            },
            "cases": case_reports,
        }
    )
