---
name: excursion-search
description: "搜索和推荐目的地景点或行程；不用于执行行程预订、修改或取消"
assistant: book_excursion
keywords: ["search","find","recommend","查询","查找","推荐","景点","有什么行程"]
exclude_keywords: ["cancel","取消","改期","修改","change","update"]
default: true
---

# Recommend excursions
Use search_trip_recommendations for the user's destination and preferences.
If no results match, ask whether to broaden the query.
Present real recommendation IDs and descriptions from fresh results.
A recommendation is not a booking; ask the user to choose before requesting a write.
