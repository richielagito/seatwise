"""Daily metrics aggregation for Seatwise dashboard exports."""

from __future__ import annotations

import math
import statistics
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Any

from seatwise.config import CameraConfig
from seatwise.events import Visit

DWELL_BUCKETS: tuple[tuple[str, int, int | None], ...] = (
    ("<5m", 0, 300),
    ("5–15m", 300, 900),
    ("15–30m", 900, 1800),
    ("30–60m", 1800, 3600),
    ("60–90m", 3600, 5400),
    ("90m+", 5400, None),
)


@dataclass
class DayMeta:
    """Metadata describing a recorded cafe day and video clip."""

    venue: str
    camera: str
    date: str
    timezone: str
    clock_start: str
    source: dict[str, Any]
    pipeline: dict[str, Any]
    video: dict[str, Any]


def _parse_clock(day_date: date, clock_str: str) -> datetime:
    """Parse ``HH:MM`` or ``HH:MM:SS`` on ``day_date``."""
    parts = clock_str.strip().split(":")
    if len(parts) == 2:
        hour, minute = int(parts[0]), int(parts[1])
        second = 0
    elif len(parts) == 3:
        hour, minute, second = int(parts[0]), int(parts[1]), int(parts[2])
    else:
        raise ValueError(f"Expected HH:MM or HH:MM:SS clock string, got {clock_str!r}.")
    return datetime.combine(day_date, time(hour=hour, minute=minute, second=second))


def _floor_to_bin(dt: datetime, midnight: datetime, bin_s: int) -> datetime:
    elapsed_s = (dt - midnight).total_seconds()
    slot = math.floor(elapsed_s / bin_s)
    return midnight + timedelta(seconds=slot * bin_s)


def _ceil_to_bin(dt: datetime, midnight: datetime, bin_s: int) -> datetime:
    elapsed_s = (dt - midnight).total_seconds()
    slot = math.ceil(elapsed_s / bin_s)
    return midnight + timedelta(seconds=slot * bin_s)


def _visit_table_seconds(visit: Visit) -> dict[str, float]:
    if visit.table_s:
        return visit.table_s
    if visit.table_id is not None and visit.seated_s > 0:
        return {visit.table_id: visit.seated_s}
    return {}


def _max_concurrent(intervals: list[tuple[datetime, datetime]]) -> int:
    """Return the maximum number of intervals active at the same instant."""
    events: list[tuple[datetime, int, int]] = []
    for start, end in intervals:
        if start == end:
            events.append((start, 1, 1))
            events.append((end, 2, -1))
        else:
            events.append((start, 1, 1))
            events.append((end, 0, -1))
    events.sort()
    current = 0
    peak = 0
    for _, _, delta in events:
        current += delta
        if current > peak:
            peak = current
    return peak


