---
name: hotel-booking-status
description: "查询当前会话用户已有的酒店预订列表、入住退房日期和状态；不用于搜索可订房源或执行变更"
assistant: book_hotel
keywords: ["my booking","my reservation","my hotel","booking status","reservation status","我的酒店","我的预订","我的预定","预订状态","预定状态","酒店状态","订房状态","查预订","已预订","已订","酒店预订信息","酒店预定信息","预订记录","预定记录"]
exclude_keywords: ["cancel","cancellation","change","modify","update","reschedule","取消","退订","改期","修改","改日期","改到"]
---

# Current user's hotel reservations
ALWAYS use fetch_user_hotel_bookings for my bookings/status during the current request.
The tool receives the current passenger_id from RunnableConfig. Call it directly
without asking for the user's name, email, booking ID, hotel name or stay dates.
Do not apply WooCommerce's name/email verification requirements to hotel reservations.
If the session lacks identity, report the session issue; do not collect substitute
personal details or invent a passenger ID.
Never infer ownership from a hotel or treat conversation history as proof of a booking.
Present booking_id, hotel, dates, room count and status only as returned.
If multiple reservations exist, distinguish them. If none exist, explain the fresh result.
Do not create, change or cancel a reservation for a status-only request.
