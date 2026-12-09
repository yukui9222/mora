"""FastAPI web backend for MORA Travel Assistant."""

from __future__ import annotations

import os
import sqlite3
import sys
import uuid
from contextlib import closing
from pathlib import Path
from typing import Any, Dict, List, Optional

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel

WEB_APP_DIR = Path(__file__).resolve().parents[1]
PROJECT_ROOT = WEB_APP_DIR.parent
FRONTEND_DIST_DIR = PROJECT_ROOT / "frontend" / "dist"

if str(PROJECT_ROOT) not in sys.path:
    sys.path.append(str(PROJECT_ROOT))

# Load environment variables from project root and local dir
load_dotenv(PROJECT_ROOT / ".env")
load_dotenv()

from .core.auth import (
    AUTH_COOKIE_NAME,
    AUTH_TOKEN_MAX_AGE,
    authenticate_demo_user,
    authenticate_user,
    create_auth_token,
    get_user_by_id,
    init_auth_db,
    list_demo_accounts,
    register_user,
    verify_auth_token,
)
from .core.trip_service import get_passenger_trips, resolve_travel_db_path
from .core.user_data_manager import (
    clear_pending_action,
    clear_user_decision,
    create_user_session,
    delete_user_session,
    get_operation_log,
    get_owned_session,
    get_pending_action,
    get_user_session,
    list_user_sessions,
    mark_session_archived,
    save_user_data,
    summarize_session,
    update_user_chat_history,
)

init_auth_db()

app = FastAPI(title="MORA 智能旅行助手")

static_dir = Path(__file__).resolve().parent / "static"
static_dir.mkdir(parents=True, exist_ok=True)
app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")

if (FRONTEND_DIST_DIR / "assets").exists():
    app.mount(
        "/assets",
        StaticFiles(directory=str(FRONTEND_DIST_DIR / "assets")),
        name="frontend-assets",
    )

templates = Jinja2Templates(directory=str(Path(__file__).resolve().parent / "templates"))


# --- Lazy loader for LangGraph chat_service ---

def _get_chat_service():
    from customer_support_chat.app.services import chat_service
    return chat_service


# --- Pydantic Schemas ---

class ChatMessage(BaseModel):
    message: str


class ApprovalDecision(BaseModel):
    decision: str


class LoginRequest(BaseModel):
    email: str
    password: str


class DemoLoginRequest(BaseModel):
    user_id: str


class RegisterRequest(BaseModel):
    email: str
    display_name: str
    password: str
    passenger_id: Optional[str] = None


class CreateSessionRequest(BaseModel):
    title: Optional[str] = None


# --- User-friendly formatting for HITL Pending Actions ---

