import importlib
import importlib.util
import asyncio
import sqlite3
import sys
import tempfile
import types
import unittest
from contextlib import contextmanager
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
MODULE_PATHS = {
    "customer_support_chat.app.services.tools.hotels": ROOT
    / "customer_support_chat/app/services/tools/hotels.py",
    "customer_support_chat.app.services.tools.cars": ROOT
    / "customer_support_chat/app/services/tools/cars.py",
    "customer_support_chat.app.services.tools.excursions": ROOT
    / "customer_support_chat/app/services/tools/excursions.py",
}


class FakeSearch:
    def __init__(self, results):
        self.results = results

    def search(self, query, limit=2):
        return self.results[:limit]


class FakeVectorDB:
    def __init__(self, *args, **kwargs):
        pass


class FakeHumanloopAdapter:
    def require_approval(self, *args, **kwargs):
        def decorator(func):
            return func

        return decorator


class FakeSettings:
    SQLITE_DB_PATH = ""


class FakeTool:
    def __init__(self, func):
        self.func = func
        self.name = func.__name__

    def __call__(self, *args, **kwargs):
        return self.func(*args, **kwargs)

    def invoke(self, tool_input):
        return self.func(**tool_input)


def fake_tool(func):
    return FakeTool(func)


@contextmanager
def import_tool_module(module_name):
    fake_vectordb_module = types.ModuleType("vectorizer.app.vectordb.vectordb")
    fake_vectordb_module.VectorDB = FakeVectorDB

    fake_settings_module = types.ModuleType("customer_support_chat.app.core.settings")
    fake_settings_module.get_settings = lambda: FakeSettings()

    fake_humanloop_module = types.ModuleType(
        "customer_support_chat.app.core.humanloop_manager"
    )
    fake_humanloop_module.humanloop_adapter = FakeHumanloopAdapter()

    fake_langchain_tools_module = types.ModuleType("langchain_core.tools")
    fake_langchain_tools_module.tool = fake_tool

    with patch.dict(
        sys.modules,
        {
            "vectorizer.app.vectordb.vectordb": fake_vectordb_module,
            "customer_support_chat.app.core.settings": fake_settings_module,
            "customer_support_chat.app.core.humanloop_manager": fake_humanloop_module,
            "langchain_core.tools": fake_langchain_tools_module,
        },
    ):
        loaded_name = f"{module_name}.under_test"
        sys.modules.pop(loaded_name, None)
        spec = importlib.util.spec_from_file_location(loaded_name, MODULE_PATHS[module_name])
        module = importlib.util.module_from_spec(spec)
        sys.modules[loaded_name] = module
        spec.loader.exec_module(module)
        yield module


