from customer_support_chat.app.core.settings import get_settings
from langchain_core.tools import tool
from langchain_core.runnables import RunnableConfig
import sqlite3
from typing import Optional, List, Dict
from customer_support_chat.app.services.business_sql import airport_code, connect_db, iso_date, result_limit

settings = get_settings()
db = settings.SQLITE_DB_PATH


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

_FARE_ALIASES = {
    "economy": "Economy",
    "经济舱": "Economy",
    "经济": "Economy",
    "comfort": "Comfort",
    "超级经济舱": "Comfort",
    "高端经济舱": "Comfort",
    "business": "Business",
    "商务舱": "Business",
    "公务舱": "Business",
    "first": "First",
    "头等舱": "First",
}


def _normalize_fare_class(raw: Optional[str]) -> str:
    if not raw:
        return "Economy"
    key = str(raw).strip().lower()
    return _FARE_ALIASES.get(key, _FARE_ALIASES.get(str(raw).strip(), "Economy"))


def _next_sequential_code(cursor: sqlite3.Cursor, table: str, column: str, prefix: str) -> str:
    rows = cursor.execute(
        f"SELECT {column} FROM {table} WHERE {column} LIKE ?", (f"{prefix}%",)
    ).fetchall()
    max_num = 0
    for (val,) in rows:
        suffix = str(val)[len(prefix):]
        if suffix.isdigit():
            max_num = max(max_num, int(suffix))
    return f"{prefix}{max_num + 1:03d}"


def _allocate_seat(cursor: sqlite3.Cursor, flight_id: int, fare_class: str) -> str:
    taken = {
        row[0]
        for row in cursor.execute(
            "SELECT seat_no FROM boarding_passes WHERE flight_id = ? AND seat_no IS NOT NULL",
            (flight_id,),
        ).fetchall()
    }
    if fare_class == "First":
        candidates = [f"{r}{c}" for r in range(1, 3) for c in ("A", "C", "D", "F")]
    elif fare_class == "Business":
        candidates = [f"{r}{c}" for r in range(3, 7) for c in ("A", "C", "D", "F")]
    else:
        candidates = [f"{r}{c}" for r in range(11, 30) for c in ("A", "C", "D", "F", "B", "E")]
    for seat in candidates:
        if seat not in taken:
            return seat
    return "18A"


@tool
async def book_flight(
    flight_id: int,
    fare_conditions: str = "Economy",
    *,
    config: RunnableConfig,
    approval_result=None,
) -> str:
    """Book a new flight ticket for the current passenger by flight_id.

    Args:
        flight_id: Real flight_id returned by search_flights.
        fare_conditions: Cabin class (Economy, Comfort, Business, or First; defaults to Economy).
    """
    configuration = config.get("configurable", {})
    passenger_id = configuration.get("passenger_id", None)
    if not passenger_id:
        raise ValueError("No passenger ID configured.")

    fare_class = _normalize_fare_class(fare_conditions)
    conn = sqlite3.connect(db)
    try:
        conn.execute("PRAGMA foreign_keys = ON")
        cursor = conn.cursor()

        flight = cursor.execute(
            """
            SELECT flight_id, flight_no, departure_airport, arrival_airport,
                   scheduled_departure, scheduled_arrival, status
            FROM flights
            WHERE flight_id = ?
            """,
            (flight_id,),
        ).fetchone()
        if not flight:
            return f"Flight {flight_id} was not found. Please search for a valid flight first."
        if str(flight[6] or "").lower() == "cancelled":
            return f"Flight {flight[1]} (ID {flight_id}) has been cancelled and cannot be booked."

        existing = cursor.execute(
            """
            SELECT t.ticket_no
            FROM tickets t
            JOIN ticket_flights tf ON t.ticket_no = tf.ticket_no
            WHERE t.passenger_id = ? AND tf.flight_id = ?
            """,
            (passenger_id, flight_id),
        ).fetchone()
        if existing:
            return (
                f"You already hold ticket {existing[0]} for flight {flight[1]} "
                f"({flight[2]} -> {flight[3]}, {flight[4]})."
            )

        ticket_no = _next_sequential_code(cursor, "tickets", "ticket_no", "TKT")
        book_ref = _next_sequential_code(cursor, "tickets", "book_ref", "BOOK")
        seat_no = _allocate_seat(cursor, flight_id, fare_class)

        with conn:
            cursor.execute(
                "INSERT INTO tickets (ticket_no, book_ref, passenger_id) VALUES (?, ?, ?)",
                (ticket_no, book_ref, passenger_id),
            )
            cursor.execute(
                "INSERT INTO ticket_flights (ticket_no, flight_id, fare_conditions) VALUES (?, ?, ?)",
                (ticket_no, flight_id, fare_class),
            )
            cursor.execute(
                "INSERT INTO boarding_passes (ticket_no, flight_id, seat_no) VALUES (?, ?, ?)",
                (ticket_no, flight_id, seat_no),
            )

        return (
            f"Flight booked successfully. Ticket: {ticket_no}, Booking Reference: {book_ref}, "
            f"Flight: {flight[1]} ({flight[2]} -> {flight[3]}), "
            f"Departure: {flight[4]}, Arrival: {flight[5]}, "
            f"Cabin: {fare_class}, Seat: {seat_no}."
        )
    finally:
        conn.close()


@tool
def search_flights(
    departure_airport: Optional[str] = None,
    arrival_airport: Optional[str] = None,
    departure_date: Optional[str] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    flight_no: Optional[str] = None,
    flight_id: Optional[int] = None,
    status: Optional[str] = None,
    limit: int = 10,
) -> List[Dict]:
    """Search live SQLite flights by structured filters, without vector retrieval.

    Airports accept IATA codes or supported Chinese cities/airport names.
    departure_date is an exact YYYY-MM-DD date; alternatively start_date and
    end_date form an inclusive departure-date range. flight_no is exact.
    Results are ordered by scheduled departure. This does not query my tickets.
    """
    result_limit(limit)
    conditions, parameters = [], []
    for field, value in (("departure_airport", departure_airport), ("arrival_airport", arrival_airport)):
        if value is not None:
            conditions.append(f"{field} = ?")
            parameters.append(airport_code(value))
    for field, value in (("flight_no", flight_no), ("flight_id", flight_id), ("status", status)):
        if value is not None:
            conditions.append(f"{field} = ?")
            parameters.append(value.upper() if field == "flight_no" else value)
    if departure_date and (start_date or end_date):
        raise ValueError("Use departure_date or a date range, not both.")
    if departure_date:
        conditions.append("substr(scheduled_departure, 1, 10) = ?")
        parameters.append(iso_date(departure_date))
    if start_date:
        start_date = iso_date(start_date)
        conditions.append("substr(scheduled_departure, 1, 10) >= ?")
        parameters.append(start_date)
    if end_date:
        end_date = iso_date(end_date)
        conditions.append("substr(scheduled_departure, 1, 10) <= ?")
        parameters.append(end_date)
    if start_date and end_date and start_date > end_date:
        raise ValueError("end_date must not be before start_date.")
    where = " AND ".join(conditions) or "1 = 1"
    with connect_db(db, readonly=True) as connection:
        rows = connection.execute(
            f"SELECT * FROM flights WHERE {where} ORDER BY scheduled_departure, flight_id LIMIT ?",
            [*parameters, limit],
        ).fetchall()
        return [dict(row) for row in rows]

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
