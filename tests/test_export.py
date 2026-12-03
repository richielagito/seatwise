"""Unit tests for seatwise.export."""

from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from pathlib import Path

from seatwise.config import CameraConfig, Line, Table
from seatwise.events import Visit
from seatwise.export import write_outputs
from seatwise.metrics import DayMeta, build_day


def test_write_outputs_files(tmp_path: Path) -> None:
    cfg = CameraConfig(
        name="cam-01",
        frame_size=(1280, 720),
        entrance=Line(a=(0.0, 100.0), b=(1280.0, 100.0), inside=1),
        tables=[
            Table(
                id="t1",
                label="Window 1",
                seats=2,
                polygon=[(100.0, 200.0), (200.0, 200.0), (200.0, 300.0), (100.0, 300.0)],
            )
        ],
    )
    meta = DayMeta(
        venue="Sample cafe",
        camera="cam-01",
        date="2026-11-28",
        timezone="Asia/Jakarta",
        clock_start="08:00:00",
        source={"title": "Clip", "url": "https://example.com", "license": "MIT"},
        pipeline={
            "version": "0.1.0",
            "detector": "RF-DETR base",
            "tracker": "ByteTrack",
            "reid": "HSV histogram",
            "fps_sampled": 5,
        },
        video={
            "src": "video/annotated.mp4",
            "poster": "video/poster.jpg",
            "clock_start": "08:00:00",
            "speed": 1,
        },
    )
    visits = [
        Visit(
            track_id=1,
            enter_t=0.0,
            exit_t=300.0,
            entered_via_door=True,
            exited_via_door=True,
            seated_s=200.0,
            table_id="t1",
            table_s={"t1": 200.0},
        ),
        Visit(
            track_id=2,
            enter_t=400.0,
            exit_t=700.0,
            entered_via_door=True,
            exited_via_door=True,
            seated_s=0.0,
            table_id=None,
            table_s={},
        ),
        Visit(
            track_id=3,
            enter_t=3600.0,
            exit_t=4200.0,
            entered_via_door=True,
            exited_via_door=True,
            seated_s=500.0,
            table_id="t1",
            table_s={"t1": 500.0},
        ),
    ]
    customers = {v.track_id: f"C-{i:03d}" for i, v in enumerate(visits, start=1)}
    day = build_day(visits, customers, cfg, meta, seated_threshold_s=60)

    out_dir = tmp_path / "out"
    write_outputs(day, out_dir)

    day_json_path = out_dir / "day.json"
    sqlite_path = out_dir / "seatwise.sqlite"
    assert day_json_path.exists()
    assert sqlite_path.exists()

    loaded = json.loads(day_json_path.read_text(encoding="utf-8"))
    assert loaded == day

    with closing(sqlite3.connect(sqlite_path)) as conn:
        visit_rows = conn.execute(
            "SELECT id, customer, table_id FROM visits ORDER BY id"
        ).fetchall()
        hourly_rows = conn.execute("SELECT hour, entries FROM hourly ORDER BY hour").fetchall()

    assert len(visit_rows) == 3
    assert visit_rows[0][1] == "C-001"
    assert visit_rows[0][2] == "t1"
    assert visit_rows[1][2] is None
    assert len(hourly_rows) == len(day["hourly"])

    # Writing again to the same directory replaces tables cleanly without duplicating rows.
    write_outputs(day, out_dir)
    with closing(sqlite3.connect(sqlite_path)) as conn:
        count = conn.execute("SELECT COUNT(*) FROM visits").fetchone()[0]
    assert count == 3
