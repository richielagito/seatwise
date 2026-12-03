"""Seatwise: open-source cafe CCTV customer analytics."""

from seatwise.config import CameraConfig, ConfigError, Line, Table, load_config
from seatwise.geometry import BBox, Point, anchor, point_in_polygon, side_of_line

__all__ = [
    "BBox",
    "CameraConfig",
    "ConfigError",
    "Line",
    "Point",
    "Table",
    "anchor",
    "load_config",
    "point_in_polygon",
    "side_of_line",
]
