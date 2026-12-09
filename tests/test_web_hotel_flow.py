"""Offline regression tests using real graph checkpoints, hotel tools and SQLite."""

import ast
import asyncio
import importlib.util
import json
import sqlite3
import sys
import tempfile
import types
import unittest
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace
from typing import Callable, Literal
from unittest.mock import MagicMock, patch


ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(importlib.util.find_spec("langchain_core"), "LangChain dependencies required")
class WebHotelFlowTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        # LangGraph 0.2.19 schedules checkpoint tasks from a worker thread;
        # match the non-debug event loop used by the web server.
        asyncio.get_running_loop().set_debug(False)

    def setUp(self):
        import httpx
        import test_dynamic_skills
        from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
        from langchain_core.runnables import RunnableLambda
        from langchain_core.tools import StructuredTool
        from langgraph.checkpoint.memory import MemorySaver
        from langgraph.graph import END, START, StateGraph
        from langgraph.prebuilt import tools_condition
        from openai import APIConnectionError
        from customer_support_chat.app.core.state import State
        from customer_support_chat.app.services.skills.nodes import create_skill_preparation_node, route_prepared_skill

        test_dynamic_skills.AssistantSkillIntegrationTest.setUpClass()
        fixture = test_dynamic_skills.AssistantSkillIntegrationTest()
        base = fixture.base_module
        self.AIMessage, self.HumanMessage, self.ToolMessage = AIMessage, HumanMessage, ToolMessage
        self.connection_error = APIConnectionError(request=httpx.Request("POST", "https://model.test/chat"))
        self.fail_at_model = self.fail_after_write = False
        self.ask_identity_at_primary = False
        self.stale_attempts = set()
        self.pending = {}
        self.logs = []
        self.selection_calls = []
        self.session = {"session_id": "hotel-session", "config": {"thread_id": "hotel-thread", "passenger_id": "user-a"}}
        self.config = {"configurable": self.session["config"]}
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.database = Path(directory.name) / "travel.sqlite"
        with closing(sqlite3.connect(self.database)) as connection, connection:
            connection.executescript((ROOT / "init_database.sql").read_text())
            connection.execute("INSERT INTO hotels VALUES (6, '上海云端华庭酒店', '上海', 'Luxury', '上海酒店', 14)")
        settings = types.ModuleType("customer_support_chat.app.core.settings")
        settings.get_settings = lambda: SimpleNamespace(SQLITE_DB_PATH=str(self.database))
        with patch.dict(sys.modules, {settings.__name__: settings}):
            hotel_tools = self.load_module("web_hotel_tools_under_test", "customer_support_chat/app/services/tools/hotels.py")

        def call(name, args, identifier):
            return AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": identifier}])

        def primary_response(prompt):
            if self.fail_at_model:
                raise self.connection_error
            messages = prompt.to_messages()
            last = messages[-1]
            if isinstance(last, ToolMessage) and last.name == "CompleteOrEscalate":
                return AIMessage(content=last.content.split("Reason: ", 1)[1])
            if self.ask_identity_at_primary:
                return AIMessage(content="请提供姓名、注册邮箱或预订编号。")
            text = next(message.content for message in reversed(messages) if isinstance(message, HumanMessage))
            return call("ToHotelBookingAssistant", {"location": "上海", "request": text}, "delegate-" + str(len(messages)))

        primary, _ = fixture.load_primary(primary_response)

        def hotel_response(prompt):
            if self.fail_at_model:
                raise self.connection_error
            messages = prompt.to_messages()
            last = messages[-1]
            result_text = last.content if isinstance(last.content, str) else json.dumps(last.content, ensure_ascii=False)
            text = next(message.content for message in reversed(messages) if isinstance(message, HumanMessage))
            if isinstance(last, ToolMessage) and last.name in {"book_hotel", "fetch_user_hotel_bookings"}:
                if self.fail_after_write and last.name == "book_hotel":
                    raise self.connection_error
                return call("CompleteOrEscalate", {"reason": result_text}, "done-" + str(len(messages)))
            if isinstance(last, ToolMessage) and last.name == "search_hotels":
                if "预定这家" in text:
                    return call("book_hotel", {"hotel_id": 6, "checkin_date": "2026-10-09", "checkout_date": "2026-10-11"}, "book-" + str(len(messages)))
                return call("CompleteOrEscalate", {"reason": result_text}, "done-" + str(len(messages)))
            # Deliberately reproduce the old model's stale answer. The wrapper
            # must require a new lookup rather than display this response.
            if "剩余" in text or "预定信息" in text:
                if text not in self.stale_attempts:
                    self.stale_attempts.add(text)
                    return AIMessage(content="还有14个房间可用，请确认预定。")
                if "预定信息" in text:
                    return call("fetch_user_hotel_bookings", {}, "status-" + str(len(messages)))
            return call("search_hotels", {"hotel_id": 6, "checkin_date": "2026-10-09", "checkout_date": "2026-10-11"}, "search-" + str(len(messages)))

        assistant_base = types.ModuleType("customer_support_chat.app.services.assistants.assistant_base")
        assistant_base.Assistant = base.Assistant
        assistant_base.CompleteOrEscalate = base.CompleteOrEscalate
        assistant_base.create_assistant_prompt = base.create_assistant_prompt
        assistant_base.llm = SimpleNamespace(bind_tools=lambda tools: RunnableLambda(hotel_response))
        tools = types.ModuleType("customer_support_chat.app.services.tools")
        for name in ("search_hotels", "fetch_user_hotel_bookings", "book_hotel", "update_hotel", "cancel_hotel"):
            setattr(tools, name, getattr(hotel_tools, name))
        tools.query_business_sql = StructuredTool.from_function(lambda query: "[]", name="query_business_sql", description="Public SQL")
        with patch.dict(sys.modules, {assistant_base.__name__: assistant_base, tools.__name__: tools}):
            hotel = self.load_module("web_hotel_assistant_under_test", "customer_support_chat/app/services/assistants/hotel_booking_assistant.py")
        self.hotel_tools = hotel_tools
        namespace = {"State": State, "Literal": Literal, "Callable": Callable,
                     "ToolMessage": ToolMessage, "END": END, "tools_condition": tools_condition,
                     "book_hotel_safe_tools": hotel.book_hotel_safe_tools}
        namespace.update({name: getattr(primary, name) for name in (
            "ToFlightBookingAssistant", "ToHotelBookingAssistant", "ToBookCarRental", "ToBookExcursion",
            "ToWooCommerceProducts", "ToWooCommerceOrders", "ToFormSubmission", "ToBlogSearch",
        )})
        for relative, names in (
            ("customer_support_chat/app/services/utils.py", {"create_entry_node", "create_tool_node_with_fallback", "handle_tool_error"}),
            ("customer_support_chat/app/graph.py", {"route_primary_assistant", "route_book_hotel", "route_hotel_tools", "should_route_to_primary"}),
        ):
            source = ast.parse((ROOT / relative).read_text())
            functions = [node for node in source.body if isinstance(node, ast.FunctionDef) and node.name in names]
            exec(compile(ast.Module(body=functions, type_ignores=[]), str(ROOT / relative), "exec"), namespace)
        builder = StateGraph(State)
        builder.add_node("primary_assistant", primary.primary_assistant)
        builder.add_node("enter_book_hotel", namespace["create_entry_node"]("Hotel Assistant", "book_hotel"))
        builder.add_node("book_hotel", hotel.hotel_booking_assistant)
        builder.add_node("book_hotel_safe_tools", namespace["create_tool_node_with_fallback"](hotel.book_hotel_safe_tools))
        builder.add_node("book_hotel_sensitive_tools", namespace["create_tool_node_with_fallback"](hotel.book_hotel_sensitive_tools))
        def choose_skill(inputs, config):
            payload = json.loads(inputs["selection_context"])
            self.selection_calls.append(payload)
            # Scripted selections isolate graph/tool/checkpoint behavior from live model accuracy.
            workflows = {
                "帮我预定这家酒店，10月9号到10月11号": "hotel-booking",
                "帮我查询一下上海云端华庭酒店的剩余房间数量": "hotel-search",
                "查询剩余房间": "hotel-search",
                "帮我查询一下我现在的酒店预定信息": "hotel-booking-status",
                "查询一下我的酒店预定信息": "hotel-booking-status",
                "查询一下我的所有酒店预定信息": "hotel-booking-status",
            }
            return {"action": "load", "skill_names": [workflows[payload["user_request"]]], "clarification": ""}
        builder.add_node("prepare_skill", create_skill_preparation_node(
            RunnableLambda(choose_skill), {"book_hotel": hotel.hotel_booking_assistant.completion_tools},
        ))
        builder.add_conditional_edges("prepare_skill", route_prepared_skill,
                                      {"book_hotel": "book_hotel", "skill_preparation_failed": END})
        builder.add_edge(START, "primary_assistant")
        builder.add_edge("enter_book_hotel", "prepare_skill")
        builder.add_conditional_edges("primary_assistant", namespace["route_primary_assistant"], {"enter_book_hotel": "enter_book_hotel", END: END})
        builder.add_conditional_edges("book_hotel", namespace["route_book_hotel"], {
            "book_hotel_safe_tools": "book_hotel_safe_tools", "book_hotel_sensitive_tools": "book_hotel_sensitive_tools", END: END,
        })
        builder.add_conditional_edges("book_hotel_safe_tools", namespace["route_hotel_tools"])
        builder.add_conditional_edges("book_hotel_sensitive_tools", namespace["route_hotel_tools"])
        self.graph = builder.compile(checkpointer=MemorySaver(), interrupt_before=["book_hotel_sensitive_tools"])
        graph = types.ModuleType("customer_support_chat.app.graph")
        graph.multi_agentic_graph = self.graph
        manager = types.ModuleType("web_app.app.core.user_data_manager")
        manager.set_pending_action = lambda session, action: self.pending.update({session: action})
        manager.get_pending_action = lambda session: self.pending.get(session)
        manager.clear_pending_action = lambda session: self.pending.pop(session, None)
        manager.clear_user_decision = lambda session: None
        manager.add_operation_log = lambda session, entry: self.logs.append(entry)
        logger = types.ModuleType("customer_support_chat.app.core.logger")
        logger.logger = MagicMock()
        with patch.dict(sys.modules, {graph.__name__: graph, manager.__name__: manager, logger.__name__: logger}):
            self.service = self.load_module("web_chat_service_under_test", "customer_support_chat/app/services/chat_service.py")

    @staticmethod
    def load_module(name, relative):
        spec = importlib.util.spec_from_file_location(name, ROOT / relative)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    def booking_count(self):
        with closing(sqlite3.connect(self.database)) as connection:
            return connection.execute("SELECT COUNT(*) FROM hotel_bookings WHERE passenger_id = 'user-a'").fetchone()[0]

    async def request_booking(self):
        response = await self.service.process_user_message(self.session, "帮我预定这家酒店，10月9号到10月11号")
        self.assertEqual(response, self.service.APPROVAL_PROMPT, self.logs[-1])
        self.assertEqual(self.booking_count(), 0)
        self.assertEqual(self.graph.get_state(self.config).next, ("book_hotel_sensitive_tools",))
        self.assertEqual(len(self.selection_calls), 1)
        return response

    async def test_approval_then_fresh_availability_and_owned_booking_query(self):
        await self.request_booking()
        responses = await asyncio.gather(*[
            self.service.process_user_decision(self.session, "approve") for _ in range(2)
        ])
        self.assertEqual(self.booking_count(), 1)
        self.assertTrue(any("Booking ID: 1" in response for response in responses))
        self.assertIn("当前没有待审批操作。", responses)
        self.assertFalse(self.pending)
        self.assertEqual(len(self.selection_calls), 1)
        snapshot = self.graph.get_state(self.config)
        self.assertFalse(snapshot.next)
        self.assertIsNone(snapshot.values.get("active_skill_assistant"))
        self.assertNotIn("book_hotel", snapshot.values.get("skill_sessions", {}))
        actual_results = [message for message in snapshot.values["messages"]
                          if isinstance(message, self.ToolMessage) and message.name == "book_hotel"]
        self.assertEqual(len(actual_results), 1)
        self.assertIn("Booking ID: 1", actual_results[0].content)
        response = await self.service.process_user_message(self.session, "帮我查询一下上海云端华庭酒店的剩余房间数量")
        row = json.loads(response)[0]
        self.assertEqual((row["room_capacity"], row["available_rooms"]), (14, 13))
        self.assertEqual(self.booking_count(), 1)
        self.assertNotIn("请确认预定", response)
        response = await self.service.process_user_message(self.session, "帮我查询一下我现在的酒店预定信息")
        reservation = json.loads(response)[0]
        self.assertEqual(reservation["booking_id"], 1)
        self.assertEqual(reservation["passenger_id"], "user-a")
        self.assertEqual(reservation["status"], "confirmed")
        self.assertEqual((reservation["checkin_date"], reservation["checkout_date"]), ("2026-10-09", "2026-10-11"))
        self.assertEqual(self.logs[-2]["type"], "tool_result")

    async def test_rejection_and_messages_while_waiting_do_not_execute_write(self):
        await self.request_booking()
        message_count = len(self.graph.get_state(self.config).values["messages"])
        response = await self.service.process_user_message(self.session, "查询剩余房间")
        self.assertEqual(response, self.service.APPROVAL_PROMPT)
        self.assertEqual(len(self.graph.get_state(self.config).values["messages"]), message_count)
        response = await self.service.process_user_decision(self.session, "reject")
        self.assertIn("No action was executed", response)
        self.assertEqual(self.booking_count(), 0)
        self.assertFalse(self.graph.get_state(self.config).next)
        self.assertFalse(self.pending)

    async def test_connection_error_is_explicit_and_does_not_fake_a_tool_result(self):
        self.fail_at_model = True
        response = await self.service.process_user_message(self.session, "帮我查询一下我现在的酒店预定信息")
        self.assertIn("模型服务连接失败", response)
        self.assertIn("未完成", response)
        self.assertEqual(self.logs[-1]["content"], "Connection error.")
        self.assertFalse(any(isinstance(message, self.ToolMessage) and message.name == "fetch_user_hotel_bookings"
                             for message in self.graph.get_state(self.config).values["messages"]))
        self.fail_at_model = False
        response = await self.service.process_user_message(self.session, "帮我查询一下我现在的酒店预定信息")
        self.assertEqual(json.loads(response), [])

    async def test_model_failure_after_write_preserves_result_without_rebooking(self):
        await self.request_booking()
        self.fail_after_write = True
        response = await self.service.process_user_decision(self.session, "approve")
        self.assertIn("Booking ID: 1", response)
        self.assertIn("模型服务连接失败", response)
        self.assertEqual(self.booking_count(), 1)
        self.assertFalse(self.pending)
        response = await self.service.process_user_decision(self.session, "approve")
        self.assertEqual(response, "当前没有待审批操作。")
        self.assertEqual(self.booking_count(), 1)
        self.fail_after_write = False
        response = await self.service.process_user_message(self.session, "查询剩余房间")
        self.assertEqual(json.loads(response)[0]["available_rooms"], 13)

    async def test_stale_pending_action_cannot_execute_after_state_is_lost(self):
        await self.request_booking()
        self.session["config"]["thread_id"] = "restarted-thread"
        response = await self.service.process_user_decision(self.session, "approve")
        self.assertIn("已失效", response)
        self.assertEqual(self.booking_count(), 0)
        self.assertFalse(self.pending)

    async def test_failed_booking_is_not_reported_as_success(self):
        await self.request_booking()
        with closing(sqlite3.connect(self.database)) as connection, connection:
            connection.execute("""INSERT INTO hotel_bookings(hotel_id, passenger_id, checkin_date, checkout_date, room_count, status)
                                  VALUES(6, 'user-b', '2026-10-09', '2026-10-11', 14, 'confirmed')""")
        response = await self.service.process_user_decision(self.session, "approve")
        self.assertIn("only 0 rooms", response)
        self.assertNotIn("successfully", response)
        self.assertEqual(self.booking_count(), 0)

    async def test_own_bookings_query_bypasses_identity_question_and_preserves_user_scope(self):
        with closing(sqlite3.connect(self.database)) as connection, connection:
            connection.executemany("""INSERT INTO hotel_bookings(hotel_id, passenger_id, checkin_date, checkout_date, room_count, status)
                                     VALUES(6, ?, '2026-10-09', '2026-10-11', 1, 'confirmed')""",
                                   [("user-a",), ("user-a",), ("user-b",)])
        self.ask_identity_at_primary = True
        for text in ("查询一下我的酒店预定信息", "查询一下我的所有酒店预定信息"):
            with self.subTest(text=text):
                log_index = len(self.logs)
                response = await self.service.process_user_message(self.session, text)
                reservations = json.loads(response)
                self.assertEqual([reservation["booking_id"] for reservation in reservations], [2, 1])
                self.assertTrue(all(reservation["passenger_id"] == "user-a" for reservation in reservations))
                self.assertNotIn("请提供", response)
                new_calls = [entry["details"]["tool_name"] for entry in self.logs[log_index:] if entry["type"] == "tool_call"]
                self.assertIn("ToHotelBookingAssistant", new_calls)
                self.assertIn("fetch_user_hotel_bookings", new_calls)
                self.assertNotIn("ToWooCommerceOrders", new_calls)
                self.assertEqual(self.booking_count(), 2)


if __name__ == "__main__":
    unittest.main()
