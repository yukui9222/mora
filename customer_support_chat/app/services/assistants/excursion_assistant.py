from customer_support_chat.app.services.tools import (
    search_trip_recommendations,
    book_excursion,
    update_excursion,
    cancel_excursion,
)
from customer_support_chat.app.services.assistants.assistant_base import (
    Assistant,
    CompleteOrEscalate,
    create_assistant_prompt,
    llm,
)

# Excursion assistant prompt
excursion_prompt = create_assistant_prompt(
    "You are the excursion assistant, responsible for trip recommendations, "
    "bookings, modifications and cancellations. Use real recommendation IDs "
    "from tool results and respect the parameters of the existing tools."
)

# Excursion tools
book_excursion_safe_tools = [search_trip_recommendations, CompleteOrEscalate]
book_excursion_sensitive_tools = [book_excursion, update_excursion, cancel_excursion]
book_excursion_tools = book_excursion_safe_tools + book_excursion_sensitive_tools

# Create the excursion assistant runnable
book_excursion_runnable = excursion_prompt | llm.bind_tools(
    book_excursion_tools
)

# Instantiate the excursion assistant
excursion_assistant = Assistant(
    book_excursion_runnable, assistant_name="book_excursion",
    completion_tools={tool.name for tool in book_excursion_sensitive_tools},
)
