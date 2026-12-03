"""Camera zone configuration dataclasses and YAML loader."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from seatwise.geometry import Point


class ConfigError(ValueError):
    """Raised when a camera zone configuration file is invalid or incompatible."""


@dataclass(frozen=True)
class Line:
    """Directed entrance line; ``inside`` (+1 or -1) marks the cafe interior side."""

    a: Point
    b: Point
    inside: int


@dataclass(frozen=True)
class Table:
    """A seated table zone defined by a pixel-coordinate polygon."""

    id: str
    label: str
    seats: int
    polygon: list[Point]


@dataclass(frozen=True)
class CameraConfig:
    """Validated per-camera geometry configuration."""

    name: str
    frame_size: tuple[int, int]
    entrance: Line | None
    tables: list[Table]


def _parse_point(raw: Any, zone_name: str) -> Point:
    if not isinstance(raw, (list, tuple)) or len(raw) != 2:
        raise ConfigError(f"Zone '{zone_name}' contains an invalid point: {raw!r}")
    x, y = raw
    if (
        isinstance(x, bool)
        or isinstance(y, bool)
        or not isinstance(x, (int, float))
        or not isinstance(y, (int, float))
    ):
        raise ConfigError(f"Zone '{zone_name}' point coordinates must be numbers: {raw!r}")
    return (float(x), float(y))


def _validate_point_in_frame(point: Point, frame_size: tuple[int, int], zone_name: str) -> None:
    w, h = frame_size
    x, y = point
    if not (0.0 <= x <= w and 0.0 <= y <= h):
        raise ConfigError(
            f"Zone '{zone_name}' has point ({x:g}, {y:g}) outside frame size {w}x{h}."
        )


def _parse_frame_size(raw: Any) -> tuple[int, int]:
    if not isinstance(raw, (list, tuple)) or len(raw) != 2:
        raise ConfigError(f"frame_size must be a [width, height] pair, got {raw!r}.")
    w, h = raw
    if (
        isinstance(w, bool)
        or isinstance(h, bool)
        or not isinstance(w, int)
        or not isinstance(h, int)
    ):
        raise ConfigError(f"frame_size values must be integers, got {raw!r}.")
    if w <= 0 or h <= 0:
        raise ConfigError(f"frame_size dimensions must be positive, got {w}x{h}.")
    return (w, h)


def _parse_entrance(raw: Any, frame_size: tuple[int, int]) -> Line | None:
    if raw is None:
        return None
    if not isinstance(raw, dict):
        raise ConfigError("Zone 'entrance' must be a mapping with keys 'a', 'b', and 'inside'.")
    for key in ("a", "b", "inside"):
        if key not in raw:
            raise ConfigError(f"Zone 'entrance' is missing required key '{key}'.")

    a = _parse_point(raw["a"], "entrance")
    b = _parse_point(raw["b"], "entrance")
    if a == b:
        raise ConfigError("Zone 'entrance' endpoints 'a' and 'b' must be distinct.")
    _validate_point_in_frame(a, frame_size, "entrance")
    _validate_point_in_frame(b, frame_size, "entrance")

    inside = raw["inside"]
    if isinstance(inside, bool) or inside not in (-1, 1):
        raise ConfigError(f"Zone 'entrance' field 'inside' must be 1 or -1, got {inside!r}.")

    return Line(a=a, b=b, inside=int(inside))


def _parse_tables(raw: Any, frame_size: tuple[int, int]) -> list[Table]:
    if raw is None:
        return []
    if not isinstance(raw, list):
        raise ConfigError("'tables' must be a list of table definitions.")

    tables: list[Table] = []
    seen_ids: set[str] = set()
    for item in raw:
        if not isinstance(item, dict):
            raise ConfigError(f"Each table entry must be a mapping, got {item!r}.")
        for key in ("id", "label", "seats", "polygon"):
            if key not in item:
                raise ConfigError(f"Table entry is missing required key '{key}': {item!r}.")

        raw_id = item["id"]
        if raw_id is None or not str(raw_id).strip():
            raise ConfigError(f"Table entry must have a non-empty 'id': {item!r}.")
        table_id = str(raw_id)
        if table_id in seen_ids:
            raise ConfigError(f"Duplicate table id '{table_id}'.")
        seen_ids.add(table_id)

        label = str(item["label"])
        seats = item["seats"]
        if isinstance(seats, bool) or not isinstance(seats, int) or seats < 0:
            raise ConfigError(f"Table '{table_id}' seats must be a non-negative integer.")

        raw_polygon = item["polygon"]
        if not isinstance(raw_polygon, list) or len(raw_polygon) < 3:
            raise ConfigError(f"Table '{table_id}' polygon must have at least 3 points.")

        polygon: list[Point] = []
        for raw_pt in raw_polygon:
            pt = _parse_point(raw_pt, table_id)
            _validate_point_in_frame(pt, frame_size, table_id)
            polygon.append(pt)

        tables.append(Table(id=table_id, label=label, seats=seats, polygon=polygon))

    return tables


def load_config(path: Path, frame_size: tuple[int, int] | None = None) -> CameraConfig:
    """Load and validate a camera zones YAML configuration file."""
    cfg_path = Path(path)
    try:
        content = cfg_path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ConfigError(f"Could not read config file '{cfg_path}': {exc}") from exc

    try:
        data = yaml.safe_load(content)
    except yaml.YAMLError as exc:
        raise ConfigError(f"Could not parse YAML in config file '{cfg_path}': {exc}") from exc
    if not isinstance(data, dict):
        raise ConfigError(f"Config file '{cfg_path}' must contain a YAML mapping.")

    if "name" not in data or not isinstance(data["name"], str) or not data["name"].strip():
        raise ConfigError("Config must include a non-empty string 'name'.")
    if "frame_size" not in data:
        raise ConfigError("Config must include 'frame_size: [width, height]'.")

    file_frame_size = _parse_frame_size(data["frame_size"])
    if frame_size is not None and frame_size != file_frame_size:
        fw, fh = file_frame_size
        vw, vh = frame_size
        raise ConfigError(
            f"Config frame_size {fw}x{fh} does not match video frame size {vw}x{vh}."
        )

    entrance = _parse_entrance(data.get("entrance"), file_frame_size)
    tables = _parse_tables(data.get("tables"), file_frame_size)

    return CameraConfig(
        name=data["name"],
        frame_size=file_frame_size,
        entrance=entrance,
        tables=tables,
    )
