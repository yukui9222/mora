---
name: flight-cancellation
description: "取消当前用户已有机票或退票；不用于仅询问退票政策、改签或公开航班查询"
assistant: update_flight
keywords: ["cancel","cancellation","取消","退票","不飞了"]
---

# Cancel a flight ticket
First call fetch_user_flight_information during the current request.
Identify ticket_no from its returned records; do not invent it or reuse unverified history.
Wait for the lookup result. If several tickets match, ask which one.
Confirm the ticket to cancel and request cancel_ticket using its ticket_no.
Wait for the existing approval flow and the actual result before reporting cancellation.
