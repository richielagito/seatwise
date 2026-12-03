"""Tests for scripts/make_sample_day.py."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import jsonschema

REPO_ROOT = Path(__file__).resolve().parents[1]
SCHEMA_PATH = REPO_ROOT / "tests" / "fixtures" / "day.schema.json"
SCRIPT_PATH = REPO_ROOT / "scripts" / "make_sample_day.py"


def _load_sample_day_module():
    spec = importlib.util.spec_from_file_location("make_sample_day", SCRIPT_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _make_clip_day() -> dict:
    return {
        "schema_version": 1,
        "meta": {
            "venue": "Demo Bistro",
            "camera": "Main Room",
            "date": "2026-11-28",
            "open": "12:00",
            "close": "12:15",
            "timezone": "Europe/Paris",
            "source": {
                "title": "Test Cafe Clip",
                "url": "https://example.com/clip",
                "license": "CC0",
            },
            "pipeline": {
                "version": "0.0.1",
                "detector": "RF-DETR base",
                "tracker": "ByteTrack",
                "reid": "HSV histogram",
                "fps_sampled": 10,
            },
            "seated_threshold_s": 2.0,
            "video": {
                "src": "video/annotated.mp4",
                "poster": "video/poster.jpg",
                "clock_start": "12:00:00",
                "speed": 1,
            },
        },
        "summary": {
            "entries": 2,
            "exits": 1,
            "unique_customers": 3,
            "avg_visit_s": 10.0,
            "median_visit_s": 10.0,
            "avg_seated_s": 8.0,
            "seated_share": 0.6667,
            "peak_hour": "12:00",
            "peak_occupancy": 3,
            "peak_occupancy_at": "12:00",
            "table_utilization": 0.1,
        },
        "hourly": [
            {
                "hour": "12:00",
                "entries": 2,
                "exits": 1,
                "avg_occupancy": 3.0,
                "max_occupancy": 3,
            }
        ],
        "occupancy": {
            "bin_minutes": 15,
            "series": [{"t": "12:00", "people": 3, "seated": 2}],
        },
        "tables": [
            {"id": "t1", "label": "Table 1", "seats": 4, "utilization": 0.1, "bins": [0.1]},
            {"id": "t2", "label": "Table 2", "seats": 2, "utilization": 0.0, "bins": [0.0]},
        ],
        "dwell_histogram": [
            {"label": "<5m", "min_s": 0, "max_s": 300, "seated": 2, "not_seated": 1},
            {"label": "5–15m", "min_s": 300, "max_s": 900, "seated": 0, "not_seated": 0},
            {"label": "15–30m", "min_s": 900, "max_s": 1800, "seated": 0, "not_seated": 0},
            {"label": "30–60m", "min_s": 1800, "max_s": 3600, "seated": 0, "not_seated": 0},
            {"label": "60–90m", "min_s": 3600, "max_s": 5400, "seated": 0, "not_seated": 0},
            {"label": "90m+", "min_s": 5400, "max_s": None, "seated": 0, "not_seated": 0},
        ],
        "visits": [
            {
                "id": "V-001",
                "customer": "C-001",
                "enter": "12:00:01",
                "exit": "12:00:11",
                "duration_s": 10.0,
                "seated_s": 8.0,
                "table": "t1",
            },
            {
                "id": "V-002",
                "customer": "C-002",
                "enter": "12:00:02",
                "exit": "12:00:12",
                "duration_s": 10.0,
                "seated_s": 8.0,
                "table": "t1",
            },
            {
                "id": "V-003",
                "customer": "C-003",
                "enter": "12:00:03",
                "exit": "12:00:13",
                "duration_s": 10.0,
                "seated_s": 0.0,
                "table": None,
            },
        ],
    }


def test_sample_day_marked_and_keeps_clip_visits(tmp_path: Path) -> None:
    clip_day = _make_clip_day()
    src_path = tmp_path / "clip_day.json"
    out_path = tmp_path / "sample_day.json"
    src_path.write_text(json.dumps(clip_day, indent=2), encoding="utf-8")

    mod = _load_sample_day_module()
    rc = mod.main(["--from", str(src_path), "--out", str(out_path), "--seed", "7"])
    assert rc == 0
    assert out_path.exists()

    result = json.loads(out_path.read_text(encoding="utf-8"))
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    jsonschema.validate(instance=result, schema=schema)

    assert result["meta"]["sample_day"] is True
    assert result["meta"]["open"] == "08:00"
    assert result["meta"]["close"] == "20:00"
    assert result["meta"]["source"] == clip_day["meta"]["source"]
    assert result["meta"]["pipeline"] == clip_day["meta"]["pipeline"]
    assert result["meta"]["video"] == clip_day["meta"]["video"]

    out_visit_ids = {v["id"] for v in result["visits"]}
    for real_visit in clip_day["visits"]:
        assert real_visit["id"] in out_visit_ids

    assert len(result["visits"]) > len(clip_day["visits"])
    assert len(result["hourly"]) == 12
    assert len(result["occupancy"]["series"]) == 48
    assert all(len(t["bins"]) == 48 for t in result["tables"])
