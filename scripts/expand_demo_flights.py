#!/usr/bin/env python3
"""Idempotently expand demo flights in travel2.sqlite across all 8 Chinese hubs.

Preserves existing flight rows (including passenger tickets) and adds realistic
daily schedules across all 56 directional routes among PEK, SHA, CAN, SZX, HGH,
TFU, XIY, and CKG so live search and flight-change demos always find options.
"""

from __future__ import annotations

import argparse
import datetime as dt
import sqlite3
from pathlib import Path

HUBS = ("PEK", "SHA", "CAN", "SZX", "HGH", "TFU", "XIY", "CKG")

# Realistic block flight durations in minutes (symmetric pairs)
ROUTE_DURATIONS_MIN: dict[tuple[str, str], int] = {
    ("CAN", "SZX"): 50,
    ("SHA", "HGH"): 55,
    ("TFU", "CKG"): 55,
    ("CKG", "XIY"): 85,
    ("TFU", "XIY"): 90,
    ("CAN", "HGH"): 125,
    ("HGH", "SZX"): 130,
    ("PEK", "XIY"): 130,
    ("CAN", "CKG"): 135,
    ("PEK", "SHA"): 135,
    ("PEK", "HGH"): 135,
    ("CKG", "SZX"): 140,
    ("CAN", "SHA"): 145,
    ("CAN", "TFU"): 150,
    ("HGH", "XIY"): 150,
    ("SHA", "SZX"): 150,
    ("SHA", "XIY"): 155,
    ("SZX", "TFU"): 155,
    ("CAN", "XIY"): 160,
    ("CKG", "HGH"): 165,
    ("CKG", "PEK"): 165,
    ("SZX", "XIY"): 165,
    ("CKG", "SHA"): 170,
    ("PEK", "TFU"): 175,
    ("HGH", "TFU"): 180,
    ("SHA", "TFU"): 185,
    ("CAN", "PEK"): 195,
    ("PEK", "SZX"): 200,
}

TOP_TIER_HUBS = {"PEK", "SHA", "CAN", "SZX", "HGH"}
EXTRA_HOT_PAIRS = {
    ("TFU", "CKG"),
    ("CKG", "TFU"),
    ("SZX", "CKG"),
    ("CKG", "SZX"),
    ("PEK", "TFU"),
    ("TFU", "PEK"),
    ("SHA", "TFU"),
    ("TFU", "SHA"),
}

AIRCRAFT_SHORT = ("A320", "A321", "B738", "C919")
AIRCRAFT_TRUNK = ("A350", "B789", "A333", "A321", "C919")


def duration_minutes(dep: str, arr: str) -> int:
    key = tuple(sorted((dep, arr)))
    return ROUTE_DURATIONS_MIN.get(key, 140)


def daily_slots(dep: str, arr: str, route_idx: int) -> list[tuple[int, int]]:
    """Return departure (hour, minute) slots per day for a route."""
    minute_offset = (route_idx * 5) % 45
    is_hot = (dep in TOP_TIER_HUBS and arr in TOP_TIER_HUBS) or (dep, arr) in EXTRA_HOT_PAIRS
    if is_hot:
        return [
            (8, minute_offset),
            (13, (minute_offset + 15) % 60),
            (19, (minute_offset + 10) % 60),
        ]
    # Secondary trunk routes: 1 daily flight, staggered morning/afternoon
    hour = 9 + (route_idx % 8)
    return [(hour, minute_offset)]


def expand_flights(db_path: Path, start_date: dt.date, days: int) -> dict[str, int]:
    con = sqlite3.connect(db_path)
    try:
        con.execute("PRAGMA foreign_keys = ON")
        before_count = con.execute("SELECT COUNT(*) FROM flights").fetchone()[0]
        existing_keys = {
            (row[0], row[1], str(row[2])[:16])
            for row in con.execute(
                "SELECT departure_airport, arrival_airport, scheduled_departure FROM flights"
            ).fetchall()
        }
        existing_flight_nos = {
            row[0] for row in con.execute("SELECT flight_no FROM flights").fetchall()
        }

        to_insert: list[tuple[str, str, str, str, str, str, str]] = []
        route_idx = 0
        seq_counter = 1001

        for dep in HUBS:
            for arr in HUBS:
                if dep == arr:
                    continue
                route_idx += 1
                dur = duration_minutes(dep, arr)
                slots = daily_slots(dep, arr, route_idx)
                aircraft_pool = AIRCRAFT_TRUNK if dur >= 150 else AIRCRAFT_SHORT

                for day_offset in range(days):
                    flight_day = start_date + dt.timedelta(days=day_offset)
                    for slot_idx, (hour, minute) in enumerate(slots):
                        dep_dt = dt.datetime(
                            flight_day.year, flight_day.month, flight_day.day, hour, minute
                        )
                        arr_dt = dep_dt + dt.timedelta(minutes=dur)
                        dep_str = dep_dt.strftime("%Y-%m-%d %H:%M:%S")
                        arr_str = arr_dt.strftime("%Y-%m-%d %H:%M:%S")
                        dedupe_key = (dep, arr, dep_str[:16])
                        if dedupe_key in existing_keys:
                            continue

                        while f"EV{seq_counter}" in existing_flight_nos:
                            seq_counter += 1
                        flight_no = f"EV{seq_counter}"
                        seq_counter += 1
                        existing_flight_nos.add(flight_no)
                        existing_keys.add(dedupe_key)

                        aircraft = aircraft_pool[(route_idx + day_offset + slot_idx) % len(aircraft_pool)]
                        to_insert.append(
                            (flight_no, dep, arr, dep_str, arr_str, "Scheduled", aircraft)
                        )

        with con:
            con.executemany(
                """
                INSERT INTO flights (
                    flight_no, departure_airport, arrival_airport,
                    scheduled_departure, scheduled_arrival, status, aircraft_code
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                to_insert,
            )

        after_count = con.execute("SELECT COUNT(*) FROM flights").fetchone()[0]
        route_count = con.execute(
            "SELECT COUNT(*) FROM (SELECT DISTINCT departure_airport, arrival_airport FROM flights)"
        ).fetchone()[0]
        integrity = con.execute("PRAGMA integrity_check").fetchone()[0]
        fk_errors = len(con.execute("PRAGMA foreign_key_check").fetchall())
        if integrity != "ok" or fk_errors != 0:
            raise RuntimeError(f"Integrity check failed: {integrity}, fk={fk_errors}")

        return {
            "before": before_count,
            "inserted": len(to_insert),
            "after": after_count,
            "distinct_routes": route_count,
        }
    finally:
        con.close()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--database",
        type=Path,
        default=Path(__file__).resolve().parents[1]
        / "customer_support_chat"
        / "data"
        / "travel2.sqlite",
    )
    parser.add_argument("--start-date", default="2026-12-09", help="Start date YYYY-MM-DD")
    parser.add_argument("--days", type=int, default=14, help="Number of days to generate")
    args = parser.parse_args()

    stats = expand_flights(args.database, dt.date.fromisoformat(args.start_date), args.days)
    print(
        f"Expanded {args.database.name}: {stats['before']} -> {stats['after']} flights "
        f"(+{stats['inserted']}), covering {stats['distinct_routes']}/56 directional routes."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
