"""Generate a labelled full-day sample ``day.json`` from a short real-clip Seatwise run.

Keeps the real clip's metadata (venue, camera, source, pipeline, video, tables) and every
real visit from the clip window, then fills the remaining open hours (default 08:00-20:00)
with deterministic simulated visits whose seated-share and duration distributions follow
the real run (falling back to realistic cafe defaults when the clip has fewer than 5 visits
or is a short time-lapse). Marks ``meta.sample_day = true``.
"""

from __future__ import annotations

import argparse
import json
import math
import random
import statistics
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Any

from seatwise.metrics import DWELL_BUCKETS

# Relative arrival weights per hour from 08:00 to 19:00 (12 open hours).
_HOURLY_WEIGHTS: dict[int, float] = {
    8: 1.35,   # morning coffee rush
    9: 1.55,
    10: 0.95,
    11: 0.85,
    12: 1.75,  # lunch peak
    13: 1.65,
    14: 1.05,
    15: 1.15,  # afternoon coffee/work
    16: 1.25,
    17: 0.90,
    18: 0.65,
    19: 0.40,
}


@dataclass
class _DayVisit:
    visit_id: str
    customer: str
    enter_dt: datetime
    exit_dt: datetime
    duration_s: float
    seated_s: float
    table_id: str | None
    entered_via_door: bool
    exited_via_door: bool


def _parse_clock(day_date: date, clock_str: str) -> datetime:
    parts = clock_str.strip().split(":")
    if len(parts) == 2:
        return datetime.combine(day_date, time(int(parts[0]), int(parts[1]), 0))
    if len(parts) == 3:
        return datetime.combine(day_date, time(int(parts[0]), int(parts[1]), int(parts[2])))
    raise ValueError(f"Expected HH:MM or HH:MM:SS, got {clock_str!r}.")


def _max_concurrent(intervals: list[tuple[datetime, datetime]]) -> int:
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


def _sample_duration(
    rng: random.Random,
    *,
    is_seated: bool,
    real_seated_durs: list[float],
    real_unseated_durs: list[float],
    use_real_durations: bool,
) -> float:
    if use_real_durations:
        pool = real_seated_durs if is_seated and real_seated_durs else real_unseated_durs
        if pool:
            base = rng.choice(pool)
            return max(60.0, base * rng.uniform(0.8, 1.25))

    if is_seated:
        # Realistic cafe seated stays spanning 15m to 105m (log-normal-ish mix).
        return float(round(min(6600.0, max(360.0, rng.lognormvariate(math.log(2100.0), 0.55)))))
    # Takeaway / quick counter stops: 2m to 14m.
    return float(round(min(900.0, max(90.0, rng.lognormvariate(math.log(320.0), 0.48)))))


