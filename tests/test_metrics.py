"""Unit tests for seatwise.metrics."""

from __future__ import annotations

import json
from pathlib import Path

import jsonschema
import pytest

from seatwise.config import CameraConfig, Line, Table
from seatwise.events import Visit
from seatwise.metrics import DayMeta, build_day

SCHEMA_PATH = Path(__file__).parent / "fixtures" / "day.schema.json"


def _load_schema() -> dict:
    return json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))


def _make_cfg() -> CameraConfig:
    return CameraConfig(
        name="cam-01",
        frame_size=(1280, 720),
        entrance=Line(a=(0.0, 100.0), b=(1280.0, 100.0), inside=1),
        tables=[
            Table(
                id="t1",
                label="Window 1",
                seats=2,
                polygon=[(100.0, 200.0), (200.0, 200.0), (200.0, 300.0), (100.0, 300.0)],
            ),
            Table(
                id="t2",
                label="Centre 1",
                seats=4,
                polygon=[(400.0, 200.0), (550.0, 200.0), (550.0, 350.0), (400.0, 350.0)],
            ),
        ],
    )


def _make_meta(clock_start: str = "08:00:00") -> DayMeta:
    return DayMeta(
        venue="Sample cafe",
        camera="cam-01",
        date="2026-11-28",
        timezone="Asia/Jakarta",
        clock_start=clock_start,
        source={
            "title": "Sample clip",
            "url": "https://example.com/clip",
            "license": "CC BY 4.0",
        },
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
            "clock_start": clock_start,
            "speed": 1,
        },
    )


def _standin_customers(visits: list[Visit]) -> dict[int, str]:
    return {v.track_id: f"C-{i:03d}" for i, v in enumerate(visits, start=1)}


def test_build_day_matches_schema() -> None:
    cfg = _make_cfg()
    meta = _make_meta("08:00:00")
    visits = [
        Visit(
            track_id=1,
            enter_t=60.0,
            exit_t=660.0,
            entered_via_door=True,
            exited_via_door=True,
            seated_s=480.0,
            table_id="t1",
            table_s={"t1": 480.0},
        ),
        Visit(
            track_id=2,
            enter_t=900.0,
            exit_t=1080.0,
            entered_via_door=True,
            exited_via_door=True,
            seated_s=0.0,
            table_id=None,
            table_s={},
        ),
        Visit(
            track_id=3,
            enter_t=1800.0,
            exit_t=3900.0,
            entered_via_door=True,
            exited_via_door=False,
            seated_s=1800.0,
            table_id="t2",
            table_s={"t2": 1800.0},
        ),
    ]
    customers = _standin_customers(visits)

    day = build_day(
        visits,
        customers,
        cfg,
        meta,
        seated_threshold_s=60,
        bin_minutes=15,
    )

    jsonschema.validate(instance=day, schema=_load_schema())
    assert day["schema_version"] == 1
    assert day["summary"]["entries"] == 3
    assert day["summary"]["exits"] == 2
    assert day["summary"]["unique_customers"] == 3
    assert len(day["visits"]) == 3
    assert len(day["tables"]) == 2
    assert day["summary"]["seated_share"] == pytest.approx(2 / 3, abs=1e-3)


def test_entries_exclude_present_at_start() -> None:
    cfg = _make_cfg()
    meta = _make_meta("08:00:00")
    visits = [
        Visit(
            track_id=1,
            enter_t=0.0,
            exit_t=300.0,
            entered_via_door=False,
            exited_via_door=True,
            seated_s=240.0,
            table_id="t1",
            table_s={"t1": 240.0},
        ),
        Visit(
            track_id=2,
            enter_t=120.0,
            exit_t=420.0,
            entered_via_door=True,
            exited_via_door=True,
            seated_s=0.0,
            table_id=None,
            table_s={},
        ),
        Visit(
            track_id=3,
            enter_t=240.0,
            exit_t=600.0,
            entered_via_door=True,
            exited_via_door=True,
            seated_s=300.0,
            table_id="t2",
            table_s={"t2": 300.0},
        ),
    ]
    customers = _standin_customers(visits)

    day = build_day(visits, customers, cfg, meta, seated_threshold_s=60)

    assert day["summary"]["entries"] == 2
    assert len(day["visits"]) == 3


def test_unique_customers_from_mapping() -> None:
    cfg = _make_cfg()
    meta = _make_meta("08:00:00")
    visits = [
        Visit(
            track_id=tid,
            enter_t=tid * 100.0,
            exit_t=tid * 100.0 + 60.0,
            entered_via_door=True,
            exited_via_door=True,
            seated_s=0.0,
            table_id=None,
            table_s={},
        )
        for tid in (1, 2, 3, 4)
    ]
    customers = {1: "C-001", 2: "C-002", 3: "C-001", 4: "C-003"}

    day = build_day(visits, customers, cfg, meta, seated_threshold_s=60)

    assert day["summary"]["unique_customers"] == 3


def test_table_bins_fraction() -> None:
    cfg = _make_cfg()
    meta = _make_meta("07:00:00")
    visits = [
        Visit(
            track_id=1,
            enter_t=0.0,
            exit_t=450.0,  # 07:00:00 to 07:07:30 = 7.5 min
            entered_via_door=True,
            exited_via_door=True,
            seated_s=450.0,
            table_id="t1",
            table_s={"t1": 450.0},
        )
    ]
    customers = {1: "C-001"}

    day = build_day(
        visits,
        customers,
        cfg,
        meta,
        seated_threshold_s=60,
        bin_minutes=15,
        open_close=("07:00", "08:00"),
    )

    t1 = next(t for t in day["tables"] if t["id"] == "t1")
    assert len(t1["bins"]) == 4
    assert t1["bins"][0] == pytest.approx(0.5)
    assert t1["bins"][1:] == [0.0, 0.0, 0.0]


