---
name: hotel-modification
description: "修改已有酒店预订"
assistant: book_hotel
keywords: ["change","modify","update","reschedule","改期","修改","改日期","改时间","改到","换日期","改入住","改酒店","调整"]
---

# Modify a hotel reservation
First call fetch_user_hotel_bookings for the current user during this request.
Identify booking_id from its returned records. If several bookings match, ask which one.
Collect the requested date/room changes and use search_hotels when availability information
is needed. Use update_hotel with booking_id, not hotel_id; never use it to create a booking.
Confirm the requested changes, then wait for the existing approval flow and tool result.
If availability changes or the update fails, report the failure and help choose alternatives.
