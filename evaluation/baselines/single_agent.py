"""Single-agent travel baseline with the same model, data, tools, and HITL.

The only intended experimental difference from the production system is that
one assistant sees all travel tools instead of delegating to domain agents.
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from langchain_core.prompts import ChatPromptTemplate
from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.prebuilt import tools_condition

from customer_support_chat.app.core.state import State
from customer_support_chat.app.services.assistants.assistant_base import Assistant, llm
from customer_support_chat.app.services.tools import (
    book_car_rental,
    book_excursion,
    book_hotel,
    cancel_car_rental,
    cancel_excursion,
    cancel_hotel,
    cancel_ticket,
    fetch_user_flight_information,
    fetch_user_hotel_bookings,
    query_business_sql,
    lookup_policy,
    search_car_rentals,
    search_flights,
    search_hotels,
    search_trip_recommendations,
    update_car_rental,
    update_excursion,
    update_hotel,
    update_ticket_to_new_flight,
)
from customer_support_chat.app.services.utils import (
    create_tool_node_with_fallback,
)


SAFE_TOOLS = [
    fetch_user_flight_information,
    fetch_user_hotel_bookings,
    query_business_sql,
    search_flights,
    lookup_policy,
    search_hotels,
    search_car_rentals,
    search_trip_recommendations,
]
SENSITIVE_TOOLS = [
    update_ticket_to_new_flight,
    cancel_ticket,
    book_hotel,
    update_hotel,
    cancel_hotel,
    book_car_rental,
    update_car_rental,
    cancel_car_rental,
    book_excursion,
    update_excursion,
    cancel_excursion,
]
ALL_TOOLS = SAFE_TOOLS + SENSITIVE_TOOLS

single_agent_prompt = ChatPromptTemplate.from_messages(
    [
        (
            "system",
            "You are a travel customer-support assistant. Handle flight, hotel, "
            "car-rental, excursion, and policy requests with the provided tools. "
            "Use lookup_policy for policy questions. Search before concluding that "
            "an entity is unavailable. Use write tools only when the user explicitly "
            "requests a booking, update, or cancellation. Call at most one tool at a "
            "time and never claim a write succeeded until its tool returns success. "
            "For hotels, room_capacity is total rooms; search_hotels with dates returns available_rooms. "
            "Use fetch_user_hotel_bookings for my reservations and obtain booking_id for modification/cancellation. "
            "For my flight tickets, booking status, updates or cancellations, first call "
            "fetch_user_flight_information during the current request, then use ticket_no "
            "from the returned records. Wait for that result before requesting a flight write. "
            "If several tickets match, ask which one. Do not query personal flight tickets "
            "for hotel, car, policy or other unrelated requests. "
            "Use structured hotel/flight search tools for ordinary filters; query_business_sql only for complex public statistics. "
            "Dynamic availability, dates, inventory, and booking status must come "
            "from a fresh search result.\nCurrent time: {time}.",
        ),
        ("placeholder", "{messages}"),
    ]
).partial(time=datetime.now())

single_agent = Assistant(single_agent_prompt | llm.bind_tools(ALL_TOOLS))


def route_tools(state: State) -> Literal["safe_tools", "sensitive_tools", "__end__"]:
    if tools_condition(state) == END:
        return END
    calls = state["messages"][-1].tool_calls
    safe_names = {tool.name for tool in SAFE_TOOLS}
    if all(call["name"] in safe_names for call in calls):
        return "safe_tools"
    return "sensitive_tools"


builder = StateGraph(State)
builder.add_node("assistant", single_agent)
builder.add_node("safe_tools", create_tool_node_with_fallback(SAFE_TOOLS))
builder.add_node("sensitive_tools", create_tool_node_with_fallback(SENSITIVE_TOOLS))
builder.add_edge(START, "assistant")
builder.add_conditional_edges("assistant", route_tools)
builder.add_edge("safe_tools", "assistant")
builder.add_edge("sensitive_tools", "assistant")

single_agent_graph = builder.compile(
    checkpointer=MemorySaver(),
    interrupt_before=["sensitive_tools"],
)
