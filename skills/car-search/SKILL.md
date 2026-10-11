---
name: car-search
description: "搜索租车目录、推荐车辆及查询日期和目录预订标记；不执行预订或变更，目录标记不能证明个人预订归属"
assistant: book_car_rental
keywords: ["search","find","available","status","查询","查找","找车","推荐","状态","有哪些车"]
exclude_keywords: ["cancel","取消","改期","修改","change","update"]
default: true
---

# Search car rentals
Use search_car_rentals with the user's location, preferences and date filters where supported.
Use fresh tool results for dates and booked state. A catalog's booked flag is not evidence
of a personal reservation owned by the current user.
If nothing matches, ask whether to broaden filters. Clarify a chosen car before booking.
