"""End-to-end task-success evaluation against the production LangGraph."""

from __future__ import annotations

import asyncio
import importlib
import os
import re
import shutil
import sqlite3
import tempfile
import uuid
from pathlib import Path
from typing import Any

from .common import load_jsonl, mean, normalize_scalar, require_fields, round_metrics
from .dynamic import DOMAIN_CONFIG, _identifier


async def _invoke_with_retry(
    graph: Any,
    graph_input: Any,
    config: dict[str, Any],
    *,
    max_attempts: int = 6,
) -> Any:
    """Retry transient model throttling without swallowing other failures."""
    for attempt in range(1, max_attempts + 1):
        try:
            return await graph.ainvoke(graph_input, config)
        except Exception as exc:
            message = str(exc).lower()
            retryable = (
                exc.__class__.__name__ == "RateLimitError"
                or "rate limit" in message
                or "error code: 429" in message
            )
            if not retryable or attempt == max_attempts:
                raise
            await asyncio.sleep(min(2 ** attempt, 30))
    raise RuntimeError("unreachable retry state")


def _patch_tool_databases(db_path: Path) -> None:
    for config in DOMAIN_CONFIG.values():
        module = importlib.import_module(config["module"])
        module.db = str(db_path)
    importlib.import_module("customer_support_chat.app.services.tools.sql_query").db = str(db_path)


def _tool_calls(messages: list[Any]) -> list[dict[str, Any]]:
    calls: list[dict[str, Any]] = []
    for message in messages:
        for call in getattr(message, "tool_calls", None) or []:
            calls.append(
                {
                    "name": call.get("name"),
                    "args": call.get("args", {}),
                    "id": call.get("id"),
                }
            )
    return calls


def _last_visible_response(messages: list[Any]) -> str:
    for message in reversed(messages):
        content = getattr(message, "content", None)
        if (
            isinstance(content, str)
            and content.strip()
            and not (getattr(message, "tool_calls", None) or [])
            and message.__class__.__name__ == "AIMessage"
        ):
            return content.strip()
    return ""


def _response_checks(response: str, case: dict[str, Any]) -> dict[str, bool]:
    folded = response.casefold()
    checks: dict[str, bool] = {}
    for value in case.get("response_contains_all", []):
        checks[f"response_contains:{value}"] = str(value).casefold() in folded
    for index, alternatives in enumerate(case.get("response_contains_any", []), start=1):
        checks[f"response_contains_any:{index}"] = any(
            str(value).casefold() in folded for value in alternatives
        )
    for index, pattern in enumerate(case.get("response_regex", []), start=1):
        checks[f"response_regex:{index}"] = bool(
            re.search(pattern, response, flags=re.IGNORECASE)
        )
    return checks


def _database_checks(db_path: Path, assertions: list[dict[str, Any]]) -> dict[str, bool]:
    checks: dict[str, bool] = {}
    with sqlite3.connect(db_path) as connection:
        connection.row_factory = sqlite3.Row
        for assertion_index, assertion in enumerate(assertions, start=1):
            table = _identifier(assertion["table"])
            where = assertion["where"]
            expected = assertion["equals"]
            if not where or not expected:
                raise ValueError("db assertion requires non-empty where and equals mappings")
            where_fields = [_identifier(field) for field in where]
            expected_fields = [_identifier(field) for field in expected]
            row = connection.execute(
                f"SELECT {', '.join(expected_fields)} FROM {table} WHERE "
                + " AND ".join(f"{field} = ?" for field in where_fields),
                [where[field] for field in where_fields],
            ).fetchone()
            for field in expected_fields:
                actual = normalize_scalar(row[field]) if row is not None else None
                wanted = normalize_scalar(expected[field])
                checks[f"db:{assertion_index}:{table}.{field}"] = actual == wanted
    return checks


def _apply_case_setup(db_path: Path, setup: list[dict[str, Any]]) -> None:
    """Put the temporary DB in a declared state before a task is executed."""
    with sqlite3.connect(db_path) as connection:
        for change in setup:
            table = _identifier(change["table"])
            if "insert" in change:
                values = change["insert"]
                fields = [_identifier(field) for field in values]
                connection.execute(
                    f"INSERT INTO {table} ({', '.join(fields)}) VALUES ({', '.join('?' for _ in fields)})",
                    [values[field] for field in fields],
                )
                continue
            where = change["where"]
            values = change["set"]
            if not where or not values:
                raise ValueError("case setup requires non-empty where and set mappings")
            where_fields = [_identifier(field) for field in where]
            value_fields = [_identifier(field) for field in values]
            cursor = connection.execute(
                f"UPDATE {table} SET "
                + ", ".join(f"{field} = ?" for field in value_fields)
                + " WHERE "
                + " AND ".join(f"{field} = ?" for field in where_fields),
                [values[field] for field in value_fields]
                + [where[field] for field in where_fields],
            )
            if cursor.rowcount != 1:
                raise ValueError(
                    f"case setup expected one {table} row, updated {cursor.rowcount}"
                )


