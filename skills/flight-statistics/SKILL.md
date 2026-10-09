---
name: flight-statistics
description: "航班公开目录统计"
assistant: update_flight
keywords: ["statistics","count","average","group by","统计","数量","分组","平均"]
---

# Public flight statistics
Use query_business_sql for complex read-only public flight/hotel catalog statistics.
Bind user values through parameters. Never query private tickets or booking tables through it.
Use structured search_flights for ordinary route/date filters instead.
