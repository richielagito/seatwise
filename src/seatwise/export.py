"""Output writers for Seatwise (day.json and SQLite database)."""

from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Any


def write_outputs(day: dict[str, Any], out_dir: Path) -> None:
    """Write ``day.json`` and ``seatwise.sqlite`` into ``out_dir``."""
    target_dir = Path(out_dir)
    target_dir.mkdir(parents=True, exist_ok=True)

    day_json_path = target_dir / "day.json"
    day_json_path.write_text(
        json.dumps(day, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )

    sqlite_path = target_dir / "seatwise.sqlite"
    with closing(sqlite3.connect(sqlite_path)) as conn:
        with conn:
            conn.execute("DROP TABLE IF EXISTS visits")
            conn.execute("DROP TABLE IF EXISTS hourly")
            conn.execute(
                """
                CREATE TABLE visits (
                    id TEXT PRIMARY KEY,
                    customer TEXT NOT NULL,
                    enter TEXT NOT NULL,
                    exit TEXT NOT NULL,
                    duration_s REAL NOT NULL,
                    seated_s REAL NOT NULL,
                    table_id TEXT
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE hourly (
                    hour TEXT PRIMARY KEY,
                    entries INTEGER NOT NULL,
                    exits INTEGER NOT NULL,
                    avg_occupancy REAL NOT NULL,
                    max_occupancy INTEGER NOT NULL
                )
                """
            )

            visits = day.get("visits", [])
            conn.executemany(
                """
                INSERT INTO visits (id, customer, enter, exit, duration_s, seated_s, table_id)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        v["id"],
                        v["customer"],
                        v["enter"],
                        v["exit"],
                        v["duration_s"],
                        v["seated_s"],
                        v["table"],
                    )
                    for v in visits
                ],
            )

            hourly = day.get("hourly", [])
            conn.executemany(
                """
                INSERT INTO hourly (hour, entries, exits, avg_occupancy, max_occupancy)
                VALUES (?, ?, ?, ?, ?)
                """,
                [
                    (
                        h["hour"],
                        h["entries"],
                        h["exits"],
                        h["avg_occupancy"],
                        h["max_occupancy"],
                    )
                    for h in hourly
                ],
            )
