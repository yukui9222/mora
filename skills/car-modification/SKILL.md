---
name: car-modification
description: "修改租车日期，包括推迟或提前用车；不用于创建预订或取消租车"
assistant: book_car_rental
keywords: ["change","update","modify","reschedule","改期","修改","改日期","改到","调整"]
---

# Change car rental dates
Use a fresh search_car_rentals result to identify the real rental ID and booked state.
Use update_car_rental only when modifying dates on an already booked rental.
Clarify the rental and requested start_date/end_date, then confirm the changes.
Wait for the existing approval flow and tool result. Changing dates alone does not book a car.