async def _run_case(
    graph: Any,
    case: dict[str, Any],
    db_path: Path,
    *,
    passenger_id: str,
    repeat: int,
) -> dict[str, Any]:
    from langchain_core.messages import ToolMessage

    config = {
        "configurable": {
            "passenger_id": case.get("passenger_id", passenger_id),
            "thread_id": f"eval-{case['id']}-{repeat}-{uuid.uuid4()}",
        }
    }
    interrupt_count = 0
    unresolved_interrupt = False

    for turn in case["turns"]:
        await _invoke_with_retry(
            graph, {"messages": [("user", turn["user"])]}, config
        )
        decisions = turn.get("approvals", [])
        if "approval" in turn:
            decisions = [turn["approval"]]
        decision_index = 0
        snapshot = await graph.aget_state(config)
        while snapshot.next:
            interrupt_count += 1
            if decision_index >= len(decisions):
                unresolved_interrupt = True
                break
            decision = decisions[decision_index]
            decision_index += 1
            if decision == "approve":
                await _invoke_with_retry(graph, None, config)
            elif decision == "reject":
                last_message = snapshot.values["messages"][-1]
                feedback = turn.get(
                    "rejection_reason",
                    "I do not approve this operation. Do not modify my booking.",
                )
                tool_messages = [
                    ToolMessage(
                        tool_call_id=call["id"],
                        content=(
                            "API call denied by user. Reasoning: "
                            f"'{feedback}'. Continue assisting without executing it."
                        ),
                    )
                    for call in last_message.tool_calls
                ]
                await _invoke_with_retry(graph, {"messages": tool_messages}, config)
            else:
                raise ValueError(
                    f"case {case['id']}: approval must be approve or reject"
                )
            snapshot = await graph.aget_state(config)
        if unresolved_interrupt:
            break

    snapshot = await graph.aget_state(config)
    messages = list(snapshot.values.get("messages", []))
    calls = _tool_calls(messages)
    called_names = [call["name"] for call in calls]
    response = _last_visible_response(messages)

    checks: dict[str, bool] = {
        "final_response_present": bool(response),
        "no_unresolved_interrupt": not unresolved_interrupt and not snapshot.next,
    }
    for tool_name in case.get("required_tools", []):
        checks[f"required_tool:{tool_name}"] = tool_name in called_names
    for tool_name in case.get("forbidden_tools", []):
        checks[f"forbidden_tool:{tool_name}"] = tool_name not in called_names
    if "expected_interrupts" in case:
        checks["expected_interrupts"] = interrupt_count == case["expected_interrupts"]
    checks.update(_response_checks(response, case))
    checks.update(_database_checks(db_path, case.get("db_assertions", [])))

    return {
        "id": case["id"],
        "repeat": repeat,
        "tags": case.get("tags", []),
        "passed": all(checks.values()),
        "checks": checks,
        "interrupt_count": interrupt_count,
        "tool_calls": calls,
        "final_response": response,
    }


def evaluate_e2e(
    dataset_path: str,
    *,
    source_db: str,
    passenger_id: str = "5102 899977",
    repeats: int = 1,
    graph_spec: str = "customer_support_chat.app.graph:multi_agentic_graph",
    case_delay_seconds: float = 0.0,
) -> dict[str, Any]:
    if repeats <= 0:
        raise ValueError("repeats must be positive")
    if case_delay_seconds < 0:
        raise ValueError("case_delay_seconds cannot be negative")
    cases = load_jsonl(dataset_path)
    for case in cases:
        require_fields(case, ("id", "turns"), dataset="end-to-end dataset")
        if not case["turns"]:
            raise ValueError(f"end-to-end case {case['id']}: turns is empty")
        for turn in case["turns"]:
            if "user" not in turn:
                raise ValueError(f"end-to-end case {case['id']}: turn has no user text")

    source_path = Path(source_db).resolve()
    if not source_path.is_file():
        raise FileNotFoundError(f"SQLite source database not found: {source_path}")

    case_reports: list[dict[str, Any]] = []
    with tempfile.TemporaryDirectory(prefix="rag-e2e-eval-") as tmpdir:
        evaluation_db = Path(tmpdir) / "travel2.sqlite"
        shutil.copy2(source_path, evaluation_db)
        os.environ["SQLITE_DB_PATH"] = str(evaluation_db)
        # The graph and all model/tool clients are imported only after isolation.
        if ":" not in graph_spec:
            raise ValueError("graph_spec must use module.path:attribute format")
        graph_module_name, graph_attribute = graph_spec.split(":", 1)
        graph_module = importlib.import_module(graph_module_name)
        _patch_tool_databases(evaluation_db)
        graph = getattr(graph_module, graph_attribute)

        async def run_all_cases() -> None:
            for repeat in range(1, repeats + 1):
                for case in cases:
                    shutil.copy2(source_path, evaluation_db)
                    _apply_case_setup(evaluation_db, case.get("setup", []))
                    case_reports.append(
                        await _run_case(
                            graph,
                            case,
                            evaluation_db,
                            passenger_id=passenger_id,
                            repeat=repeat,
                        )
                    )
                    if case_delay_seconds:
                        await asyncio.sleep(case_delay_seconds)

        asyncio.run(run_all_cases())

    by_repeat = []
    for repeat in range(1, repeats + 1):
        results = [item for item in case_reports if item["repeat"] == repeat]
        by_repeat.append(
            {
                "repeat": repeat,
                "task_success_rate": mean(float(item["passed"]) for item in results),
            }
        )
    return round_metrics(
        {
            "evaluation": "end_to_end_task_success",
            "dataset": str(dataset_path),
            "source_db": str(source_path),
            "graph": graph_spec,
            "case_count": len(cases),
            "repeats": repeats,
            "case_delay_seconds": case_delay_seconds,
            "metrics": {
                "task_success_rate": mean(
                    float(item["passed"]) for item in case_reports
                ),
                "successful_runs": sum(item["passed"] for item in case_reports),
                "total_runs": len(case_reports),
            },
            "by_repeat": by_repeat,
            "cases": case_reports,
        }
    )
