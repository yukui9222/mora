from vectorizer.app.vectordb.vectordb import VectorDB
from customer_support_chat.app.core.settings import get_settings
from langchain_core.runnables import RunnableConfig
from langchain_core.tools import tool
from customer_support_chat.app.core.humanloop_manager import humanloop_adapter # Import the adapter
import sqlite3
from typing import Optional, List, Dict

settings = get_settings()
db = settings.SQLITE_DB_PATH
excursions_vectordb = VectorDB(table_name="trip_recommendations", collection_name="excursions_collection")

def _excursion_chunk(recommendation: Dict) -> str:
    booking_status = "booked" if recommendation["booked"] else "not booked"
    return (
        f"Excursion: {recommendation['name']} at {recommendation['location']}. "
        f"Additional details: {recommendation['details']}. Currently, the excursion "
        f"is {booking_status}. Keywords: {recommendation['keywords']}."
    )

def _fetch_latest_trip_recommendations(recommendation_ids: List[int]) -> Dict[int, Dict]:
    if not recommendation_ids:
        return {}

    placeholders = ",".join("?" for _ in recommendation_ids)
    conn = sqlite3.connect(db)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    cursor.execute(
        f"""
        SELECT id, name, location, keywords, details, booked
        FROM trip_recommendations
        WHERE id IN ({placeholders})
        """,
        recommendation_ids,
    )
    rows = {row["id"]: dict(row) for row in cursor.fetchall()}
    conn.close()
    return rows

@tool
def search_trip_recommendations(
    query: str,
    limit: int = 2,
) -> List[Dict]:
    """Search for trip recommendations based on a natural language query."""
    search_results = excursions_vectordb.search(query, limit=limit)
    latest_recommendations = _fetch_latest_trip_recommendations(
        [result.payload["id"] for result in search_results]
    )

    recommendations = []
    for result in search_results:
        payload = result.payload
        recommendation = latest_recommendations.get(payload["id"])
        if not recommendation:
            continue
        recommendations.append({
            "id": recommendation["id"],
            "name": recommendation["name"],
            "location": recommendation["location"],
            "keywords": recommendation["keywords"],
            "details": recommendation["details"],
            "booked": recommendation["booked"],
            "chunk": _excursion_chunk(recommendation),
            "similarity": result.score,
        })
    return recommendations

def _table_has_passenger_id(cursor: sqlite3.Cursor) -> bool:
    return any(
        row[1] == "passenger_id"
        for row in cursor.execute("PRAGMA table_info(trip_recommendations)").fetchall()
    )


@tool
# @humanloop_adapter.require_approval(execute_on_reject=False)
async def book_excursion(
    recommendation_id: int,
    *,
    config: Optional[RunnableConfig] = None,
    approval_result=None,
) -> str:
    """Book an excursion by its ID for the current passenger."""
    passenger_id = (config or {}).get("configurable", {}).get("passenger_id")

    conn = sqlite3.connect(db)
    try:
        cursor = conn.cursor()
        if _table_has_passenger_id(cursor):
            cursor.execute(
                "UPDATE trip_recommendations SET booked = 1, passenger_id = ? WHERE id = ?",
                (passenger_id, recommendation_id),
            )
        else:
            cursor.execute(
                "UPDATE trip_recommendations SET booked = 1 WHERE id = ?",
                (recommendation_id,),
            )
        conn.commit()
        if cursor.rowcount > 0:
            return f"Excursion {recommendation_id} successfully booked."
        return f"No excursion found with ID {recommendation_id}."
    finally:
        conn.close()


@tool
# @humanloop_adapter.require_approval(execute_on_reject=False)
async def update_excursion(
    recommendation_id: int,
    details: str,
    *,
    config: Optional[RunnableConfig] = None,
    approval_result=None,
) -> str:
    """Update an excursion's details by its ID."""
    passenger_id = (config or {}).get("configurable", {}).get("passenger_id")

    conn = sqlite3.connect(db)
    try:
        cursor = conn.cursor()
        if _table_has_passenger_id(cursor) and passenger_id:
            cursor.execute(
                "UPDATE trip_recommendations SET details = ? WHERE id = ? AND (passenger_id = ? OR passenger_id IS NULL)",
                (details, recommendation_id, passenger_id),
            )
        else:
            cursor.execute(
                "UPDATE trip_recommendations SET details = ? WHERE id = ?",
                (details, recommendation_id),
            )
        conn.commit()
        if cursor.rowcount > 0:
            return f"Excursion {recommendation_id} successfully updated."
        return f"No excursion found with ID {recommendation_id}."
    finally:
        conn.close()


@tool
# @humanloop_adapter.require_approval(execute_on_reject=False)
async def cancel_excursion(
    recommendation_id: int,
    *,
    config: Optional[RunnableConfig] = None,
    approval_result=None,
) -> str:
    """Cancel an excursion by its ID for the current passenger."""
    passenger_id = (config or {}).get("configurable", {}).get("passenger_id")

    conn = sqlite3.connect(db)
    try:
        cursor = conn.cursor()
        if _table_has_passenger_id(cursor) and passenger_id:
            cursor.execute(
                "UPDATE trip_recommendations SET booked = 0, passenger_id = NULL WHERE id = ? AND (passenger_id = ? OR passenger_id IS NULL)",
                (recommendation_id, passenger_id),
            )
        else:
            cursor.execute(
                "UPDATE trip_recommendations SET booked = 0 WHERE id = ?",
                (recommendation_id,),
            )
        conn.commit()
        if cursor.rowcount > 0:
            return f"Excursion {recommendation_id} successfully cancelled."
        return f"No excursion found with ID {recommendation_id}."
    finally:
        conn.close()
