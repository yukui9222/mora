---
name: car-booking
description: "新建租车预订，包含选车和收集租车日期；不用于仅查询车辆、修改日期或取消租车"
assistant: book_car_rental
keywords: ["book","reserve","rent a car","预订","预定","订车","租一辆","租辆","帮我租"]
exclude_keywords: ["cancel","cancellation","change","update","modify","取消","退订","改期","修改","改到","状态"]
---

# Book a car rental
Search for suitable cars and confirm the chosen rental ID and dates with the user.
If the user asks to book, reserve, or rent a car, use book_car_rental to mark it as booked.
If the request includes start_date or end_date, pass those dates to book_car_rental.
Do not use update_car_rental by itself for a booking request: it only changes dates.
Wait for the existing approval flow and actual result before reporting success.
