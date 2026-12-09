"""Read-only travel itinerary queries backed by the project's SQLite database."""

from __future__ import annotations

import os
import sqlite3
from contextlib import closing
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List

PROJECT_ROOT = Path(__file__).resolve().parents[3]

AIRPORT_INFO: Dict[str, Dict[str, str]] = {
    "PEK": {"city": "北京", "airport": "首都国际机场"},
    "PKX": {"city": "北京", "airport": "大兴国际机场"},
    "SHA": {"city": "上海", "airport": "虹桥国际机场"},
    "PVG": {"city": "上海", "airport": "浦东国际机场"},
    "CAN": {"city": "广州", "airport": "白云国际机场"},
    "SZX": {"city": "深圳", "airport": "宝安国际机场"},
    "TFU": {"city": "成都", "airport": "天府国际机场"},
    "CTU": {"city": "成都", "airport": "双流国际机场"},
    "XIY": {"city": "西安", "airport": "咸阳国际机场"},
    "HGH": {"city": "杭州", "airport": "萧山国际机场"},
    "CKG": {"city": "重庆", "airport": "江北国际机场"},
    "NKG": {"city": "南京", "airport": "禄口国际机场"},
    "WUH": {"city": "武汉", "airport": "天河国际机场"},
    "CSX": {"city": "长沙", "airport": "黄花国际机场"},
    "KMG": {"city": "昆明", "airport": "长水国际机场"},
    "XMN": {"city": "厦门", "airport": "高崎国际机场"},
}

FARE_CLASS_LABELS = {
    "Economy": "经济舱",
    "Comfort": "超级经济舱",
    "Business": "商务舱",
    "First": "头等舱",
}

FLIGHT_STATUS_LABELS = {
    "Scheduled": "计划准点",
    "On Time": "准点",
    "Delayed": "预计延误",
    "Boarding": "正在登机",
    "Departed": "已起飞",
    "Arrived": "已到达",
    "Cancelled": "已取消",
}

PRICE_TIER_LABELS = {
    "Budget": "经济精选",
    "Mid-tier": "舒适品质",
    "Luxury": "豪华尊享",
}

HOTEL_STATUS_LABELS = {
    "confirmed": "已确认",
    "cancelled": "已取消",
}


def resolve_travel_db_path() -> Path:
    configured = os.environ.get("SQLITE_DB_PATH", "").strip()
    if configured:
        candidate = Path(configured)
        if candidate.is_absolute() and candidate.exists():
            return candidate
        rel_project = (PROJECT_ROOT / candidate).resolve()
        if rel_project.exists():
            return rel_project
        if candidate.exists():
            return candidate.resolve()
    return PROJECT_ROOT / "customer_support_chat" / "data" / "travel2.sqlite"


def _airport_meta(code: str) -> Dict[str, str]:
    upper = (code or "").upper()
    info = AIRPORT_INFO.get(upper)
    if info:
        return {"code": upper, "city": info["city"], "airport": info["airport"]}
    return {"code": upper, "city": upper, "airport": f"{upper} 机场"}


