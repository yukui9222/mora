"""Authentication and user account storage for the MORA web application."""

from __future__ import annotations

import hashlib
import hmac
import os
import secrets
import sqlite3
import uuid
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

WEB_APP_DIR = Path(__file__).resolve().parents[2]
USER_DATA_DIR = WEB_APP_DIR / "user_data"
AUTH_DB_PATH = USER_DATA_DIR / "auth.db"
AUTH_SECRET_PATH = USER_DATA_DIR / ".auth_secret"

AUTH_COOKIE_NAME = "mora_auth"
AUTH_TOKEN_MAX_AGE = 7 * 24 * 3600  # 7 days

DEMO_ACCOUNTS: List[Dict[str, str]] = [
    {
        "user_id": "demo-user-lin-zhiyao",
        "email": "lin@mora.travel",
        "display_name": "林知遥",
        "passenger_id": "5102 899977",
        "membership_tier": "金卡旅客",
        "avatar_color": "#2563EB",
        "password": "mora1234",
        "demo_summary": "广州-杭州-上海 2 段航程 · 2 笔酒店预订",
    },
    {
        "user_id": "demo-user-chen-mo",
        "email": "chen@mora.travel",
        "display_name": "陈默",
        "passenger_id": "1234 567890",
        "membership_tier": "银卡旅客",
        "avatar_color": "#0284C7",
        "password": "mora1234",
        "demo_summary": "深圳-重庆 经济舱 25F 航程",
    },
    {
        "user_id": "demo-user-su-wanqing",
        "email": "su@mora.travel",
        "display_name": "苏婉清",
        "passenger_id": "9876 543210",
        "membership_tier": "黑钻旅客",
        "avatar_color": "#0F172A",
        "password": "mora1234",
        "demo_summary": "深圳-广州 头等舱 1A 航程",
    },
]

AVATAR_PALETTE = ("#0F766E", "#1D4ED8", "#0369A1", "#334155", "#047857", "#4338CA")


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _get_secret() -> str:
    env_secret = os.environ.get("MORA_AUTH_SECRET", "").strip()
    if env_secret:
        return env_secret
    USER_DATA_DIR.mkdir(parents=True, exist_ok=True)
    if AUTH_SECRET_PATH.exists():
        secret = AUTH_SECRET_PATH.read_text(encoding="utf-8").strip()
        if secret:
            return secret
    secret = secrets.token_urlsafe(48)
    AUTH_SECRET_PATH.write_text(secret, encoding="utf-8")
    try:
        os.chmod(AUTH_SECRET_PATH, 0o600)
    except OSError:
        pass
    return secret


def _serializer() -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(_get_secret(), salt="mora-web-auth-v1")


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=16384, r=8, p=1)
    return f"scrypt${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        scheme, salt_hex, digest_hex = stored_hash.split("$", 2)
        if scheme != "scrypt":
            return False
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(digest_hex)
        actual = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=16384, r=8, p=1)
        return hmac.compare_digest(actual, expected)
    except (ValueError, TypeError):
        return False


