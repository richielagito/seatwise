"""Interactive zone authoring helper and YAML serializer for camera configs."""

from __future__ import annotations

import math
from collections.abc import Callable
from pathlib import Path
from typing import Any, Literal

import cv2
import numpy as np
import yaml

from seatwise.config import ConfigError, Line, Table
from seatwise.geometry import Point, side_of_line

DrawerMode = Literal["idle", "entrance", "table"]

_NON_INTERACTIVE_BACKENDS = {"agg", "cairo", "pdf", "pgf", "ps", "svg", "template"}


def _format_coord(value: float) -> int | float:
    coord = float(value)
    if not math.isfinite(coord):
        raise ConfigError(f"Coordinate must be finite, got {value!r}.")
    if coord.is_integer():
        return int(coord)
    return coord


def _validate_point_in_frame(point: Point, frame_size: tuple[int, int], zone_name: str) -> None:
    w, h = frame_size
    x, y = point
    if not (math.isfinite(x) and math.isfinite(y)):
        raise ConfigError(f"Zone '{zone_name}' contains a non-finite point: {point!r}.")
    if not (0.0 <= x <= w and 0.0 <= y <= h):
        raise ConfigError(
            f"Zone '{zone_name}' has point ({x:g}, {y:g}) outside frame size {w}x{h}."
        )


def zones_to_yaml(
    name: str,
    frame_size: tuple[int, int],
    entrance: Line | None,
    tables: list[Table],
) -> str:
    """Serialize camera zones to YAML matching ``seatwise.config.load_config``."""
    if not isinstance(name, str) or not name.strip():
        raise ConfigError("Config must include a non-empty string 'name'.")

    if len(frame_size) != 2:
        raise ConfigError(f"frame_size must be a (width, height) pair, got {frame_size!r}.")
    w, h = frame_size
    if (
        isinstance(w, bool)
        or isinstance(h, bool)
        or not isinstance(w, int)
        or not isinstance(h, int)
    ):
        raise ConfigError(f"frame_size values must be integers, got {frame_size!r}.")
    if w <= 0 or h <= 0:
        raise ConfigError(f"frame_size dimensions must be positive, got {w}x{h}.")

    entrance_data: dict[str, Any] | None = None
    if entrance is not None:
        if entrance.a == entrance.b:
            raise ConfigError("Zone 'entrance' endpoints 'a' and 'b' must be distinct.")
        _validate_point_in_frame(entrance.a, frame_size, "entrance")
        _validate_point_in_frame(entrance.b, frame_size, "entrance")
        if isinstance(entrance.inside, bool) or entrance.inside not in (-1, 1):
            raise ConfigError(
                f"Zone 'entrance' field 'inside' must be 1 or -1, got {entrance.inside!r}."
            )
        entrance_data = {
            "a": [_format_coord(entrance.a[0]), _format_coord(entrance.a[1])],
            "b": [_format_coord(entrance.b[0]), _format_coord(entrance.b[1])],
            "inside": int(entrance.inside),
        }

    tables_data: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for table in tables:
        table_id = str(table.id).strip()
        if not table_id:
            raise ConfigError("Each table must have a non-empty 'id'.")
        if table_id in seen_ids:
            raise ConfigError(f"Duplicate table id '{table_id}'.")
        seen_ids.add(table_id)

        if isinstance(table.seats, bool) or not isinstance(table.seats, int) or table.seats < 0:
            raise ConfigError(f"Table '{table_id}' seats must be a non-negative integer.")
        if len(table.polygon) < 3:
            raise ConfigError(f"Table '{table_id}' polygon must have at least 3 points.")

        polygon_data: list[list[int | float]] = []
        for pt in table.polygon:
            _validate_point_in_frame(pt, frame_size, table_id)
            polygon_data.append([_format_coord(pt[0]), _format_coord(pt[1])])

        tables_data.append(
            {
                "id": table_id,
                "label": str(table.label),
                "seats": int(table.seats),
                "polygon": polygon_data,
            }
        )

    payload: dict[str, Any] = {
        "name": name,
        "frame_size": [w, h],
        "entrance": entrance_data,
        "tables": tables_data,
    }
    return yaml.safe_dump(payload, sort_keys=False)


