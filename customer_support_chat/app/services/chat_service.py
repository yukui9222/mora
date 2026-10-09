"""Run web conversations and resume approved LangGraph tool operations."""

import asyncio
import os
import sys
from typing import Any, Dict
from weakref import WeakValueDictionary

from langchain_core.messages import AIMessage, ToolMessage
from openai import APIConnectionError, APITimeoutError

from customer_support_chat.app.core.logger import logger
from customer_support_chat.app.graph import multi_agentic_graph

try:
    project_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
    if project_root not in sys.path:
        sys.path.append(project_root)
    from web_app.app.core.user_data_manager import (
        add_operation_log, clear_pending_action, clear_user_decision,
        get_pending_action, set_pending_action,
    )
    WEB_APP_AVAILABLE = True
except ImportError as error:
    logger.warning("Web approval interface unavailable: %s", error)
    WEB_APP_AVAILABLE = False


SENSITIVE_NODES = {
    "update_flight_sensitive_tools", "book_car_rental_sensitive_tools",
    "book_hotel_sensitive_tools", "book_excursion_sensitive_tools",
}
APPROVAL_PROMPT = "请在审批弹窗中确认或拒绝待执行操作；确认前不会执行。"
_session_locks = WeakValueDictionary()


def _session_lock(session_data):
    key = session_data.get("config", {}).get("thread_id") or session_data["session_id"]
    lock = _session_locks.get(key)
    if lock is None:
        lock = asyncio.Lock()
        _session_locks[key] = lock
    return lock


def _has_tool_calls(message: Any) -> bool:
    return bool(getattr(message, "tool_calls", None))


def _is_visible_ai_response(message: Any) -> bool:
    content = getattr(message, "content", None)
    return (
        isinstance(message, AIMessage)
        and isinstance(content, str)
        and bool(content.strip())
        and not _has_tool_calls(message)
    )


def _message_identity(message: Any) -> Any:
    return getattr(message, "id", None) or id(message)


def _log(session_data, entry):
    if WEB_APP_AVAILABLE:
        add_operation_log(session_data["session_id"], entry)


def _error_response(error):
    if isinstance(error, APITimeoutError):
        return "模型服务请求超时，本次处理未完成，请稍后重试。"
    if isinstance(error, APIConnectionError):
        return "模型服务连接失败，本次处理未完成，请稍后重试。"
    return "处理请求时发生错误，本次处理未完成，请稍后重试。"


def _pending_from_snapshot(snapshot):
    if len(snapshot.next) != 1 or snapshot.next[0] not in SENSITIVE_NODES:
        return None
    messages = snapshot.values.get("messages", [])
    calls = getattr(messages[-1], "tool_calls", None) if messages else None
    if not calls:
        return None
    return {
        "node": snapshot.next[0],
        "tool_calls": [{"id": call["id"], "name": call["name"], "args": call["args"]} for call in calls],
        "timestamp": asyncio.get_running_loop().time(),
    }


async def _store_pending(session_data, config):
    pending = _pending_from_snapshot(await multi_agentic_graph.aget_state(config))
    if pending and WEB_APP_AVAILABLE:
        set_pending_action(session_data["session_id"], pending)
        _log(session_data, {
            "type": "system_message", "title": "HITL Interrupt",
            "content": "Sensitive action requires user approval",
            "details": {"tool_calls": pending["tool_calls"]},
        })
    return pending


async def _stream_graph(session_data, graph_input, config):
    initial_snapshot = await multi_agentic_graph.aget_state(config)
    initial_messages = initial_snapshot.values.get("messages", []) if initial_snapshot.values else []
    printed_message_ids = {_message_identity(message) for message in initial_messages}
    latest_response = None
    # Async execution also supports the async travel write tools during approval.
    async for event in multi_agentic_graph.astream(graph_input, config, stream_mode="values"):
        for message in event.get("messages", []):
            identifier = _message_identity(message)
            if identifier in printed_message_ids:
                continue
            printed_message_ids.add(identifier)
            if _has_tool_calls(message):
                for call in message.tool_calls:
                    _log(session_data, {
                        "type": "tool_call", "title": f"{call['name']} call",
                        "content": "\n".join(f"{key}: {value}" for key, value in call["args"].items()),
                        "details": {"tool_name": call["name"], "tool_call_id": call["id"], "parameters": call["args"]},
                    })
            elif isinstance(message, ToolMessage):
                _log(session_data, {
                    "type": "tool_result", "title": f"{message.name or 'Tool'} Result",
                    "content": message.content, "details": {"tool_call_id": message.tool_call_id},
                })
            elif _is_visible_ai_response(message):
                latest_response = message.content
                _log(session_data, {"type": "ai_response", "title": "AI Response", "content": message.content})
    return latest_response


