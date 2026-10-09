"""Bounded, read-only SQL for open-ended hotel/flight catalog questions."""

import sqlite3
import time
from typing import Dict, List, Optional, Union

from langchain_core.tools import tool

from customer_support_chat.app.core.settings import get_settings
from customer_support_chat.app.services.business_sql import connect_db, result_limit

db = get_settings().SQLITE_DB_PATH

PUBLIC_COLUMNS = {
    "hotels": {"id", "name", "location", "price_tier", "description", "room_capacity"},
    "flights": {
        "flight_id", "flight_no", "departure_airport", "arrival_airport",
        "scheduled_departure", "scheduled_arrival", "actual_departure",
        "actual_arrival", "status", "aircraft_code",
    },
}
SAFE_FUNCTIONS = {
    "count", "sum", "avg", "min", "max", "total", "round", "abs",
    "coalesce", "ifnull", "nullif", "lower", "upper", "length", "substr",
    "substring", "trim", "ltrim", "rtrim", "replace", "instr", "like",
    "date", "time", "datetime", "julianday", "strftime", "unixepoch",
    "row_number", "rank", "dense_rank",
}


def _authorize(action, table, column, database, source):
    if action == sqlite3.SQLITE_SELECT:
        return sqlite3.SQLITE_OK
    if action == sqlite3.SQLITE_READ:
        if (database == "main" or database is None and not column) and table in PUBLIC_COLUMNS:
            if not column or column in PUBLIC_COLUMNS[table]:
                return sqlite3.SQLITE_OK
    if action == sqlite3.SQLITE_FUNCTION and (column or "").lower() in SAFE_FUNCTIONS:
        return sqlite3.SQLITE_OK
    # Includes writes, ATTACH, PRAGMA, system tables, private reservations,
    # extension/file functions and recursive CTEs.
    return sqlite3.SQLITE_DENY


@tool
def query_business_sql(
    sql: str,
    parameters: Optional[List[Union[str, int, float, None]]] = None,
    limit: int = 50,
) -> Dict:
    """Execute ONE read-only SQLite SELECT for complex public catalog questions.

    Prefer search_hotels/search_flights for ordinary filters and availability.
    For statistics, comparisons or combinations, generate SQL using only:
    hotels(id, name, location, price_tier, description, room_capacity);
    flights(flight_id, flight_no, departure_airport, arrival_airport,
    scheduled_departure, scheduled_arrival, actual_departure, actual_arrival,
    status, aircraft_code).
    room_capacity is TOTAL physical rooms, NOT availability. Dates are ISO text;
    airports are IATA codes. price_tier: Budget/Mid-tier/Luxury, not a money price.
    Bind user values through ? and parameters. SELECT/nonrecursive WITH only.
    Personal bookings/tickets are inaccessible: use their dedicated user tools.
    Date availability must use search_hotels, never derive it from total capacity.
    Return columns, row arrays and a truncated flag; never treat partial rows as
    complete totals. DDL, DML, PRAGMA, ATTACH and recursive queries are denied.
    """
    result_limit(limit)
    if not isinstance(sql, str) or not sql.strip() or len(sql) > 8000:
        raise ValueError("Provide a SQL SELECT of at most 8000 characters.")
    with connect_db(db, readonly=True) as connection:
        connection.execute("PRAGMA query_only = ON")
        connection.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 100_000)
        connection.setlimit(sqlite3.SQLITE_LIMIT_SQL_LENGTH, 8000)
        connection.setlimit(sqlite3.SQLITE_LIMIT_VDBE_OP, 100_000)
        connection.setlimit(sqlite3.SQLITE_LIMIT_COMPOUND_SELECT, 20)
        connection.set_authorizer(_authorize)
        deadline = time.monotonic() + 1
        steps = 0

        def stop_expensive_query():
            nonlocal steps
            steps += 1000
            return steps > 1_000_000 or time.monotonic() > deadline

        connection.set_progress_handler(stop_expensive_query, 1000)
        try:
            cursor = connection.execute(sql, parameters or [])
            if cursor.description is None:
                raise ValueError("Only a read-only SELECT is allowed.")
            rows = cursor.fetchmany(limit + 1)
            return {
                "columns": [item[0] for item in cursor.description],
                "rows": [list(row) for row in rows[:limit]],
                "truncated": len(rows) > limit,
            }
        except (sqlite3.Error, MemoryError) as exc:
            raise ValueError(f"SQL rejected or failed: {exc}") from exc