def read_first_frame(video_path: Path) -> tuple[np.ndarray, tuple[int, int]]:
    """Read the first BGR frame of ``video_path`` and return ``(frame, (width, height))``."""
    path = Path(video_path)
    if not path.exists():
        raise FileNotFoundError(f"Video file not found: {path}")

    cap = cv2.VideoCapture(str(path))
    if not cap.isOpened():
        cap.release()
        raise RuntimeError(f"Could not open video: {path}")

    try:
        ok, frame = cap.read()
    finally:
        cap.release()

    if not ok or frame is None:
        raise RuntimeError(f"Could not read first frame from video: {path}")

    h, w = frame.shape[:2]
    return frame, (int(w), int(h))


class ZoneDrawerState:
    """Pure state machine for interactive entrance and table zone authoring."""

    def __init__(self, name: str, frame_size: tuple[int, int], out_path: Path) -> None:
        self.name = name
        self.frame_size = frame_size
        self.out_path = Path(out_path)
        self.entrance: Line | None = None
        self.tables: list[Table] = []
        self.mode: DrawerMode = "idle"
        self.draft_points: list[Point] = []
        self.status = "Press [e] to set entrance, [t] to add a table, [s] to save, [q] to quit."

    def _clamp(self, pt: Point) -> Point:
        w, h = self.frame_size
        x = min(max(float(pt[0]), 0.0), float(w))
        y = min(max(float(pt[1]), 0.0), float(h))
        return (x, y)

    def _next_table_id(self) -> str:
        existing = {t.id for t in self.tables}
        index = len(self.tables) + 1
        while f"t{index}" in existing:
            index += 1
        return f"t{index}"

    def start_entrance(self) -> str:
        self.mode = "entrance"
        self.draft_points.clear()
        self.status = (
            "Entrance mode: click endpoint A, endpoint B, then a point on the INSIDE side."
        )
        return self.status

    def start_table(self) -> str:
        self.mode = "table"
        self.draft_points.clear()
        self.status = "Table mode: click polygon vertices (>= 3), then press Enter to close."
        return self.status

    def cancel(self) -> str:
        self.mode = "idle"
        self.draft_points.clear()
        self.status = "Cancelled current drawing."
        return self.status

    def undo_point(self) -> str:
        if self.draft_points:
            self.draft_points.pop()
            self.status = f"Removed last point ({len(self.draft_points)} remaining)."
        return self.status

    def add_point(self, pt: Point) -> str:
        if self.mode == "idle":
            self.status = "Press [e] for entrance or [t] for table before clicking."
            return self.status

        clamped = self._clamp(pt)

        if self.mode == "entrance":
            if len(self.draft_points) == 0:
                self.draft_points.append(clamped)
                self.status = (
                    f"Entrance A set at ({clamped[0]:g}, {clamped[1]:g}). Click endpoint B."
                )
                return self.status

            if len(self.draft_points) == 1:
                if clamped == self.draft_points[0]:
                    self.status = "Endpoint B must differ from endpoint A. Click again."
                    return self.status
                self.draft_points.append(clamped)
                self.status = (
                    f"Entrance B set at ({clamped[0]:g}, {clamped[1]:g}). "
                    "Click a point on the INSIDE side."
                )
                return self.status

            a, b = self.draft_points[0], self.draft_points[1]
            inside = side_of_line(clamped, a, b)
            if inside == 0:
                self.status = "Point is on the entrance line; click clearly on the inside side."
                return self.status

            self.entrance = Line(a=a, b=b, inside=inside)
            self.draft_points.clear()
            self.mode = "idle"
            self.status = (
                f"Entrance saved (inside={inside:+d}). Press [t] to add a table or [s] to save."
            )
            return self.status

        self.draft_points.append(clamped)
        self.status = (
            f"Table point {len(self.draft_points)} added ({clamped[0]:g}, {clamped[1]:g}). "
            "Press Enter to close."
        )
        return self.status

    def finish_table(self, label: str, seats: int) -> Table | None:
        if self.mode != "table" or len(self.draft_points) < 3:
            self.status = "Need at least 3 points to close a table polygon."
            return None

        table_id = self._next_table_id()
        clean_label = label.strip() or f"Table {len(self.tables) + 1}"
        table = Table(
            id=table_id,
            label=clean_label,
            seats=seats,
            polygon=list(self.draft_points),
        )
        self.tables.append(table)
        self.draft_points.clear()
        self.mode = "idle"
        self.status = f"Added {table.id} ({table.label}, {table.seats} seats)."
        return table

    def save(self) -> Path:
        yaml_text = zones_to_yaml(
            name=self.name,
            frame_size=self.frame_size,
            entrance=self.entrance,
            tables=self.tables,
        )
        self.out_path.parent.mkdir(parents=True, exist_ok=True)
        self.out_path.write_text(yaml_text, encoding="utf-8")
        self.status = f"Saved {self.out_path} ({len(self.tables)} tables)."
        return self.out_path