TOOL_META: Dict[str, Dict[str, str]] = {
    "book_hotel": {
        "title": "确认酒店预订",
        "subtitle": "确认后将为您锁定房源并生成正式入住订单",
        "category": "酒店预订",
        "kind": "hotel",
        "tone": "confirm",
        "confirm_label": "确认预订",
        "cancel_label": "取消",
    },
    "update_hotel": {
        "title": "确认修改酒店订单",
        "subtitle": "确认后将按新方案更新您的入住安排",
        "category": "酒店变更",
        "kind": "hotel",
        "tone": "confirm",
        "confirm_label": "确认修改",
        "cancel_label": "暂不修改",
    },
    "cancel_hotel": {
        "title": "确认取消酒店预订",
        "subtitle": "取消后将释放当前房源，订单状态变更为已取消",
        "category": "酒店退订",
        "kind": "hotel",
        "tone": "danger",
        "confirm_label": "确认退订",
        "cancel_label": "保留预订",
    },
    "book_flight": {
        "title": "确认机票预订",
        "subtitle": "确认后将为您出票分配座位并写入「我的行程」",
        "category": "机票预订",
        "kind": "flight",
        "tone": "confirm",
        "confirm_label": "确认购票",
        "cancel_label": "取消",
    },
    "update_ticket_to_new_flight": {
        "title": "确认航班改签",
        "subtitle": "确认后您的机票将变更至以下目标航班",
        "category": "航班改签",
        "kind": "flight",
        "tone": "confirm",
        "confirm_label": "确认改签",
        "cancel_label": "取消",
    },
    "cancel_ticket": {
        "title": "确认机票退票",
        "subtitle": "退票后原机票将失效，请仔细核对航程信息",
        "category": "机票退订",
        "kind": "flight",
        "tone": "danger",
        "confirm_label": "确认退票",
        "cancel_label": "保留机票",
    },
    "book_car_rental": {
        "title": "确认租车预订",
        "subtitle": "确认后将为您锁定所选租车服务",
        "category": "租车预订",
        "kind": "car",
        "tone": "confirm",
        "confirm_label": "确认预订",
        "cancel_label": "取消",
    },
    "update_car_rental": {
        "title": "确认修改租车订单",
        "subtitle": "确认后将更新您的取还车时间安排",
        "category": "租车变更",
        "kind": "car",
        "tone": "confirm",
        "confirm_label": "确认修改",
        "cancel_label": "暂不修改",
    },
    "cancel_car_rental": {
        "title": "确认取消租车预订",
        "subtitle": "取消后将释放该车辆预订",
        "category": "租车退订",
        "kind": "car",
        "tone": "danger",
        "confirm_label": "确认取消",
        "cancel_label": "保留预订",
    },
    "book_excursion": {
        "title": "确认加入行程活动",
        "subtitle": "确认后将把该景点行程加入您的旅行清单",
        "category": "景点行程",
        "kind": "excursion",
        "tone": "confirm",
        "confirm_label": "确认预订",
        "cancel_label": "取消",
    },
    "update_excursion": {
        "title": "确认修改行程活动",
        "subtitle": "确认后将更新您的游玩备注与安排",
        "category": "行程变更",
        "kind": "excursion",
        "tone": "confirm",
        "confirm_label": "确认修改",
        "cancel_label": "暂不修改",
    },
    "cancel_excursion": {
        "title": "确认移除行程活动",
        "subtitle": "取消后该活动将从您的行程清单中移除",
        "category": "行程退订",
        "kind": "excursion",
        "tone": "danger",
        "confirm_label": "确认移除",
        "cancel_label": "保留行程",
    },
}

FIELD_LABELS: Dict[str, str] = {
    "hotel_id": "酒店",
    "booking_id": "订单编号",
    "checkin_date": "入住日期",
    "checkout_date": "退房日期",
    "room_count": "预订间数",
    "ticket_no": "机票号",
    "flight_id": "航班",
    "fare_conditions": "舱位",
    "new_flight_id": "目标航班",
    "rental_id": "租车服务",
    "recommendation_id": "景点活动",
    "start_date": "开始日期",
    "end_date": "结束日期",
    "details": "备注说明",
}


def _lookup_entity_display(key: str, value: Any) -> Optional[str]:
    db_path = resolve_travel_db_path()
    if not db_path.exists():
        return None
    try:
        with closing(sqlite3.connect(db_path)) as conn:
            if key == "hotel_id":
                row = conn.execute(
                    "SELECT name, location FROM hotels WHERE id = ?", (value,)
                ).fetchone()
                if row:
                    return f"{row[0]}（{row[1]}）"
            elif key in {"new_flight_id", "flight_id"}:
                row = conn.execute(
                    "SELECT flight_no, departure_airport, arrival_airport, scheduled_departure FROM flights WHERE flight_id = ?",
                    (value,),
                ).fetchone()
                if row:
                    return f"{row[0]} · {row[1]} → {row[2]}（{str(row[3])[:16]}）"
            elif key == "rental_id":
                row = conn.execute(
                    "SELECT name, location FROM car_rentals WHERE id = ?", (value,)
                ).fetchone()
                if row:
                    return f"{row[0]}（{row[1]}）"
            elif key == "recommendation_id":
                row = conn.execute(
                    "SELECT name, location FROM trip_recommendations WHERE id = ?",
                    (value,),
                ).fetchone()
                if row:
                    return f"{row[0]}（{row[1]}）"
    except sqlite3.Error:
        return None
    return None


