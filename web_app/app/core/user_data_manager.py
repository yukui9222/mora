"""Session JSON storage with multi-session support per authenticated user."""

from __future__ import annotations

import json
import os
import re
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

WEB_APP_DIR = Path(__file__).resolve().parents[2]
USER_DATA_DIR = str(WEB_APP_DIR / "user_data")

DEFAULT_SESSION_TITLE = "新对话"
_SAFE_ID_RE = re.compile(r"[^A-Za-z0-9_.-]")


def _sanitize_session_id(session_id: str) -> str:
    cleaned = _SAFE_ID_RE.sub("", str(session_id or ""))
    if not cleaned or cleaned in {".", ".."}:
        raise ValueError("Invalid session_id")
    return cleaned


def _now_iso() -> str:
    return datetime.now().isoformat()


def initialize_user_data_dir():
    """Initialize the user data directory if it doesn't exist."""
    if not os.path.exists(USER_DATA_DIR):
        os.makedirs(USER_DATA_DIR, exist_ok=True)


def get_user_data_file(session_id: str) -> str:
    """Get the file path for a specific user's data."""
    safe_id = _sanitize_session_id(session_id)
    return os.path.join(USER_DATA_DIR, f"{safe_id}.json")


def _default_session_payload(
    session_id: str,
    owner_user_id: Optional[str] = None,
    passenger_id: Optional[str] = None,
    title: str = DEFAULT_SESSION_TITLE,
) -> Dict[str, Any]:
    now = _now_iso()
    payload: Dict[str, Any] = {
        "session_id": session_id,
        "owner_user_id": owner_user_id,
        "title": title or DEFAULT_SESSION_TITLE,
        "archived": False,
        "chat_history": [],
        "pending_action": None,
        "user_decision": None,
        "operation_log": [],
        "created_at": now,
        "updated_at": now,
    }
    if owner_user_id or passenger_id:
        payload["config"] = {
            "thread_id": session_id,
            "passenger_id": passenger_id or "5102 899977",
            "user_id": owner_user_id or str(uuid.uuid4()),
        }
    return payload


def load_user_data(session_id: str) -> Dict[str, Any]:
    """Load user data from the individual JSON file."""
    initialize_user_data_dir()
    try:
        user_file = get_user_data_file(session_id)
    except ValueError:
        return {}

    if not os.path.exists(user_file):
        return {}

    try:
        with open(user_file, "r", encoding="utf-8") as f:
            return json.load(f)
    except (json.JSONDecodeError, FileNotFoundError, OSError):
        return {}


def save_user_data(session_id: str, data: Dict[str, Any]):
    """Save user data to the individual JSON file."""
    initialize_user_data_dir()
    user_file = get_user_data_file(session_id)
    data["updated_at"] = _now_iso()
    with open(user_file, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)


def get_user_session(session_id: str) -> Dict[str, Any]:
    """Get a user session by session ID, creating a new one if it doesn't exist."""
    user_data = load_user_data(session_id)

    if not user_data:
        user_data = _default_session_payload(session_id)
        save_user_data(session_id, user_data)

    return user_data


def create_user_session(
    owner_user_id: str,
    passenger_id: str,
    title: str = DEFAULT_SESSION_TITLE,
) -> Dict[str, Any]:
    """Create and persist a new conversation session for an authenticated user."""
    session_id = str(uuid.uuid4())
    payload = _default_session_payload(
        session_id=session_id,
        owner_user_id=owner_user_id,
        passenger_id=passenger_id,
        title=title,
    )
    save_user_data(session_id, payload)
    return payload


def summarize_session(session_data: Dict[str, Any]) -> Dict[str, Any]:
    history = session_data.get("chat_history") or []
    last_preview = ""
    if history:
        last_item = history[-1]
        last_preview = (
            last_item.get("ai_response") or last_item.get("user_message") or ""
        ).replace("\n", " ").strip()[:60]

    return {
        "session_id": session_data.get("session_id", ""),
        "title": session_data.get("title") or DEFAULT_SESSION_TITLE,
        "archived": bool(session_data.get("archived", False)),
        "has_pending_action": bool(session_data.get("pending_action")),
        "message_count": len(history),
        "last_preview": last_preview,
        "created_at": session_data.get("created_at") or "",
        "updated_at": session_data.get("updated_at") or session_data.get("created_at") or "",
    }


