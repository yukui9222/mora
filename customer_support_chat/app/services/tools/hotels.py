from typing import Dict, List, Optional

from langchain_core.runnables import RunnableConfig
from langchain_core.tools import tool

from customer_support_chat.app.core.settings import get_settings
from customer_support_chat.app.services.business_sql import (
    connect_db, like_pattern, passenger_from_config, positive_rooms,
    result_limit, stay_dates,
)
from customer_support_chat.app.services.hotel_inventory import available_rooms

db = get_settings().SQLITE_DB_PATH


@tool
def search_hotels(
    location: Optional[str] = None, name: Optional[str] = None,
    price_tier: Optional[str] = None, hotel_id: Optional[int] = None,
    checkin_date: Optional[str] = None, checkout_date: Optional[str] = None,
    room_count: int = 1, limit: int = 10,
) -> List[Dict]:
    """Query live SQLite hotels by structured filters. Dates use YYYY-MM-DD.

    price_tier: Budget, Mid-tier or Luxury. With both dates, return only hotels
    with enough rooms on EVERY night; available_rooms is the minimum free rooms
    over that stay. Without dates, return catalog/total capacity only, never
    claim date-specific availability. room_capacity is total hotel rooms.
    """
    result_limit(limit)
    positive_rooms(room_count)
    if bool(checkin_date) != bool(checkout_date):
        raise ValueError("Provide both checkin_date and checkout_date.")
    parameters, conditions = [], []
    for field, value in (("location", location), ("name", name)):
        if value is not None:
            conditions.append(f"h.{field} LIKE ? ESCAPE '\\'")
            parameters.append(like_pattern(value))
    if price_tier is not None:
        if price_tier not in {"Budget", "Mid-tier", "Luxury"}:
            raise ValueError("Unknown price_tier; use Budget, Mid-tier or Luxury.")
        conditions.append("h.price_tier = ?")
        parameters.append(price_tier)
    if hotel_id is not None:
        conditions.append("h.id = ?")
        parameters.append(hotel_id)

    cte, join, availability = "", "", "NULL"
    if checkin_date:
        checkin_date, checkout_date = stay_dates(checkin_date, checkout_date)
        # Compute nightly occupancy before LIMIT, including checkout boundaries.
        cte = """WITH RECURSIVE nights(day) AS (
            SELECT ? UNION ALL SELECT date(day, '+1 day') FROM nights
            WHERE date(day, '+1 day') < ?
        ), nightly AS (
            SELECT h.id, n.day, COALESCE(SUM(b.room_count), 0) AS occupied
            FROM hotels h CROSS JOIN nights n
            LEFT JOIN hotel_bookings b ON b.hotel_id = h.id
              AND b.status = 'confirmed' AND b.checkin_date <= n.day
              AND b.checkout_date > n.day
            GROUP BY h.id, n.day
        ), peak AS (SELECT id, MAX(occupied) AS occupied FROM nightly GROUP BY id)
        """
        join = "LEFT JOIN peak p ON p.id = h.id"
        availability = "h.room_capacity - COALESCE(p.occupied, 0)"
        conditions.append(f"{availability} >= ?")
        parameters = [checkin_date, checkout_date, *parameters, room_count]
    where = " AND ".join(conditions) or "1 = 1"
    sql = f"""{cte} SELECT h.id, h.name, h.location, h.price_tier,
        h.description, h.room_capacity, {availability} AS available_rooms
        FROM hotels h {join} WHERE {where}
        ORDER BY CASE h.price_tier WHEN 'Budget' THEN 1 WHEN 'Mid-tier' THEN 2 ELSE 3 END,
                 h.id LIMIT ?"""
    with connect_db(db, readonly=True) as connection:
        return [dict(row) for row in connection.execute(sql, [*parameters, limit])]


@tool
def fetch_user_hotel_bookings(
    hotel_id: Optional[int] = None, status: Optional[str] = "confirmed",
    limit: int = 20, *, config: RunnableConfig,
) -> List[Dict]:
    """Fetch the CURRENT user's hotel reservations, including their booking_id.

    Use for 'my bookings', modifications and cancellations. status can be
    confirmed, cancelled, or null for both. Identity comes from session config.
    Listing the user's reservations requires no name, email, booking ID, hotel
    name or stay dates from the user. Omit hotel_id to list their reservations.
    """
    passenger_id = passenger_from_config(config)
    result_limit(limit)
    conditions, parameters = ["b.passenger_id = ?"], [passenger_id]
    if hotel_id is not None:
        conditions.append("b.hotel_id = ?")
        parameters.append(hotel_id)
    if status is not None:
        if status not in {"confirmed", "cancelled"}:
            raise ValueError("Unknown booking status.")
        conditions.append("b.status = ?")
        parameters.append(status)
    with connect_db(db, readonly=True) as connection:
        rows = connection.execute(
            f"""SELECT b.*, h.name, h.location FROM hotel_bookings b
                JOIN hotels h ON h.id = b.hotel_id
                WHERE {' AND '.join(conditions)} ORDER BY b.booking_id DESC LIMIT ?""",
            [*parameters, limit],
        ).fetchall()
        return [dict(row) for row in rows]


