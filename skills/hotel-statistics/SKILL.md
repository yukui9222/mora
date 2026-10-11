---
name: hotel-statistics
description: "酒店公开目录的数量、分组、平均等统计；按住宿日期查询剩余房量使用酒店搜索流程"
assistant: book_hotel
keywords: ["statistics","count","average","group by","统计","数量","各城市","分组","平均"]
exclude_keywords: ["剩余","空房","库存","房量","可用","availability","available"]
---

# Hotel catalog statistics
Use query_business_sql only for complex read-only statistics of public hotels/flights fields.
Bind user-supplied values through parameters. Private reservations must use their dedicated tool.
For actual date availability or room inventory, use search_hotels rather than catalog totals.
Explain the result and any truncation without inferring personal booking status.
