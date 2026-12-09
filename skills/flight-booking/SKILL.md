---
name: flight-booking
description: "为当前用户新预订机票，包含确认航班班次、出发日期与舱位；不用于改签已有客票、退票或仅查询航班时刻"
assistant: update_flight
keywords: ["book","reserve","buy","purchase","预订","预定","订票","买票","订机票","购票","订一","订这","订第一","帮我订"]
exclude_keywords: ["cancel","cancellation","change","modify","update","reschedule","取消","退票","改签","改期","修改","换航班","改到","我的机票","已有客票"]
---

# Book a new flight ticket
Identify the real target flight_id from search_flights during the current conversation.
If route or departure date is missing, ask the user before searching. If the user already
selected a concrete flight from fresh search_flights results (for example "第一趟" or a
specific flight_no), map it directly to its exact flight_id without asking for passport,
ID number, email, or phone — the booking tool automatically uses the logged-in passenger_id.
Default fare_conditions to "Economy" unless the user specifies Comfort, Business, or First.
Call book_flight(flight_id, fare_conditions) only with a real flight_id from tool results.
Wait for the existing approval flow and the tool result before claiming the ticket is booked.
