---
name: excursion-booking
description: "预订推荐行程，包含查找和确认行程对象；不用于仅推荐景点、修改或取消已有行程"
assistant: book_excursion
keywords: ["book","reserve","预订","预定","预约","订行程"]
exclude_keywords: ["cancel","cancellation","change","update","modify","取消","退订","改期","修改"]
---

# Book an excursion
Search for recommendations and clarify the user's chosen real recommendation ID.
Confirm the trip details and call book_excursion only when the user requests a booking.
Wait for the existing approval flow and the actual result before reporting success.