def _connect() -> sqlite3.Connection:
    USER_DATA_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(AUTH_DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def _serialize_user(row: sqlite3.Row) -> Dict[str, Any]:
    return {
        "user_id": row["user_id"],
        "email": row["email"],
        "display_name": row["display_name"],
        "passenger_id": row["passenger_id"],
        "membership_tier": row["membership_tier"],
        "avatar_color": row["avatar_color"],
        "is_demo": bool(row["is_demo"]),
        "demo_summary": row["demo_summary"] or "",
        "created_at": row["created_at"],
    }


def init_auth_db() -> None:
    """Create the users table and seed demo traveler accounts idempotently."""
    with closing(_connect()) as conn, conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                user_id TEXT PRIMARY KEY,
                email TEXT UNIQUE NOT NULL,
                display_name TEXT NOT NULL,
                passenger_id TEXT NOT NULL,
                membership_tier TEXT NOT NULL DEFAULT '标准旅客',
                avatar_color TEXT NOT NULL DEFAULT '#0F766E',
                password_hash TEXT NOT NULL,
                is_demo INTEGER NOT NULL DEFAULT 0,
                demo_summary TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL
            )
            """
        )
        for account in DEMO_ACCOUNTS:
            existing = conn.execute(
                "SELECT user_id FROM users WHERE email = ?", (account["email"],)
            ).fetchone()
            if existing is None:
                conn.execute(
                    """
                    INSERT INTO users (
                        user_id, email, display_name, passenger_id,
                        membership_tier, avatar_color, password_hash,
                        is_demo, demo_summary, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, 1, ?, ?)
                    """,
                    (
                        account["user_id"],
                        account["email"],
                        account["display_name"],
                        account["passenger_id"],
                        account["membership_tier"],
                        account["avatar_color"],
                        hash_password(account["password"]),
                        account["demo_summary"],
                        _now_iso(),
                    ),
                )
            else:
                conn.execute(
                    "UPDATE users SET avatar_color = ? WHERE user_id = ? AND is_demo = 1",
                    (account["avatar_color"], account["user_id"]),
                )


def list_demo_accounts() -> List[Dict[str, Any]]:
    init_auth_db()
    with closing(_connect()) as conn:
        rows = conn.execute(
            """
            SELECT user_id, email, display_name, passenger_id,
                   membership_tier, avatar_color, is_demo, demo_summary, created_at
            FROM users
            WHERE is_demo = 1
            ORDER BY CASE user_id
                WHEN 'demo-user-lin-zhiyao' THEN 1
                WHEN 'demo-user-chen-mo' THEN 2
                WHEN 'demo-user-su-wanqing' THEN 3
                ELSE 99
            END
            """
        ).fetchall()
        return [_serialize_user(row) for row in rows]


def get_user_by_id(user_id: str) -> Optional[Dict[str, Any]]:
    if not user_id:
        return None
    init_auth_db()
    with closing(_connect()) as conn:
        row = conn.execute(
            """
            SELECT user_id, email, display_name, passenger_id,
                   membership_tier, avatar_color, is_demo, demo_summary, created_at
            FROM users
            WHERE user_id = ?
            """,
            (user_id,),
        ).fetchone()
        return _serialize_user(row) if row else None


def authenticate_user(email: str, password: str) -> Optional[Dict[str, Any]]:
    normalized = (email or "").strip().lower()
    if not normalized or not password:
        return None
    init_auth_db()
    with closing(_connect()) as conn:
        row = conn.execute(
            "SELECT * FROM users WHERE email = ?", (normalized,)
        ).fetchone()
        if row is None or not verify_password(password, row["password_hash"]):
            return None
        return _serialize_user(row)


def authenticate_demo_user(user_id: str) -> Optional[Dict[str, Any]]:
    init_auth_db()
    with closing(_connect()) as conn:
        row = conn.execute(
            "SELECT * FROM users WHERE user_id = ? AND is_demo = 1", (user_id,)
        ).fetchone()
        return _serialize_user(row) if row else None


def register_user(
    email: str,
    display_name: str,
    password: str,
    passenger_id: Optional[str] = None,
) -> Dict[str, Any]:
    normalized_email = (email or "").strip().lower()
    clean_name = (display_name or "").strip()
    if not normalized_email or "@" not in normalized_email:
        raise ValueError("请输入有效的邮箱地址。")
    if len(clean_name) < 1 or len(clean_name) > 24:
        raise ValueError("请输入 1 到 24 个字符的姓名或昵称。")
    if len(password or "") < 6:
        raise ValueError("密码长度至少需要 6 位。")

    clean_passenger_id = (passenger_id or "").strip()
    if not clean_passenger_id:
        # Generate a realistic passenger ID; users can also bind an existing demo passenger ID.
        digits = f"{secrets.randbelow(9000) + 1000} {secrets.randbelow(900000) + 100000}"
        clean_passenger_id = digits

    user_id = str(uuid.uuid4())
    avatar_color = AVATAR_PALETTE[hash(normalized_email) % len(AVATAR_PALETTE)]

    init_auth_db()
    with closing(_connect()) as conn, conn:
        existing = conn.execute(
            "SELECT user_id FROM users WHERE email = ?", (normalized_email,)
        ).fetchone()
        if existing is not None:
            raise ValueError("该邮箱已注册，请直接登录。")
        conn.execute(
            """
            INSERT INTO users (
                user_id, email, display_name, passenger_id,
                membership_tier, avatar_color, password_hash,
                is_demo, demo_summary, created_at
            ) VALUES (?, ?, ?, ?, '标准旅客', ?, ?, 0, '', ?)
            """,
            (
                user_id,
                normalized_email,
                clean_name,
                clean_passenger_id,
                avatar_color,
                hash_password(password),
                _now_iso(),
            ),
        )
        row = conn.execute("SELECT * FROM users WHERE user_id = ?", (user_id,)).fetchone()
        return _serialize_user(row)


def create_auth_token(user_id: str) -> str:
    return _serializer().dumps({"uid": user_id})


def verify_auth_token(token: Optional[str]) -> Optional[str]:
    if not token:
        return None
    try:
        payload = _serializer().loads(token, max_age=AUTH_TOKEN_MAX_AGE)
        uid = payload.get("uid") if isinstance(payload, dict) else None
        return str(uid) if uid else None
    except (BadSignature, SignatureExpired, TypeError):
        return None
