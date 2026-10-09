# customer_support_chat/app/services/assistants/form_submission_assistant.py

from customer_support_chat.app.services.tools.forms import submit_form
from customer_support_chat.app.services.assistants.assistant_base import (
    Assistant,
    create_assistant_prompt,
    llm,
    CompleteOrEscalate,
)
from pydantic import BaseModel, Field
from typing import Dict, Any

# Define task delegation tool for Form Submission
class ToFormSubmission(BaseModel):
    """Transfers work to a specialized assistant to handle user form submissions."""
    form_data: Dict[str, Any] = Field(description="A dictionary containing form field names as keys and user inputs as values.")

# Form submission assistant prompt
form_submission_assistant_prompt = create_assistant_prompt(
    "You are the form submission assistant, responsible for collecting inquiry information "
    "and submitting it through the existing submit_form tool. Submission requires the user's "
    "confirmation. "
)

# Form submission assistant tools
form_submission_assistant_tools = [
    submit_form,
    CompleteOrEscalate,
]

# Create the form submission assistant runnable
form_submission_assistant_runnable = form_submission_assistant_prompt | llm.bind_tools(form_submission_assistant_tools)

# Instantiate the form submission assistant
form_submission_assistant = Assistant(
    form_submission_assistant_runnable, assistant_name="form_submission",
    completion_tools={"submit_form"},
)
