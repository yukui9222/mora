---
name: hotel-cancellation
description: "取消当前用户已有的酒店预订，包括不再入住或退订；不用于仅询问退订政策、调整日期或新建预订"
assistant: book_hotel
keywords: ["cancel","cancellation","取消","退订","不住了","退房订单"]
---

# Cancel a hotel reservation
First call fetch_user_hotel_bookings during the current request.
For 'cancel it', identify the current user's reservation from these fresh records.
If several reservations match, ask which reservation the user wants to cancel.
Confirm the selected reservation, then call cancel_hotel with booking_id, not hotel_id.
Cancellation releases only that reservation's room nights and does not change hotel capacity.
Wait for the existing approval flow and the actual tool result before reporting cancellation.
