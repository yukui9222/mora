---
name: car-cancellation
description: "取消已有租车预订，包括不再租用车辆；不用于仅查询车辆、新建预订或修改日期"
assistant: book_car_rental
keywords: ["cancel","cancellation","取消","退订","不租了"]
---

# Cancel a car rental
Find the relevant real rental ID through fresh search_car_rentals results.
Clarify the user's intended rental if multiple matches exist and confirm cancellation.
Request cancel_car_rental only for the user's actual cancellation request.
Wait for the existing approval flow and tool result before claiming the rental was cancelled.
