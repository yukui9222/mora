from customer_support_chat.app.services.tools import (
    search_hotels,
    fetch_user_hotel_bookings,
    query_business_sql,
    book_hotel,
    update_hotel,
    cancel_hotel,
)
from customer_support_chat.app.services.assistants.assistant_base import (
    Assistant,
    CompleteOrEscalate,
    create_assistant_prompt,
    llm,
)

# Hotel booking assistant prompt
hotel_booking_prompt = create_assistant_prompt(
    "You are the hotel assistant, responsible for hotel searches, reservations, "
    "modifications, cancellations and status. "
    "room_capacity is total physical rooms; available_rooms is date-dependent availability. "
    "For customer hotel search results, present the stay dates and available_rooms. "
    "Show room_capacity only when the user explicitly asks for total hotel capacity. "
    "For hotel searches or availability, if the stay dates are missing or ambiguous, "
    "ask for check-in/check-out dates and "
    "the requested room count; state that remaining rooms are not yet determined. "
    "Do not substitute a total-capacity figure or silently assume today's date. "
    "Always obtain fresh tool results in the current request for hotel searches, availability "
    "and personal reservations. Never reuse pre-booking inventory after a write. An availability "
    "or booking-status question does not authorize another reservation. "
    "price_tier is a category, not an exact monetary price. "
    "Reservations belong to the current session user and have a booking_id. "
    "For personal reservation queries, call fetch_user_hotel_bookings directly. Identity "
    "is supplied by the session passenger_id through RunnableConfig; do not ask for a name, "
    "email, booking ID, hotel name or stay dates before listing the user's reservations. "
    "If session identity is unavailable, report that session issue; personal details in "
    "chat cannot replace the session identity. "
    "Modify or cancel with booking_id, not hotel_id. "
    "query_business_sql is restricted to read-only public catalog statistics."
)

# Hotel booking tools
book_hotel_safe_tools = [search_hotels, fetch_user_hotel_bookings, query_business_sql, CompleteOrEscalate]
book_hotel_sensitive_tools = [book_hotel, update_hotel, cancel_hotel]
book_hotel_tools = book_hotel_safe_tools + book_hotel_sensitive_tools

# Create the hotel booking assistant runnable
book_hotel_runnable = hotel_booking_prompt | llm.bind_tools(
    book_hotel_tools
)

# Instantiate the hotel booking assistant
hotel_booking_assistant = Assistant(
    book_hotel_runnable, assistant_name="book_hotel",
    completion_tools={tool.name for tool in book_hotel_sensitive_tools},
    required_read_tools={
        "hotel-search": "search_hotels",
        "hotel-booking": "search_hotels",
        "hotel-booking-status": "fetch_user_hotel_bookings",
    },
)
