---
name: hotel-booking
description: "新建酒店预订，包含选房、确认住宿日期和房间数；不用于已有预订的状态查询、修改或取消"
assistant: book_hotel
keywords: ["book","reserve","reservation","预订","预定","订房","订酒店","订一","订个","帮我订"]
exclude_keywords: ["cancel","cancellation","change","modify","update","reschedule","取消","退订","改期","修改","改日期","改到","我的预订","我的预定","已预订","预订状态","预定状态","booking status","my booking","my reservation","酒店预订信息","酒店预定信息","预订记录","预定记录"]
---

# New hotel reservation
Collect location or a chosen hotel, checkin_date, checkout_date and room_count.
Refresh search_hotels for the requested dates and rooms. Do not answer from old occupancy.
Explain the matching hotel and date-dependent available_rooms, then confirm the user's choice.
Present the queried stay dates and remaining rooms, without adding the hotel's total
capacity unless the user explicitly asks for it. If dates are missing, ask for them
and the room count before claiming availability; do not guess a stay period.
Use book_hotel(hotel_id, checkin_date, checkout_date, room_count) for the new reservation.
Never create a booking with update_hotel. Different users can book the same hotel; every
reservation has its own booking_id and status.
Wait for the existing approval flow and the tool result before claiming success.