def list_user_sessions(owner_user_id: str) -> List[Dict[str, Any]]:
    """List all sessions owned by a given user, newest first."""
    initialize_user_data_dir()
    sessions: List[Dict[str, Any]] = []
    for entry in os.scandir(USER_DATA_DIR):
        if not entry.is_file() or not entry.name.endswith(".json"):
            continue
        try:
            with open(entry.path, "r", encoding="utf-8") as f:
                data = json.load(f)
        except (json.JSONDecodeError, OSError):
            continue
        if data.get("owner_user_id") != owner_user_id:
            continue
        sessions.append(summarize_session(data))

    sessions.sort(key=lambda item: item.get("updated_at") or item.get("created_at") or "", reverse=True)
    return sessions


def get_owned_session(session_id: str, owner_user_id: str) -> Optional[Dict[str, Any]]:
    data = load_user_data(session_id)
    if not data or data.get("owner_user_id") != owner_user_id:
        return None
    return data


def delete_user_session(session_id: str, owner_user_id: str) -> bool:
    data = get_owned_session(session_id, owner_user_id)
    if not data:
        return False
    try:
        os.remove(get_user_data_file(session_id))
        return True
    except OSError:
        return False


def mark_session_archived(session_id: str) -> None:
    data = load_user_data(session_id)
    if data:
        data["archived"] = True
        save_user_data(session_id, data)


def _derive_title(user_message: str) -> str:
    compact = " ".join((user_message or "").strip().split())
    if not compact:
        return DEFAULT_SESSION_TITLE
    if len(compact) <= 22:
        return compact
    return compact[:22].rstrip() + "…"


def update_user_chat_history(
    session_id: str,
    user_message: str,
    ai_response: str,
    kind: str = "chat",
    decision: Optional[str] = None,
):
    """Update the chat history for a user session."""
    user_data = load_user_data(session_id)

    if not user_data:
        user_data = _default_session_payload(session_id)

    entry: Dict[str, Any] = {
        "timestamp": _now_iso(),
        "user_message": user_message,
        "ai_response": ai_response,
        "kind": kind,
    }
    if decision:
        entry["decision"] = decision

    user_data.setdefault("chat_history", []).append(entry)

    if (
        kind == "chat"
        and (not user_data.get("title") or user_data.get("title") == DEFAULT_SESSION_TITLE)
        and not user_message.startswith("[User ")
    ):
        user_data["title"] = _derive_title(user_message)

    save_user_data(session_id, user_data)


def set_pending_action(session_id: str, action_details: Dict[str, Any]):
    """Set a pending action for a user session."""
    user_data = load_user_data(session_id)
    if not user_data:
        user_data = _default_session_payload(session_id)
    user_data["pending_action"] = action_details
    save_user_data(session_id, user_data)


def get_pending_action(session_id: str) -> Optional[Dict[str, Any]]:
    """Get the pending action for a user session."""
    session_data = get_user_session(session_id)
    return session_data.get("pending_action")


def clear_pending_action(session_id: str):
    """Clear the pending action for a user session."""
    user_data = load_user_data(session_id)
    if user_data:
        user_data["pending_action"] = None
        save_user_data(session_id, user_data)


def set_user_decision(session_id: str, decision: str):
    """Set the user decision for a pending action."""
    user_data = load_user_data(session_id)
    if not user_data:
        user_data = _default_session_payload(session_id)
    user_data["user_decision"] = decision
    save_user_data(session_id, user_data)


def get_user_decision(session_id: str) -> Optional[str]:
    """Get the user decision for a user session."""
    session_data = get_user_session(session_id)
    return session_data.get("user_decision")


def clear_user_decision(session_id: str):
    """Clear the user decision for a pending action."""
    user_data = load_user_data(session_id)
    if user_data:
        user_data["user_decision"] = None
        save_user_data(session_id, user_data)


def add_operation_log(session_id: str, log_entry: Dict[str, Any]):
    """Add an operation log entry to a user session."""
    user_data = load_user_data(session_id)
    if not user_data:
        user_data = _default_session_payload(session_id)
    if "timestamp" not in log_entry:
        log_entry["timestamp"] = _now_iso()
    user_data.setdefault("operation_log", []).append(log_entry)
    save_user_data(session_id, user_data)


def get_operation_log(session_id: str, limit: int = 50) -> List[Dict[str, Any]]:
    """Get the operation log for a user session, with optional limit."""
    session_data = get_user_session(session_id)
    log = session_data.get("operation_log", [])
    if limit > 0 and len(log) > limit:
        return log[-limit:]
    return log


def clear_operation_log(session_id: str):
    """Clear the operation log for a user session."""
    user_data = load_user_data(session_id)
    if user_data:
        user_data["operation_log"] = []
        save_user_data(session_id, user_data)