class FreshSqlPayloadTest(unittest.TestCase):
    def make_db(self, schema, insert_sql, values):
        tmpdir = tempfile.TemporaryDirectory()
        db_path = Path(tmpdir.name) / "travel.sqlite"
        conn = sqlite3.connect(db_path)
        conn.execute(schema)
        conn.execute(insert_sql, values)
        conn.commit()
        conn.close()
        self.addCleanup(tmpdir.cleanup)
        return str(db_path)

    def test_hotel_search_returns_latest_sql_state_after_qdrant_recall(self):
        with import_tool_module("customer_support_chat.app.services.tools.hotels") as hotels:
            hotels.db = self.make_db(
                """
                CREATE TABLE hotels (
                    id INTEGER PRIMARY KEY,
                    name TEXT NOT NULL,
                    location TEXT NOT NULL,
                    price_tier TEXT NOT NULL,
                    description TEXT NOT NULL,
                    room_capacity INTEGER NOT NULL CHECK (room_capacity BETWEEN 0 AND 15),
                    checkin_date DATE,
                    checkout_date DATE,
                    booked INTEGER NOT NULL DEFAULT 0
                )
                """,
                """
                INSERT INTO hotels
                    (id, name, location, price_tier, description, room_capacity,
                     checkin_date, checkout_date, booked)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    1,
                    "北京燕云商务酒店",
                    "北京",
                    "Mid-tier",
                    "定位舒适高效，适合商务出行和历史文化游览。",
                    12,
                    "2025-09-01",
                    "2025-09-01",
                    1,
                ),
            )
            hotels.hotels_vectordb = FakeSearch(
                [
                    SimpleNamespace(
                        score=0.99,
                        payload={
                            "id": 1,
                            "name": "北京燕云商务酒店",
                            "location": "北京",
                            "price_tier": "Mid-tier",
                            "room_capacity": 8,
                            "checkin_date": "2025-09-01",
                            "checkout_date": "2025-09-01",
                            "booked": 0,
                            "content": "Currently, the booked status is: not booked.",
                        },
                    )
                ]
            )

            results = hotels.search_hotels.invoke({"query": "北京 酒店剩余房间", "limit": 1})

        self.assertEqual(results[0]["booked"], 1)
        self.assertEqual(results[0]["room_capacity"], 12)
        self.assertIn("商务出行", results[0]["description"])
        self.assertIn("has 12 rooms remaining", results[0]["chunk"])
        self.assertIn("booked status is: booked", results[0]["chunk"])

    def test_hotel_booking_decrements_and_cancellation_restores_remaining_rooms(self):
        with import_tool_module("customer_support_chat.app.services.tools.hotels") as hotels:
            db_path = self.make_db(
                """
                CREATE TABLE hotels (
                    id INTEGER PRIMARY KEY,
                    name TEXT NOT NULL,
                    location TEXT NOT NULL,
                    price_tier TEXT NOT NULL,
                    description TEXT NOT NULL,
                    room_capacity INTEGER NOT NULL CHECK (room_capacity BETWEEN 0 AND 15),
                    checkin_date DATE,
                    checkout_date DATE,
                    booked INTEGER NOT NULL DEFAULT 0
                )
                """,
                """
                INSERT INTO hotels
                    (id, name, location, price_tier, description, room_capacity,
                     checkin_date, checkout_date, booked)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    1,
                    "北京燕云商务酒店",
                    "北京",
                    "Mid-tier",
                    "定位舒适高效，适合商务出行。",
                    12,
                    None,
                    None,
                    0,
                ),
            )
            hotels.db = db_path

            book_result = asyncio.run(hotels.book_hotel.func(hotel_id=1))
            conn = sqlite3.connect(db_path)
            booked_row = conn.execute(
                "SELECT room_capacity, booked FROM hotels WHERE id = 1"
            ).fetchone()
            conn.close()

            cancel_result = asyncio.run(hotels.cancel_hotel.func(hotel_id=1))
            conn = sqlite3.connect(db_path)
            cancelled_row = conn.execute(
                "SELECT room_capacity, booked FROM hotels WHERE id = 1"
            ).fetchone()
            conn.close()

        self.assertIn("successfully booked", book_result)
        self.assertEqual(booked_row, (11, 1))
        self.assertIn("successfully cancelled", cancel_result)
        self.assertEqual(cancelled_row, (12, 0))

    def test_car_search_returns_latest_sql_state_after_qdrant_recall(self):
        with import_tool_module("customer_support_chat.app.services.tools.cars") as cars:
            cars.db = self.make_db(
                """
                CREATE TABLE car_rentals (
                    id INTEGER PRIMARY KEY,
                    name TEXT NOT NULL,
                    location TEXT NOT NULL,
                    price_tier TEXT NOT NULL,
                    start_date DATE,
                    end_date DATE,
                    booked INTEGER NOT NULL DEFAULT 0
                )
                """,
                """
                INSERT INTO car_rentals
                    (id, name, location, price_tier, start_date, end_date, booked)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    7,
                    "City Wheels",
                    "Los Angeles, CA",
                    "Budget",
                    "2025-08-28",
                    "2025-08-30",
                    1,
                ),
            )
            cars.cars_vectordb = FakeSearch(
                [
                    SimpleNamespace(
                        score=0.88,
                        payload={
                            "id": 7,
                            "name": "City Wheels",
                            "location": "Los Angeles, CA",
                            "price_tier": "Budget",
                            "start_date": "2025-08-28",
                            "end_date": "2025-08-30",
                            "booked": 0,
                            "content": "Currently, the rental is: not booked.",
                        },
                    )
                ]
            )

            results = cars.search_car_rentals.invoke(
                {"query": "Los Angeles budget car", "limit": 1}
            )

        self.assertEqual(results[0]["booked"], 1)
        self.assertIn("rental is: booked", results[0]["chunk"])

    def test_car_booking_with_requested_start_date_marks_rental_booked(self):
        with import_tool_module("customer_support_chat.app.services.tools.cars") as cars:
            db_path = self.make_db(
                """
                CREATE TABLE car_rentals (
                    id INTEGER PRIMARY KEY,
                    name TEXT NOT NULL,
                    location TEXT NOT NULL,
                    price_tier TEXT NOT NULL,
                    start_date DATE,
                    end_date DATE,
                    booked INTEGER NOT NULL DEFAULT 0
                )
                """,
                """
                INSERT INTO car_rentals
                    (id, name, location, price_tier, start_date, end_date, booked)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    6,
                    "Premium Car Service",
                    "New York, NY",
                    "Luxury",
                    "2025-08-27",
                    "2025-08-30",
                    0,
                ),
            )
            cars.db = db_path

            result = asyncio.run(
                cars.book_car_rental.func(
                    rental_id=6,
                    start_date=date(2025, 8, 28),
                )
            )

            conn = sqlite3.connect(db_path)
            row = conn.execute(
                "SELECT start_date, end_date, booked FROM car_rentals WHERE id = 6"
            ).fetchone()
            conn.close()

        self.assertEqual(result, "Car rental 6 successfully booked.")
        self.assertEqual(row, ("2025-08-28", "2025-08-30", 1))

    def test_excursion_search_returns_latest_sql_state_after_qdrant_recall(self):
        with import_tool_module(
            "customer_support_chat.app.services.tools.excursions"
        ) as excursions:
            excursions.db = self.make_db(
                """
                CREATE TABLE trip_recommendations (
                    id INTEGER PRIMARY KEY,
                    name TEXT NOT NULL,
                    location TEXT NOT NULL,
                    keywords TEXT,
                    details TEXT,
                    booked INTEGER NOT NULL DEFAULT 0
                )
                """,
                """
                INSERT INTO trip_recommendations
                    (id, name, location, keywords, details, booked)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    3,
                    "Beach Tour",
                    "Miami, FL",
                    "beach,water",
                    "Updated beach itinerary",
                    1,
                ),
            )
            excursions.excursions_vectordb = FakeSearch(
                [
                    SimpleNamespace(
                        score=0.77,
                        payload={
                            "id": 3,
                            "name": "Beach Tour",
                            "location": "Miami, FL",
                            "keywords": "beach,water",
                            "details": "Old beach itinerary",
                            "booked": 0,
                            "content": "Currently, the excursion is not booked.",
                        },
                    )
                ]
            )

            results = excursions.search_trip_recommendations.invoke(
                {"query": "Miami beach", "limit": 1}
            )

        self.assertEqual(results[0]["booked"], 1)
        self.assertEqual(results[0]["details"], "Updated beach itinerary")
        self.assertIn("excursion is booked", results[0]["chunk"])


if __name__ == "__main__":
    unittest.main()