def _duration_label(start_str: str, end_str: str) -> str:
    try:
        start = datetime.fromisoformat(str(start_str).replace("Z", "+00:00"))
        end = datetime.fromisoformat(str(end_str).replace("Z", "+00:00"))
        minutes = int((end - start).total_seconds() // 60)
        if minutes <= 0:
            return ""
        hours, rem = divmod(minutes, 60)
        if hours and rem:
            return f"{hours}小时{rem}分"
        if hours:
            return f"{hours}小时"
        return f"{rem}分钟"
    except ValueError:
        return ""


def _nights_count(checkin: str, checkout: str) -> int:
    try:
        d1 = datetime.strptime(checkin, "%Y-%m-%d")
        d2 = datetime.strptime(checkout, "%Y-%m-%d")
        return max(1, (d2 - d1).days)
    except (ValueError, TypeError):
        return 1


def get_passenger_trips(passenger_id: str) -> Dict[str, Any]:
    """Fetch flights, hotel bookings, car rentals, and booked excursions."""
    db_path = resolve_travel_db_path()
    if not db_path.exists():
        return {
            "passenger_id": passenger_id,
            "summary": {
                "total": 0,
                "flights": 0,
                "hotels": 0,
                "cars": 0,
                "excursions": 0,
            },
            "flights": [],
            "hotels": [],
            "cars": [],
            "excursions": [],
        }

    flights: List[Dict[str, Any]] = []
    hotels: List[Dict[str, Any]] = []
    cars: List[Dict[str, Any]] = []
    excursions: List[Dict[str, Any]] = []

    with closing(sqlite3.connect(db_path)) as conn:
        conn.row_factory = sqlite3.Row

        flight_rows = conn.execute(
            """
            SELECT
                t.ticket_no,
                t.book_ref,
                f.flight_id,
                f.flight_no,
                f.departure_airport,
                f.arrival_airport,
                f.scheduled_departure,
                f.scheduled_arrival,
                f.status,
                f.aircraft_code,
                tf.fare_conditions,
                bp.seat_no
            FROM tickets t
            JOIN ticket_flights tf ON t.ticket_no = tf.ticket_no
            JOIN flights f ON tf.flight_id = f.flight_id
            LEFT JOIN boarding_passes bp
                ON bp.ticket_no = t.ticket_no AND bp.flight_id = f.flight_id
            WHERE t.passenger_id = ?
            ORDER BY f.scheduled_departure ASC
            """,
            (passenger_id,),
        ).fetchall()

        for row in flight_rows:
            dep = _airport_meta(row["departure_airport"])
            arr = _airport_meta(row["arrival_airport"])
            flights.append(
                {
                    "ticket_no": row["ticket_no"],
                    "book_ref": row["book_ref"],
                    "flight_id": row["flight_id"],
                    "flight_no": row["flight_no"],
                    "departure": dep,
                    "arrival": arr,
                    "scheduled_departure": row["scheduled_departure"],
                    "scheduled_arrival": row["scheduled_arrival"],
                    "duration_label": _duration_label(
                        row["scheduled_departure"], row["scheduled_arrival"]
                    ),
                    "status": row["status"],
                    "status_label": FLIGHT_STATUS_LABELS.get(row["status"], row["status"]),
                    "fare_conditions": row["fare_conditions"],
                    "fare_label": FARE_CLASS_LABELS.get(
                        row["fare_conditions"], row["fare_conditions"]
                    ),
                    "seat_no": row["seat_no"] or "待值机选座",
                    "aircraft_code": row["aircraft_code"] or "",
                }
            )

        hotel_rows = conn.execute(
            """
            SELECT
                hb.booking_id,
                hb.hotel_id,
                hb.checkin_date,
                hb.checkout_date,
                hb.room_count,
                hb.status,
                h.name,
                h.location,
                h.price_tier,
                h.description
            FROM hotel_bookings hb
            JOIN hotels h ON hb.hotel_id = h.id
            WHERE hb.passenger_id = ?
            ORDER BY
                CASE hb.status WHEN 'confirmed' THEN 0 ELSE 1 END,
                hb.checkin_date ASC
            """,
            (passenger_id,),
        ).fetchall()

        for row in hotel_rows:
            hotels.append(
                {
                    "booking_id": row["booking_id"],
                    "hotel_id": row["hotel_id"],
                    "name": row["name"],
                    "location": row["location"],
                    "price_tier": row["price_tier"],
                    "price_tier_label": PRICE_TIER_LABELS.get(
                        row["price_tier"], row["price_tier"]
                    ),
                    "description": row["description"],
                    "checkin_date": row["checkin_date"],
                    "checkout_date": row["checkout_date"],
                    "nights": _nights_count(row["checkin_date"], row["checkout_date"]),
                    "room_count": row["room_count"],
                    "status": row["status"],
                    "status_label": HOTEL_STATUS_LABELS.get(row["status"], row["status"]),
                }
            )

        # Scope car_rentals and trip_recommendations strictly to passenger_id
        # when the passenger_id column exists.
        car_cols = {
            row[1] for row in conn.execute("PRAGMA table_info(car_rentals)").fetchall()
        }
        if "passenger_id" in car_cols:
            car_rows = conn.execute(
                """
                SELECT id, name, location, price_tier, start_date, end_date
                FROM car_rentals
                WHERE booked = 1 AND passenger_id = ?
                ORDER BY start_date ASC, id ASC
                """,
                (passenger_id,),
            ).fetchall()
        else:
            car_rows = []
        for row in car_rows:
            cars.append(
                {
                    "id": row["id"],
                    "name": row["name"],
                    "location": row["location"],
                    "price_tier": row["price_tier"],
                    "price_tier_label": PRICE_TIER_LABELS.get(
                        row["price_tier"], row["price_tier"]
                    ),
                    "start_date": row["start_date"] or "待定",
                    "end_date": row["end_date"] or "待定",
                }
            )

        exc_cols = {
            row[1]
            for row in conn.execute("PRAGMA table_info(trip_recommendations)").fetchall()
        }
        if "passenger_id" in exc_cols:
            excursion_rows = conn.execute(
                """
                SELECT id, name, location, keywords, details
                FROM trip_recommendations
                WHERE booked = 1 AND passenger_id = ?
                ORDER BY id ASC
                """,
                (passenger_id,),
            ).fetchall()
        else:
            excursion_rows = []
        for row in excursion_rows:
            raw_keywords = row["keywords"] or ""
            keywords = [kw.strip() for kw in raw_keywords.split(",") if kw.strip()]
            excursions.append(
                {
                    "id": row["id"],
                    "name": row["name"],
                    "location": row["location"],
                    "keywords": keywords[:4],
                    "details": row["details"] or "",
                }
            )

    active_hotels = [h for h in hotels if h["status"] == "confirmed"]
    return {
        "passenger_id": passenger_id,
        "summary": {
            "total": len(flights) + len(active_hotels) + len(cars) + len(excursions),
            "flights": len(flights),
            "hotels": len(active_hotels),
            "cars": len(cars),
            "excursions": len(excursions),
        },
        "flights": flights,
        "hotels": hotels,
        "cars": cars,
        "excursions": excursions,
    }
