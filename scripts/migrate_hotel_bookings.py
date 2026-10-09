#!/usr/bin/env python3
"""Back up and migrate legacy hotel rows to date-based reservations.

Legacy reservations retain NULL ownership: the old schema did not identify
their owner. Total capacity is recovered as remaining capacity + booked.
"""

import argparse
import sqlite3
from contextlib import closing
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def migrate(db_path):
    db_path = Path(db_path).resolve()
    connection = sqlite3.connect(db_path.as_uri() + "?mode=rw", uri=True)
    connection.row_factory = sqlite3.Row
    try:
        connection.execute("BEGIN IMMEDIATE")
        columns = {row["name"] for row in connection.execute("PRAGMA table_info(hotels)")}
        has_bookings = connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='hotel_bookings'"
        ).fetchone()
        if "booked" not in columns:
            if not has_bookings:
                raise ValueError("Unexpected partial migration: hotel_bookings is missing.")
            connection.rollback()
            return {"migrated": False, "legacy_unassigned": 0}
        if has_bookings:
            raise ValueError("Mixed old/new schema; refusing to overwrite existing bookings.")
        legacy = connection.execute("SELECT * FROM hotels WHERE booked = 1").fetchall()
        for row in legacy:
            try:
                start = date.fromisoformat(row["checkin_date"])
                end = date.fromisoformat(row["checkout_date"])
            except (ValueError, TypeError) as exc:
                raise ValueError(f"Legacy hotel {row['id']} has missing/invalid dates.") from exc
            if end <= start or row["room_capacity"] >= 15:
                raise ValueError(f"Legacy hotel {row['id']} has inconsistent dates or capacity.")

        backup = db_path.with_name(db_path.name + ".hotel-backup-" + datetime.now().strftime("%Y%m%d%H%M%S%f"))
        with closing(sqlite3.connect(db_path.as_uri() + "?mode=ro", uri=True)) as source:
            with closing(sqlite3.connect(backup)) as target:
                source.backup(target)

        schema = (ROOT / "init_database.sql").read_text(encoding="utf-8")
        section = schema.split("-- Create hotels table", 1)[1].split("-- Create car_rentals table", 1)[0]
        hotel_sql = "CREATE TABLE hotels (" + section.split("CREATE TABLE hotels (", 1)[1].split(";", 1)[0] + ";"
        booking_sql = "CREATE TABLE hotel_bookings (" + section.split("CREATE TABLE hotel_bookings (", 1)[1].split(";", 1)[0] + ";"
        connection.execute(hotel_sql.replace("CREATE TABLE hotels (", "CREATE TABLE hotels_new (", 1))
        connection.execute("""
            INSERT INTO hotels_new (id, name, location, price_tier, description, room_capacity)
            SELECT id, name, location, price_tier, description, room_capacity + booked FROM hotels
        """)
        connection.execute("DROP TABLE hotels")
        connection.execute("ALTER TABLE hotels_new RENAME TO hotels")
        connection.execute(booking_sql)
        connection.executemany(
            """INSERT INTO hotel_bookings
               (hotel_id, passenger_id, checkin_date, checkout_date, room_count, status)
               VALUES (?, NULL, ?, ?, 1, 'confirmed')""",
            [(row["id"], row["checkin_date"], row["checkout_date"]) for row in legacy],
        )
        connection.execute("CREATE INDEX idx_hotels_location ON hotels(location)")
        connection.execute("CREATE INDEX idx_hotel_bookings_user ON hotel_bookings(passenger_id, status)")
        connection.execute("CREATE INDEX idx_hotel_bookings_inventory ON hotel_bookings(hotel_id, status, checkin_date, checkout_date)")
        if connection.execute("PRAGMA foreign_key_check").fetchall():
            raise ValueError("Migration failed foreign key check.")
        connection.commit()
        return {"migrated": True, "legacy_unassigned": len(legacy), "backup": str(backup)}
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", default=str(ROOT / "customer_support_chat/data/travel2.sqlite"))
    print(migrate(parser.parse_args().db))
