"""Pure-Python 2D geometry helpers for bounding boxes, lines, and zone polygons."""

from __future__ import annotations

Point = tuple[float, float]
BBox = tuple[float, float, float, float]


def anchor(bbox: BBox) -> Point:
    """Return the bottom-centre point (feet) of an (x1, y1, x2, y2) bounding box."""
    x1, _y1, x2, y2 = bbox
    return ((x1 + x2) / 2.0, float(y2))


def point_in_polygon(p: Point, polygon: list[Point]) -> bool:
    """Return True if point p lies inside polygon using ray casting."""
    if len(polygon) < 3:
        return False

    px, py = p
    inside = False
    n = len(polygon)
    j = n - 1
    for i in range(n):
        xi, yi = polygon[i]
        xj, yj = polygon[j]
        if (yi > py) != (yj > py):
            x_intersect = (xj - xi) * (py - yi) / (yj - yi) + xi
            if px < x_intersect:
                inside = not inside
        j = i
    return inside


def side_of_line(p: Point, a: Point, b: Point) -> int:
    """Return +1, -1, or 0 for the sign of the 2D cross product (b - a) x (p - a)."""
    cross = (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0])
    if cross > 0:
        return 1
    if cross < 0:
        return -1
    return 0