def _prompt_table_details(
    default_label: str,
    input_fn: Callable[[str], str] = input,
) -> tuple[str, int]:
    try:
        raw_label = input_fn(f"Table label [{default_label}]: ").strip()
    except EOFError:
        return default_label, 2
    label = raw_label or default_label

    while True:
        try:
            raw_seats = input_fn("Seats [2]: ").strip()
        except EOFError:
            return label, 2
        if not raw_seats:
            return label, 2
        try:
            seats = int(raw_seats)
        except ValueError:
            print("Please enter a non-negative integer for seats.")
            continue
        if seats < 0:
            print("Seats must be >= 0.")
            continue
        return label, seats


def _inside_normal_arrow(line: Line, length: float = 36.0) -> tuple[Point, Point]:
    mx = (line.a[0] + line.b[0]) / 2.0
    my = (line.a[1] + line.b[1]) / 2.0
    dx = line.b[0] - line.a[0]
    dy = line.b[1] - line.a[1]
    norm = math.hypot(dx, dy)
    if norm == 0:
        return (mx, my), (mx, my)
    nx, ny = -dy / norm, dx / norm
    candidate = (mx + nx * length, my + ny * length)
    if side_of_line(candidate, line.a, line.b) != line.inside:
        nx, ny = -nx, -ny
        candidate = (mx + nx * length, my + ny * length)
    return (mx, my), candidate