@tool
async def book_hotel(
    hotel_id: int, checkin_date: str, checkout_date: str,
    room_count: int = 1, *, config: RunnableConfig, approval_result=None,
) -> str:
    """Create a user-owned reservation, returning booking_id. Dates: YYYY-MM-DD.

    Multiple users may book the same hotel if capacity permits. Require explicit
    stay dates. Total hotel capacity never changes when booking or cancelling.
    """
    passenger_id = passenger_from_config(config)
    checkin_date, checkout_date = stay_dates(checkin_date, checkout_date)
    positive_rooms(room_count)
    with connect_db(db) as connection:
        with connection:
            # Serialize capacity check and insert across concurrent writers.
            connection.execute("BEGIN IMMEDIATE")
            remaining = available_rooms(connection, hotel_id, checkin_date, checkout_date)
            if remaining < room_count:
                return f"Hotel {hotel_id} has only {remaining} rooms available for the requested stay."
            cursor = connection.execute(
                """INSERT INTO hotel_bookings
                   (hotel_id, passenger_id, checkin_date, checkout_date, room_count, status)
                   VALUES (?, ?, ?, ?, ?, 'confirmed')""",
                (hotel_id, passenger_id, checkin_date, checkout_date, room_count),
            )
            return f"Hotel {hotel_id} successfully booked. Booking ID: {cursor.lastrowid}."


@tool
async def update_hotel(
    booking_id: int, checkin_date: Optional[str] = None,
    checkout_date: Optional[str] = None, room_count: Optional[int] = None,
    *, config: RunnableConfig, approval_result=None,
) -> str:
    """Modify the CURRENT user's confirmed reservation by booking_id, not hotel_id.

    Omitted fields retain old values. Validate new capacity excluding this
    reservation's old occupancy. Never creates a booking.
    """
    passenger_id = passenger_from_config(config)
    with connect_db(db) as connection:
        with connection:
            connection.execute("BEGIN IMMEDIATE")
            booking = connection.execute(
                "SELECT * FROM hotel_bookings WHERE booking_id = ? AND passenger_id = ?",
                (booking_id, passenger_id),
            ).fetchone()
            if booking is None or booking["status"] != "confirmed":
                return f"No active booking {booking_id} found for the current user."
            start, end = stay_dates(
                checkin_date if checkin_date is not None else booking["checkin_date"],
                checkout_date if checkout_date is not None else booking["checkout_date"],
            )
            rooms = positive_rooms(room_count if room_count is not None else booking["room_count"])
            remaining = available_rooms(
                connection, booking["hotel_id"], start, end, exclude_booking=booking_id,
            )
            if remaining < rooms:
                return f"Only {remaining} rooms are available for the requested change; booking unchanged."
            connection.execute(
                """UPDATE hotel_bookings SET checkin_date = ?, checkout_date = ?, room_count = ?
                   WHERE booking_id = ? AND passenger_id = ? AND status = 'confirmed'""",
                (start, end, rooms, booking_id, passenger_id),
            )
            return f"Hotel booking {booking_id} successfully updated."


@tool
async def cancel_hotel(
    booking_id: int, *, config: RunnableConfig, approval_result=None,
) -> str:
    """Cancel the CURRENT user's reservation by booking_id; retains history.

    Cancellation releases only this booking's room nights and is idempotent.
    """
    passenger_id = passenger_from_config(config)
    with connect_db(db) as connection:
        with connection:
            cursor = connection.execute(
                """UPDATE hotel_bookings SET status = 'cancelled'
                   WHERE booking_id = ? AND passenger_id = ? AND status = 'confirmed'""",
                (booking_id, passenger_id),
            )
            if cursor.rowcount:
                return f"Hotel booking {booking_id} successfully cancelled."
            return f"No active booking {booking_id} found for the current user."