async def _write_results(config, calls):
    identifiers = {call["id"] for call in calls}
    snapshot = await multi_agentic_graph.aget_state(config)
    return [message.content for message in snapshot.values.get("messages", [])
            if isinstance(message, ToolMessage) and message.tool_call_id in identifiers]


async def _reject_snapshot(config, pending):
    # Mark the sensitive node resolved without executing its tools. The existing
    # edges then return to the specialist with real rejection ToolMessages.
    await multi_agentic_graph.aupdate_state(config, {"messages": [
        ToolMessage(name=call["name"], tool_call_id=call["id"],
                    content="User rejected this operation. No action was executed. Do not retry it without a new explicit request.")
        for call in pending["tool_calls"]
    ]}, as_node=pending["node"])


async def process_user_message(session_data: Dict[str, Any], user_message: str) -> str:
    config = {"configurable": session_data.get("config", {})}
    async with _session_lock(session_data):
        try:
            # Do not append a new user turn between a tool call and its result.
            if await _store_pending(session_data, config):
                return APPROVAL_PROMPT
            if WEB_APP_AVAILABLE and get_pending_action(session_data["session_id"]):
                # The checkpoint may have expired while the UI kept an approval.
                clear_pending_action(session_data["session_id"])
                clear_user_decision(session_data["session_id"])
            _log(session_data, {"type": "user_input", "title": "User Message", "content": user_message})
            response = await _stream_graph(session_data, {"messages": [("user", user_message)]}, config)
            pending = await _store_pending(session_data, config)
            if pending:
                if WEB_APP_AVAILABLE:
                    return APPROVAL_PROMPT
                await _reject_snapshot(config, pending)
                await _stream_graph(session_data, None, config)
                return "当前环境不支持审批，待确认操作未执行。"
            return response or "未取得查询结果，请补充信息后重试。"
        except Exception as error:
            logger.exception("Failed to process user message")
            _log(session_data, {"type": "error", "title": "Processing Error", "content": str(error)})
            return _error_response(error)


async def archive_session(session_data: Dict[str, Any]) -> bool:
    """Explicit close hook; incomplete tool/approval runs must remain resumable."""
    from customer_support_chat.app.graph import memory_runtime

    config = {"configurable": session_data.get("config", {})}
    async with _session_lock(session_data):
        snapshot = await multi_agentic_graph.aget_state(config)
        if snapshot.next:
            return False
        messages = snapshot.values.get("messages", [])
        if not messages:
            return True
        if snapshot.values.get("memory_last_finalized_id") == messages[-1].id:
            return True  # Already archived by the normal round-finalize node.
        updates = await memory_runtime.afinalize(snapshot.values, config)
        if not updates:
            return False
        await multi_agentic_graph.aupdate_state(config, updates, as_node="memory_finalize")
        return True


async def process_user_decision(session_data: Dict[str, Any], decision: str) -> str:
    if not WEB_APP_AVAILABLE:
        return "当前环境不支持审批。"
    if decision.lower() not in {"approve", "reject"}:
        return "无效的审批决定，请选择确认或拒绝。"
    config = {"configurable": session_data.get("config", {})}
    async with _session_lock(session_data):
        pending = get_pending_action(session_data["session_id"])
        if not pending:
            return "当前没有待审批操作。"
        calls = pending.get("tool_calls", [])
        try:
            current = _pending_from_snapshot(await multi_agentic_graph.aget_state(config))
            if not current or current["tool_calls"] != calls:
                clear_pending_action(session_data["session_id"])
                clear_user_decision(session_data["session_id"])
                return "待审批操作已失效，请重新发起请求。"
            _log(session_data, {"type": "user_input", "title": "User Decision", "content": f"User {decision.lower()}d the action"})
            clear_pending_action(session_data["session_id"])
            clear_user_decision(session_data["session_id"])
            if decision.lower() == "reject":
                await _reject_snapshot(config, current)
            # Approval resumes the original tool node exactly once. ToolNode
            # records results and passes RunnableConfig, including user identity.
            response = await _stream_graph(session_data, None, config)
            results = await _write_results(config, calls)
            if await _store_pending(session_data, config):
                return "\n".join([*(str(result) for result in results), APPROVAL_PROMPT])
            return response or "\n".join(str(result) for result in results) or "审批已处理，但未取得执行结果。"
        except Exception as error:
            logger.exception("Failed to process approval decision")
            _log(session_data, {"type": "error", "title": "Decision Processing Error", "content": str(error)})
            results = await _write_results(config, calls)
            if results:
                # A later model failure must not hide committed writes or make
                # the user approve and execute the same operation a second time.
                return "\n".join([*(str(result) for result in results), _error_response(error)])
            await _store_pending(session_data, config)
            return _error_response(error)
