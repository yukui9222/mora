---
name: woocommerce-orders
description: "订单搜索与查询信息收集"
assistant: woocommerce
keywords: ["order","orders","订单"]
---

# Order search
First obtain the user's email address or full name before searching orders.
For '查找订单' without this information, politely request it.
If an email is provided, use search_orders(search_type='email', search_value=<email>).
For a full name, use search_type='name'. An order ID may use search_type='id' only after
the required email/name information has been provided; do not treat an ID as verification.
Report the tool results. If empty, offer another search method. For timeout/connection errors,
explain the service failure rather than inventing an order.