def _build_structured_summary(kind: str, args: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    from .core.trip_service import (
        FARE_CLASS_LABELS,
        PRICE_TIER_LABELS,
        _airport_meta,
        _duration_label,
        _nights_count,
    )

    db_path = resolve_travel_db_path()
    if not db_path.exists():
        return None
    try:
        with closing(sqlite3.connect(db_path)) as conn:
            conn.row_factory = sqlite3.Row
            if kind == "hotel":
                hotel_name = ""
                location = ""
                tier_label = ""
                checkin = args.get("checkin_date")
                checkout = args.get("checkout_date")
                room_count = args.get("room_count")
                booking_id = args.get("booking_id")

                if args.get("hotel_id") is not None:
                    row = conn.execute(
                        "SELECT name, location, price_tier FROM hotels WHERE id = ?",
                        (args["hotel_id"],),
                    ).fetchone()
                    if row:
                        hotel_name = row["name"]
                        location = row["location"]
                        tier_label = PRICE_TIER_LABELS.get(row["price_tier"], row["price_tier"])
                elif booking_id is not None:
                    row = conn.execute(
                        """
                        SELECT h.name, h.location, h.price_tier,
                               hb.checkin_date, hb.checkout_date, hb.room_count
                        FROM hotel_bookings hb
                        JOIN hotels h ON hb.hotel_id = h.id
                        WHERE hb.booking_id = ?
                        """,
                        (booking_id,),
                    ).fetchone()
                    if row:
                        hotel_name = row["name"]
                        location = row["location"]
                        tier_label = PRICE_TIER_LABELS.get(row["price_tier"], row["price_tier"])
                        checkin = checkin or row["checkin_date"]
                        checkout = checkout or row["checkout_date"]
                        room_count = room_count or row["room_count"]

                if hotel_name:
                    return {
                        "name": hotel_name,
                        "location": location,
                        "price_tier_label": tier_label,
                        "checkin_date": checkin or "",
                        "checkout_date": checkout or "",
                        "nights": _nights_count(checkin, checkout) if checkin and checkout else None,
                        "room_count": int(room_count) if room_count else 1,
                        "booking_id": booking_id,
                    }

            elif kind == "flight":
                row = None
                target_flight_id = args.get("new_flight_id")
                if target_flight_id is None:
                    target_flight_id = args.get("flight_id")
                if target_flight_id is not None:
                    row = conn.execute(
                        """
                        SELECT flight_no, departure_airport, arrival_airport,
                               scheduled_departure, scheduled_arrival, aircraft_code
                        FROM flights WHERE flight_id = ?
                        """,
                        (target_flight_id,),
                    ).fetchone()
                elif args.get("ticket_no"):
                    row = conn.execute(
                        """
                        SELECT f.flight_no, f.departure_airport, f.arrival_airport,
                               f.scheduled_departure, f.scheduled_arrival, f.aircraft_code
                        FROM ticket_flights tf
                        JOIN flights f ON tf.flight_id = f.flight_id
                        WHERE tf.ticket_no = ?
                        LIMIT 1
                        """,
                        (args["ticket_no"],),
                    ).fetchone()
                if row:
                    raw_fare = args.get("fare_conditions")
                    fare_map = {
                        "economy": "Economy",
                        "经济舱": "Economy",
                        "comfort": "Comfort",
                        "超级经济舱": "Comfort",
                        "business": "Business",
                        "商务舱": "Business",
                        "first": "First",
                        "头等舱": "First",
                    }
                    canonical_fare = fare_map.get(str(raw_fare or "").strip().lower(), str(raw_fare or "Economy"))
                    fare_label = FARE_CLASS_LABELS.get(canonical_fare, canonical_fare) if (raw_fare or args.get("flight_id") is not None) else ""
                    return {
                        "ticket_no": args.get("ticket_no") or "",
                        "flight_no": row["flight_no"],
                        "aircraft_code": row["aircraft_code"] or "",
                        "fare_label": fare_label,
                        "departure": _airport_meta(row["departure_airport"]),
                        "arrival": _airport_meta(row["arrival_airport"]),
                        "scheduled_departure": row["scheduled_departure"],
                        "scheduled_arrival": row["scheduled_arrival"],
                        "duration_label": _duration_label(
                            row["scheduled_departure"], row["scheduled_arrival"]
                        ),
                    }

            elif kind == "car" and args.get("rental_id") is not None:
                row = conn.execute(
                    "SELECT name, location, price_tier, start_date, end_date FROM car_rentals WHERE id = ?",
                    (args["rental_id"],),
                ).fetchone()
                if row:
                    return {
                        "name": row["name"],
                        "location": row["location"],
                        "price_tier_label": PRICE_TIER_LABELS.get(row["price_tier"], row["price_tier"]),
                        "start_date": args.get("start_date") or row["start_date"] or "",
                        "end_date": args.get("end_date") or row["end_date"] or "",
                    }

            elif kind == "excursion" and args.get("recommendation_id") is not None:
                row = conn.execute(
                    "SELECT name, location, keywords, details FROM trip_recommendations WHERE id = ?",
                    (args["recommendation_id"],),
                ).fetchone()
                if row:
                    return {
                        "name": row["name"],
                        "location": row["location"],
                        "details": args.get("details") or row["details"] or "",
                    }
    except sqlite3.Error:
        return None
    return None


def enrich_pending_action(pending_action: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    if not pending_action:
        return None
    items: List[Dict[str, Any]] = []
    for call in pending_action.get("tool_calls", []):
        tool_name = call.get("name", "")
        args = call.get("args") or {}
        meta = TOOL_META.get(
            tool_name,
            {
                "title": "确认旅行服务变更",
                "subtitle": "此操作将变更您的行程订单，请核对信息后确认",
                "category": "行程操作",
                "kind": "generic",
                "tone": "confirm",
                "confirm_label": "确认执行",
                "cancel_label": "取消",
            },
        )
        fields: List[Dict[str, str]] = []
        for k, v in args.items():
            if v is None or v == "":
                continue
            label = FIELD_LABELS.get(k, k)
            looked_up = _lookup_entity_display(k, v)
            display_val = looked_up if looked_up else (
                f"{v} 间" if k == "room_count" else str(v)
            )
            fields.append({"label": label, "value": display_val})
        items.append(
            {
                "id": call.get("id", ""),
                "title": meta["title"],
                "subtitle": meta["subtitle"],
                "category": meta["category"],
                "kind": meta["kind"],
                "tone": meta["tone"],
                "confirm_label": meta["confirm_label"],
                "cancel_label": meta["cancel_label"],
                "summary": _build_structured_summary(meta["kind"], args),
                "fields": fields,
            }
        )
    return {
        "node": pending_action.get("node"),
        "timestamp": pending_action.get("timestamp"),
        "items": items,
    }


def _set_auth_cookie(response: Response, user_id: str) -> None:
    token = create_auth_token(user_id)
    response.set_cookie(
        key=AUTH_COOKIE_NAME,
        value=token,
        httponly=True,
        samesite="lax",
        max_age=AUTH_TOKEN_MAX_AGE,
        path="/",
    )


def get_optional_user(request: Request) -> Optional[Dict[str, Any]]:
    token = request.cookies.get(AUTH_COOKIE_NAME)
    user_id = verify_auth_token(token)
    if not user_id:
        return None
    return get_user_by_id(user_id)


def require_user(request: Request) -> Dict[str, Any]:
    user = get_optional_user(request)
    if not user:
        raise HTTPException(status_code=401, detail="请先登录后再继续操作。")
    return user


def _build_session_context(session_record: Dict[str, Any], user: Dict[str, Any]) -> Dict[str, Any]:
    config = session_record.get("config") or {}
    config["thread_id"] = session_record["session_id"]
    config["passenger_id"] = user["passenger_id"]
    config["user_id"] = user["user_id"]
    session_record["config"] = config
    session_record["owner_user_id"] = user["user_id"]
    save_user_data(session_record["session_id"], session_record)
    return {
        "session_id": session_record["session_id"],
        "config": config,
        "user_data": session_record,
    }


def _serialize_session_detail(session_record: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "session": summarize_session(session_record),
        "messages": session_record.get("chat_history") or [],
        "pending_action": enrich_pending_action(session_record.get("pending_action")),
    }


# --- Authentication API ---

@app.get("/api/auth/demo-accounts")
async def api_demo_accounts():
    return {"accounts": list_demo_accounts()}


@app.get("/api/auth/me")
async def api_auth_me(user: Optional[Dict[str, Any]] = Depends(get_optional_user)):
    return {"authenticated": user is not None, "user": user}


@app.post("/api/auth/login")
async def api_auth_login(payload: LoginRequest, response: Response):
    user = authenticate_user(payload.email, payload.password)
    if not user:
        raise HTTPException(status_code=401, detail="邮箱或密码不正确，请重试。")
    _set_auth_cookie(response, user["user_id"])
    return {"user": user}


@app.post("/api/auth/demo-login")
async def api_auth_demo_login(payload: DemoLoginRequest, response: Response):
    user = authenticate_demo_user(payload.user_id)
    if not user:
        raise HTTPException(status_code=404, detail="未找到对应的体验账号。")
    _set_auth_cookie(response, user["user_id"])
    return {"user": user}


@app.post("/api/auth/register")
async def api_auth_register(payload: RegisterRequest, response: Response):
    try:
        user = register_user(
            email=payload.email,
            display_name=payload.display_name,
            password=payload.password,
            passenger_id=payload.passenger_id,
        )
    except ValueError as err:
        raise HTTPException(status_code=400, detail=str(err))
    _set_auth_cookie(response, user["user_id"])
    return {"user": user}


@app.post("/api/auth/logout")
async def api_auth_logout(response: Response):
    response.delete_cookie(key=AUTH_COOKIE_NAME, path="/")
    return {"ok": True}


# --- Trips Dashboard API ---

@app.get("/api/trips")
async def api_get_trips(user: Dict[str, Any] = Depends(require_user)):
    return get_passenger_trips(user["passenger_id"])


# --- Multi-Session Chat & HITL API ---

@app.get("/api/sessions")
async def api_list_sessions(user: Dict[str, Any] = Depends(require_user)):
    sessions = list_user_sessions(user["user_id"])
    return {"sessions": sessions}


@app.post("/api/sessions")
async def api_create_session(
    payload: Optional[CreateSessionRequest] = None,
    user: Dict[str, Any] = Depends(require_user),
):
    title = (payload.title or "").strip() if payload else ""
    record = create_user_session(
        owner_user_id=user["user_id"],
        passenger_id=user["passenger_id"],
        title=title or "新对话",
    )
    return _serialize_session_detail(record)


@app.get("/api/sessions/{session_id}")
async def api_get_session(session_id: str, user: Dict[str, Any] = Depends(require_user)):
    record = get_owned_session(session_id, user["user_id"])
    if not record:
        raise HTTPException(status_code=404, detail="对话不存在或无权访问。")
    return _serialize_session_detail(record)


@app.delete("/api/sessions/{session_id}")
async def api_delete_session(session_id: str, user: Dict[str, Any] = Depends(require_user)):
    deleted = delete_user_session(session_id, user["user_id"])
    if not deleted:
        raise HTTPException(status_code=404, detail="对话不存在或无权删除。")
    return {"deleted": True}


@app.post("/api/sessions/{session_id}/archive")
async def api_archive_session(session_id: str, user: Dict[str, Any] = Depends(require_user)):
    record = get_owned_session(session_id, user["user_id"])
    if not record:
        raise HTTPException(status_code=404, detail="对话不存在或无权归档。")
    context = _build_session_context(record, user)
    try:
        chat_service = _get_chat_service()
        archived = await chat_service.archive_session(context)
    except Exception as exc:
        raise HTTPException(
            status_code=503,
            detail=f"记忆归档服务暂不可用，请确认后端依赖已启动。（{type(exc).__name__}）",
        )
    if not archived:
        raise HTTPException(
            status_code=409,
            detail="当前对话尚有未完成的待确认操作或归档未完成，请稍后重试。",
        )
    mark_session_archived(session_id)
    updated = get_owned_session(session_id, user["user_id"]) or record
    return {"archived": True, "session": summarize_session(updated)}


@app.post("/api/sessions/{session_id}/chat")
async def api_session_chat(
    session_id: str,
    chat_message: ChatMessage,
    user: Dict[str, Any] = Depends(require_user),
):
    text = (chat_message.message or "").strip()
    if not text:
        raise HTTPException(status_code=400, detail="请输入消息内容。")
    record = get_owned_session(session_id, user["user_id"])
    if not record:
        raise HTTPException(status_code=404, detail="对话不存在或无权访问。")
    context = _build_session_context(record, user)
    try:
        chat_service = _get_chat_service()
        ai_response = await chat_service.process_user_message(context, text)
    except Exception as exc:
        print(f"Error processing session chat: {exc}")
        ai_response = "智能助手服务连接异常（请检查模型 API、Redis 或向量库配置是否已启动），本次请求未完成。"

    update_user_chat_history(session_id, text, ai_response, kind="chat")
    refreshed = get_owned_session(session_id, user["user_id"]) or get_user_session(session_id)
    return {
        "response": ai_response,
        **_serialize_session_detail(refreshed),
    }


@app.post("/api/sessions/{session_id}/decision")
async def api_session_decision(
    session_id: str,
    payload: ApprovalDecision,
    user: Dict[str, Any] = Depends(require_user),
):
    decision = (payload.decision or "").strip().lower()
    if decision not in {"approve", "reject"}:
        raise HTTPException(status_code=400, detail="无效的确认选项。")
    record = get_owned_session(session_id, user["user_id"])
    if not record:
        raise HTTPException(status_code=404, detail="对话不存在或无权访问。")
    context = _build_session_context(record, user)
    try:
        chat_service = _get_chat_service()
        ai_response = await chat_service.process_user_decision(context, decision)
    except Exception as exc:
        print(f"Error processing session decision: {exc}")
        raise HTTPException(status_code=500, detail="处理确认请求时发生错误，请稍后重试。")

    label = "已确认执行该预订/变更操作" if decision == "approve" else "已取消该预订/变更操作"
    update_user_chat_history(
        session_id,
        label,
        ai_response,
        kind="decision",
        decision=decision,
    )
    refreshed = get_owned_session(session_id, user["user_id"]) or get_user_session(session_id)
    return {
        "response": ai_response,
        **_serialize_session_detail(refreshed),
    }


# --- Legacy endpoints preserved for backwards compatibility ---

def get_session_data(request: Request):
    """Get or create session data for the current legacy cookie session."""
    session_id = request.cookies.get("session_id")
    if not session_id:
        session_id = str(uuid.uuid4())

    session_data = get_user_session(session_id)
    if "config" not in session_data:
        session_data["config"] = {
            "thread_id": session_id,
            "passenger_id": "5102 899977",
        }
    if "user_id" not in session_data["config"]:
        session_data["config"]["user_id"] = (
            request.cookies.get("memory_user_id") or str(uuid.uuid4())
        )
        save_user_data(session_id, session_data)

    return {
        "session_id": session_id,
        "config": session_data["config"],
        "user_data": session_data,
    }


@app.post("/chat")
async def legacy_chat(chat_message: ChatMessage, session_data: dict = Depends(get_session_data)):
    try:
        chat_service = _get_chat_service()
        ai_response = await chat_service.process_user_message(session_data, chat_message.message)
        update_user_chat_history(session_data["session_id"], chat_message.message, ai_response)
        return JSONResponse(content={"response": ai_response})
    except Exception as e:
        print(f"Error processing chat message: {e}")
        return JSONResponse(
            content={"error": "An unexpected error occurred. Please try again later."},
            status_code=500,
        )


@app.post("/archive-session")
async def legacy_archive_session(session_data: dict = Depends(get_session_data)):
    chat_service = _get_chat_service()
    if not await chat_service.archive_session(session_data):
        raise HTTPException(status_code=409, detail="会话尚未完成或记忆归档失败，请稍后重试。")
    return {"archived": True}


@app.get("/pending-action")
async def legacy_get_pending_action(session_data: dict = Depends(get_session_data)):
    try:
        pending_action = get_pending_action(session_data["session_id"])
        return JSONResponse(content={"pending_action": pending_action or None})
    except Exception as e:
        print(f"Error checking pending action: {e}")
        return JSONResponse(
            content={"error": "An unexpected error occurred. Please try again later."},
            status_code=500,
        )


@app.post("/approve-action")
async def legacy_approve_action(request: Request, session_data: dict = Depends(get_session_data)):
    try:
        chat_service = _get_chat_service()
        ai_response = await chat_service.process_user_decision(session_data, "approve")
        update_user_chat_history(session_data["session_id"], "[User approved action]", ai_response)
        return JSONResponse(content={"response": ai_response})
    except Exception as e:
        print(f"Error processing approval: {e}")
        return JSONResponse(
            content={"error": "An unexpected error occurred. Please try again later."},
            status_code=500,
        )


@app.post("/reject-action")
async def legacy_reject_action(request: Request, session_data: dict = Depends(get_session_data)):
    try:
        chat_service = _get_chat_service()
        ai_response = await chat_service.process_user_decision(session_data, "reject")
        update_user_chat_history(session_data["session_id"], "[User rejected action]", ai_response)
        return JSONResponse(content={"response": ai_response})
    except Exception as e:
        print(f"Error processing rejection: {e}")
        return JSONResponse(
            content={"error": "An unexpected error occurred. Please try again later."},
            status_code=500,
        )


@app.get("/operation-log")
async def legacy_get_operation_log(session_data: dict = Depends(get_session_data)):
    try:
        operation_log = get_operation_log(session_data["session_id"], limit=20)
        return JSONResponse(content={"operation_log": operation_log})
    except Exception as e:
        print(f"Error retrieving operation log: {e}")
        return JSONResponse(
            content={"error": "An unexpected error occurred. Please try again later."},
            status_code=500,
        )


# --- Frontend SPA Entry ---

def _serve_frontend_or_legacy(request: Request, session_data: dict):
    index_file = FRONTEND_DIST_DIR / "index.html"
    if index_file.exists():
        return FileResponse(str(index_file))
    response = templates.TemplateResponse(
        "chat.html",
        {
            "request": request,
            "session_id": session_data["session_id"],
            "chat_history": session_data["user_data"].get("chat_history", []),
        },
    )
    response.set_cookie(key="session_id", value=session_data["session_id"])
    response.set_cookie(
        key="memory_user_id",
        value=session_data["config"]["user_id"],
        httponly=True,
        samesite="lax",
        max_age=365 * 24 * 3600,
    )
    return response


@app.get("/", response_class=HTMLResponse)
async def get_root_page(request: Request, session_data: dict = Depends(get_session_data)):
    return _serve_frontend_or_legacy(request, session_data)


@app.get("/{full_path:path}")
async def spa_fallback(full_path: str, request: Request):
    if full_path.startswith("api/"):
        raise HTTPException(status_code=404, detail="API endpoint not found.")
    candidate = (FRONTEND_DIST_DIR / full_path).resolve()
    if (
        FRONTEND_DIST_DIR.exists()
        and candidate.is_file()
        and str(candidate).startswith(str(FRONTEND_DIST_DIR.resolve()))
    ):
        return FileResponse(str(candidate))
    index_file = FRONTEND_DIST_DIR / "index.html"
    if index_file.exists():
        return FileResponse(str(index_file))
    raise HTTPException(status_code=404, detail="Page not found.")
