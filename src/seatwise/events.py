"""Events engine: converts per-frame track observations into customer visits."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass

from seatwise.config import CameraConfig, Line, Table
from seatwise.geometry import BBox, Point, anchor, point_in_polygon, side_of_line


@dataclass(frozen=True)
class Observation:
    """Single tracked person detection at ``t`` seconds from video start."""

    t: float
    track_id: int
    bbox: BBox


@dataclass
class Visit:
    """Aggregated visit metrics for a single track."""

    track_id: int
    enter_t: float
    exit_t: float
    entered_via_door: bool
    exited_via_door: bool
    seated_s: float
    table_id: str | None
    table_s: dict[str, float]

    @property
    def duration_s(self) -> float:
        """Total visit span in seconds."""
        return self.exit_t - self.enter_t


def _evaluate_door_crossings(
    anchors: list[Point],
    entrance: Line | None,
    hysteresis_frames: int,
) -> tuple[bool, bool]:
    """Return ``(entered_via_door, exited_via_door)`` using frame-count hysteresis."""
    if entrance is None:
        return (False, False)

    inside_side = entrance.inside
    outside_side = -inside_side

    confirmed_side: int | None = None
    ever_confirmed_inside = False
    saw_outside_before_inside = False
    entered_via_door = False

    run_side: int | None = None
    run_len = 0

    for point in anchors:
        side = side_of_line(point, entrance.a, entrance.b)
        if side == 0:
            run_side = None
            run_len = 0
            continue

        if side == outside_side and not ever_confirmed_inside:
            saw_outside_before_inside = True

        if side == run_side:
            run_len += 1
        else:
            run_side = side
            run_len = 1

        if run_len >= hysteresis_frames and confirmed_side != side:
            confirmed_side = side
            if side == inside_side:
                if not ever_confirmed_inside and saw_outside_before_inside:
                    entered_via_door = True
                ever_confirmed_inside = True

    exited_via_door = ever_confirmed_inside and confirmed_side == outside_side
    return (entered_via_door, exited_via_door)


def _find_table_id(point: Point, tables: list[Table]) -> str | None:
    for table in tables:
        if point_in_polygon(point, table.polygon):
            return table.id
    return None


def _evaluate_table_time(
    track_obs: list[Observation],
    anchors: list[Point],
    tables: list[Table],
    seated_threshold_s: float,
) -> tuple[float, str | None, dict[str, float]]:
    """Compute seated duration, primary table, and per-table seated durations."""
    if not tables:
        return (0.0, None, {})

    table_s: dict[str, float] = {}
    current_table: str | None = None
    stretch_start_t = 0.0
    stretch_end_t = 0.0

    def _flush() -> None:
        if current_table is None:
            return
        stretch_s = stretch_end_t - stretch_start_t
        if stretch_s >= seated_threshold_s:
            table_s[current_table] = table_s.get(current_table, 0.0) + stretch_s

    for obs, point in zip(track_obs, anchors, strict=True):
        tid = _find_table_id(point, tables)
        if tid != current_table:
            _flush()
            current_table = tid
            stretch_start_t = obs.t
            stretch_end_t = obs.t
        else:
            stretch_end_t = obs.t

    _flush()

    if not table_s:
        return (0.0, None, {})

    seated_s = sum(table_s.values())
    primary_table = max(table_s, key=table_s.__getitem__)
    return (seated_s, primary_table, table_s)


def build_visits(
    observations: Iterable[Observation],
    cfg: CameraConfig,
    *,
    seated_threshold_s: float = 60,
    min_visit_s: float = 5,
    hysteresis_frames: int = 3,
) -> list[Visit]:
    """Group observations by track and build filtered Visit records."""
    if hysteresis_frames < 1:
        raise ValueError(f"hysteresis_frames must be >= 1, got {hysteresis_frames}.")
    if seated_threshold_s < 0:
        raise ValueError(f"seated_threshold_s must be >= 0, got {seated_threshold_s}.")
    if min_visit_s < 0:
        raise ValueError(f"min_visit_s must be >= 0, got {min_visit_s}.")

    grouped: dict[int, list[Observation]] = defaultdict(list)
    for obs in observations:
        grouped[obs.track_id].append(obs)

    visits: list[Visit] = []
    for track_id, track_obs in grouped.items():
        track_obs.sort(key=lambda o: o.t)
        enter_t = track_obs[0].t
        exit_t = track_obs[-1].t
        if exit_t - enter_t < min_visit_s:
            continue

        anchors = [anchor(obs.bbox) for obs in track_obs]
        entered_via_door, exited_via_door = _evaluate_door_crossings(
            anchors,
            cfg.entrance,
            hysteresis_frames,
        )
        seated_s, table_id, table_s = _evaluate_table_time(
            track_obs,
            anchors,
            cfg.tables,
            seated_threshold_s,
        )

        visits.append(
            Visit(
                track_id=track_id,
                enter_t=enter_t,
                exit_t=exit_t,
                entered_via_door=entered_via_door,
                exited_via_door=exited_via_door,
                seated_s=seated_s,
                table_id=table_id,
                table_s=table_s,
            )
        )

    visits.sort(key=lambda v: (v.enter_t, v.track_id))
    return visits
