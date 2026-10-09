"""Shared validation for structured travel tools, independent of vector stores."""

import sqlite3
from contextlib import contextmanager
from datetime import date, datetime
from pathlib import Path

AIRPORT_ALIASES = {
    "北京": "PEK", "北京首都": "PEK", "首都": "PEK",
    "上海": "SHA", "上海虹桥": "SHA", "虹桥": "SHA",
    "广州": "CAN", "广州白云": "CAN", "白云": "CAN",
    "深圳": "SZX", "深圳宝安": "SZX", "宝安": "SZX",
    "成都": "TFU", "成都天府": "TFU", "天府": "TFU",
    "西安": "XIY", "西安咸阳": "XIY", "咸阳": "XIY",
    "杭州": "HGH", "杭州萧山": "HGH", "萧山": "HGH",
    "重庆": "CKG", "重庆江北": "CKG", "江北": "CKG",
}


@contextmanager
def connect_db(db_path, *, readonly=False):
    # mode=rw also prevents configuration typos from creating an empty DB.
    uri = Path(db_path).resolve().as_uri() + ("?mode=ro" if readonly else "?mode=rw")
    connection = sqlite3.connect(uri, uri=True, timeout=10)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    try:
        yield connection
    finally:
        connection.close()


def iso_date(value):
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    return date.fromisoformat(value).isoformat()


def stay_dates(checkin_date, checkout_date):
    start, end = iso_date(checkin_date), iso_date(checkout_date)
    nights = (date.fromisoformat(end) - date.fromisoformat(start)).days
    if not 1 <= nights <= 365:
        raise ValueError("Checkout must be after check-in; stays must be 1–365 nights.")
    return start, end


def positive_rooms(room_count):
    if isinstance(room_count, bool) or not isinstance(room_count, int) or room_count < 1:
        raise ValueError("room_count must be a positive integer.")
    return room_count


def result_limit(limit):
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 100:
        raise ValueError("limit must be between 1 and 100.")
    return limit


def like_pattern(value):
    return "%" + value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


def airport_code(value):
    value = value.strip()
    return AIRPORT_ALIASES.get(value.removesuffix("机场"), value.upper())


def passenger_from_config(config):
    passenger_id = config.get("configurable", {}).get("passenger_id")
    if not passenger_id:
        raise ValueError("No passenger ID configured.")
    return str(passenger_id)
