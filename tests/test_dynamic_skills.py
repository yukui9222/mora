import ast
import importlib.util
import json
import sys
import tempfile
import types
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import yaml

from customer_support_chat.app.services.skills import SkillRegistry, SkillRuntime
from customer_support_chat.app.services.skills.runtime import SkillPreparationError
from customer_support_chat.app.services.skills.nodes import create_skill_preparation_node, route_prepared_skill
from customer_support_chat.app.services.skills.selection import SkillSelection, create_skill_selector


ROOT = Path(__file__).resolve().parents[1]


def human(text, identifier):
    return {"role": "user", "content": text, "id": identifier}


def checkpoint(prepared):
    return {key: prepared[key] for key in ("skill_sessions", "active_skill_assistant")}


def selection(*names, action="load", clarification=""):
    return {"action": action, "skill_names": list(names), "clarification": clarification}


class RecordingSelector:
    """Scripted model output for offline control-flow tests, not an accuracy benchmark."""
    def __init__(self, result, responses=()):
        self.result = result
        self.responses = list(responses)
        self.payloads = []
        self.configs = []

    def invoke(self, inputs, config=None):
        self.payloads.append(json.loads(inputs["selection_context"]))
        self.configs.append(config)
        result = self.responses.pop(0) if self.responses else self.result
        if isinstance(result, Exception):
            raise result
        return result


class DynamicSkillsTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.directory = Path(directory.name)
        self.registry = SkillRegistry(self.directory)
        self.selector = RecordingSelector(selection("hotel-cancel"))
        self.runtime = SkillRuntime(self.registry, selector=self.selector)
        self.write_skill("hotel-cancel", "取消流程 V1", ["取消", "cancel"])
        self.write_skill("hotel-book", "预订流程 V1", ["预订", "book"])

    def write_skill(self, name, body, keywords=(), assistant="book_hotel", **metadata):
        path = self.directory / name / "SKILL.md"
        path.parent.mkdir(exist_ok=True)
        header = {"name": name, "description": name, "assistant": assistant,
                  "keywords": list(keywords), **metadata}
        path.write_text("---\n" + yaml.safe_dump(header, allow_unicode=True)
                        + "---\n" + body, encoding="utf-8")
        return path

    def test_selector_sees_only_domain_metadata_and_loads_only_selected_body(self):
        self.write_skill("flight-cancel", "航班正文不能暴露", assistant="update_flight")
        config = {"configurable": {"thread_id": "thread", "passenger_id": "user"}}
        with patch.object(self.registry, "load", wraps=self.registry.load) as load:
            prepared = self.runtime.prepare("book_hotel", {"messages": [human("取消酒店", "1")]}, config=config)
        self.assertIn("取消流程 V1", prepared["skill_context"])
        self.assertNotIn("预订流程 V1", prepared["skill_context"])
        self.assertEqual([call.args[0].name for call in load.call_args_list], ["hotel-cancel"])
        catalog = self.selector.payloads[0]["available_skills"]
        self.assertEqual({item["name"] for item in catalog}, {"hotel-book", "hotel-cancel"})
        self.assertTrue(all(set(item) == {"name", "description"} for item in catalog))
        self.assertNotIn("正文", json.dumps(self.selector.payloads, ensure_ascii=False))
        self.assertIs(self.selector.configs[0], config)

    def test_model_choice_handles_negation_and_unlisted_phrasing_without_keyword_rules(self):
        self.write_skill("hotel-change", "修改流程", exclude_keywords=["取消"])
        self.selector.result = selection("hotel-change")
        prepared = self.runtime.prepare("book_hotel", {"messages": [human("不要取消，入住往后挪一天", "1")]})
        self.assertIn("修改流程", prepared["skill_context"])
        self.assertNotIn("取消流程", prepared["skill_context"])

    def test_runtime_rejects_primary_before_reading_skills_or_calling_selector(self):
        with patch.object(SkillRegistry, "discover", side_effect=AssertionError("Primary read skills")):
            with self.assertRaisesRegex(ValueError, "fixed prompt"):
                self.runtime.prepare("primary_assistant", {"messages": [human("取消酒店", "1")]})
        self.assertFalse(self.selector.payloads)

    def test_checkpoint_resume_keeps_version_without_selector_or_file_reads(self):
        state = {"messages": [human("取消酒店", "1")]}
        original = self.runtime.prepare("book_hotel", state)
        self.write_skill("hotel-cancel", "取消流程 V2")
        restored = json.loads(json.dumps(checkpoint(original)))
        with patch.object(self.registry, "discover", side_effect=AssertionError("Reloaded")):
            resumed = self.runtime.prepare("book_hotel", {**state, **restored})
            context = self.runtime.context("book_hotel", {**state, **restored})
        self.assertEqual(resumed["skill_context"], original["skill_context"])
        self.assertEqual(context["skill_context"], original["skill_context"])
        self.assertEqual(len(self.selector.payloads), 1)
        fresh = self.runtime.prepare("book_hotel", {"messages": [human("取消酒店", "2")]})
        self.assertIn("取消流程 V2", fresh["skill_context"])
        self.assertNotEqual(fresh["skill_sessions"]["book_hotel"]["skills"][0]["version"],
                            original["skill_sessions"]["book_hotel"]["skills"][0]["version"])

    def test_short_followup_reuses_snapshot_even_when_file_deleted(self):
        state = {"messages": [human("取消酒店", "1")]}
        original = self.runtime.prepare("book_hotel", state)
        (self.directory / "hotel-cancel" / "SKILL.md").unlink()
        self.selector.result = selection(action="reuse")
        state = {**checkpoint(original), "messages": state["messages"] + [human("第二个", "2")]}
        continued = self.runtime.prepare("book_hotel", state)
        self.assertIn("取消流程 V1", continued["skill_context"])
        self.assertEqual(self.selector.payloads[-1]["active_skills"][0]["name"], "hotel-cancel")

    def test_changed_operation_or_new_task_reloads_even_if_names_are_unchanged(self):
        state = {"messages": [human("取消酒店", "1")]}
        original = self.runtime.prepare("book_hotel", state)
        self.selector.result = selection("hotel-book")
        state = {**checkpoint(original), "messages": state["messages"] + [human("帮我预订酒店", "2")]}
        changed = self.runtime.prepare("book_hotel", state)
        self.assertIn("预订流程 V1", changed["skill_context"])
        self.write_skill("hotel-book", "预订流程 V2")
        state = {**checkpoint(changed), "messages": state["messages"] + [human("另订一家", "3")]}
        fresh = self.runtime.prepare("book_hotel", state)
        self.assertIn("预订流程 V2", fresh["skill_context"])

    def test_changing_domain_discards_previous_domain_task(self):
        self.write_skill("flight-cancel", "航班流程", assistant="update_flight")
        hotel = self.runtime.prepare("book_hotel", {"messages": [human("取消酒店", "1")]})
        self.selector.result = selection("flight-cancel")
        flight = self.runtime.prepare("update_flight", {**checkpoint(hotel), "messages": [human("取消航班", "2")]})
        self.assertNotIn("book_hotel", flight["skill_sessions"])
        self.assertEqual(flight["active_skill_assistant"], "update_flight")
        self.assertEqual(self.selector.payloads[-1]["active_skills"], [])

    def test_current_delegation_survives_tool_response_and_stale_delegation_is_ignored(self):
        delegation = {"assistant": "book_hotel", "args": {"request": "book hotel"}, "tool_call_id": "handoff"}
        state = {"messages": [human("取消酒店", "old"),
                 {"tool_calls": [{"name": "ToHotelBookingAssistant", "args": delegation["args"], "id": "handoff"}]},
                 human("2030-01-10", "new")], "skill_delegation": delegation}
        self.runtime.prepare("book_hotel", state)
        self.assertEqual(self.selector.payloads[-1]["delegation"], {})
        state["messages"] += [
            {"tool_calls": [{"name": "ToHotelBookingAssistant", "args": delegation["args"], "id": "handoff"}]},
            {"role": "tool", "tool_call_id": "handoff", "content": "Hotel handoff"},
        ]
        self.selector.result = selection("hotel-book")
        prepared = self.runtime.prepare("book_hotel", state)
        self.assertEqual(self.selector.payloads[-1]["delegation"], {"request": "book hotel"})
        self.assertIn("预订流程", prepared["skill_context"])
        self.assertEqual(prepared["skill_sessions"]["book_hotel"]["delegation_id"], "handoff")

    def test_complete_or_escalate_ends_task_then_reload_uses_new_version(self):
        state = {"messages": [human("取消酒店", "1")]}
        original = self.runtime.prepare("book_hotel", state)
        finished = self.runtime.finish("book_hotel", state, original,
                                       SimpleNamespace(tool_calls=[{"name": "CompleteOrEscalate"}]), set())
        self.assertNotIn("book_hotel", finished["skill_sessions"])
        self.write_skill("hotel-cancel", "取消流程 V2")
        fresh = self.runtime.prepare("book_hotel", {**finished, "messages": [human("取消酒店", "2")]})
        self.assertIn("取消流程 V2", fresh["skill_context"])

    def test_write_result_ends_scope_but_waiting_for_approval_does_not(self):
        state = {"messages": [human("取消酒店", "1")]}
        prepared = self.runtime.prepare("book_hotel", state)
        pending = SimpleNamespace(tool_calls=[{"name": "cancel_hotel", "id": "write-1"}])
        update = self.runtime.finish("book_hotel", state, prepared, pending, {"cancel_hotel"})
        self.assertIn("book_hotel", update["skill_sessions"])
        state["messages"] += [{"tool_calls": pending.tool_calls}, {"tool_call_id": "write-1", "content": "Cancelled"}]
        finished = self.runtime.finish("book_hotel", state, prepared, SimpleNamespace(tool_calls=[]), {"cancel_hotel"})
        self.assertNotIn("book_hotel", finished["skill_sessions"])

    def test_new_user_task_after_write_does_not_reuse_completed_scope(self):
        state = {"messages": [human("取消酒店", "1")]}
        prepared = self.runtime.prepare("book_hotel", state)
        self.write_skill("hotel-cancel", "取消流程 V2")
        state = {**checkpoint(prepared), "messages": state["messages"] + [
            {"tool_calls": [{"name": "cancel_hotel", "id": "write-1"}]},
            {"tool_call_id": "write-1", "content": "Cancelled"},
        ]}
        self.assertIn("取消流程 V1", self.runtime.prepare("book_hotel", state, {"cancel_hotel"})["skill_context"])
        state["messages"].append(human("取消另一个酒店", "2"))
        fresh = self.runtime.prepare("book_hotel", state, {"cancel_hotel"})
        self.assertIn("取消流程 V2", fresh["skill_context"])
        self.assertEqual(self.selector.payloads[-1]["active_skills"], [])

    def test_discovery_refreshes_metadata_and_legacy_keywords_are_optional(self):
        path = self.write_skill("hotel-status", "状态流程")
        self.assertEqual(len(self.registry.discover()), 3)
        self.write_skill("hotel-status", "状态流程", ["订单"])
        metadata = next(s for s in self.registry.discover() if s.name == "hotel-status")
        self.assertEqual(metadata.keywords, ("订单",))
        path.unlink()
        self.assertEqual(len(self.registry.discover()), 2)

    def test_invalid_metadata_is_skipped_and_empty_body_blocks_preparation(self):
        invalid = self.directory / "invalid"
        invalid.mkdir()
        (invalid / "SKILL.md").write_text("---\nname: [broken\n---\nbad", encoding="utf-8")
        with self.assertLogs("customer_support_chat.app.services.skills.catalog", level="WARNING"):
            self.assertEqual(len(self.registry.discover()), 2)
        self.write_skill("empty", "")
        self.selector.result = selection("empty")
        with self.assertLogs(level="WARNING"), self.assertRaises(SkillPreparationError):
            self.runtime.prepare("book_hotel", {"messages": [human("空", "1")]})
        self.assertEqual(len(self.selector.payloads), 2)

    def test_invalid_model_output_and_cross_domain_names_never_unlock_execution(self):
        self.write_skill("flight-cancel", "航班流程", assistant="update_flight")
        for result in (None, selection(), selection("invented"), selection("flight-cancel"),
                       selection("hotel-book", "hotel-book"),
                       selection("hotel-book", "hotel-cancel", "third"), selection(action="reuse")):
            with self.subTest(result=result), self.assertLogs(level="WARNING"):
                selector = RecordingSelector(result)
                with self.assertRaises(SkillPreparationError):
                    self.runtime.prepare("book_hotel", {"messages": [human("处理酒店", "1")]}, selector=selector)
                self.assertEqual(len(selector.payloads), 2)

    def test_retry_recovers_invalid_selection_and_passes_only_two_valid_skills(self):
        selector = RecordingSelector(selection("hotel-book", "hotel-cancel"), responses=[selection("invented")])
        with self.assertLogs(level="WARNING"):
            prepared = self.runtime.prepare("book_hotel", {"messages": [human("处理酒店", "1")]}, selector=selector)
        self.assertEqual(len(prepared["skill_sessions"]["book_hotel"]["skills"]), 2)
        self.assertTrue(selector.payloads[-1]["selection_error"])

    def test_partial_body_load_and_missing_selector_do_not_produce_a_ready_state(self):
        self.write_skill("empty", "")
        self.selector.result = selection("hotel-book", "empty")
        state = {"messages": [human("处理酒店", "1")]}
        with self.assertLogs(level="WARNING"), self.assertRaises(SkillPreparationError):
            self.runtime.prepare("book_hotel", state)
        self.assertNotIn("skill_sessions", state)
        with self.assertRaises(SkillPreparationError):
            SkillRuntime(self.registry).prepare("book_hotel", state)

    def test_context_rejects_unprepared_new_turns_and_error_states(self):
        state = {"messages": [human("取消酒店", "1")]}
        prepared = self.runtime.prepare("book_hotel", state)
        for blocked in (state, {**state, **checkpoint(prepared), "messages": [human("预订酒店", "2")]},
                        {**state, **checkpoint(prepared), "skill_preparation_error": "failed"}):
            with self.subTest(state=blocked), self.assertRaises(SkillPreparationError):
                self.runtime.context("book_hotel", blocked)

    def test_ambiguous_intent_returns_clarification_without_a_business_workflow(self):
        question = "您希望查询可用酒店，还是调整已有预订？"
        self.selector.result = selection(action="clarify", clarification=question)
        node = create_skill_preparation_node(self.selector, {"book_hotel": set()}, self.runtime)
        state = {"messages": [human("处理一下酒店", "1")], "skill_delegation": {"assistant": "book_hotel"}}
        update = node(state, {})
        self.assertEqual(update["messages"][0].content, question)
        self.assertEqual(update["skill_sessions"], {})
        self.assertEqual(route_prepared_skill(update), "skill_preparation_failed")
        self.assertEqual(len(self.selector.payloads), 1)

    def test_structured_selector_registers_only_selection_schema(self):
        from langchain_core.runnables import RunnableLambda
        from unittest.mock import Mock
        seen = []
        model = Mock()
        model.with_structured_output.return_value = RunnableLambda(
            lambda prompt: seen.append(prompt.to_messages()) or SkillSelection(**selection("hotel-book")))
        result = create_skill_selector(model).invoke({"selection_context": "domain metadata"})
        self.assertEqual(result.skill_names, ["hotel-book"])
        model.with_structured_output.assert_called_once_with(SkillSelection, method="function_calling")
        self.assertIn("negation", seen[0][0].content)
        self.assertEqual(seen[0][1].content, "domain metadata")

    def test_installed_chat_adapter_parses_structured_selection_without_network(self):
        import httpx
        from langchain_openai import ChatOpenAI
        requests = []

        def handle(request):
            requests.append(json.loads(request.content))
            return httpx.Response(200, json={
                "id": "chatcmpl-offline", "object": "chat.completion", "created": 0,
                "model": "gpt-4o-mini", "choices": [{"index": 0, "finish_reason": "tool_calls", "message": {
                    "role": "assistant", "content": None,
                    "tool_calls": [{"id": "selection", "type": "function", "function": {
                        "name": "SkillSelection", "arguments": json.dumps(selection("hotel-book")),
                    }}],
                }}],
            })

        with httpx.Client(transport=httpx.MockTransport(handle)) as client:
            model = ChatOpenAI(model="gpt-4o-mini", api_key="offline-test-key",
                               base_url="https://model.test/v1", http_client=client)
            result = create_skill_selector(model).invoke({"selection_context": "domain metadata"})
        self.assertIsInstance(result, SkillSelection)
        self.assertEqual(result.skill_names, ["hotel-book"])
        self.assertEqual([tool["function"]["name"] for tool in requests[0]["tools"]], ["SkillSelection"])
        self.assertEqual(requests[0]["tool_choice"]["function"]["name"], "SkillSelection")
        self.assertEqual(requests[0]["messages"][-1]["content"], "domain metadata")