def build_sample_day(
    clip_day: dict[str, Any],
    *,
    seed: int = 7,
    open_clock: str = "08:00",
    close_clock: str = "20:00",
    target_sim_visits: int = 115,
) -> dict[str, Any]:
    """Expand a short real-clip ``day.json`` into a labelled full-day sample payload."""
    rng = random.Random(seed)
    meta = clip_day["meta"]
    day_date = date.fromisoformat(meta["date"])
    open_dt = _parse_clock(day_date, open_clock)
    close_dt = _parse_clock(day_date, close_clock)
    if close_dt <= open_dt:
        raise ValueError(f"close ({close_clock}) must be after open ({open_clock}).")

    bin_minutes = int(clip_day.get("occupancy", {}).get("bin_minutes", 15))
    bin_s = bin_minutes * 60
    seated_threshold_s = float(meta.get("seated_threshold_s", 60.0))
    tables_meta: list[dict[str, Any]] = [
        {"id": t["id"], "label": t["label"], "seats": int(t["seats"])}
        for t in clip_day.get("tables", [])
    ]
    table_ids = [t["id"] for t in tables_meta]
    table_weights = [max(1, t["seats"]) for t in tables_meta]

    # 1. Preserve every real visit from the clip verbatim.
    real_visits: list[_DayVisit] = []
    used_visit_ids: set[str] = set()
    used_customer_ids: set[str] = set()
    for raw in clip_day.get("visits", []):
        enter_dt = _parse_clock(day_date, raw["enter"])
        exit_dt = _parse_clock(day_date, raw["exit"])
        if exit_dt < enter_dt:
            exit_dt = enter_dt + timedelta(seconds=float(raw["duration_s"]))
        vid = str(raw["id"])
        cid = str(raw["customer"])
        used_visit_ids.add(vid)
        used_customer_ids.add(cid)
        real_visits.append(
            _DayVisit(
                visit_id=vid,
                customer=cid,
                enter_dt=enter_dt,
                exit_dt=exit_dt,
                duration_s=float(raw["duration_s"]),
                seated_s=float(raw["seated_s"]),
                table_id=raw.get("table"),
                entered_via_door=True,
                exited_via_door=True,
            )
        )

    clip_start_dt = (
        min(v.enter_dt for v in real_visits)
        if real_visits
        else _parse_clock(day_date, meta["video"]["clock_start"])
    )
    clip_end_dt = (
        max(v.exit_dt for v in real_visits)
        if real_visits
        else clip_start_dt + timedelta(seconds=60)
    )

    # 2. Derive seated share and duration distributions from the real run (with fallback).
    if len(real_visits) >= 5:
        raw_seated_share = sum(1 for v in real_visits if v.seated_s > 0) / len(real_visits)
        seated_share_p = min(0.85, max(0.35, raw_seated_share))
        real_durs = [v.duration_s for v in real_visits]
        use_real_durations = statistics.median(real_durs) >= 60.0
    else:
        seated_share_p = 0.62
        use_real_durations = False

    real_seated_durs = [v.duration_s for v in real_visits if v.seated_s > 0]
    real_unseated_durs = [v.duration_s for v in real_visits if v.seated_s <= 0]

    # 3. Generate simulated visits across open..close, avoiding the exact clip window.
    open_hours: list[int] = []
    cursor = open_dt.replace(minute=0, second=0, microsecond=0)
    while cursor < close_dt:
        open_hours.append(cursor.hour)
        cursor += timedelta(hours=1)

    hour_weights = [_HOURLY_WEIGHTS.get(h, 0.8) for h in open_hours]
    sim_visits: list[_DayVisit] = []
    customer_last_exit: dict[str, datetime] = {}

    next_v_num = 1
    next_c_num = 1

    def _alloc_visit_id() -> str:
        nonlocal next_v_num
        while True:
            cand = f"S-{next_v_num:03d}"
            next_v_num += 1
            if cand not in used_visit_ids:
                used_visit_ids.add(cand)
                return cand

    def _alloc_customer_id(enter_dt: datetime) -> str:
        nonlocal next_c_num
        # ~12% repeat customer rate (only reuse customers who already exited earlier).
        eligible = [
            cid
            for cid, last_exit in customer_last_exit.items()
            if last_exit + timedelta(minutes=30) <= enter_dt
        ]
        if eligible and rng.random() < 0.12:
            return rng.choice(eligible)
        while True:
            cand = f"C-{next_c_num:03d}"
            next_c_num += 1
            if cand not in used_customer_ids:
                used_customer_ids.add(cand)
                return cand

    for _ in range(target_sim_visits):
        hour = rng.choices(open_hours, weights=hour_weights, k=1)[0]
        minute = rng.randint(0, 59)
        second = rng.randint(0, 59)
        enter_dt = datetime.combine(day_date, time(hour=hour, minute=minute, second=second))
        if enter_dt < open_dt:
            enter_dt = open_dt + timedelta(seconds=rng.randint(30, 300))
        if enter_dt >= close_dt - timedelta(minutes=3):
            enter_dt = close_dt - timedelta(minutes=rng.randint(4, 20))

        # Keep the real clip window clean of simulated arrivals.
        if clip_start_dt <= enter_dt <= clip_end_dt:
            enter_dt = clip_end_dt + timedelta(seconds=rng.randint(15, 180))
            if enter_dt >= close_dt - timedelta(minutes=3):
                continue

        is_seated = bool(table_ids) and (rng.random() < seated_share_p)
        duration_s = _sample_duration(
            rng,
            is_seated=is_seated,
            real_seated_durs=real_seated_durs,
            real_unseated_durs=real_unseated_durs,
            use_real_durations=use_real_durations,
        )
        max_dur_s = max(60.0, (close_dt - enter_dt).total_seconds())
        duration_s = round(min(duration_s, max_dur_s), 2)
        exit_dt = enter_dt + timedelta(seconds=duration_s)

        if is_seated and duration_s >= max(seated_threshold_s, 120.0):
            table_id = rng.choices(table_ids, weights=table_weights, k=1)[0]
            seated_s = round(duration_s * rng.uniform(0.72, 0.92), 2)
        else:
            table_id = None
            seated_s = 0.0

        cid = _alloc_customer_id(enter_dt)
        customer_last_exit[cid] = exit_dt
        sim_visits.append(
            _DayVisit(
                visit_id=_alloc_visit_id(),
                customer=cid,
                enter_dt=enter_dt,
                exit_dt=exit_dt,
                duration_s=duration_s,
                seated_s=seated_s,
                table_id=table_id,
                entered_via_door=True,
                exited_via_door=True,
            )
        )

    all_visits = sorted(real_visits + sim_visits, key=lambda v: (v.enter_dt, v.visit_id))

    # 4. Aggregate occupancy, tables, hourly, dwell_histogram, and summary.
    total_s = (close_dt - open_dt).total_seconds()
    n_bins = int(math.ceil(total_s / bin_s))
    slot_bounds: list[tuple[datetime, datetime]] = [
        (open_dt + timedelta(seconds=i * bin_s), open_dt + timedelta(seconds=(i + 1) * bin_s))
        for i in range(n_bins)
    ]

    occupancy_series: list[dict[str, Any]] = []
    for b_start, b_end in slot_bounds:
        people_intervals: list[tuple[datetime, datetime]] = []
        seated_intervals: list[tuple[datetime, datetime]] = []
        for v in all_visits:
            if v.enter_dt < b_end and v.exit_dt > b_start:
                clipped = (max(v.enter_dt, b_start), min(v.exit_dt, b_end))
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

    tables_payload: list[dict[str, Any]] = []
    for table in tables_meta:
        bin_occ = [0.0] * n_bins
        for v in all_visits:
            if v.table_id != table["id"] or v.seated_s <= 0 or v.duration_s <= 0:
                continue
            weight = min(1.0, v.seated_s / v.duration_s)
            for idx, (b_start, b_end) in enumerate(slot_bounds):
                overlap_s = (min(v.exit_dt, b_end) - max(v.enter_dt, b_start)).total_seconds()
                if overlap_s > 0:
                    bin_occ[idx] += overlap_s * weight
        bins = [round(min(1.0, occ / bin_s), 4) for occ in bin_occ]
        utilization = round(sum(bins) / len(bins), 4) if bins else 0.0
        tables_payload.append(
            {
                "id": table["id"],
                "label": table["label"],
                "seats": table["seats"],
                "utilization": utilization,
                "bins": bins,
            }
        )

    hourly_payload: list[dict[str, Any]] = []
    hour_cursor = open_dt.replace(minute=0, second=0, microsecond=0)
    while hour_cursor < close_dt:
        hour_end = hour_cursor + timedelta(hours=1)
        h_entries = sum(
            1 for v in all_visits if v.entered_via_door and hour_cursor <= v.enter_dt < hour_end
        )
        h_exits = sum(
            1 for v in all_visits if v.exited_via_door and hour_cursor <= v.exit_dt < hour_end
        )
        hour_people = [
            slot["people"]
            for (b_start, _), slot in zip(slot_bounds, occupancy_series, strict=True)
            if hour_cursor <= b_start < hour_end
        ]
        hourly_payload.append(
            {
                "hour": hour_cursor.strftime("%H:%M"),
                "entries": h_entries,
                "exits": h_exits,
                "avg_occupancy": round(sum(hour_people) / len(hour_people), 2)
                if hour_people
                else 0.0,
                "max_occupancy": max(hour_people, default=0),
            }
        )
        hour_cursor = hour_end

    dwell_payload: list[dict[str, Any]] = [
        {"label": label, "min_s": min_s, "max_s": max_s, "seated": 0, "not_seated": 0}
        for label, min_s, max_s in DWELL_BUCKETS
    ]
    for v in all_visits:
        for bucket in dwell_payload:
            min_s = bucket["min_s"]
            max_s = bucket["max_s"]
            if v.duration_s >= min_s and (max_s is None or v.duration_s < max_s):
                if v.seated_s > 0:
                    bucket["seated"] += 1
                else:
                    bucket["not_seated"] += 1
                break

    visits_payload = [
        {
            "id": v.visit_id,
            "customer": v.customer,
            "enter": v.enter_dt.strftime("%H:%M:%S"),
            "exit": v.exit_dt.strftime("%H:%M:%S"),
            "duration_s": round(v.duration_s, 2),
            "seated_s": round(v.seated_s, 2),
            "table": v.table_id,
        }
        for v in all_visits
    ]

    entries = sum(1 for v in all_visits if v.entered_via_door)
    exits = sum(1 for v in all_visits if v.exited_via_door)
    durations = [v.duration_s for v in all_visits]
    seated_durations = [v.seated_s for v in all_visits if v.seated_s > 0]
    open_str = open_dt.strftime("%H:%M")

    peak_hour = (
        max(hourly_payload, key=lambda h: h["entries"])["hour"]
        if hourly_payload and any(h["entries"] > 0 for h in hourly_payload)
        else open_str
    )
    peak_slot = max(occupancy_series, key=lambda s: s["people"])
    peak_occupancy = peak_slot["people"]
    peak_occupancy_at = peak_slot["t"] if peak_occupancy > 0 else open_str

    meta_out = {
        "venue": meta["venue"],
        "camera": meta["camera"],
        "date": meta["date"],
        "open": open_str,
        "close": close_dt.strftime("%H:%M"),
        "timezone": meta["timezone"],
        "source": dict(meta["source"]),
        "pipeline": dict(meta["pipeline"]),
        "seated_threshold_s": seated_threshold_s,
        "video": dict(meta["video"]),
        "sample_day": True,
    }

    return {
        "schema_version": 1,
        "meta": meta_out,
        "summary": {
            "entries": entries,
            "exits": exits,
            "unique_customers": len({v.customer for v in all_visits}),
            "avg_visit_s": round(sum(durations) / len(durations), 2) if durations else 0.0,
            "median_visit_s": round(statistics.median(durations), 2) if durations else 0.0,
            "avg_seated_s": round(sum(seated_durations) / len(seated_durations), 2)
            if seated_durations
            else 0.0,
            "seated_share": round(len(seated_durations) / len(all_visits), 4)
            if all_visits
            else 0.0,
            "peak_hour": peak_hour,
            "peak_occupancy": peak_occupancy,
            "peak_occupancy_at": peak_occupancy_at,
            "table_utilization": round(
                sum(t["utilization"] for t in tables_payload) / len(tables_payload), 4
            )
            if tables_payload
            else 0.0,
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


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Build a labelled full-day sample day.json from a real Seatwise clip run."
    )
    parser.add_argument(
        "--from",
        dest="source_day",
        type=Path,
        required=True,
        help="Path to the real clip's day.json (e.g. runs/demo/day.json).",
    )
    parser.add_argument(
        "--out",
        type=Path,
        required=True,
        help="Output path for the sample day.json (e.g. dashboard/public/data/day.json).",
    )
    parser.add_argument("--seed", type=int, default=7, help="Random seed (default: 7).")
    parser.add_argument("--open", dest="open_clock", default="08:00", help="Open time (HH:MM).")
    parser.add_argument("--close", dest="close_clock", default="20:00", help="Close time (HH:MM).")
    args = parser.parse_args(list(argv) if argv is not None else None)

    try:
        clip_day = json.loads(args.source_day.read_text(encoding="utf-8"))
        sample_day = build_sample_day(
            clip_day,
            seed=args.seed,
            open_clock=args.open_clock,
            close_clock=args.close_clock,
        )
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(sample_day, indent=2) + "\n", encoding="utf-8")
    except Exception as exc:
        print(f"make_sample_day: error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
