from vectorizer.app.vectordb.vectordb import VectorDB
from customer_support_chat.app.core.settings import get_settings
from langchain_core.tools import tool
from langchain_core.runnables import RunnableConfig
from customer_support_chat.app.core.humanloop_manager import humanloop_adapter # Import the adapter
import sqlite3
from typing import Optional, Union, List, Dict
from datetime import datetime, date
import pytz

settings = get_settings()
db = settings.SQLITE_DB_PATH
flights_vectordb = VectorDB(table_name="flights", collection_name="flights_collection")


def _flight_chunk(flight: Dict) -> str:
    return (
        f"Flight {flight['flight_no']} from {flight['departure_airport']} to "
        f"{flight['arrival_airport']} is scheduled to depart at "
        f"{flight['scheduled_departure']} and arrive at "
        f"{flight['scheduled_arrival']}. Its current status is "
        f"{flight['status']}, with actual departure "
        f"{flight['actual_departure']} and actual arrival "
        f"{flight['actual_arrival']}. The aircraft code is "
        f"{flight['aircraft_code']}."
    )


def _fetch_latest_flights(flight_ids: List[int]) -> Dict[int, Dict]:
    if not flight_ids:
        return {}

    placeholders = ",".join("?" for _ in flight_ids)
    conn = sqlite3.connect(db)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    cursor.execute(
        f"""
        SELECT flight_id, flight_no, departure_airport, arrival_airport,
               scheduled_departure, scheduled_arrival, actual_departure,
               actual_arrival, status, aircraft_code
        FROM flights
        WHERE flight_id IN ({placeholders})
        """,
        flight_ids,
    )
    rows = {row["flight_id"]: dict(row) for row in cursor.fetchall()}
    conn.close()
    return rows


@tool
def fetch_user_flight_information(*, config: RunnableConfig) -> List[Dict]:
    """Fetch all tickets for the user along with corresponding flight information and seat assignments."""
    configuration = config.get("configurable", {})
    passenger_id = configuration.get("passenger_id", None)
    if not passenger_id:
        raise ValueError("No passenger ID configured.")

    conn = sqlite3.connect(db)
    cursor = conn.cursor()

    query = """
    SELECT 
        t.ticket_no, t.book_ref,
        f.flight_id, f.flight_no, f.departure_airport, f.arrival_airport, f.scheduled_departure, f.scheduled_arrival,
        bp.seat_no, tf.fare_conditions
    FROM 
        tickets t
        JOIN ticket_flights tf ON t.ticket_no = tf.ticket_no
        JOIN flights f ON tf.flight_id = f.flight_id
        LEFT JOIN boarding_passes bp ON bp.ticket_no = t.ticket_no AND bp.flight_id = f.flight_id
    WHERE 
        t.passenger_id = ?
    """
    cursor.execute(query, (passenger_id,))
    rows = cursor.fetchall()
    column_names = [column[0] for column in cursor.description]
    results = [dict(zip(column_names, row)) for row in rows]

    cursor.close()
    conn.close()

    return results

@tool
def search_flights(
    query: str,
    limit: int = 2,
) -> List[Dict]:
    """Search for flights based on a natural language query."""
    search_results = flights_vectordb.search(query, limit=limit)
    latest_flights = _fetch_latest_flights(
        [result.payload["flight_id"] for result in search_results]
    )

    flights = []
    for result in search_results:
        payload = result.payload
        flight = latest_flights.get(payload["flight_id"])
        if not flight:
            continue
        flights.append({
            "flight_id": flight["flight_id"],
            "flight_no": flight["flight_no"],
            "departure_airport": flight["departure_airport"],
            "arrival_airport": flight["arrival_airport"],
            "scheduled_departure": flight["scheduled_departure"],
            "scheduled_arrival": flight["scheduled_arrival"],
            "status": flight["status"],
            "aircraft_code": flight["aircraft_code"],
            "actual_departure": flight["actual_departure"],
            "actual_arrival": flight["actual_arrival"],
            "chunk": _flight_chunk(flight),
            "similarity": result.score,
        })
    return flights

@tool
# @humanloop_adapter.require_approval(execute_on_reject=False)
async def update_ticket_to_new_flight(
    ticket_no: str, new_flight_id: int, *, config: RunnableConfig, approval_result=None
) -> str:
    """Update the user's ticket to a new valid flight."""
    # If approval is rejected, this function body won't execute.
    # If approval is granted, approval_result will contain the approval details.
    
    configuration = config.get("configurable", {})
    passenger_id = configuration.get("passenger_id", None)
    if not passenger_id:
        raise ValueError("No passenger ID configured.")

    conn = sqlite3.connect(db)
    cursor = conn.cursor()

    # Check if the ticket exists and belongs to the passenger
    cursor.execute(
        "SELECT * FROM tickets WHERE ticket_no = ? AND passenger_id = ?",
        (ticket_no, passenger_id),
    )
    ticket = cursor.fetchone()
    if not ticket:
        conn.close()
        # This case should ideally not be reached if user intent was confirmed, but we keep the check.
        return f"Ticket {ticket_no} not found for passenger {passenger_id}."

    # Update the flight in ticket_flights
    cursor.execute(
        "UPDATE ticket_flights SET flight_id = ? WHERE ticket_no = ?",
        (new_flight_id, ticket_no),
    )
    conn.commit()

    conn.close()
    if cursor.rowcount > 0:
        return f"Ticket {ticket_no} successfully updated to flight {new_flight_id}."
    else:
        return f"Failed to update ticket {ticket_no}."

@tool
# @humanloop_adapter.require_approval(execute_on_reject=False)
async def cancel_ticket(ticket_no: str, *, config: RunnableConfig, approval_result=None) -> str:
    """Cancel the user's ticket and remove it from the database."""
    # If approval is rejected, this function body won't execute.
    # If approval is granted, approval_result will contain the approval details.

    configuration = config.get("configurable", {})
    passenger_id = configuration.get("passenger_id", None)
    if not passenger_id:
        raise ValueError("No passenger ID configured.")

    conn = sqlite3.connect(db)
    cursor = conn.cursor()

    # Check if the ticket exists and belongs to the passenger
    cursor.execute(
        "SELECT * FROM tickets WHERE ticket_no = ? AND passenger_id = ?",
        (ticket_no, passenger_id),
    )
    ticket = cursor.fetchone()
    if not ticket:
        conn.close()
        # This case should ideally not be reached if user intent was confirmed, but we keep the check.
        return f"Ticket {ticket_no} not found for passenger {passenger_id}."

    # Delete from ticket_flights
    cursor.execute(
        "DELETE FROM ticket_flights WHERE ticket_no = ?",
        (ticket_no,),
    )
    # Delete from tickets
    cursor.execute(
        "DELETE FROM tickets WHERE ticket_no = ?",
        (ticket_no,),
    )
    conn.commit()

    conn.close()
    return f"Ticket {ticket_no} successfully cancelled."