def test_empty_day_valid() -> None:
    cfg = _make_cfg()
    meta = _make_meta("08:00:00")

    day = build_day(
        [],
        {},
        cfg,
        meta,
        seated_threshold_s=60,
        bin_minutes=15,
    )

    jsonschema.validate(instance=day, schema=_load_schema())
    summary = day["summary"]
    assert summary["entries"] == 0
    assert summary["exits"] == 0
    assert summary["unique_customers"] == 0
    assert summary["avg_visit_s"] == 0
    assert summary["median_visit_s"] == 0
    assert summary["avg_seated_s"] == 0
    assert summary["seated_share"] == 0
    assert summary["peak_occupancy"] == 0
    assert summary["table_utilization"] == 0
    assert summary["peak_hour"] == day["meta"]["open"]
    assert summary["peak_occupancy_at"] == day["meta"]["open"]
    assert day["hourly"] == []
    assert day["occupancy"]["series"] == []
    assert day["dwell_histogram"] == []
    assert day["visits"] == []
    assert len(day["tables"]) == 2
    for table in day["tables"]:
        assert table["utilization"] == 0
        assert all(b == 0 for b in table["bins"])


def test_empty_day_with_open_close_has_zero_bins() -> None:
    cfg = _make_cfg()
    meta = _make_meta("08:00:00")

    day = build_day(
        [],
        {},
        cfg,
        meta,
        seated_threshold_s=60,
        bin_minutes=15,
        open_close=("08:00", "09:00"),
    )

    jsonschema.validate(instance=day, schema=_load_schema())
    assert day["meta"]["open"] == "08:00"
    assert day["meta"]["close"] == "09:00"
    assert day["summary"]["peak_hour"] == "08:00"
    assert day["summary"]["peak_occupancy_at"] == "08:00"
    for table in day["tables"]:
        assert table["bins"] == [0.0, 0.0, 0.0, 0.0]


def test_custom_bin_minutes_and_auto_open_close() -> None:
    cfg = _make_cfg()
    meta = _make_meta("08:05:00")
    visits = [
        Visit(
            track_id=1,
            enter_t=0.0,  # 08:05:00 -> rounds down to 08:00
            exit_t=2100.0,  # 08:40:00 -> rounds up to 09:00 with bin_minutes=30
            entered_via_door=True,
            exited_via_door=True,
            seated_s=1800.0,
            table_id="t1",
            table_s={"t1": 1800.0},
        )
    ]

    day = build_day(
        visits,
        {1: "C-001"},
        cfg,
        meta,
        seated_threshold_s=60,
        bin_minutes=30,
    )

    jsonschema.validate(instance=day, schema=_load_schema())
    assert day["meta"]["open"] == "08:00"
    assert day["meta"]["close"] == "09:00"
    assert day["occupancy"]["bin_minutes"] == 30
    assert len(day["occupancy"]["series"]) == 2
    assert len(day["tables"][0]["bins"]) == 2


def test_occupancy_counts_concurrent_not_sequential() -> None:
    cfg = _make_cfg()
    meta = _make_meta("08:00:00")
    visits = [
        # Two sequential takeaway visits inside [08:00, 08:15) -> peak concurrent is 1
        Visit(
            track_id=1,
            enter_t=0.0,
            exit_t=240.0,
            entered_via_door=True,
            exited_via_door=True,
            seated_s=0.0,
            table_id=None,
            table_s={},
        ),
        Visit(
            track_id=2,
            enter_t=300.0,
            exit_t=540.0,
            entered_via_door=True,
            exited_via_door=True,
            seated_s=0.0,
            table_id=None,
            table_s={},
        ),
        # Two overlapping visits inside [08:15, 08:30) -> peak concurrent is 2
        Visit(
            track_id=3,
            enter_t=900.0,
            exit_t=1500.0,
            entered_via_door=True,
            exited_via_door=True,
            seated_s=480.0,
            table_id="t1",
            table_s={"t1": 480.0},
        ),
        Visit(
            track_id=4,
            enter_t=1100.0,
            exit_t=1700.0,
            entered_via_door=True,
            exited_via_door=True,
            seated_s=0.0,
            table_id=None,
            table_s={},
        ),
    ]

    day = build_day(
        visits,
        _standin_customers(visits),
        cfg,
        meta,
        seated_threshold_s=60,
        bin_minutes=15,
        open_close=("08:00", "08:30"),
    )

    assert day["occupancy"]["series"][0] == {"t": "08:00", "people": 1, "seated": 0}
    assert day["occupancy"]["series"][1] == {"t": "08:15", "people": 2, "seated": 1}
    assert day["summary"]["peak_occupancy"] == 2
    assert day["summary"]["peak_occupancy_at"] == "08:15"


def test_peak_hour_tie_picks_earliest() -> None:
    cfg = _make_cfg()
    meta = _make_meta("08:00:00")
    visits = [
        Visit(
            track_id=1,
            enter_t=60.0,  # 08:01
            exit_t=360.0,
            entered_via_door=True,
            exited_via_door=True,
            seated_s=0.0,
            table_id=None,
            table_s={},
        ),
        Visit(
            track_id=2,
            enter_t=3660.0,  # 09:01
            exit_t=3960.0,
            entered_via_door=True,
            exited_via_door=True,
            seated_s=0.0,
            table_id=None,
            table_s={},
        ),
    ]

    day = build_day(
        visits,
        _standin_customers(visits),
        cfg,
        meta,
        seated_threshold_s=60,
        open_close=("08:00", "10:00"),
    )

    assert day["summary"]["peak_hour"] == "08:00"