def draw_zones_interactive(
    video_path: Path,
    out_path: Path,
    *,
    name: str | None = None,
    input_fn: Callable[[str], str] = input,
) -> Path:
    """Open the first video frame in an interactive matplotlib window to author ``zones.yaml``.

    Because the core package installs ``opencv-python-headless`` (no ``cv2.imshow``),
    this helper uses matplotlib's interactive GUI window (optional ``gui`` extra).
    """
    frame_bgr, frame_size = read_first_frame(video_path)
    frame_rgb = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB)
    cam_name = (name or "").strip() or Path(video_path).stem or "camera"
    state = ZoneDrawerState(name=cam_name, frame_size=frame_size, out_path=out_path)

    try:
        import matplotlib
        import matplotlib.pyplot as plt
        from matplotlib.patches import Polygon as MplPolygon
    except ImportError as exc:
        raise RuntimeError(
            "Interactive zone drawing requires matplotlib. "
            "Install with: uv sync --extra gui"
        ) from exc

    backend = matplotlib.get_backend().lower()
    if backend in _NON_INTERACTIVE_BACKENDS:
        raise RuntimeError(
            f"Matplotlib backend {backend!r} is non-interactive; "
            "run in a desktop environment with a GUI backend (e.g. TkAgg) to draw zones."
        )

    fig, ax = plt.subplots(figsize=(10, 6))
    manager = fig.canvas.manager
    if manager is not None:
        if hasattr(manager, "set_window_title"):
            manager.set_window_title(f"Seatwise draw-zones — {cam_name}")
        key_handler_id = getattr(manager, "key_press_handler_id", None)
        if key_handler_id is not None:
            fig.canvas.mpl_disconnect(key_handler_id)

    def _redraw() -> None:
        ax.clear()
        ax.imshow(frame_rgb)
        ax.set_xlim(0, frame_size[0])
        ax.set_ylim(frame_size[1], 0)

        if state.entrance is not None:
            e = state.entrance
            ax.plot([e.a[0], e.b[0]], [e.a[1], e.b[1]], color="#10b981", linewidth=2.5)
            ax.scatter([e.a[0], e.b[0]], [e.a[1], e.b[1]], color="#10b981", s=36, zorder=5)
            start, end = _inside_normal_arrow(e)
            ax.annotate(
                "",
                xy=end,
                xytext=start,
                arrowprops={"arrowstyle": "->", "color": "#10b981", "lw": 2.0},
            )
            ax.text(
                end[0],
                end[1],
                "inside",
                color="#10b981",
                fontsize=9,
                fontweight="bold",
                bbox={"facecolor": "#09090b", "alpha": 0.7, "edgecolor": "none", "pad": 2},
            )

        for table in state.tables:
            poly = MplPolygon(
                table.polygon,
                closed=True,
                facecolor=(0.96, 0.62, 0.04, 0.25),
                edgecolor="#f59e0b",
                linewidth=2.0,
            )
            ax.add_patch(poly)
            cx = sum(p[0] for p in table.polygon) / len(table.polygon)
            cy = sum(p[1] for p in table.polygon) / len(table.polygon)
            ax.text(
                cx,
                cy,
                f"{table.id}: {table.label} ({table.seats})",
                color="#ffffff",
                fontsize=8,
                ha="center",
                va="center",
                bbox={"facecolor": "#09090b", "alpha": 0.75, "edgecolor": "none", "pad": 2},
            )

        if state.draft_points:
            xs = [p[0] for p in state.draft_points]
            ys = [p[1] for p in state.draft_points]
            ax.plot(
                xs,
                ys,
                color="#38bdf8",
                linewidth=2.0,
                linestyle="--",
                marker="o",
                markersize=5,
            )

        ax.set_title(
            f"[{state.mode.upper()}] {state.status}\n"
            "Keys: [e] entrance  [t] table  [Enter] close table  "
            "[Backspace] undo  [Esc] cancel  [s] save  [q] quit",
            fontsize=9,
        )
        fig.canvas.draw_idle()

    def _on_click(event: Any) -> None:
        if event.inaxes is not ax or event.button != 1:
            return
        if event.xdata is None or event.ydata is None:
            return
        toolbar = getattr(fig.canvas, "toolbar", None)
        if toolbar is not None and getattr(toolbar, "mode", ""):
            return
        pt = (float(round(event.xdata)), float(round(event.ydata)))
        msg = state.add_point(pt)
        print(msg)
        _redraw()

    def _on_key(event: Any) -> None:
        key = (event.key or "").lower()
        if key == "e":
            print(state.start_entrance())
            _redraw()
        elif key == "t":
            print(state.start_table())
            _redraw()
        elif key in ("enter", "return"):
            if state.mode == "table":
                if len(state.draft_points) < 3:
                    print(state.finish_table("", 0) or state.status)
                    _redraw()
                    return
                default_label = f"Table {len(state.tables) + 1}"
                print(f"\nClosing table polygon ({len(state.draft_points)} points):")
                label, seats = _prompt_table_details(default_label, input_fn=input_fn)
                state.finish_table(label=label, seats=seats)
                print(state.status)
                _redraw()
        elif key == "backspace":
            print(state.undo_point())
            _redraw()
        elif key == "escape":
            print(state.cancel())
            _redraw()
        elif key == "s":
            state.save()
            print(state.status)
            _redraw()
        elif key == "q":
            plt.close(fig)

    fig.canvas.mpl_connect("button_press_event", _on_click)
    fig.canvas.mpl_connect("key_press_event", _on_key)

    print(state.status)
    _redraw()
    plt.tight_layout()
    plt.show()
    return state.out_path
