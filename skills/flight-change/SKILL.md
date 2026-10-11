---
name: flight-change
description: "将当前用户已有机票改签到其他航班，包括推迟或提前出行；不用于仅查航班或取消机票"
assistant: update_flight
keywords: ["change","update","modify","reschedule","改签","改期","改航班","修改","换航班","改到"]
---

# Change an existing flight ticket
First call fetch_user_flight_information during the current request.
Identify ticket_no from its returned records and wait for that lookup result before any write.
If several tickets match, ask which ticket. Collect the new route/date preferences and use
search_flights to find a real target flight_id. Confirm the new details with the user;
use lookup evidence already available for fees and do not invent amounts.
Call update_ticket_to_new_flight only with the actual ticket_no and new flight_id.
Wait for the existing approval flow and tool result before claiming the ticket changed.
