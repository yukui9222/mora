from customer_support_chat.app.services.tools import (
    search_car_rentals,
    book_car_rental,
    update_car_rental,
    cancel_car_rental,
)
from customer_support_chat.app.services.assistants.assistant_base import (
    Assistant,
    CompleteOrEscalate,
    create_assistant_prompt,
    llm,
)

# Car rental assistant prompt
car_rental_prompt = create_assistant_prompt(
    "You are the car rental assistant, responsible for searching, booking, modifying "
    "and cancelling car rentals. Use real rental IDs from tool results. "
    "book_car_rental creates a booking; update_car_rental only changes dates."
)

# Car rental tools
book_car_rental_safe_tools = [search_car_rentals, CompleteOrEscalate]
book_car_rental_sensitive_tools = [book_car_rental, update_car_rental, cancel_car_rental]
book_car_rental_tools = book_car_rental_safe_tools + book_car_rental_sensitive_tools

# Create the car rental assistant runnable
book_car_rental_runnable = car_rental_prompt | llm.bind_tools(
    book_car_rental_tools
)

# Instantiate the car rental assistant
car_rental_assistant = Assistant(
    book_car_rental_runnable, assistant_name="book_car_rental",
    completion_tools={tool.name for tool in book_car_rental_sensitive_tools},
)
