# customer_support_chat/app/services/assistants/blog_search_assistant.py

from customer_support_chat.app.services.tools.blog import search_blog_posts
from customer_support_chat.app.services.assistants.assistant_base import (
    Assistant,
    create_assistant_prompt,
    llm,
    CompleteOrEscalate,
)
from pydantic import BaseModel, Field

# Define task delegation tool for Blog Search
class ToBlogSearch(BaseModel):
    """Transfers work to a specialized assistant to handle blog post searches."""
    keyword: str = Field(description="The keyword to search for in blog posts.")

# Blog search assistant prompt
blog_search_assistant_prompt = create_assistant_prompt(
    "You are the blog search assistant, responsible for finding articles through the existing "
    "search_blog_posts tool. "
)

# Blog search assistant tools
blog_search_assistant_tools = [
    search_blog_posts,
    CompleteOrEscalate,
]

# Create the blog search assistant runnable
blog_search_assistant_runnable = blog_search_assistant_prompt | llm.bind_tools(blog_search_assistant_tools)

# Instantiate the blog search assistant
blog_search_assistant = Assistant(
    blog_search_assistant_runnable, assistant_name="blog_search",
    completion_tools={"search_blog_posts"},
)
