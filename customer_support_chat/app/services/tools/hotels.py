from vectorizer.app.vectordb.vectordb import VectorDB
from customer_support_chat.app.core.settings import get_settings
from langchain_core.tools import tool
from customer_support_chat.app.core.humanloop_manager import humanloop_adapter # Import the adapter
import sqlite3
from typing import Optional, Union, List, Dict
from datetime import datetime, date

settings = get_settings()
db = settings.SQLITE_DB_PATH
hotels_vectordb = VectorDB(table_name="hotels", collection_name="hotels_collection")

def _hotel_chunk(hotel: Dict) -> str:
    booking_status = "booked" if hotel["booked"] else "not booked"
    return (
        f"Hotel {hotel['name']} located in {hotel['location']} is categorized as "
        f"{hotel['price_tier']} tier. {hotel['description']} It currently has "
        f"{hotel['room_capacity']} rooms "
        f"remaining for booking. The check-in date is {hotel['checkin_date']} "
        f"and the check-out date is {hotel['checkout_date']}. Currently, the booked "
        f"status is: {booking_status}."
    )

def _fetch_latest_hotels(hotel_ids: List[int]) -> Dict[int, Dict]:
    if not hotel_ids:
        return {}

    placeholders = ",".join("?" for _ in hotel_ids)
    conn = sqlite3.connect(db)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    cursor.execute(
        f"""
        SELECT id, name, location, price_tier, description, room_capacity,
               checkin_date, checkout_date, booked
        FROM hotels
        WHERE id IN ({placeholders})
        """,
        hotel_ids,
    )
    rows = {row["id"]: dict(row) for row in cursor.fetchall()}
    conn.close()
    return rows

@tool
def search_hotels(
    query: str,
    limit: int = 2,
) -> List[Dict]:
    """Search for hotels based on a natural language query."""
    search_results = hotels_vectordb.search(query, limit=limit)
    latest_hotels = _fetch_latest_hotels([result.payload["id"] for result in search_results])

    hotels = []
    for result in search_results:
        payload = result.payload
        hotel = latest_hotels.get(payload["id"])
        if not hotel:
            continue
        hotels.append({
            "id": hotel["id"],
            "name": hotel["name"],
            "location": hotel["location"],
            "price_tier": hotel["price_tier"],
            "description": hotel["description"],
            "room_capacity": hotel["room_capacity"],
            "checkin_date": hotel["checkin_date"],
            "checkout_date": hotel["checkout_date"],
            "booked": hotel["booked"],
            "chunk": _hotel_chunk(hotel),
            "similarity": result.score,
        })
    return hotels

@tool
# @humanloop_adapter.require_approval(execute_on_reject=False)
async def book_hotel(hotel_id: int, approval_result=None) -> str:
    """Book one room at a hotel and decrement its remaining-room inventory."""
    # If approval is rejected, this function body won't execute.
    # If approval is granted, approval_result will contain the approval details.
    
    conn = sqlite3.connect(db)
    cursor = conn.cursor()

    cursor.execute(
        """
        UPDATE hotels
        SET booked = 1, room_capacity = room_capacity - 1
        WHERE id = ? AND booked = 0 AND room_capacity > 0
        """,
        (hotel_id,),
    )
    updated = cursor.rowcount
    conn.commit()

    if updated > 0:
        conn.close()
        return f"Hotel {hotel_id} successfully booked. One room was deducted from the remaining inventory."

    cursor.execute("SELECT booked, room_capacity FROM hotels WHERE id = ?", (hotel_id,))
    hotel = cursor.fetchone()
    conn.close()
    if not hotel:
        return f"No hotel found with ID {hotel_id}."
    if hotel[1] <= 0:
        return f"Hotel {hotel_id} has no rooms remaining."
    return f"Hotel {hotel_id} is already booked."

@tool
# @humanloop_adapter.require_approval(execute_on_reject=False)
async def update_hotel(
    hotel_id: int,
    checkin_date: Optional[Union[datetime, date]] = None,
    checkout_date: Optional[Union[datetime, date]] = None,
    approval_result=None
) -> str:
    """Update a hotel's check-in and check-out dates by its ID and mark it as booked."""
    # If approval is rejected, this function body won't execute.
    # If approval is granted, approval_result will contain the approval details.
    
    conn = sqlite3.connect(db)
    cursor = conn.cursor()

    # Creating a booking through this tool deducts one room; changing the dates
    # of an existing booking must not deduct a second room.
    cursor.execute(
        """
        UPDATE hotels
        SET room_capacity = CASE
                WHEN booked = 0 THEN room_capacity - 1
                ELSE room_capacity
            END,
            booked = 1
        WHERE id = ? AND (booked = 1 OR room_capacity > 0)
        """,
        (hotel_id,),
    )
    updated = cursor.rowcount

    if updated > 0:
        if checkin_date:
            cursor.execute(
                "UPDATE hotels SET checkin_date = ? WHERE id = ?",
                (checkin_date.strftime('%Y-%m-%d'), hotel_id),
            )
        if checkout_date:
            cursor.execute(
                "UPDATE hotels SET checkout_date = ? WHERE id = ?",
                (checkout_date.strftime('%Y-%m-%d'), hotel_id),
            )
        conn.commit()
        conn.close()
        return f"Hotel {hotel_id} successfully updated and booked."

    cursor.execute("SELECT room_capacity FROM hotels WHERE id = ?", (hotel_id,))
    hotel = cursor.fetchone()
    conn.close()
    if not hotel:
        return f"No hotel found with ID {hotel_id}."
    return f"Hotel {hotel_id} has no rooms remaining."

@tool
# @humanloop_adapter.require_approval(execute_on_reject=False)
async def cancel_hotel(hotel_id: int, approval_result=None) -> str:
    """Cancel a hotel booking and restore one room to remaining inventory."""
    # If approval is rejected, this function body won't execute.
    # If approval is granted, approval_result will contain the approval details.
    
    conn = sqlite3.connect(db)
    cursor = conn.cursor()

    cursor.execute(
        """
        UPDATE hotels
        SET booked = 0, room_capacity = room_capacity + 1
        WHERE id = ? AND booked = 1 AND room_capacity < 15
        """,
        (hotel_id,),
    )
    updated = cursor.rowcount
    conn.commit()

    if updated > 0:
        conn.close()
        return f"Hotel {hotel_id} successfully cancelled. One room was restored to the remaining inventory."

    cursor.execute("SELECT booked FROM hotels WHERE id = ?", (hotel_id,))
    hotel = cursor.fetchone()
    conn.close()
    if not hotel:
        return f"No hotel found with ID {hotel_id}."
    return f"Hotel {hotel_id} has no active booking to cancel."
