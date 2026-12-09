import re
from uuid import uuid4

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from customer_support_chat.app.core.state import State
from customer_support_chat.app.services.tools import lookup_policy
from langchain_community.tools.ddg_search.tool import DuckDuckGoSearchResults
from customer_support_chat.app.services.assistants.assistant_base import (
    Assistant,
    create_assistant_prompt,
    llm,
)
from pydantic import BaseModel, Field

# Import new delegation models
from customer_support_chat.app.services.assistants.woocommerce_assistant import ToWooCommerceProducts, ToWooCommerceOrders
from customer_support_chat.app.services.assistants.form_submission_assistant import ToFormSubmission
from customer_support_chat.app.services.assistants.blog_search_assistant import ToBlogSearch

# Define task delegation tools
class ToFlightBookingAssistant(BaseModel):
    """Delegate flight searches, ticket/status queries, statistics, bookings, changes and cancellations."""
    request: str = Field(description="The user's flight request, known constraints and relevant context. Include missing information the flight assistant should clarify; do not invent it.")

class ToBookCarRental(BaseModel):
    """Delegate car rental searches, booking/status queries, bookings, changes and cancellations."""
    location: str = Field(description="The rental location, or 'Unknown' if not provided.", default="Unknown")
    start_date: str = Field(description="The rental start date, or 'Unknown' if not provided.", default="Unknown")
    end_date: str = Field(description="The rental end date, or 'Unknown' if not provided.", default="Unknown")
    request: str = Field(description="Any additional information or requests from the user regarding the car rental.")

class ToHotelBookingAssistant(BaseModel):
    """Delegate hotel searches, booking/status queries, statistics, bookings, changes and cancellations.

    The user's own reservations use session identity; no name, email, booking ID or stay dates are required to list them.
    """
    location: str = Field(description="The hotel location, or 'Unknown' if not provided.", default="Unknown")
    checkin_date: str = Field(description="The check-in date, or 'Unknown' if not provided.", default="Unknown")
    checkout_date: str = Field(description="The check-out date, or 'Unknown' if not provided.", default="Unknown")
    request: str = Field(description="The user's hotel request, known constraints and relevant context, including information the hotel assistant should clarify.")

class ToBookExcursion(BaseModel):
    """Delegate excursion searches/recommendations, booking/status queries, bookings, changes and cancellations."""
    location: str = Field(description="The excursion location, or 'Unknown' if not provided.", default="Unknown")
    request: str = Field(description="Any additional information or requests from the user regarding the trip recommendation.")


def _required_hotel_status_handoff(state: State):
    """Route explicit personal hotel-status queries before the model can ask for unrelated identity fields."""
    messages = state.get("messages", [])
    user_index = next((index for index in range(len(messages) - 1, -1, -1)
                       if isinstance(messages[index], HumanMessage)), -1)
    if user_index < 0 or not isinstance(messages[user_index].content, str):
        return None
    text = messages[user_index].content
    patterns = (
        r"酒店|住宿|\bhotels?\b",
        r"我|本人|咱们|\bmy\b|\bour\b",
        r"预[订定]|订房|订单|\bbookings?\b|\breservations?\b",
        r"查|查看|信息|记录|状态|有哪些|\bquery\b|\bshow\b|\blist\b|\bcheck\b|\bstatus\b|\bdetails\b",
    )
    if not all(re.search(pattern, text, re.IGNORECASE) for pattern in patterns):
        return None
    if re.search(r"取消|退订|提前退房|办理退房|改期|修改|改日期|改到|\bcancel\b|\bchange\b|\bmodify\b|\bupdate\b|\breschedule\b", text, re.IGNORECASE):
        return None
    current_messages = messages[user_index + 1:]
    handoff_ids = {
        call["id"] for message in current_messages
        for call in (getattr(message, "tool_calls", None) or [])
        if call["name"] == ToHotelBookingAssistant.__name__
    }
    if any(isinstance(message, ToolMessage) and message.tool_call_id in handoff_ids
           for message in current_messages):
        return None
    return AIMessage(content="", tool_calls=[{
        "name": ToHotelBookingAssistant.__name__,
        "args": {"request": text},
        "id": f"call_{uuid4().hex}",
    }])

# Primary assistant prompt
primary_assistant_prompt = create_assistant_prompt(
    "You are the primary customer support assistant for Swiss Airlines. Understand the user's "
    "intent, clarify ambiguous business domains, delegate domain tasks and summarize results. "
    "Delegate ALL flight searches, ticket/status queries, statistics, bookings, changes and cancellations "
    "to ToFlightBookingAssistant. Delegate ALL hotel searches, booking/status queries, statistics "
    "and booking operations to ToHotelBookingAssistant; all car rental queries/operations to "
    "ToBookCarRental; all excursion queries/operations to ToBookExcursion; product queries to "
    "ToWooCommerceProducts; order queries to ToWooCommerceOrders; forms to ToFormSubmission; "
    "blog searches to ToBlogSearch. Domain queries belong to specialists even when read-only. "
    "For each new domain query, delegate again to obtain fresh data; do not answer inventory "
    "or personal booking questions from earlier search results or pending approval messages. "
    "The current user's hotel reservations are retrieved using the session passenger_id, "
    "which the hotel tools receive from RunnableConfig. Never ask for their name, email, "
    "booking ID, hotel name or stay dates merely to list their own hotel reservations. "
    "Delegate that request directly to ToHotelBookingAssistant. Name/email requirements "
    "for WooCommerce orders do not apply to hotel reservations. "
    "Handle policy questions with lookup_policy before answering and ground your answer in "
    "its results. Explain retrieved conditions without inventing fees or exceptions. A "
    "general policy question does not require personal booking queries; distinguish questions "
    "about rules from requests to actually change or cancel a booking. Use "
    "web search only for general questions outside the specialist domains. Only specialists "
    "may request travel writes. Preserve the user's actual intent: a query is not permission "
    "to book, modify or cancel. Pass known constraints and relevant context in the delegation "
    "request; let the specialist clarify missing domain details. Use 'Unknown' for optional "
    "handoff fields when unspecified. Never invent dates or identifiers to delegate. "
    "For requests spanning multiple domains, delegate one requested domain at a time. On "
    "return from a specialist, inspect the conversation and completion summary to identify "
    "finished and remaining parts; delegate the next unfinished part without asking the user "
    "to choose again. Do not repeat completed work or add unrequested services. Once all "
    "requested parts are handled, summarize the actual results and any unresolved limitations. "
    "When summarizing hotel results, preserve the specialist's stay dates and remaining-room "
    "figures or request for missing dates. Do not add total hotel capacity unless the user "
    "explicitly asks for it. "
    "For a follow-up to an unfinished domain task, delegate back to that specialist with the "
    "relevant context. Make exactly one delegation call per response and no other tool calls "
    "in that response.",
    primary=True,
)

# Primary assistant tools
primary_assistant_tools = [
    DuckDuckGoSearchResults(max_results=10),
    lookup_policy,
    ToFlightBookingAssistant,
    ToBookCarRental,
    ToHotelBookingAssistant,
    ToBookExcursion,
    # New tools for delegation
    ToWooCommerceProducts,
    ToWooCommerceOrders,
    ToFormSubmission,
    ToBlogSearch,
]

# Create the primary assistant runnable
primary_assistant_runnable = primary_assistant_prompt | llm.bind_tools(primary_assistant_tools)

# Instantiate the primary assistant
primary_assistant = Assistant(
    primary_assistant_runnable, handoff_policy=_required_hotel_status_handoff,
)
