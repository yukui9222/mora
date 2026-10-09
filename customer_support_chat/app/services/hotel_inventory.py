"""Date-based hotel inventory; checkout dates do not consume a room night."""

from collections import defaultdict


def available_rooms(connection, hotel_id, checkin_date, checkout_date, *, exclude_booking=None):
    hotel = connection.execute(
        "SELECT room_capacity FROM hotels WHERE id = ?", (hotel_id,)
    ).fetchone()
    if hotel is None:
        raise ValueError(f"No hotel found with ID {hotel_id}.")
    rows = connection.execute(
        """SELECT checkin_date, checkout_date, room_count FROM hotel_bookings
           WHERE hotel_id = ? AND status = 'confirmed'
             AND checkin_date < ? AND checkout_date > ?
             AND (? IS NULL OR booking_id != ?)""",
        (hotel_id, checkout_date, checkin_date, exclude_booking, exclude_booking),
    ).fetchall()
    changes = defaultdict(int)
    for row in rows:
        changes[max(checkin_date, row["checkin_date"])] += row["room_count"]
        changes[min(checkout_date, row["checkout_date"])] -= row["room_count"]
    occupied = peak = 0
    for day in sorted(changes):
        occupied += changes[day]
        peak = max(peak, occupied)
    return hotel["room_capacity"] - peak
