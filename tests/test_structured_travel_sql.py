import asyncio
import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path

from test_tools_fresh_sql_payload import import_tool_module
from scripts.migrate_hotel_bookings import migrate

ROOT = Path(__file__).resolve().parents[1]
USER_A = {"configurable": {"passenger_id": "A"}}
USER_B = {"configurable": {"passenger_id": "B"}}


class StructuredTravelSqlTest(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmpdir.cleanup)
        self.db = str(Path(self.tmpdir.name) / "travel.sqlite")
        with closing(sqlite3.connect(self.db)) as connection, connection:
            connection.executescript((ROOT / "init_database.sql").read_text())
            connection.execute("INSERT INTO hotels VALUES (1, '北京酒店', '北京', 'Budget', '安静', 2)")
            connection.execute("""INSERT INTO flights VALUES
                (1, 'EV0001', 'PEK', 'SHA', '2030-01-10 09:00:00',
                 '2030-01-10 11:00:00', NULL, NULL, 'Scheduled', '320')""")

    def load(self, domain):
        context = import_tool_module(f"customer_support_chat.app.services.tools.{domain}")
        module = context.__enter__()
        self.addCleanup(context.__exit__, None, None, None)
        module.db = self.db
        return module

    def book(self, module, user=USER_A, start="2030-01-10", end="2030-01-12", rooms=1):
        return asyncio.run(module.book_hotel.func(
            hotel_id=1, checkin_date=start, checkout_date=end,
            room_count=rooms, config=user,
        ))

    def availability(self, module, start="2030-01-10", end="2030-01-12"):
        return module.search_hotels.func(hotel_id=1, checkin_date=start, checkout_date=end)

    def test_multiple_users_share_hotel_and_full_stay_is_rejected(self):
        hotels = self.load("hotels")
        self.assertIn("successfully booked", self.book(hotels))
        self.assertIn("successfully booked", self.book(hotels, USER_B))
        self.assertIn("only 0 rooms", self.book(hotels))
        self.assertEqual(self.availability(hotels), [])
        self.assertEqual(hotels.search_hotels.func(hotel_id=1)[0]["room_capacity"], 2)
        self.assertIsNone(hotels.search_hotels.func(hotel_id=1)[0]["available_rooms"])

    def test_checkout_boundary_and_disjoint_bookings_use_peak_not_sum(self):
        hotels = self.load("hotels")
        self.book(hotels, start="2030-01-10", end="2030-01-11")
        self.book(hotels, USER_B, start="2030-01-11", end="2030-01-12")
        self.assertEqual(self.availability(hotels)[0]["available_rooms"], 1)
        self.assertIn("successfully booked", self.book(hotels))
        self.assertIn("successfully booked", self.book(hotels, start="2030-01-12", end="2030-01-13", rooms=2))

    def test_cancellation_is_owned_idempotent_and_releases_only_own_nights(self):
        hotels = self.load("hotels")
        self.book(hotels)
        self.book(hotels, USER_B)
        self.assertIn("No active booking", asyncio.run(hotels.cancel_hotel.func(booking_id=1, config=USER_B)))
        self.assertIn("successfully cancelled", asyncio.run(hotels.cancel_hotel.func(booking_id=1, config=USER_A)))
        self.assertIn("No active booking", asyncio.run(hotels.cancel_hotel.func(booking_id=1, config=USER_A)))
        self.assertEqual(self.availability(hotels)[0]["available_rooms"], 1)
        self.assertEqual(hotels.fetch_user_hotel_bookings.func(config=USER_A), [])
        self.assertEqual(hotels.fetch_user_hotel_bookings.func(config=USER_B)[0]["booking_id"], 2)

    def test_update_excludes_own_occupancy_and_rolls_back_unavailable_change(self):
        hotels = self.load("hotels")
        self.book(hotels)
        self.book(hotels, USER_B)
        self.assertIn("successfully updated", asyncio.run(hotels.update_hotel.func(booking_id=1, config=USER_A)))
        self.assertIn("booking unchanged", asyncio.run(hotels.update_hotel.func(booking_id=1, room_count=2, config=USER_A)))
        self.assertEqual(hotels.fetch_user_hotel_bookings.func(config=USER_A)[0]["room_count"], 1)
        self.assertIn("No active booking", asyncio.run(hotels.update_hotel.func(booking_id=1, config=USER_B)))
        self.assertIn("successfully updated", asyncio.run(hotels.update_hotel.func(
            booking_id=1, checkin_date="2030-02-01", checkout_date="2030-02-03", config=USER_A,
        )))
        self.assertEqual(self.availability(hotels)[0]["available_rooms"], 1)

    def test_invalid_dates_rooms_and_missing_identity_do_not_create_bookings(self):
        hotels = self.load("hotels")
        for start, end in [("2030-01-10", "2030-01-10"), ("2030-02-30", "2030-03-01")]:
            with self.assertRaises(ValueError):
                self.book(hotels, start=start, end=end)
        for rooms in (0, -1):
            with self.assertRaises(ValueError):
                self.book(hotels, rooms=rooms)
        with self.assertRaises(ValueError):
            self.book(hotels, user={})
        with self.assertRaises(ValueError):
            hotels.search_hotels.func(checkin_date="2030-01-10")
        self.assertEqual(hotels.fetch_user_hotel_bookings.func(config=USER_A), [])

    def test_concurrent_bookings_cannot_oversell_last_room(self):
        hotels = self.load("hotels")
        with closing(sqlite3.connect(self.db)) as connection, connection:
            connection.execute("UPDATE hotels SET room_capacity = 1")
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda user: self.book(hotels, user), [USER_A, USER_B]))
        self.assertEqual(sum("successfully booked" in result for result in results), 1)
        with closing(sqlite3.connect(self.db)) as connection, connection:
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM hotel_bookings").fetchone()[0], 1)

    def test_new_hotels_and_flights_are_visible_without_vector_index(self):
        hotels, flights = self.load("hotels"), self.load("flights")
        with closing(sqlite3.connect(self.db)) as connection, connection:
            connection.execute("INSERT INTO hotels VALUES (2, '新酒店', '上海', 'Luxury', '新开业', 3)")
            connection.execute("""INSERT INTO flights VALUES
                (2, 'NEW002', 'SHA', 'PEK', '2030-02-01 10:00:00',
                 '2030-02-01 12:00:00', NULL, NULL, 'Scheduled', '320')""")
        self.assertEqual(hotels.search_hotels.func(location="上海")[0]["id"], 2)
        self.assertEqual(flights.search_flights.func(
            departure_airport="上海虹桥", arrival_airport="北京", departure_date="2030-02-01",
        )[0]["flight_id"], 2)
        self.assertEqual(flights.search_flights.func(departure_date="2030-01-11"), [])
        self.assertEqual(hotels.search_hotels.func(name="' OR 1=1 --"), [])
        self.assertEqual(hotels.search_hotels.func(name="%"), [])

    def test_readonly_generated_sql_supports_aggregations_and_limits(self):
        sql = self.load("sql_query")
        result = sql.query_business_sql.func(
            sql="SELECT location, COUNT(*) FROM hotels WHERE location = ? GROUP BY location",
            parameters=["北京"],
        )
        self.assertEqual(result["rows"], [["北京", 1]])
        self.assertFalse(result["truncated"])
        result = sql.query_business_sql.func(sql="SELECT 1 UNION ALL SELECT 2", limit=1)
        self.assertTrue(result["truncated"])
        result = sql.query_business_sql.func(sql="WITH x AS (SELECT id FROM hotels) SELECT COUNT(*) FROM x")
        self.assertEqual(result["rows"], [[1]])

    def test_date_availability_is_filtered_before_result_limit(self):
        hotels = self.load("hotels")
        self.book(hotels, rooms=2)
        with closing(sqlite3.connect(self.db)) as connection, connection:
            connection.execute("INSERT INTO hotels VALUES (2, '另一酒店', '北京', 'Budget', '空闲', 2)")
        result = hotels.search_hotels.func(
            location="北京", checkin_date="2030-01-10", checkout_date="2030-01-12", limit=1,
        )
        self.assertEqual(result[0]["id"], 2)
        self.assertEqual(result[0]["available_rooms"], 2)

    def test_generated_sql_stops_expensive_cross_join(self):
        sql = self.load("sql_query")
        with closing(sqlite3.connect(self.db)) as connection, connection:
            connection.executemany(
                "INSERT INTO hotels VALUES (?, '酒店', '北京', 'Budget', '测试', 2)",
                [(number,) for number in range(2, 102)],
            )
        with self.assertRaisesRegex(ValueError, "interrupted"):
            sql.query_business_sql.func(sql="SELECT COUNT(*) FROM hotels a CROSS JOIN hotels b CROSS JOIN hotels c CROSS JOIN hotels d")

    def test_generated_sql_denies_writes_private_tables_and_resource_abuse(self):
        sql = self.load("sql_query")
        rejected = [
            "DELETE FROM hotels", "WITH x AS (SELECT 1) UPDATE hotels SET room_capacity=0",
            "SELECT * FROM hotel_bookings", "SELECT COUNT(*) FROM tickets",
            "SELECT * FROM sqlite_master", "PRAGMA query_only=OFF",
            "ATTACH DATABASE ':memory:' AS other", "SELECT load_extension('bad')",
            "SELECT randomblob(999999999)", "SELECT 1; DELETE FROM hotels",
            "WITH RECURSIVE x(n) AS (SELECT 1 UNION ALL SELECT n+1 FROM x) SELECT SUM(n) FROM x",
        ]
        for query in rejected:
            with self.subTest(sql=query), self.assertRaises(ValueError):
                sql.query_business_sql.func(sql=query)
        with closing(sqlite3.connect(self.db)) as connection, connection:
            self.assertEqual(connection.execute("SELECT room_capacity FROM hotels").fetchone()[0], 2)


