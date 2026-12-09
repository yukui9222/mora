"""Offline integration: real LangGraph, real persistent Chroma, fake Redis I/O."""

import asyncio
import ast
import importlib
import json
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import MagicMock, patch

import chromadb
import fakeredis
from chromadb.config import Settings
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langgraph.graph import END, START, StateGraph
from langgraph.checkpoint.base import empty_checkpoint

from customer_support_chat.app.core.state import State
from customer_support_chat.app.services.memory.checkpointer import RedisCheckpointSaver
from customer_support_chat.app.services.memory.context import memory_context_message
from customer_support_chat.app.services.memory.runtime import MemoryRuntime, MemoryUpdate, retention_start
from customer_support_chat.app.services.memory.store import ChromaMemoryStore, memory_id


def settings(directory):
    return SimpleNamespace(
        CHROMA_MEMORY_PATH=directory, MEMORY_MESSAGE_THRESHOLD=15,
        MEMORY_KEEP_MESSAGES=5, MEMORY_RECALL_LIMIT=3, MEMORY_MODEL_MAX_TOKENS=2048,
    )


class OfflineEmbeddings:
    def embed_query(self, text):
        return [1.0, float("成都" in text), float("上海" in text)]

    def embed_documents(self, texts):
        return [self.embed_query(text) for text in texts]


class OfflineMemoryModel:
    def __init__(self):
        self.payloads = []
        self.fail = False
        self.facts = []

    def with_structured_output(self, schema):
        return self

    def invoke(self, messages, **kwargs):
        if self.fail:
            raise RuntimeError("model unavailable")
        payload = json.loads(messages[-1].content)
        self.payloads.append(payload)
        start = payload["retain_from"]
        prior = payload["existing_summary"]
        return MemoryUpdate(
            session_summary=prior + "成都会话归档：" + "；".join(m["content"] for m in payload["messages"]),
            compressed_summary=prior + "成都早期对话：" + "；".join(m["content"] for m in payload["messages"][:start]) if start else "",
            preferences=self.facts,
        )


class LayeredMemoryTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        asyncio.get_running_loop().set_debug(False)
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.settings = settings(directory.name)
        self.server = fakeredis.FakeServer()
        self.redis = fakeredis.FakeRedis(server=self.server)
        self.saver = RedisCheckpointSaver(self.redis)
        client = chromadb.PersistentClient(path=directory.name, settings=Settings(anonymized_telemetry=False))
        self.store = ChromaMemoryStore(self.settings, client=client, embeddings=OfflineEmbeddings())
        self.model = OfflineMemoryModel()
        self.runtime = MemoryRuntime(self.settings, self.model, self.store)
        self.config = {"configurable": {"thread_id": "thread-a", "user_id": "user-a"}}

    def graph(self, saver=None, *, tools=False):
        builder = StateGraph(State)
        recall, finalize = self.runtime.nodes()
        builder.add_node("memory_recall", recall)
        builder.add_node("memory_finalize", finalize)
        def assistant(state):
            if tools and isinstance(state["messages"][-1], HumanMessage):
                return {"messages": AIMessage(content="", tool_calls=[{"id": "call-1", "name": "book", "args": {}}])}
            return {"messages": AIMessage(content="本轮完成")}
        builder.add_node("assistant", assistant)
        builder.add_edge(START, "memory_recall")
        builder.add_edge("memory_recall", "assistant")
        if tools:
            builder.add_node("sensitive_tools", lambda state: {
                "messages": ToolMessage(content="Booking ID: 1", tool_call_id="call-1"),
            })
            builder.add_conditional_edges("assistant", lambda state: "sensitive_tools" if state["messages"][-1].tool_calls else "memory_finalize")
            builder.add_edge("sensitive_tools", "assistant")
        else:
            builder.add_edge("assistant", "memory_finalize")
        builder.add_edge("memory_finalize", END)
        return builder.compile(checkpointer=saver or self.saver, interrupt_before=["sensitive_tools"] if tools else [])

    async def test_compression_survives_new_saver_and_preserves_business_state(self):
        graph = self.graph()
        history = [HumanMessage(content=f"需求{i}", id=f"h{i}") if i % 2 == 0
                   else AIMessage(content=f"回复{i}", id=f"a{i}") for i in range(14)]
        await graph.aupdate_state(self.config, {
            "messages": history, "summary": "已知预算3000元。",
            "dialog_state": "book_hotel", "skill_sessions": {"book_hotel": {"version": "pinned"}},
        })
        await graph.ainvoke({"messages": [HumanMessage(content="继续安排成都行程")]}, self.config)
        state = (await graph.aget_state(self.config)).values
        self.assertEqual(len(state["messages"]), 5)
        self.assertIn("已知预算3000元", state["summary"])
        self.assertEqual(state["dialog_state"], ["book_hotel"])
        self.assertEqual(state["skill_sessions"], {"book_hotel": {"version": "pinned"}})
        self.assertNotIn("memory_context", [m.type for m in state["messages"]])
        second = RedisCheckpointSaver(fakeredis.FakeRedis(server=self.server))
        restored = self.graph(second)
        self.assertEqual((await restored.aget_state(self.config)).values["summary"], state["summary"])
        await restored.ainvoke({"messages": [HumanMessage(content="下一轮")]}, self.config)
        next_state = (await restored.aget_state(self.config)).values
        self.assertEqual(len(next_state["messages"]), 7)
        self.assertEqual(next_state["summary"], state["summary"])
        summaries, _ = self.store._collections()
        self.assertEqual(summaries.count(), 1)  # Same thread is updated, not appended.

    async def test_short_turn_archives_and_merges_only_evidenced_user_preferences(self):
        self.model.facts = [
            {"key": "accommodation", "value": "安静酒店", "evidence": "我喜欢安静的酒店"},
            {"key": "dietary", "value": "素食", "evidence": "不存在的用户原话"},
        ]
        graph = self.graph()
        await graph.ainvoke({"messages": [HumanMessage(content="我喜欢安静的酒店，请推荐成都住宿")]}, self.config)
        state = (await graph.aget_state(self.config)).values
        self.assertEqual(len(state["messages"]), 2)
        self.assertNotIn("summary", state)
        self.assertEqual(self.store.get_profile("user-a")["accommodation"]["value"], "安静酒店")
        self.assertNotIn("dietary", self.store.get_profile("user-a"))
        self.model.facts = []
        await graph.ainvoke({"messages": [HumanMessage(content="再推荐一家")]}, self.config)
        self.assertEqual(self.store.get_profile("user-a")["accommodation"]["value"], "安静酒店")
        count = len(self.model.payloads)
        state = (await graph.aget_state(self.config)).values
        self.assertEqual(self.runtime.finalize(state, self.config), {})
        self.assertEqual(len(self.model.payloads), count)
        summaries, _ = self.store._collections()
        archived = summaries.get(ids=[memory_id("session", "user-a", "thread-a")])["documents"][0]
        self.assertIn("再推荐一家", archived)
        self.assertIn("本轮完成", archived)

    async def test_recall_isolates_users_and_excludes_current_thread(self):
        self.store.save_session("user-a", "past-a", "成都旧旅行，酒店需求已确认")
        self.store.save_session("user-b", "past-b", "其他用户的上海旅行，不能泄漏")
        self.store.save_session("user-a", "thread-a", "当前会话不重复召回")
        update = await self.runtime.arecall({"messages": [HumanMessage(content="成都住宿")]}, self.config)
        self.assertIn("成都旧旅行", update["memory_context"])
        self.assertNotIn("其他用户", update["memory_context"])
        self.assertNotIn("不重复召回", update["memory_context"])
        empty = await self.runtime.arecall({"messages": [HumanMessage(content="上海住宿")], "memory_context": "stale"},
                                          {"configurable": {"thread_id": "new", "user_id": "nobody"}})
        self.assertEqual(empty["memory_context"], "")
        with self.assertRaisesRegex(ValueError, "different memory user"):
            self.runtime.recall({"memory_user_id": "user-b"}, self.config)

    async def test_interrupted_tools_resume_with_another_saver_without_compression(self):
        graph = self.graph(tools=True)
        await graph.ainvoke({"messages": [HumanMessage(content="预订酒店")]}, self.config)
        pending = await graph.aget_state(self.config)
        self.assertEqual(pending.next, ("sensitive_tools",))
        self.assertEqual(self.model.payloads, [])
        resumed = self.graph(RedisCheckpointSaver(fakeredis.FakeRedis(server=self.server)), tools=True)
        await resumed.ainvoke(None, self.config)
        done = await resumed.aget_state(self.config)
        self.assertFalse(done.next)
        self.assertEqual(sum(isinstance(m, ToolMessage) for m in done.values["messages"]), 1)
        self.assertEqual(len(self.model.payloads), 1)

    async def test_read_and_write_renew_whole_thread_ttl_then_expiration_loses_checkpoint(self):
        graph = self.graph()
        await graph.ainvoke({"messages": [HumanMessage(content="推荐成都酒店")]}, self.config)
        key = self.saver._key(self.config)
        self.redis.expire(key, 100)
        await graph.aget_state(self.config)
        self.assertGreater(self.redis.ttl(key), 86390)
        self.redis.pexpire(key, 1)
        await asyncio.sleep(0.02)
        self.assertIsNone(await self.saver.aget_tuple(self.config))
        self.assertEqual(self.store._collections()[0].count(), 1)

    async def test_model_or_storage_failure_never_deletes_messages(self):
        graph = self.graph()
        history = [HumanMessage(content=f"需求{i}") for i in range(15)]
        self.model.fail = True
        await graph.ainvoke({"messages": history}, self.config)
        state = (await graph.aget_state(self.config)).values
        self.assertEqual(len(state["messages"]), 16)
        self.assertNotIn("memory_last_finalized_id", state)
        self.model.fail = False
        original = self.store.save_session
        self.store.save_session = lambda *args: (_ for _ in ()).throw(RuntimeError("Chroma unavailable"))
        self.assertEqual(await self.runtime.afinalize(state, self.config), {})
        self.assertEqual(len(state["messages"]), 16)
        self.store.save_session = original

    async def test_chroma_work_runs_in_worker_thread(self):
        loop_thread = threading.get_ident()
        original = self.store.recall
        calls = []
        def recall(*args):
            calls.append(threading.get_ident())
            return original(*args)
        self.store.recall = recall
        await self.runtime.arecall({"messages": [HumanMessage(content="推荐成都酒店")]}, self.config)
        self.assertTrue(calls)
        self.assertNotEqual(calls[0], loop_thread)

    def test_persistent_store_can_be_reopened_and_preferences_can_change(self):
        self.store.save_session("user-a", "old-trip", "成都旅行摘要")
        self.store.merge_profile("user-a", [{"key": "accommodation", "value": "安静",
                                              "evidence": "喜欢安静"}])
        reopened = ChromaMemoryStore(self.settings, embeddings=OfflineEmbeddings())
        self.assertEqual(reopened.get_profile("user-a")["accommodation"]["value"], "安静")
        reopened.merge_profile("user-a", [{"key": "accommodation", "value": "交通方便",
                                           "evidence": "现在更喜欢交通方便"}])
        self.assertEqual(self.store.get_profile("user-a")["accommodation"]["value"], "交通方便")
        histories, _ = reopened.recall("user-a", "new-trip", "成都", 3)
        self.assertEqual(histories, ["成都旅行摘要"])

    def test_web_user_id_persists_and_can_span_different_threads(self):
        path = Path(__file__).resolve().parents[1] / "web_app/app/main.py"
        function = next(node for node in ast.parse(path.read_text()).body
                        if isinstance(node, ast.FunctionDef) and node.name == "get_session_data")
        sessions = {}
        def get_session(session_id):
            return sessions.setdefault(session_id, {"config": {"thread_id": session_id, "passenger_id": "demo"}})
        import uuid
        namespace = {"uuid": uuid, "Request": object, "get_user_session": get_session,
                     "save_user_data": MagicMock()}
        exec(compile(ast.Module(body=[function], type_ignores=[]), str(path), "exec"), namespace)
        first = namespace["get_session_data"](SimpleNamespace(cookies={"session_id": "first"}))
        again = namespace["get_session_data"](SimpleNamespace(cookies={"session_id": "first"}))
        self.assertEqual(first["config"]["user_id"], again["config"]["user_id"])
        next_thread = namespace["get_session_data"](SimpleNamespace(cookies={
            "session_id": "second", "memory_user_id": first["config"]["user_id"],
        }))
        stranger = namespace["get_session_data"](SimpleNamespace(cookies={"session_id": "stranger"}))
        self.assertEqual(first["config"]["user_id"], next_thread["config"]["user_id"])
        self.assertNotEqual(first["config"]["thread_id"], next_thread["config"]["thread_id"])
        self.assertNotEqual(first["config"]["user_id"], stranger["config"]["user_id"])
        self.assertEqual(first["config"]["passenger_id"], "demo")

    async def test_explicit_archive_retries_failure_but_never_resolves_pending_approval(self):
        path = Path(__file__).resolve().parents[1] / "customer_support_chat/app/services/chat_service.py"
        spec = importlib.util.spec_from_file_location("memory_archive_service_under_test", path)
        service = importlib.util.module_from_spec(spec)
        module = ModuleType("customer_support_chat.app.graph")
        module.memory_runtime = self.runtime
        module.multi_agentic_graph = self.graph()
        session = {"session_id": "session-a", "config": self.config["configurable"]}
        with patch.dict(sys.modules, {module.__name__: module}):
            spec.loader.exec_module(service)
            self.model.fail = True
            await module.multi_agentic_graph.ainvoke({"messages": [HumanMessage(content="成都住宿")]}, self.config)
            self.model.fail = False
            self.assertTrue(await service.archive_session(session))
            self.assertEqual(self.store._collections()[0].count(), 1)
            calls = len(self.model.payloads)
            self.assertTrue(await service.archive_session(session))
            self.assertEqual(len(self.model.payloads), calls)
            pending_graph = self.graph(tools=True)
            service.multi_agentic_graph = pending_graph
            pending_config = {"configurable": {"thread_id": "approval-thread", "user_id": "user-a"}}
            await pending_graph.ainvoke({"messages": [HumanMessage(content="预订酒店")]}, pending_config)
            pending_session = {"session_id": "pending", "config": pending_config["configurable"]}
            self.assertFalse(await service.archive_session(pending_session))
            self.assertEqual((await pending_graph.aget_state(pending_config)).next, ("sensitive_tools",))

    def test_production_graph_all_assistant_endings_archive(self):
        # Execute the shipped graph declarations and routers with offline
        # assistants. This checks actual wiring without initializing business
        # clients or calling the live guardrail/model APIs.
        path = Path(__file__).resolve().parents[1] / "customer_support_chat/app/graph.py"
        source = ast.parse(path.read_text())
        namespace = {}
        for node in source.body:
            if not isinstance(node, ast.ImportFrom):
                continue
            if node.module.startswith(("typing", "langgraph", "langchain_core")) or node.module.endswith("core.state"):
                module = importlib.import_module(node.module)
                for alias in node.names:
                    namespace[alias.asname or alias.name] = getattr(module, alias.name)
            else:
                for alias in node.names:
                    namespace[alias.asname or alias.name] = type(alias.name, (), {})
        names = ["primary_assistant", "update_flight", "book_car_rental", "book_hotel", "book_excursion",
                 "woocommerce", "form_submission", "blog_search"]
        assistant_aliases = ["primary_assistant", "flight_booking_assistant", "car_rental_assistant",
                             "hotel_booking_assistant", "excursion_assistant", "woocommerce_assistant",
                             "form_submission_assistant", "blog_search_assistant"]
        for alias in assistant_aliases:
            namespace[alias] = lambda state, config: {"messages": AIMessage(content="离线最终回复")}
        for key in list(namespace):
            if key.endswith("_tools"):
                namespace[key] = []
        namespace.update({
            "get_settings": lambda: self.settings,
            "MemoryRuntime": lambda *args: self.runtime,
            "create_checkpointer": lambda _: self.saver,
            "llm": self.model, "logger": MagicMock(),
            "jailbreak_guardrail_agent": SimpleNamespace(invoke=lambda _: SimpleNamespace(is_safe=True)),
            "relevance_guardrail_agent": SimpleNamespace(invoke=lambda _: SimpleNamespace(is_relevant=True)),
            "create_entry_node": lambda *args: lambda state: {},
            "create_tool_node_with_fallback": lambda *args: lambda state: {},
            "create_skill_selector": lambda _: None,
            "create_skill_preparation_node": lambda *args: lambda state: {
                "active_skill_assistant": state["skill_delegation"]["assistant"],
                "skill_preparation_error": None,
                "skill_sessions": {state["skill_delegation"]["assistant"]: {"skills": [{"name": "offline"}]}},
            },
            "route_prepared_skill": lambda state: state["active_skill_assistant"],
        })
        body = [node for node in source.body if not isinstance(node, (ast.Import, ast.ImportFrom))]
        exec(compile(ast.Module(body=body, type_ignores=[]), str(path), "exec"), namespace)
        graph = namespace["multi_agentic_graph"]
        entry_nodes = dict(zip(names[1:], ["enter_update_flight", "enter_book_car_rental", "enter_book_hotel",
                                         "enter_book_excursion", "enter_woocommerce", "enter_form_submission", "enter_blog_search"]))
        for name in names:
            with self.subTest(assistant=name):
                config = {"configurable": {"thread_id": name, "user_id": "user-a"}}
                if name == "primary_assistant":
                    graph.invoke({"messages": [HumanMessage(content="需求")]}, config)
                else:
                    graph.update_state(config, {"messages": [HumanMessage(content="需求")],
                                                "skill_delegation": {"assistant": name}}, as_node=entry_nodes[name])
                    graph.invoke(None, config)
                snapshot = graph.get_state(config)
                self.assertFalse(snapshot.next)
                self.assertEqual(snapshot.values["memory_last_finalized_id"], snapshot.values["messages"][-1].id)
        self.assertEqual(self.store._collections()[0].count(), len(names))

    def test_tool_pairing_moves_boundary_and_pending_calls_are_not_compressed(self):
        messages = [HumanMessage(content="需求", id="u"),
                    AIMessage(content="", id="c", tool_calls=[{"id": "one", "name": "lookup", "args": {}}]),
                    AIMessage(content="补充", id="a"),
                    ToolMessage(content="result", id="t", tool_call_id="one"),
                    AIMessage(content="完成", id="done")]
        self.assertEqual(retention_start(messages, 2), 1)
        pending = {"messages": messages[:-2] + [AIMessage(content="等待确认", id="pending")]}
        self.assertEqual(self.runtime.finalize(pending, self.config), {})

    def test_prompt_memory_is_ephemeral_and_warns_against_stale_tool_facts(self):
        state = {"messages": [HumanMessage(content="需求")], "summary": "当前预算3000", "memory_context": "历史偏好"}
        message = memory_context_message(state)
        self.assertIn("当前预算3000", message.content)
        self.assertIn("历史偏好", message.content)
        self.assertIn("checked again", message.content)
        self.assertEqual(len(state["messages"]), 1)

    def test_checkpoint_listing_and_write_idempotency(self):
        graph = self.graph()
        # Sync invocation also works for CLI, including sync memory nodes.
        graph.invoke({"messages": [HumanMessage(content="成都酒店")]}, self.config)
        checkpoints = list(self.saver.list(self.config))
        self.assertGreater(len(checkpoints), 1)
        current = checkpoints[0].config
        self.saver.put_writes(current, [("example", "first")], "task")
        self.saver.put_writes(current, [("example", "second")], "task")
        writes = self.saver.get_tuple(current).pending_writes
        self.assertIn(("task", "example", "first"), writes)
        self.assertNotIn(("task", "example", "second"), writes)
        older = list(self.saver.list(self.config, before=current, limit=1))
        self.assertEqual(len(older), 1)
        self.assertLess(older[0].config["configurable"]["checkpoint_id"], current["configurable"]["checkpoint_id"])

    def test_checkpoint_history_is_bounded_and_old_pending_writes_are_pruned(self):
        saver = RedisCheckpointSaver(self.redis, history_limit=2)
        config = self.config
        for index in range(5):
            checkpoint = empty_checkpoint()
            checkpoint["id"] = f"checkpoint-{index:04}"
            config = saver.put(config, checkpoint, {"source": "loop", "step": index}, {})
            saver.put_writes(config, [("messages", [AIMessage(content=f"reply-{index}")])], "task")
        retained = list(saver.list(self.config))
        self.assertEqual(len(retained), 2)
        self.assertEqual(retained[0].config["configurable"]["checkpoint_id"], "checkpoint-0004")
        self.assertEqual(retained[1].config["configurable"]["checkpoint_id"], "checkpoint-0003")
        self.assertEqual(len(self.redis.hkeys(saver._key(config))), 4)


if __name__ == "__main__":
    unittest.main()
