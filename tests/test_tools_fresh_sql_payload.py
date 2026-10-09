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
    "customer_support_chat.app.services.tools.flights": ROOT
    / "customer_support_chat/app/services/tools/flights.py",
    "customer_support_chat.app.services.tools.sql_query": ROOT
    / "customer_support_chat/app/services/tools/sql_query.py",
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

    fake_runnables_module = types.ModuleType("langchain_core.runnables")
    fake_runnables_module.RunnableConfig = dict

    with patch.dict(
        sys.modules,
        {
            "vectorizer.app.vectordb.vectordb": fake_vectordb_module,
            "customer_support_chat.app.core.settings": fake_settings_module,
            "customer_support_chat.app.core.humanloop_manager": fake_humanloop_module,
            "langchain_core.tools": fake_langchain_tools_module,
            "langchain_core.runnables": fake_runnables_module,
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
