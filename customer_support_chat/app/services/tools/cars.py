from vectorizer.app.vectordb.vectordb import VectorDB
from customer_support_chat.app.core.settings import get_settings
from langchain_core.runnables import RunnableConfig
from langchain_core.tools import tool
from customer_support_chat.app.core.humanloop_manager import humanloop_adapter # Import the adapter
import sqlite3
from typing import List, Dict, Optional, Union
from datetime import datetime, date

settings = get_settings()
db = settings.SQLITE_DB_PATH

cars_vectordb = VectorDB(table_name="car_rentals", collection_name="car_rentals_collection")

def _format_sql_date(value: Union[datetime, date, str]) -> str:
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%d")
    if isinstance(value, date):
        return value.isoformat()
    return str(value)

def _car_rental_chunk(rental: Dict) -> str:
    booking_status = "booked" if rental["booked"] else "not booked"
    return (
        f"Car rental: {rental['name']}, located at: {rental['location']}, price tier: "
        f"{rental['price_tier']}. Rental period starts on {rental['start_date']} and "
        f"ends on {rental['end_date']}. Currently, the rental is: {booking_status}."
    )

def _fetch_latest_car_rentals(rental_ids: List[int]) -> Dict[int, Dict]:
    if not rental_ids:
        return {}

    placeholders = ",".join("?" for _ in rental_ids)
    conn = sqlite3.connect(db)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    cursor.execute(
        f"""
        SELECT id, name, location, price_tier, start_date, end_date, booked
        FROM car_rentals
        WHERE id IN ({placeholders})
        """,
        rental_ids,
    )
    rows = {row["id"]: dict(row) for row in cursor.fetchall()}
    conn.close()
    return rows

@tool
def search_car_rentals(
    query: str,
    limit: int = 2,
) -> List[Dict]:
    """Search for car rentals based on a natural language query."""
    search_results = cars_vectordb.search(query, limit=limit)
    latest_rentals = _fetch_latest_car_rentals(
        [result.payload["id"] for result in search_results]
    )

    rentals = []
    for result in search_results:
        payload = result.payload
        rental = latest_rentals.get(payload["id"])
        if not rental:
            continue
        rentals.append({
            "id": rental["id"],
            "name": rental["name"],
            "location": rental["location"],
            "price_tier": rental["price_tier"],
            "start_date": rental["start_date"],
            "end_date": rental["end_date"],
            "booked": rental["booked"],
            "chunk": _car_rental_chunk(rental),
            "similarity": result.score,
        })
    return rentals

def _table_has_passenger_id(cursor: sqlite3.Cursor) -> bool:
    return any(
        row[1] == "passenger_id"
        for row in cursor.execute("PRAGMA table_info(car_rentals)").fetchall()
    )


@tool
# @humanloop_adapter.require_approval(execute_on_reject=False)
async def book_car_rental(
    rental_id: int,
    start_date: Optional[Union[datetime, date, str]] = None,
    end_date: Optional[Union[datetime, date, str]] = None,
    *,
    config: Optional[RunnableConfig] = None,
    approval_result=None,
) -> str:
    """Book a car rental by its ID for the current passenger, optionally updating the rental dates."""
    passenger_id = (config or {}).get("configurable", {}).get("passenger_id")

    conn = sqlite3.connect(db)
    try:
        cursor = conn.cursor()
        updates = ["booked = 1"]
        params: List[object] = []
        if _table_has_passenger_id(cursor):
            updates.append("passenger_id = ?")
            params.append(passenger_id)
        if start_date:
            updates.append("start_date = ?")
            params.append(_format_sql_date(start_date))
        if end_date:
            updates.append("end_date = ?")
            params.append(_format_sql_date(end_date))
        params.append(rental_id)

        cursor.execute(
            f"UPDATE car_rentals SET {', '.join(updates)} WHERE id = ?",
            params,
        )
        conn.commit()
        if cursor.rowcount > 0:
            return f"Car rental {rental_id} successfully booked."
        return f"No car rental found with ID {rental_id}."
    finally:
        conn.close()


@tool
# @humanloop_adapter.require_approval(execute_on_reject=False)
async def update_car_rental(
    rental_id: int,
    start_date: Optional[Union[datetime, date]] = None,
    end_date: Optional[Union[datetime, date]] = None,
    *,
    config: Optional[RunnableConfig] = None,
    approval_result=None,
) -> str:
    """Update a car rental's start and end dates by its ID."""
    passenger_id = (config or {}).get("configurable", {}).get("passenger_id")

    conn = sqlite3.connect(db)
    try:
        cursor = conn.cursor()
        has_pid = _table_has_passenger_id(cursor) and bool(passenger_id)
        updated = 0
        if start_date:
            if has_pid:
                cursor.execute(
                    "UPDATE car_rentals SET start_date = ? WHERE id = ? AND (passenger_id = ? OR passenger_id IS NULL)",
                    (_format_sql_date(start_date), rental_id, passenger_id),
                )
            else:
                cursor.execute(
                    "UPDATE car_rentals SET start_date = ? WHERE id = ?",
                    (_format_sql_date(start_date), rental_id),
                )
            updated += cursor.rowcount
        if end_date:
            if has_pid:
                cursor.execute(
                    "UPDATE car_rentals SET end_date = ? WHERE id = ? AND (passenger_id = ? OR passenger_id IS NULL)",
                    (_format_sql_date(end_date), rental_id, passenger_id),
                )
            else:
                cursor.execute(
                    "UPDATE car_rentals SET end_date = ? WHERE id = ?",
                    (_format_sql_date(end_date), rental_id),
                )
            updated += cursor.rowcount
        conn.commit()
        if updated > 0:
            return f"Car rental {rental_id} successfully updated."
        return f"No car rental found with ID {rental_id}."
    finally:
        conn.close()


@tool
# @humanloop_adapter.require_approval(execute_on_reject=False)
async def cancel_car_rental(
    rental_id: int,
    *,
    config: Optional[RunnableConfig] = None,
    approval_result=None,
) -> str:
    """Cancel a car rental by its ID for the current passenger."""
    passenger_id = (config or {}).get("configurable", {}).get("passenger_id")

    conn = sqlite3.connect(db)
    try:
        cursor = conn.cursor()
        if _table_has_passenger_id(cursor) and passenger_id:
            cursor.execute(
                "UPDATE car_rentals SET booked = 0, passenger_id = NULL WHERE id = ? AND (passenger_id = ? OR passenger_id IS NULL)",
                (rental_id, passenger_id),
            )
        else:
            cursor.execute("UPDATE car_rentals SET booked = 0 WHERE id = ?", (rental_id,))
        conn.commit()
        if cursor.rowcount > 0:
            return f"Car rental {rental_id} successfully cancelled."
        return f"No car rental found with ID {rental_id}."
    finally:
        conn.close()
