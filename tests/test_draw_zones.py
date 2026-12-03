"""Tests for zone YAML serialization, interactive drawer state, and ``seatwise draw-zones`` CLI."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import cv2
import numpy as np
import pytest

from seatwise import cli
from seatwise.config import CameraConfig, ConfigError, Line, Table, load_config
from seatwise.draw_zones import ZoneDrawerState, read_first_frame, zones_to_yaml


def test_zones_yaml_roundtrip(tmp_path: Path) -> None:
    expected = CameraConfig(
        name="cafe-front",
        frame_size=(1280, 720),
        entrance=Line(a=(100.0, 50.0), b=(100.0, 400.0), inside=1),
        tables=[
            Table(
                id="t1",
                label="Window 1",
                seats=2,
                polygon=[(200.0, 200.0), (350.0, 200.0), (350.0, 350.0), (200.0, 350.0)],
            ),
            Table(
                id="t2",
                label="Corner: 2",
                seats=4,
                polygon=[(500.5, 200.25), (700.0, 200.0), (700.0, 400.0), (500.0, 400.0)],
            ),
        ],
    )

    yaml_text = zones_to_yaml(
        expected.name,
        expected.frame_size,
        expected.entrance,
        expected.tables,
    )
    out_path = tmp_path / "zones.yaml"
    out_path.write_text(yaml_text, encoding="utf-8")

    loaded = load_config(out_path, frame_size=expected.frame_size)
    assert loaded == expected


def test_zones_yaml_roundtrip_without_entrance_or_tables(tmp_path: Path) -> None:
    expected = CameraConfig(
        name="quiet-cam",
        frame_size=(640, 480),
        entrance=None,
        tables=[],
    )

    yaml_text = zones_to_yaml(
        expected.name,
        expected.frame_size,
        expected.entrance,
        expected.tables,
    )
    out_path = tmp_path / "zones.yaml"
    out_path.write_text(yaml_text, encoding="utf-8")

    loaded = load_config(out_path, frame_size=expected.frame_size)
    assert loaded == expected


def test_zones_to_yaml_rejects_invalid_inputs() -> None:
    with pytest.raises(ConfigError):
        zones_to_yaml("", (640, 480), None, [])

    with pytest.raises(ConfigError):
        zones_to_yaml("cam", (0, 480), None, [])

    with pytest.raises(ConfigError):
        zones_to_yaml(
            "cam",
            (640, 480),
            Line(a=(10.0, 10.0), b=(10.0, 10.0), inside=1),
            [],
        )

    with pytest.raises(ConfigError):
        zones_to_yaml(
            "cam",
            (640, 480),
            None,
            [Table(id="t1", label="Bad", seats=2, polygon=[(10.0, 10.0), (20.0, 20.0)])],
        )

    with pytest.raises(ConfigError):
        zones_to_yaml(
            "cam",
            (640, 480),
            None,
            [
                Table(
                    id="t1",
                    label="Out of bounds",
                    seats=2,
                    polygon=[(10.0, 10.0), (900.0, 10.0), (900.0, 100.0)],
                )
            ],
        )


def test_zone_drawer_state_entrance_table_and_save(tmp_path: Path) -> None:
    out_path = tmp_path / "nested" / "zones.yaml"
    state = ZoneDrawerState(name="demo-cam", frame_size=(320, 240), out_path=out_path)

    # Set entrance: 2 endpoints + 1 click on the inside side.
    state.start_entrance()
    assert state.mode == "entrance"
    state.add_point((0.0, 80.0))
    state.add_point((320.0, 80.0))
    # Collinear click is rejected and stays in entrance mode.
    msg = state.add_point((160.0, 80.0))
    assert "on the entrance line" in msg.lower()
    assert state.mode == "entrance"
    assert state.entrance is None

    # Valid inside click below y=80 -> inside == +1 for (0,80)->(320,80).
    state.add_point((160.0, 160.0))
    assert state.mode == "idle"
    assert state.entrance == Line(a=(0.0, 80.0), b=(320.0, 80.0), inside=1)

    # Add table: need at least 3 points before finishing.
    state.start_table()
    assert state.mode == "table"
    state.add_point((100.0, 140.0))
    state.add_point((220.0, 140.0))
    assert state.finish_table(label="Window", seats=2) is None
    assert state.mode == "table"

    state.add_point((220.0, 220.0))
    state.add_point((100.0, 220.0))
    table = state.finish_table(label="Window", seats=2)
    assert table is not None
    assert table.id == "t1"
    assert table.label == "Window"
    assert table.seats == 2
    assert state.mode == "idle"
    assert len(state.tables) == 1

    saved_path = state.save()
    assert saved_path == out_path
    loaded = load_config(out_path, frame_size=(320, 240))
    assert loaded.name == "demo-cam"
    assert loaded.entrance == Line(a=(0.0, 80.0), b=(320.0, 80.0), inside=1)
    assert loaded.tables == [table]


def test_read_first_frame_and_cli_draw_zones(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    video_path = tmp_path / "clip.mp4"
    fourcc = cv2.VideoWriter_fourcc(*"mp4v")
    writer = cv2.VideoWriter(str(video_path), fourcc, 5.0, (160, 120))
    try:
        frame = np.full((120, 160, 3), 42, dtype=np.uint8)
        writer.write(frame)
    finally:
        writer.release()

    first, size = read_first_frame(video_path)
    assert size == (160, 120)
    assert first.shape == (120, 160, 3)

    captured: dict[str, Any] = {}

    def _fake_draw_zones(video: Path, out: Path, *, name: str | None = None) -> Path:
        captured["video"] = video
        captured["out"] = out
        captured["name"] = name
        return out

    monkeypatch.setattr(cli, "draw_zones_interactive", _fake_draw_zones)

    out_yaml = tmp_path / "zones.yaml"
    rc = cli.main(["draw-zones", str(video_path), "--out", str(out_yaml), "--name", "front"])
    assert rc == 0
    assert captured == {"video": video_path, "out": out_yaml, "name": "front"}
