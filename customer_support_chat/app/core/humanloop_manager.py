# humanloop_manager.py
import os
from gohumanloop  import DefaultHumanLoopManager , APIProvider
#from gohumanloop import   APIProvider
from gohumanloop.adapters.langgraph_adapter import HumanloopAdapter

# Initialize HumanLoopManager and HumanloopAdapter for GoHumanLoop
# This is done in a separate file to avoid circular imports
# humanloop_manager = DefaultHumanLoopManager(
#     initial_providers=TerminalProvider(name="TerminalProvider")
# )
# humanloop_adapter = HumanloopAdapter(humanloop_manager, default_timeout=60)

gohumanloop_api_key = os.environ.get("GOHUMANLOOP_API_KEY")

if gohumanloop_api_key:
    # GoHumanLoop is optional. Read credentials from the environment only.
    humanloop_manager = DefaultHumanLoopManager(
        APIProvider(
            name="ApiProvider",
            api_base_url=os.environ.get(
                "GOHUMANLOOP_API_URL", "http://127.0.0.1:9800/api"
            ),
            api_key=gohumanloop_api_key,
            default_platform="feishu",
        )
    )
    humanloop_adapter = HumanloopAdapter(
        manager=humanloop_manager,
        default_timeout=300,
    )
else:
    humanloop_manager = None
    humanloop_adapter = None
