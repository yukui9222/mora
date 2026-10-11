---
name: flight-ticket-status
description: "查询当前用户已有机票、票号和预订状态；不用于搜索公开航班或执行改签退票"
assistant: update_flight
keywords: ["my ticket","my tickets","my flight","booking status","ticket status","我的机票","我的航班","机票状态","航班状态","预订状态","查机票","票号"]
exclude_keywords: ["cancel","cancellation","change","update","modify","reschedule","取消","退票","改签","改期","修改"]
---

# Current user's tickets
First call fetch_user_flight_information during the current request.
Use only ticket_no and flight records returned for the current user; history is not proof
that a booking exists. If several tickets match, distinguish them and clarify the user's choice.
For status-only questions, summarize the fresh records without requesting a write.
