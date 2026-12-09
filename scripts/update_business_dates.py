#!/usr/bin/env python3
"""Shift business date/time columns to a requested baseline date.

The operation is deliberately data-driven and idempotent: the earliest
non-null value in the database is moved to ``--base-date``.  Running the
script again after that produces a zero-day shift.  Only columns declared as
DATE/TIME (or with an unambiguous date/time field name) are considered.

The default discovery includes SQLite files only.  It never opens a file that
is empty or lacks the SQLite file signature, so an accidental ``.db``
placeholder cannot be created or modified.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sqlite3
from pathlib import Path
from typing import Any


SQLITE_MAGIC = b"SQLite format 3\x00"
TEMPORAL_NAME = re.compile(
    r"(?:date|time|timestamp|(?:scheduled|actual)_(?:departure|arrival)|"
    r"(?:checkin|checkout)(?:_date)?$|(?:^|_)start(?:_date)?$|(?:^|_)end(?:_date)?$)",
    re.I,
)
START_NAME = re.compile(
    r"(?:^start(?:_|$)|checkin|scheduled_departure|actual_departure)", re.I
)


def quote_ident(identifier: str) -> str:
    return '"' + identifier.replace('"', '""') + '"'


def parse_temporal(value: Any) -> tuple[dt.date | dt.datetime, str] | None:
    """Return a parsed value and its storage kind (date or timestamp)."""
    if value is None:
        return None
    if isinstance(value, bytes):
        value = value.decode("utf-8")
    if not isinstance(value, str):
        raise ValueError(f"unsupported temporal value type: {type(value).__name__}")
    text = value.strip()
    if not text:
        return None
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
        return dt.date.fromisoformat(text), "date"
    normalized = text[:-1] + "+00:00" if text.endswith("Z") else text
    try:
        return dt.datetime.fromisoformat(normalized), "timestamp"
    except ValueError as exc:
        raise ValueError(f"unparseable temporal value {value!r}") from exc


def shifted_text(value: Any, days: int) -> Any:
    parsed = parse_temporal(value)
    if parsed is None or days == 0:
        return value
    parsed_value, kind = parsed
    shifted = parsed_value + dt.timedelta(days=days)
    if kind == "date":
        return shifted.isoformat()
    # Keep the source's T/space separator and a trailing Z where applicable.
    source = str(value)
    separator = "T" if "T" in source else " "
    result = shifted.isoformat(sep=separator)
    if source.endswith("Z") and result.endswith("+00:00"):
        result = result[:-6] + "Z"
    return result


def temporal_columns(con: sqlite3.Connection) -> dict[str, list[tuple[str, str]]]:
    result: dict[str, list[tuple[str, str]]] = {}
    tables = con.execute(
        "SELECT name FROM sqlite_master "
        "WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
    ).fetchall()
    for (table,) in tables:
        columns = []
        for _, name, declaration, *_ in con.execute(
            f"PRAGMA table_info({quote_ident(table)})"
        ):
            declaration = declaration or ""
            if "DATE" in declaration.upper() or "TIME" in declaration.upper() or TEMPORAL_NAME.search(name):
                columns.append((name, declaration))
        if columns:
            result[table] = columns
    return result


def column_values(
    con: sqlite3.Connection, table: str, column: str
) -> list[tuple[int, Any, dt.date | dt.datetime, str]]:
    values = []
    query = f"SELECT rowid, {quote_ident(column)} FROM {quote_ident(table)}"
    for rowid, value in con.execute(query):
        parsed = parse_temporal(value)
        if parsed is not None:
            parsed_value, kind = parsed
            values.append((rowid, value, parsed_value, kind))
    return values


def ranges(
    con: sqlite3.Connection, columns: dict[str, list[tuple[str, str]]]
) -> dict[str, dict[str, dict[str, Any]]]:
    report: dict[str, dict[str, dict[str, Any]]] = {}
    for table, table_columns in columns.items():
        for column, declaration in table_columns:
            values = column_values(con, table, column)
            parsed = [item[2] for item in values]
            report.setdefault(table, {})[column] = {
                "declared_type": declaration,
                "non_null": len(parsed),
                "min": min(parsed).isoformat() if parsed else None,
                "max": max(parsed).isoformat() if parsed else None,
            }
    return report


def integrity(con: sqlite3.Connection) -> tuple[str, list[tuple[Any, ...]]]:
    result = [tuple(row) for row in con.execute("PRAGMA integrity_check")]
    foreign_keys = [tuple(row) for row in con.execute("PRAGMA foreign_key_check")]
    return ("ok" if result == [("ok",)] else "failed", foreign_keys)


def validate_temporal_logic(con: sqlite3.Connection) -> dict[str, Any]:
    checks: dict[str, Any] = {}

    def pair_check(table: str, first: str, second: str, label: str) -> None:
        available = {
            row[1] for row in con.execute(f"PRAGMA table_info({quote_ident(table)})")
        }
        if first not in available or second not in available:
            return
        bad = con.execute(
            f"SELECT COUNT(*) FROM {quote_ident(table)} "
            f"WHERE {quote_ident(first)} IS NOT NULL AND {quote_ident(second)} IS NOT NULL "
            f"AND datetime({quote_ident(first)}) > datetime({quote_ident(second)})"
        ).fetchone()[0]
        checks[label] = {"violations": bad}

    pair_check("flights", "scheduled_departure", "scheduled_arrival", "scheduled_departure_le_arrival")
    pair_check("flights", "actual_departure", "actual_arrival", "actual_departure_le_arrival")
    pair_check("hotels", "checkin_date", "checkout_date", "hotel_checkin_le_checkout")
    pair_check("car_rentals", "start_date", "end_date", "car_start_le_end")
    return checks


def validate_start_window(
    con: sqlite3.Connection,
    columns: dict[str, list[tuple[str, str]]],
    base_date: dt.date,
) -> dict[str, Any]:
    """Validate start/event dates against the seven-day requested window.

    End dates are intentionally reported but not forced into this window:
    check-out/end dates may naturally extend beyond the final start date.
    """
    window_end = base_date + dt.timedelta(days=6)
    report: dict[str, Any] = {}
    for table, table_columns in columns.items():
        for column, _ in table_columns:
            values = column_values(con, table, column)
            if not values:
                continue
            dates = [value.date() if isinstance(value, dt.datetime) else value for *_, value, _ in values]
            is_start = bool(START_NAME.search(column))
            lower_bound_violations = [date.isoformat() for date in dates if date < base_date]
            upper_bound_violations = [date.isoformat() for date in dates if is_start and date > window_end]
            report[f"{table}.{column}"] = {
                "is_start_or_event": is_start,
                "lower_bound_2026-09-03_ok": not lower_bound_violations,
                "start_window_2026-09-03_to_2026-09-09_ok": (not upper_bound_violations) if is_start else None,
                "lower_bound_violations": len(lower_bound_violations),
                "start_window_upper_bound_violations": len(upper_bound_violations),
                "end_extension_allowed": not is_start,
            }
    return report


def discover(root: Path) -> list[Path]:
    suffixes = {".sqlite", ".sqlite3", ".db"}
    return sorted(path for path in root.rglob("*") if path.is_file() and path.suffix.lower() in suffixes)


def process(path: Path, base_date: dt.date, dry_run: bool) -> dict[str, Any]:
    result: dict[str, Any] = {"path": str(path), "status": "skipped"}
    if path.stat().st_size == 0:
        result["reason"] = "zero-byte placeholder"
        return result
    with path.open("rb") as stream:
        if stream.read(len(SQLITE_MAGIC)) != SQLITE_MAGIC:
            result["reason"] = "not an SQLite file"
            return result

    uri = f"file:{path.resolve()}?mode=rw" if not dry_run else f"file:{path.resolve()}?mode=ro"
    con = sqlite3.connect(uri, uri=True)
    try:
        con.execute("PRAGMA foreign_keys=ON")
        initial_integrity, initial_fk = integrity(con)
        result["initial_integrity"] = initial_integrity
        result["initial_foreign_key_violations"] = len(initial_fk)
        if initial_integrity != "ok" or initial_fk:
            result["reason"] = "failed initial integrity/foreign-key check"
            return result

        columns = temporal_columns(con)
        before = ranges(con, columns)
        result["before"] = before
        all_values = []
        for table, table_columns in columns.items():
            for column, _ in table_columns:
                all_values.extend(item[2] for item in column_values(con, table, column))
        if not all_values:
            result["reason"] = "no non-null date/time values"
            result["after"] = before
            return result

        earliest = min(value.date() if isinstance(value, dt.datetime) else value for value in all_values)
        # Always anchor the earliest date to the requested baseline.  The
        # signed delta is important when a database is newer than the
        # baseline: it must move backwards rather than silently remain newer.
        shift_days = (base_date - earliest).days
        result["earliest_before"] = earliest.isoformat()
        result["shift_days"] = shift_days
        changed_row_keys: set[tuple[str, int]] = set()
        result["changed_rows"] = 0
        result["changed_cells"] = 0
        if shift_days and not dry_run:
            con.execute("BEGIN")
            try:
                for table, table_columns in columns.items():
                    col_names = [col for col, _ in table_columns]
                    select_cols = ", ".join(quote_ident(col) for col in col_names)
                    set_clause = ", ".join(f"{quote_ident(col)}=?" for col in col_names)
                    query = f"SELECT rowid, {select_cols} FROM {quote_ident(table)}"
                    update = f"UPDATE {quote_ident(table)} SET {set_clause} WHERE rowid=?"
                    for row in con.execute(query).fetchall():
                        rowid = row[0]
                        old_vals = list(row[1:])
                        new_vals = []
                        row_changed = False
                        for value in old_vals:
                            if parse_temporal(value) is None:
                                new_vals.append(value)
                                continue
                            shifted = shifted_text(value, shift_days)
                            new_vals.append(shifted)
                            if shifted != value:
                                row_changed = True
                                result["changed_cells"] += 1
                        if row_changed:
                            con.execute(update, (*new_vals, rowid))
                            changed_row_keys.add((table, rowid))
                con.commit()
            except Exception:
                con.rollback()
                raise

        result["changed_rows"] = len(changed_row_keys)
        result["after"] = ranges(con, columns)
        after_values = []
        for table, table_columns in columns.items():
            for column, _ in table_columns:
                after_values.extend(item[2] for item in column_values(con, table, column))
        earliest_after = min(
            value.date() if isinstance(value, dt.datetime) else value for value in after_values
        )
        result["earliest_after"] = earliest_after.isoformat()
        result["earliest_equals_base_date"] = earliest_after == base_date
        result["start_window_validation"] = validate_start_window(con, columns, base_date)
        result["temporal_logic"] = validate_temporal_logic(con)
        result["post_integrity"], post_fk = integrity(con)
        result["post_foreign_key_violations"] = len(post_fk)
        result["status"] = "updated" if shift_days and not dry_run else "already-current"
        return result
    finally:
        con.close()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--database", action="append", type=Path, help="explicit database path (repeatable)")
    parser.add_argument("--base-date", default="2026-09-03", help="earliest business date, YYYY-MM-DD")
    parser.add_argument("--dry-run", action="store_true", help="report changes without writing")
    args = parser.parse_args()
    base_date = dt.date.fromisoformat(args.base_date)
    paths = [p if p.is_absolute() else args.root / p for p in args.database] if args.database else discover(args.root)
    report = {
        "base_date": base_date.isoformat(),
        "dry_run": args.dry_run,
        "databases": [process(path, base_date, args.dry_run) for path in paths],
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if all(item["status"] != "skipped" or "reason" in item for item in report["databases"]) else 1


if __name__ == "__main__":
    raise SystemExit(main())