@unittest.skipUnless(importlib.util.find_spec("langchain_core"), "LangChain dependencies required")
class AssistantSkillIntegrationTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Import dependencies before patch.dict restores sys.modules, so prompt
        # and runnable instances keep the same class identities throughout QA.
        for name in (
            "langchain_core.prompts", "langchain_core.runnables",
            "langchain_core.messages", "langchain_openai",
            "langgraph.checkpoint.memory", "langgraph.graph",
            "customer_support_chat.app.core.state",
        ):
            importlib.import_module(name)
        settings = types.ModuleType("customer_support_chat.app.core.settings")
        settings.get_settings = lambda: SimpleNamespace(
            OPENAI_MODEL="test", OPENAI_API_KEY="test", OPENAI_BASE_URL=None, MAX_TOKENS=1000,
        )
        path = ROOT / "customer_support_chat/app/services/assistants/assistant_base.py"
        spec = importlib.util.spec_from_file_location("skill_assistant_under_test", path)
        module = importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules, {settings.__name__: settings}), patch("langchain_openai.ChatOpenAI"):
            spec.loader.exec_module(module)
        cls.Assistant = module.Assistant
        cls.create_prompt = staticmethod(module.create_assistant_prompt)
        cls.base_module = module

    def setUp(self):
        self.selector = RecordingSelector(selection("hotel-cancellation"))
        self.runtime = SkillRuntime(SkillRegistry(ROOT / "skills"), selector=self.selector)

    def load_primary(self, respond):
        """Load the real primary prompt/bindings without external clients or LLM calls."""
        from langchain_core.runnables import RunnableLambda
        from langchain_core.tools import StructuredTool
        from pydantic import BaseModel, Field

        prefix = "customer_support_chat.app.services.assistants"
        base = types.ModuleType(f"{prefix}.assistant_base")
        base.Assistant = self.Assistant
        base.create_assistant_prompt = self.create_prompt
        bound_tools = []
        def bind_tools(tools):
            bound_tools.extend(tools)
            return RunnableLambda(respond)
        base.llm = SimpleNamespace(bind_tools=bind_tools)
        tools = types.ModuleType("customer_support_chat.app.services.tools")
        tools.lookup_policy = StructuredTool.from_function(
            lambda query: "Policy evidence", name="lookup_policy", description="Policy retrieval",
        )
        web = types.ModuleType("langchain_community.tools.ddg_search.tool")
        web.DuckDuckGoSearchResults = lambda **kwargs: StructuredTool.from_function(
            lambda query: "General web result", name="duckduckgo_results_json", description="General search",
        )
        stubs = {base.__name__: base, tools.__name__: tools, web.__name__: web}
        # Reuse the shipped handoff schemas while avoiding specialist client initialization.
        for filename in ("woocommerce_assistant", "form_submission_assistant", "blog_search_assistant"):
            dependency = types.ModuleType(f"{prefix}.{filename}")
            dependency.__dict__.update(BaseModel=BaseModel, Field=Field, Dict=dict, Any=object)
            source = ast.parse((ROOT / f"customer_support_chat/app/services/assistants/{filename}.py").read_text())
            classes = [node for node in source.body if isinstance(node, ast.ClassDef) and node.name.startswith("To")]
            exec(compile(ast.Module(body=classes, type_ignores=[]), str(ROOT / filename), "exec"), dependency.__dict__)
            stubs[dependency.__name__] = dependency
        path = ROOT / "customer_support_chat/app/services/assistants/primary_assistant.py"
        spec = importlib.util.spec_from_file_location("primary_assistant_under_test", path)
        module = importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules, stubs):
            spec.loader.exec_module(module)
        return module, bound_tools

    def test_primary_has_fixed_prompt_domain_delegations_and_no_skill_access(self):
        from langchain_core.messages import AIMessage, HumanMessage

        captured = []
        def respond(prompt):
            captured.append(prompt.to_messages())
            return AIMessage(content="请说明需要哪类服务")
        module, bound_tools = self.load_primary(respond)
        hotel = self.runtime.prepare("book_hotel", {"messages": [human("取消酒店", "1")]})
        state = {**checkpoint(hotel), "messages": [HumanMessage(content="你好")]}
        with patch.object(SkillRuntime, "prepare", side_effect=AssertionError("Primary loaded skills")), \
                patch.object(SkillRegistry, "discover", side_effect=AssertionError("Primary read catalog")):
            update = module.primary_assistant(state)
        self.assertIsNone(module.primary_assistant.assistant_name)
        self.assertEqual(set(update), {"messages"})
        self.assertEqual(checkpoint(state), checkpoint(hotel))
        self.assertEqual(module.primary_assistant_prompt.input_variables, [])
        self.assertEqual(sum(message.type == "system" for message in captured[0]), 1)
        fixed_prompt = captured[0][0].content
        for forbidden in ("skill_context", "skill_catalog", "Task workflow", "hotel-cancellation"):
            self.assertNotIn(forbidden, fixed_prompt)
        self.assertIn("ALL flight searches", fixed_prompt)
        self.assertIn("next unfinished part", fixed_prompt)
        names = {getattr(item, "name", getattr(item, "__name__", None)) for item in bound_tools}
        self.assertEqual(names, {
            "lookup_policy", "duckduckgo_results_json", "ToFlightBookingAssistant",
            "ToHotelBookingAssistant", "ToBookCarRental", "ToBookExcursion",
            "ToWooCommerceProducts", "ToWooCommerceOrders", "ToFormSubmission", "ToBlogSearch",
        })
        self.assertIn("flight searches", module.ToFlightBookingAssistant.__doc__)
        self.assertEqual(module.ToHotelBookingAssistant(request="查询上海酒店").location, "Unknown")
        self.assertEqual(module.ToBookCarRental(request="查询租车").start_date, "Unknown")
        self.assertEqual(module.ToBookExcursion(request="查询行程").location, "Unknown")

    def test_primary_routes_personal_hotel_queries_before_model_or_skill_loading(self):
        from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

        calls = []
        def respond(prompt):
            calls.append(prompt)
            return AIMessage(content="预订结果汇总")
        module, _ = self.load_primary(respond)
        for text in (
            "查询一下我的酒店预定信息", "查询一下我的所有酒店预定信息",
            "帮我查询一下我现在的酒店预定信息", "查询我的酒店预订，退房日期也告诉我",
            "Show my hotel reservation details",
        ):
            with self.subTest(text=text):
                state = {"messages": [HumanMessage(content=text)]}
                with patch.object(SkillRegistry, "discover", side_effect=AssertionError("Primary read skills")):
                    update = module.primary_assistant(state)
                call = update["messages"].tool_calls[0]
                self.assertEqual(call["name"], "ToHotelBookingAssistant")
                self.assertEqual(call["args"], {"request": text})
                self.assertEqual(set(update), {"messages"})
                self.assertEqual(calls, [])
        current_call = update["messages"]
        state["messages"] += [current_call, ToolMessage(content="Hotel handoff", tool_call_id=current_call.tool_calls[0]["id"])]
        self.assertEqual(module.primary_assistant(state)["messages"].content, "预订结果汇总")
        self.assertEqual(len(calls), 1)
        for text in ("取消我的酒店预订", "查询酒店退订政策", "查询我的电商订单"):
            with self.subTest(text=text):
                self.assertIsNone(module._required_hotel_status_handoff({"messages": [HumanMessage(content=text)]}))
        # An old turn's delegation cannot satisfy a new query.
        state["messages"].append(HumanMessage(content="查询一下我的酒店预定信息"))
        update = module.primary_assistant(state)
        self.assertEqual(update["messages"].tool_calls[0]["name"], "ToHotelBookingAssistant")
        self.assertEqual(len(calls), 1)

    def test_real_graph_delegates_two_domains_with_skills_only_in_specialists(self):
        from typing import Literal
        from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
        from langchain_core.runnables import RunnableLambda
        from langchain_core.tools import StructuredTool
        from langgraph.graph import END, START, StateGraph
        from langgraph.prebuilt import ToolNode, tools_condition
        from customer_support_chat.app.core.state import State

        prompts = {"primary": [], "update_flight": [], "book_hotel": []}
        trace = []
        def call(name, args, identifier):
            return AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": identifier}])
        def primary_response(prompt):
            prompts["primary"].append(prompt.to_messages())
            trace.append("primary")
            if len(prompts["primary"]) == 1:
                return call("ToFlightBookingAssistant", {"request": "查询北京到上海的航班"}, "delegate-flight")
            if len(prompts["primary"]) == 2:
                return call("ToHotelBookingAssistant", {"location": "上海", "request": "查询上海酒店"}, "delegate-hotel")
            return AIMessage(content="航班 MU100；酒店 上海酒店。")
        primary, _ = self.load_primary(primary_response)
        safe_tools = {}
        specialists = {}
        for assistant, search_name, result in (
            ("update_flight", "search_flights", "航班 MU100"),
            ("book_hotel", "search_hotels", "上海酒店"),
        ):
            search = StructuredTool.from_function(
                lambda query, result=result: result, name=search_name, description="Offline domain lookup",
            )
            safe_tools[assistant] = [search, self.base_module.CompleteOrEscalate]
            def respond(prompt, assistant=assistant, search_name=search_name):
                prompts[assistant].append(prompt.to_messages())
                trace.append(assistant)
                last = prompt.to_messages()[-1]
                if isinstance(last, ToolMessage) and last.name == search_name:
                    return call("CompleteOrEscalate", {"reason": last.content}, f"done-{assistant}")
                return call(search_name, {"query": "requested domain"}, f"search-{assistant}")
            specialists[assistant] = self.Assistant(
                self.create_prompt(assistant) | RunnableLambda(respond),
                assistant_name=assistant, skill_runtime=self.runtime,
            )

        # Use the project's entry handshake and routing functions with real LangGraph/ToolNode.
        namespace = {"Literal": Literal, "State": State, "END": END, "tools_condition": tools_condition,
                     "ToolMessage": ToolMessage, "Callable": object,
                     "update_flight_safe_tools": safe_tools["update_flight"],
                     "book_hotel_safe_tools": safe_tools["book_hotel"]}
        namespace.update({name: getattr(primary, name) for name in (
            "ToFlightBookingAssistant", "ToHotelBookingAssistant", "ToBookCarRental", "ToBookExcursion",
            "ToWooCommerceProducts", "ToWooCommerceOrders", "ToFormSubmission", "ToBlogSearch",
        )})
        for relative, names in (
            ("customer_support_chat/app/services/utils.py", {"create_entry_node"}),
            ("customer_support_chat/app/graph.py", {
                "route_primary_assistant", "route_update_flight", "route_book_hotel",
                "should_route_to_primary", "route_update_flight_tools", "route_hotel_tools",
            }),
        ):
            source = ast.parse((ROOT / relative).read_text())
            functions = [node for node in source.body if isinstance(node, ast.FunctionDef) and node.name in names]
            exec(compile(ast.Module(body=functions, type_ignores=[]), str(ROOT / relative), "exec"), namespace)
        builder = StateGraph(State)
        builder.add_node("primary_assistant", primary.primary_assistant)
        def choose(inputs, config):
            payload = json.loads(inputs["selection_context"])
            trace.append("prepare_skill")
            assistant = payload["assistant"]
            self.assertEqual(payload["delegation"]["request"], {
                "update_flight": "查询北京到上海的航班", "book_hotel": "查询上海酒店",
            }[assistant])
            self.assertTrue(all(item["name"].startswith("flight-" if assistant == "update_flight" else "hotel-")
                                for item in payload["available_skills"]))
            return selection("flight-search" if assistant == "update_flight" else "hotel-search")
        builder.add_node("prepare_skill", create_skill_preparation_node(
            RunnableLambda(choose), {"update_flight": set(), "book_hotel": set()}, self.runtime,
        ))
        builder.add_conditional_edges("prepare_skill", route_prepared_skill, {
            "update_flight": "update_flight", "book_hotel": "book_hotel", "skill_preparation_failed": END,
        })
        builder.add_edge(START, "primary_assistant")
        builder.add_conditional_edges("primary_assistant", namespace["route_primary_assistant"], {
            "enter_update_flight": "enter_update_flight", "enter_book_hotel": "enter_book_hotel", END: END,
        })
        for assistant, entry, route, tool_route, tool_node in (
            ("update_flight", "enter_update_flight", "route_update_flight", "route_update_flight_tools", "update_flight_safe_tools"),
            ("book_hotel", "enter_book_hotel", "route_book_hotel", "route_hotel_tools", "book_hotel_safe_tools"),
        ):
            builder.add_node(entry, namespace["create_entry_node"](assistant, assistant))
            builder.add_node(assistant, specialists[assistant])
            builder.add_node(tool_node, ToolNode(safe_tools[assistant]))
            builder.add_edge(entry, "prepare_skill")
            builder.add_conditional_edges(assistant, namespace[route], {tool_node: tool_node, END: END})
            builder.add_conditional_edges(tool_node, namespace[tool_route])
        with patch.object(self.runtime.registry, "load", wraps=self.runtime.registry.load) as load:
            final = builder.compile().invoke({"messages": [HumanMessage(content="查询北京到上海的航班和上海酒店")]})
        self.assertEqual(trace, ["primary", "prepare_skill", "update_flight", "update_flight", "primary",
                                 "prepare_skill", "book_hotel", "book_hotel", "primary"])
        self.assertEqual([item.args[0].name for item in load.call_args_list], ["flight-search", "hotel-search"])
        for prompt in prompts["primary"]:
            systems = [message.content for message in prompt if message.type == "system"]
            self.assertEqual(len(systems), 1)
            self.assertNotIn("Task workflow", systems[0])
        for assistant, heading in (("update_flight", "# Public flight search"), ("book_hotel", "# Hotel search and availability")):
            for prompt in prompts[assistant]:
                systems = [message.content for message in prompt if message.type == "system"]
                self.assertIn(heading, systems[1])
        self.assertEqual(final["skill_sessions"], {})
        self.assertIsNone(final["active_skill_assistant"])
        self.assertEqual(final["messages"][-1].content, "航班 MU100；酒店 上海酒店。")

    def test_injects_only_current_workflow_preserves_config_and_message_history(self):
        from langchain_core.messages import AIMessage, HumanMessage
        from langchain_core.runnables import RunnableLambda

        captured = []
        def respond(prompt, config):
            captured.append((prompt.to_messages(), config))
            return AIMessage(content="请选择要取消的预订")

        assistant = self.Assistant(
            self.create_prompt("Hotel role") | RunnableLambda(respond),
            assistant_name="book_hotel", skill_runtime=self.runtime,
        )
        state = {"messages": [HumanMessage(content="取消酒店", id="user-1")]}
        config = {"configurable": {"thread_id": "test-thread", "passenger_id": "test-user"}}
        state.update(checkpoint(self.runtime.prepare("book_hotel", state, config=config)))
        with patch.object(self.runtime, "prepare", side_effect=AssertionError("Business agent reselected skills")):
            update = assistant(state, config)
        prompt = "\n".join(m.content for m in captured[0][0])
        self.assertIn("# Cancel a hotel reservation", prompt)
        self.assertNotIn("# New hotel reservation", prompt)
        self.assertEqual(captured[0][1]["configurable"]["passenger_id"], "test-user")
        self.assertEqual(len(state["messages"]), 1)
        self.assertNotIn("skill_context", state)
        self.assertNotIn("skill_context", update)

    def test_specialist_cannot_call_business_model_without_preparation(self):
        from langchain_core.messages import AIMessage, HumanMessage
        from langchain_core.runnables import RunnableLambda
        from unittest.mock import Mock
        respond = Mock(return_value=AIMessage(content="incorrect business answer"))
        assistant = self.Assistant(self.create_prompt("Hotel role") | RunnableLambda(respond),
                                   assistant_name="book_hotel", skill_runtime=self.runtime)
        update = assistant({"messages": [HumanMessage(content="取消酒店")]})
        self.assertIn("尚未准备好", update["messages"].content)
        self.assertFalse(update["messages"].tool_calls)
        respond.assert_not_called()

    def test_failed_preparation_never_enters_business_node_and_pairs_handoff(self):
        from typing import Callable
        from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
        from langgraph.graph import END, START, StateGraph
        from customer_support_chat.app.core.state import State
        from unittest.mock import Mock
        source = ast.parse((ROOT / "customer_support_chat/app/services/utils.py").read_text())
        namespace = {"Callable": Callable, "State": State, "ToolMessage": ToolMessage}
        exec(compile(ast.Module(body=[node for node in source.body if isinstance(node, ast.FunctionDef)
                                     and node.name == "create_entry_node"], type_ignores=[]), "entry", "exec"), namespace)
        selector = RecordingSelector(selection("flight-cancellation"))
        business = Mock(return_value={"messages": AIMessage(content="should not run")})
        builder = StateGraph(State)
        builder.add_node("enter_book_hotel", namespace["create_entry_node"]("Hotel", "book_hotel"))
        builder.add_node("prepare_skill", create_skill_preparation_node(selector, {"book_hotel": set()}, self.runtime))
        builder.add_node("book_hotel", lambda state: business(state))
        builder.add_edge(START, "enter_book_hotel")
        builder.add_edge("enter_book_hotel", "prepare_skill")
        builder.add_conditional_edges("prepare_skill", route_prepared_skill,
                                      {"book_hotel": "book_hotel", "skill_preparation_failed": END})
        builder.add_edge("book_hotel", END)
        with self.assertLogs(level="WARNING"):
            final = builder.compile().invoke({"messages": [HumanMessage(content="取消酒店"), AIMessage(content="", tool_calls=[{
                "id": "handoff", "name": "ToHotelBookingAssistant", "args": {"request": "取消酒店"},
            }])]})
        business.assert_not_called()
        self.assertEqual(final["messages"][2].tool_call_id, "handoff")
        self.assertEqual(final["skill_sessions"], {})
        self.assertTrue(final["skill_preparation_error"])

    def test_existing_assistant_without_skill_configuration_remains_compatible(self):
        from langchain_core.messages import AIMessage
        from langchain_core.runnables import RunnableLambda

        captured = []
        def respond(state):
            captured.append(state)
            return AIMessage(content="Baseline response")
        assistant = self.Assistant(RunnableLambda(respond))
        state = {"messages": [("user", "hi")]}
        update = assistant(state)
        self.assertEqual(captured[0], state)
        self.assertEqual(set(update), {"messages"})

    def test_old_results_cannot_authorize_an_answer_completion_or_write(self):
        from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
        from langchain_core.runnables import RunnableLambda

        state = {"messages": [
            HumanMessage(content="查询酒店空房", id="old-user"),
            AIMessage(content="", tool_calls=[{"name": "search_hotels", "args": {}, "id": "old-search"}]),
            ToolMessage(content='[{"available_rooms": 14}]', tool_call_id="old-search", name="search_hotels"),
            HumanMessage(content="查询上海酒店剩余房间", id="new-user"),
        ]}
        self.selector.result = selection("hotel-search")
        state.update(checkpoint(self.runtime.prepare("book_hotel", state)))
        for attempted in (
            AIMessage(content="还有14间房"),
            AIMessage(content="", tool_calls=[{"name": "CompleteOrEscalate", "args": {"reason": "还有14间"}, "id": "done"}]),
            AIMessage(content="", tool_calls=[{"name": "book_hotel", "args": {}, "id": "write"}]),
        ):
            with self.subTest(attempted=attempted):
                captured = []
                def respond(prompt):
                    captured.append(prompt.to_messages())
                    return attempted
                assistant = self.Assistant(
                    self.create_prompt("Hotel role") | RunnableLambda(respond),
                    assistant_name="book_hotel", skill_runtime=self.runtime,
                    completion_tools={"book_hotel"}, required_read_tools={"hotel-search": "search_hotels"},
                )
                result = assistant(state)["messages"]
                self.assertEqual(len(captured), 3)
                self.assertFalse(result.tool_calls)
                self.assertIn("尚未取得最新数据", result.content)
                self.assertNotIn("14", result.content)
                self.assertIn("search_hotels", captured[-1][-1].content)
                self.assertEqual(len(state["messages"]), 4)

    def test_failed_lookup_is_not_a_fresh_successful_result(self):
        from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
        from langchain_core.runnables import RunnableLambda

        assistant = self.Assistant(
            self.create_prompt("Hotel role") | RunnableLambda(lambda prompt: AIMessage(content="还有14间房")),
            assistant_name="book_hotel", skill_runtime=self.runtime,
            required_read_tools={"hotel-search": "search_hotels"},
        )
        state = {"messages": [
            HumanMessage(content="查询上海酒店剩余房间"),
            AIMessage(content="", tool_calls=[{"name": "search_hotels", "args": {}, "id": "failed-search"}]),
            ToolMessage(content="Error: database error", status="error", name="search_hotels", tool_call_id="failed-search"),
        ]}
        self.selector.result = selection("hotel-search")
        state.update(checkpoint(self.runtime.prepare("book_hotel", state)))
        result = assistant(state)["messages"]
        self.assertIn("尚未取得最新数据", result.content)
        self.assertNotIn("14", result.content)

    def test_real_graph_checkpoint_pins_workflow_through_approval_resume(self):
        from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
        from langchain_core.runnables import RunnableLambda
        from langgraph.checkpoint.memory import MemorySaver
        from langgraph.graph import END, START, StateGraph
        from customer_support_chat.app.core.state import State

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "cancel" / "SKILL.md"
            path.parent.mkdir()
            header = "---\nname: cancel\ndescription: cancellation\nassistant: book_hotel\nkeywords: [cancel]\n---\n"
            path.write_text(header + "PINNED WORKFLOW V1", encoding="utf-8")
            selector = RecordingSelector(selection("cancel"))
            runtime = SkillRuntime(SkillRegistry(directory), selector=selector)
            prompts = []
            def respond(prompt):
                prompts.append("\n".join(m.content for m in prompt.to_messages()))
                if len(prompts) == 1:
                    return AIMessage(content="", tool_calls=[{"name": "cancel_hotel", "args": {"booking_id": 1}, "id": "write-1"}])
                return AIMessage(content="Cancelled from tool result")
            assistant = self.Assistant(
                self.create_prompt("Hotel role") | RunnableLambda(respond),
                assistant_name="book_hotel", skill_runtime=runtime, completion_tools={"cancel_hotel"},
            )
            builder = StateGraph(State)
            builder.add_node("prepare_skill", create_skill_preparation_node(selector, {"book_hotel": {"cancel_hotel"}}, runtime))
            builder.add_node("assistant", assistant)
            builder.add_node("sensitive_tools", lambda state: {
                "messages": [ToolMessage(content="Cancelled", tool_call_id="write-1")],
            })
            builder.add_edge(START, "prepare_skill")
            builder.add_conditional_edges("prepare_skill", route_prepared_skill,
                                          {"book_hotel": "assistant", "skill_preparation_failed": END})
            builder.add_conditional_edges("assistant", lambda state: "sensitive_tools" if state["messages"][-1].tool_calls else END)
            builder.add_edge("sensitive_tools", "assistant")
            graph = builder.compile(checkpointer=MemorySaver(), interrupt_before=["sensitive_tools"])
            config = {"configurable": {"thread_id": "approval-test"}}
            graph.invoke({"messages": [HumanMessage(content="cancel hotel", id="user-1")],
                          "skill_delegation": {"assistant": "book_hotel"}}, config)
            self.assertEqual(graph.get_state(config).next, ("sensitive_tools",))
            path.write_text(header + "UPDATED WORKFLOW V2", encoding="utf-8")
            graph.invoke(None, config)
            self.assertEqual(len(prompts), 2)
            self.assertTrue(all("PINNED WORKFLOW V1" in prompt for prompt in prompts))
            self.assertNotIn("UPDATED WORKFLOW V2", prompts[-1])
            self.assertNotIn("book_hotel", graph.get_state(config).values["skill_sessions"])
            self.assertEqual(len(selector.payloads), 1)


if __name__ == "__main__":
    unittest.main()
