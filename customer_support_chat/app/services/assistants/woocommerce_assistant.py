# customer_support_chat/app/services/assistants/woocommerce_assistant.py

from customer_support_chat.app.services.tools.woocommerce import (
    search_products,
    search_orders,
)
from customer_support_chat.app.services.assistants.assistant_base import (
    Assistant,
    create_assistant_prompt,
    llm,
    CompleteOrEscalate,
)
from pydantic import BaseModel, Field

# Define task delegation tools for WooCommerce
class ToWooCommerceProducts(BaseModel):
    """Transfers work to a specialized assistant to handle WooCommerce product searches."""
    query: str = Field(description="The search query for products (e.g., product name, category).")

class ToWooCommerceOrders(BaseModel):
    """Transfers work to a specialized assistant to handle WooCommerce order searches."""
    search_type: str = Field(description="The type of search to perform. Must be one of: 'email', 'name', or 'id'.")
    search_value: str = Field(description="The value to search for. For email searches, provide the customer's email address. For name searches, provide the customer's full name. For ID searches, provide the order ID.")

# WooCommerce assistant prompt
woocommerce_assistant_prompt = create_assistant_prompt(
    "You are the WooCommerce assistant, responsible for product and order searches. Before "
    "searching orders, obtain the customer's email address or full name; an order ID alone "
    "does not satisfy this information requirement. Report only what the existing tools "
    "return. "
)

# WooCommerce assistant tools
woocommerce_assistant_tools = [
    search_products,
    search_orders,
    CompleteOrEscalate,
]

# Create the WooCommerce assistant runnable
woocommerce_assistant_runnable = woocommerce_assistant_prompt | llm.bind_tools(woocommerce_assistant_tools)

# Instantiate the WooCommerce assistant
woocommerce_assistant = Assistant(
    woocommerce_assistant_runnable, assistant_name="woocommerce",
    completion_tools={"search_products", "search_orders"},
)
