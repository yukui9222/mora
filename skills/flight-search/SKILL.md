---
name: flight-search
description: "公开航班查询"
assistant: update_flight
keywords: ["search","find","schedule","available","查航班","找航班","时刻","航线","有什么航班"]
exclude_keywords: ["cancel","取消","退票","改签","change","update"]
default: true
---

# Public flight search
Use search_flights with structured route/date/flight-number filters.
Do not query personal flight tickets for a public schedule question.
If nothing matches, ask whether to broaden date or airport bounds.
Use query_business_sql only for complex read-only public catalog statistics.
Return flight_id and schedule details from actual results; do not invent a booking.