class HotelMigrationTest(unittest.TestCase):
    def test_migration_preserves_unowned_legacy_booking_and_is_idempotent(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "legacy.sqlite"
            with closing(sqlite3.connect(path)) as connection, connection:
                connection.execute("""CREATE TABLE hotels (id INTEGER PRIMARY KEY, name TEXT,
                    location TEXT, price_tier TEXT, description TEXT, room_capacity INTEGER,
                    checkin_date TEXT, checkout_date TEXT, booked INTEGER)""")
                connection.execute("INSERT INTO hotels VALUES (4,'旧酒店','上海','Budget','旧数据',7,'2030-01-10','2030-01-12',1)")
            report = migrate(path)
            self.assertTrue(Path(report["backup"]).is_file())
            with closing(sqlite3.connect(path)) as connection, connection:
                self.assertEqual(connection.execute("SELECT room_capacity FROM hotels").fetchone()[0], 8)
                self.assertEqual(connection.execute("SELECT hotel_id, passenger_id, room_count FROM hotel_bookings").fetchone(), (4, None, 1))
                self.assertNotIn("booked", {row[1] for row in connection.execute("PRAGMA table_info(hotels)")})
            self.assertFalse(migrate(path)["migrated"])

    def test_invalid_legacy_booking_rolls_back_without_erasing_data(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "legacy.sqlite"
            with closing(sqlite3.connect(path)) as connection, connection:
                connection.execute("""CREATE TABLE hotels (id INTEGER PRIMARY KEY, name TEXT,
                    location TEXT, price_tier TEXT, description TEXT, room_capacity INTEGER,
                    checkin_date TEXT, checkout_date TEXT, booked INTEGER)""")
                connection.execute("INSERT INTO hotels VALUES (1,'旧酒店','上海','Budget','旧数据',7,NULL,NULL,1)")
            with self.assertRaises(ValueError):
                migrate(path)
            with closing(sqlite3.connect(path)) as connection, connection:
                self.assertEqual(connection.execute("SELECT booked FROM hotels").fetchone()[0], 1)


if __name__ == "__main__":
    unittest.main()