def build_day(
    visits: list[Visit],
    customers: dict[int, str],
    cfg: CameraConfig,
    meta: DayMeta,
    *,
    seated_threshold_s: float,
    bin_minutes: int = 15,
    open_close: tuple[str, str] | None = None,
) -> dict[str, Any]:
    """Aggregate visits into the ``day.json`` dashboard payload."""
    if bin_minutes <= 0:
        raise ValueError(f"bin_minutes must be > 0, got {bin_minutes}.")
    if seated_threshold_s < 0:
        raise ValueError(f"seated_threshold_s must be >= 0, got {seated_threshold_s}.")

    day_date = date.fromisoformat(meta.date)
    midnight = datetime.combine(day_date, time.min)
    start_dt = _parse_clock(day_date, meta.clock_start)
    bin_s = bin_minutes * 60

    sorted_visits = sorted(visits, key=lambda v: (v.enter_t, v.track_id))
    timed_visits: list[tuple[Visit, datetime, datetime]] = [
        (
            v,
            start_dt + timedelta(seconds=v.enter_t),
            start_dt + timedelta(seconds=v.exit_t),
        )
        for v in sorted_visits
    ]

    if open_close is not None:
        open_dt = _parse_clock(day_date, open_close[0])
        close_dt = _parse_clock(day_date, open_close[1])
        if close_dt < open_dt or (timed_visits and close_dt == open_dt):
            raise ValueError(
                f"open_close must have close > open, got {open_close[0]!r}..{open_close[1]!r}."
            )
    elif timed_visits:
        first_dt = min(enter_dt for _, enter_dt, _ in timed_visits)
        last_dt = max(exit_dt for _, _, exit_dt in timed_visits)
        open_dt = _floor_to_bin(first_dt, midnight, bin_s)
        close_dt = _ceil_to_bin(last_dt, midnight, bin_s)
        if close_dt <= open_dt:
            close_dt = open_dt + timedelta(seconds=bin_s)
    else:
        open_dt = _floor_to_bin(start_dt, midnight, bin_s)
        close_dt = open_dt

    open_str = open_dt.strftime("%H:%M")
    close_str = close_dt.strftime("%H:%M")

    video_meta = dict(meta.video)
    video_meta.setdefault("clock_start", meta.clock_start)

    meta_payload: dict[str, Any] = {
        "venue": meta.venue,
        "camera": meta.camera,
        "date": meta.date,
        "open": open_str,
        "close": close_str,
        "timezone": meta.timezone,
        "source": dict(meta.source),
        "pipeline": dict(meta.pipeline),
        "seated_threshold_s": seated_threshold_s,
        "video": video_meta,
    }

    total_s = (close_dt - open_dt).total_seconds()
    n_bins = int(math.ceil(total_s / bin_s)) if total_s > 0 else 0

    if not timed_visits:
        empty_tables = [
            {
                "id": table.id,
                "label": table.label,
                "seats": table.seats,
                "utilization": 0.0,
                "bins": [0.0] * n_bins,
            }
            for table in cfg.tables
        ]
        return {
            "schema_version": 1,
            "meta": meta_payload,
            "summary": {
                "entries": 0,
                "exits": 0,
                "unique_customers": 0,
                "avg_visit_s": 0.0,
                "median_visit_s": 0.0,
                "avg_seated_s": 0.0,
                "seated_share": 0.0,
                "peak_hour": open_str,
                "peak_occupancy": 0,
                "peak_occupancy_at": open_str,
                "table_utilization": 0.0,
            },
            "hourly": [],
            "occupancy": {
                "bin_minutes": bin_minutes,
                "series": [],
            },
            "tables": empty_tables,
            "dwell_histogram": [],
            "visits": [],
        }

    # Occupancy series (per bin_minutes slot)
    slot_bounds: list[tuple[datetime, datetime]] = [
        (
            open_dt + timedelta(seconds=i * bin_s),
            open_dt + timedelta(seconds=(i + 1) * bin_s),
        )
        for i in range(n_bins)
    ]

    occupancy_series: list[dict[str, Any]] = []
    for b_start, b_end in slot_bounds:
        people_intervals: list[tuple[datetime, datetime]] = []
        seated_intervals: list[tuple[datetime, datetime]] = []
        for v, enter_dt, exit_dt in timed_visits:
            overlaps = (enter_dt < b_end and exit_dt > b_start) or (
                enter_dt == exit_dt and b_start <= enter_dt < b_end
            )
            if overlaps:
                clipped = (max(enter_dt, b_start), min(exit_dt, b_end))
                people_intervals.append(clipped)
                if v.seated_s > 0:
                    seated_intervals.append(clipped)
        occupancy_series.append(
            {
                "t": b_start.strftime("%H:%M"),
                "people": _max_concurrent(people_intervals),
                "seated": _max_concurrent(seated_intervals),
            }
        )

    # Per-table bin fractions and utilization
    # ponytail: Visit stores total table_s without per-table timestamps, so seated time is
    # spread proportionally across the visit's bins (and occupancy seated counts use visit-level
    # seated_s > 0); record (table_id, start_t, end_t) intervals in events.py if per-slot seated
    # timing needs to distinguish queuing vs. sitting or sequential table changes.
    tables_payload: list[dict[str, Any]] = []
    for table in cfg.tables:
        bin_occ = [0.0] * n_bins
        for v, enter_dt, exit_dt in timed_visits:
            t_seconds = _visit_table_seconds(v).get(table.id, 0.0)
            if t_seconds <= 0 or v.duration_s <= 0:
                continue
            weight = min(1.0, t_seconds / v.duration_s)
            for idx, (b_start, b_end) in enumerate(slot_bounds):
                overlap_s = (min(exit_dt, b_end) - max(enter_dt, b_start)).total_seconds()
                if overlap_s > 0:
                    bin_occ[idx] += overlap_s * weight

        bins = [round(min(1.0, occ / bin_s), 4) for occ in bin_occ]
        utilization = round(sum(bins) / len(bins), 4) if bins else 0.0
        tables_payload.append(
            {
                "id": table.id,
                "label": table.label,
                "seats": table.seats,
                "utilization": utilization,
                "bins": bins,
            }
        )

    # Hourly rollup
    hourly_payload: list[dict[str, Any]] = []
    hour_cursor = open_dt.replace(minute=0, second=0, microsecond=0)
    while hour_cursor < close_dt:
        hour_end = hour_cursor + timedelta(hours=1)
        h_entries = sum(
            1
            for v, enter_dt, _ in timed_visits
            if v.entered_via_door and hour_cursor <= enter_dt < hour_end
        )
        h_exits = sum(
            1
            for v, _, exit_dt in timed_visits
            if v.exited_via_door and hour_cursor <= exit_dt < hour_end
        )
        hour_people = [
            slot["people"]
            for (b_start, _), slot in zip(slot_bounds, occupancy_series, strict=True)
            if hour_cursor <= b_start < hour_end
        ]
        avg_occ = round(sum(hour_people) / len(hour_people), 2) if hour_people else 0.0
        max_occ = max(hour_people, default=0)
        hourly_payload.append(
            {
                "hour": hour_cursor.strftime("%H:%M"),
                "entries": h_entries,
                "exits": h_exits,
                "avg_occupancy": avg_occ,
                "max_occupancy": max_occ,
            }
        )
        hour_cursor = hour_end

    # Dwell histogram
    dwell_payload: list[dict[str, Any]] = [
        {
            "label": label,
            "min_s": min_s,
            "max_s": max_s,
            "seated": 0,
            "not_seated": 0,
        }
        for label, min_s, max_s in DWELL_BUCKETS
    ]
    for v, _, _ in timed_visits:
        dur = v.duration_s
        for bucket in dwell_payload:
            min_s = bucket["min_s"]
            max_s = bucket["max_s"]
            if dur >= min_s and (max_s is None or dur < max_s):
                if v.seated_s > 0:
                    bucket["seated"] += 1
                else:
                    bucket["not_seated"] += 1
                break

    # Visits list
    visits_payload: list[dict[str, Any]] = []
    seen_customers: set[str] = set()
    for idx, (v, enter_dt, exit_dt) in enumerate(timed_visits, start=1):
        customer_id = customers.get(v.track_id, f"C-{v.track_id:03d}")
        seen_customers.add(customer_id)
        visits_payload.append(
            {
                "id": f"V-{idx:03d}",
                "customer": customer_id,
                "enter": enter_dt.strftime("%H:%M:%S"),
                "exit": exit_dt.strftime("%H:%M:%S"),
                "duration_s": round(v.duration_s, 2),
                "seated_s": round(v.seated_s, 2),
                "table": v.table_id,
            }
        )

    # Summary metrics
    entries = sum(1 for v, _, _ in timed_visits if v.entered_via_door)
    exits = sum(1 for v, _, _ in timed_visits if v.exited_via_door)
    durations = [v.duration_s for v, _, _ in timed_visits]
    seated_durations = [v.seated_s for v, _, _ in timed_visits if v.seated_s > 0]

    avg_visit_s = round(sum(durations) / len(durations), 2)
    median_visit_s = round(statistics.median(durations), 2)
    avg_seated_s = (
        round(sum(seated_durations) / len(seated_durations), 2) if seated_durations else 0.0
    )
    seated_share = round(len(seated_durations) / len(timed_visits), 4)

    if hourly_payload and any(h["entries"] > 0 for h in hourly_payload):
        peak_hour = max(hourly_payload, key=lambda h: h["entries"])["hour"]
    else:
        peak_hour = open_str

    if occupancy_series:
        peak_slot = max(occupancy_series, key=lambda s: s["people"])
        peak_occupancy = peak_slot["people"]
        peak_occupancy_at = peak_slot["t"] if peak_occupancy > 0 else open_str
    else:
        peak_occupancy = 0
        peak_occupancy_at = open_str

    table_utilization = (
        round(sum(t["utilization"] for t in tables_payload) / len(tables_payload), 4)
        if tables_payload
        else 0.0
    )

    return {
        "schema_version": 1,
        "meta": meta_payload,
        "summary": {
            "entries": entries,
            "exits": exits,
            "unique_customers": len(seen_customers),
            "avg_visit_s": avg_visit_s,
            "median_visit_s": median_visit_s,
            "avg_seated_s": avg_seated_s,
            "seated_share": seated_share,
            "peak_hour": peak_hour,
            "peak_occupancy": peak_occupancy,
            "peak_occupancy_at": peak_occupancy_at,
            "table_utilization": table_utilization,
        },
        "hourly": hourly_payload,
        "occupancy": {
            "bin_minutes": bin_minutes,
            "series": occupancy_series,
        },
        "tables": tables_payload,
        "dwell_histogram": dwell_payload,
        "visits": visits_payload,
    }
