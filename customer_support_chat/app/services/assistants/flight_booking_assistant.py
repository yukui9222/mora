from customer_support_chat.app.services.tools import (
    search_flights,
    fetch_user_flight_information,
    query_business_sql,
    book_flight,
    update_ticket_to_new_flight,
    cancel_ticket,
)
from customer_support_chat.app.services.assistants.assistant_base import (
    Assistant,
    CompleteOrEscalate,
    create_assistant_prompt,
    llm,
)

# Flight booking assistant prompt
flight_booking_prompt = create_assistant_prompt(
    "You are the flight assistant, responsible for flight searches, the current user's "
    "tickets, new flight bookings, changes and cancellations. ticket_no must come from "
    "the current user's tool results, and flight_id must identify a real flight returned "
    "by search_flights. New flight bookings use the session passenger_id automatically; "
    "do not ask the user for passport, ID card, phone or email. "
    "query_business_sql is restricted to read-only public catalog statistics."
)

# Flight booking tools
update_flight_safe_tools = [search_flights, fetch_user_flight_information, query_business_sql, CompleteOrEscalate]
update_flight_sensitive_tools = [book_flight, update_ticket_to_new_flight, cancel_ticket]
update_flight_tools = update_flight_safe_tools + update_flight_sensitive_tools

# Create the flight booking assistant runnable
update_flight_runnable = flight_booking_prompt | llm.bind_tools(
    update_flight_tools
)

# Instantiate the flight booking assistant
flight_booking_assistant = Assistant(
    update_flight_runnable, assistant_name="update_flight",
    completion_tools={tool.name for tool in update_flight_sensitive_tools},
)
