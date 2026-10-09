import sqlite3
import tempfile
import unittest
from collections import Counter
from datetime import date, datetime, timedelta
from pathlib import Path

import setup_database


ROOT = Path(__file__).resolve().parents[1]
EXPECTED_CITIES = {"北京", "上海", "广州", "深圳", "成都", "西安", "杭州", "重庆"}
EXPECTED_AIRPORTS = {"PEK", "SHA", "CAN", "SZX", "TFU", "XIY", "HGH", "CKG"}


class ChinaTravelDatasetTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmpdir = tempfile.TemporaryDirectory()
        cls.db_path = Path(cls.tmpdir.name) / "travel.sqlite"
        cls.conn = sqlite3.connect(cls.db_path)
        cls.conn.executescript((ROOT / "init_database.sql").read_text(encoding="utf-8"))
        setup_database.populate_sample_data(cls.conn.cursor())
        cls.conn.commit()

    @classmethod
    def tearDownClass(cls):
        cls.conn.close()
        cls.tmpdir.cleanup()

    def test_hotels_cover_all_cities_and_include_room_capacity(self):
        columns = {
            row[1]: row for row in self.conn.execute("PRAGMA table_info(hotels)").fetchall()
        }
        self.assertIn("room_capacity", columns)
        self.assertIn("description", columns)
        self.assertNotIn("booked", columns)
        self.assertNotIn("checkin_date", columns)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM hotel_bookings").fetchone()[0], 0)
        self.assertEqual(columns["room_capacity"][3], 1, "room_capacity must be NOT NULL")
        self.assertEqual(columns["description"][3], 1, "description must be NOT NULL")
        schema_sql = self.conn.execute(
            "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'hotels'"
        ).fetchone()[0]
        self.assertIn("room_capacity BETWEEN 0 AND 15", schema_sql)

        rows = self.conn.execute(
            "SELECT location, price_tier, room_capacity, description FROM hotels"
        ).fetchall()
        city_counts = Counter(row[0] for row in rows)
        self.assertEqual(set(city_counts), EXPECTED_CITIES)
        self.assertTrue(all(city_counts[city] >= 3 for city in EXPECTED_CITIES))
        self.assertTrue(
            all(isinstance(row[2], int) and 8 <= row[2] <= 15 for row in rows)
        )
        self.assertTrue(all(len(row[3]) >= 80 for row in rows))
        self.assertEqual(
            {"Budget", "Mid-tier", "Luxury"}, {row[1] for row in rows}
        )

    def test_flights_cover_exactly_seven_future_dates_and_chinese_airports(self):
        rows = self.conn.execute(
            """
            SELECT departure_airport, arrival_airport, scheduled_departure, flight_no
            FROM flights
            """
        ).fetchall()
        self.assertEqual(len(rows), 28)
        self.assertTrue(all(row[3].startswith("EV") for row in rows))

        airports = {row[0] for row in rows} | {row[1] for row in rows}
        self.assertEqual(airports, EXPECTED_AIRPORTS)
        departure_dates = {
            datetime.fromisoformat(row[2]).date() for row in rows
        }
        self.assertEqual(len(departure_dates), 7)
        self.assertEqual((max(departure_dates) - min(departure_dates)).days, 6)
        self.assertGreaterEqual(min(departure_dates), date.today())
        self.assertLessEqual(max(departure_dates), date.today() + timedelta(days=7))

    def test_each_city_has_three_detailed_attractions(self):
        rows = self.conn.execute(
            "SELECT name, location, details FROM trip_recommendations"
        ).fetchall()
        city_counts = Counter(row[1] for row in rows)
        self.assertEqual(set(city_counts), EXPECTED_CITIES)
        self.assertTrue(all(city_counts[city] >= 3 for city in EXPECTED_CITIES))
        self.assertTrue(all(len(row[2]) >= 30 for row in rows))

    def test_rag_markdown_covers_all_attractions(self):
        markdown_path = ROOT / "faq_documents/china_city_attractions.md"
        markdown = markdown_path.read_text(encoding="utf-8")
        attraction_names = {
            row[0]
            for row in self.conn.execute("SELECT name FROM trip_recommendations")
        }
        self.assertEqual(len(attraction_names), 24)
        self.assertTrue(all(city in markdown for city in EXPECTED_CITIES))
        self.assertTrue(all(name in markdown for name in attraction_names))
        self.assertEqual(markdown.count("\n### "), 24)


if __name__ == "__main__":
    unittest.main()
