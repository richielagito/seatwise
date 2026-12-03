"""Unit tests for the events engine (visits, entries, seated time)."""

from __future__ import annotations

import pytest

from seatwise.config import CameraConfig, Line, Table
from seatwise.events import Observation, Visit, build_visits
from seatwise.geometry import Point


def walk(
    track_id: int,
    points: list[Point],
    t0: float = 0.0,
    dt: float = 1.0,
) -> list[Observation]:
    """Build synthetic Observations whose bottom-centre anchors match ``points``."""
    half_w = 10.0
    height = 40.0
    return [
        Observation(
            t=t0 + i * dt,
            track_id=track_id,
            bbox=(x - half_w, y - height, x + half_w, y),
        )
        for i, (x, y) in enumerate(points)
    ]


def make_cfg(*, with_entrance: bool = True) -> CameraConfig:
    """Create a 1000x800 cafe config with an entrance at y=100 (inside: y>100) and two tables."""
    # Line (0, 100) -> (1000, 100): cross product for (x, y) is 1000 * (y - 100).
    # So side_of_line is +1 for y > 100 (inside) and -1 for y < 100 (outside).
    entrance = Line(a=(0.0, 100.0), b=(1000.0, 100.0), inside=1) if with_entrance else None
    t1 = Table(
        id="t1",
        label="Table 1",
        seats=2,
        polygon=[(100.0, 200.0), (200.0, 200.0), (200.0, 300.0), (100.0, 300.0)],
    )
    t2 = Table(
        id="t2",
        label="Table 2",
        seats=4,
        polygon=[(400.0, 200.0), (500.0, 200.0), (500.0, 300.0), (400.0, 300.0)],
    )
    return CameraConfig(
        name="cam-main",
        frame_size=(1000, 800),
        entrance=entrance,
        tables=[t1, t2],
    )


OUTSIDE: Point = (500.0, 50.0)
INSIDE: Point = (500.0, 150.0)
ON_LINE: Point = (500.0, 100.0)
IN_T1: Point = (150.0, 250.0)
IN_T2: Point = (450.0, 250.0)


def test_enter_through_door_counts_entry() -> None:
    cfg = make_cfg()
    obs = walk(1, [OUTSIDE] * 3 + [INSIDE] * 10, t0=0.0, dt=1.0)

    visits = build_visits(obs, cfg)

    assert len(visits) == 1
    visit = visits[0]
    assert isinstance(visit, Visit)
    assert visit.track_id == 1
    assert visit.entered_via_door is True
    assert visit.exited_via_door is False
    assert visit.enter_t == pytest.approx(0.0)
    assert visit.exit_t == pytest.approx(12.0)
    assert visit.duration_s == pytest.approx(12.0)


def test_jitter_on_line_is_one_entry() -> None:
    cfg = make_cfg()
    dt = 0.2
    # Oscillate across the entrance line every frame for 2 s (10 frames), then settle inside.
    jitter = [OUTSIDE if i % 2 == 0 else INSIDE for i in range(10)]
    settled = [INSIDE] * 30
    obs = walk(1, jitter + settled, t0=0.0, dt=dt)

    visits = build_visits(obs, cfg, hysteresis_frames=3)

    assert len(visits) == 1
    assert visits[0].entered_via_door is True
    assert visits[0].exited_via_door is False


def test_present_at_start_not_an_entry() -> None:
    cfg = make_cfg()
    obs = walk(7, [INSIDE] * 10, t0=5.0, dt=1.0)

    visits = build_visits(obs, cfg)

    assert len(visits) == 1
    visit = visits[0]
    assert visit.entered_via_door is False
    assert visit.exited_via_door is False
    assert visit.enter_t == pytest.approx(5.0)
    assert visit.exit_t == pytest.approx(14.0)


def test_seated_requires_threshold() -> None:
    cfg = make_cfg()
    dt = 1.0

    # 70 s inside table t1 -> seated
    obs_long = walk(1, [IN_T1] * 71, t0=0.0, dt=dt)
    visits_long = build_visits(obs_long, cfg, seated_threshold_s=60)
    assert len(visits_long) == 1
    assert visits_long[0].seated_s == pytest.approx(70.0, abs=dt)
    assert visits_long[0].table_id == "t1"
    assert visits_long[0].table_s["t1"] == pytest.approx(70.0, abs=dt)

    # 30 s inside table t1 -> below threshold, not seated
    obs_short = walk(2, [IN_T1] * 31, t0=0.0, dt=dt)
    visits_short = build_visits(obs_short, cfg, seated_threshold_s=60)
    assert len(visits_short) == 1
    assert visits_short[0].seated_s == 0.0
    assert visits_short[0].table_id is None
    assert visits_short[0].table_s == {}


def test_short_flicker_dropped() -> None:
    cfg = make_cfg()
    # 2 s track (t = 0.0 .. 2.0) is below default min_visit_s=5
    obs = walk(1, [INSIDE] * 11, t0=0.0, dt=0.2)

    visits = build_visits(obs, cfg)

    assert visits == []


def test_two_tables_picks_longest() -> None:
    cfg = make_cfg()
    dt = 1.0
    # 80 s at t1 (81 points -> 80 s span), then 120 s at t2 (121 points -> 120 s span)
    points = [IN_T1] * 81 + [IN_T2] * 121
    obs = walk(1, points, t0=0.0, dt=dt)

    visits = build_visits(obs, cfg, seated_threshold_s=60)

    assert len(visits) == 1
    visit = visits[0]
    assert visit.table_id == "t2"
    assert set(visit.table_s.keys()) == {"t1", "t2"}
    assert visit.table_s["t1"] == pytest.approx(80.0, abs=dt)
    assert visit.table_s["t2"] == pytest.approx(120.0, abs=dt)
    assert visit.seated_s == pytest.approx(200.0, abs=2 * dt)


def test_no_entrance_configured_never_counts_door_entry() -> None:
    cfg = make_cfg(with_entrance=False)
    obs = walk(1, [OUTSIDE] * 5 + [INSIDE] * 10, t0=0.0, dt=1.0)

    visits = build_visits(obs, cfg)

    assert len(visits) == 1
    assert visits[0].entered_via_door is False
    assert visits[0].exited_via_door is False


def test_enter_and_exit_through_door() -> None:
    cfg = make_cfg()
    obs = walk(1, [OUTSIDE] * 3 + [INSIDE] * 10 + [OUTSIDE] * 4, t0=0.0, dt=1.0)

    visits = build_visits(obs, cfg, hysteresis_frames=3)

    assert len(visits) == 1
    assert visits[0].entered_via_door is True
    assert visits[0].exited_via_door is True


def test_crossing_without_hysteresis_not_counted() -> None:
    cfg = make_cfg()
    # Crosses inside for only 2 frames (< hysteresis_frames=3), then returns outside.
    obs = walk(1, [OUTSIDE] * 5 + [INSIDE] * 2 + [OUTSIDE] * 5, t0=0.0, dt=1.0)

    visits = build_visits(obs, cfg, hysteresis_frames=3)

    assert len(visits) == 1
    assert visits[0].entered_via_door is False
    assert visits[0].exited_via_door is False


def test_unsorted_observations_and_multiple_tracks() -> None:
    cfg = make_cfg()
    track_late = walk(2, [OUTSIDE] * 3 + [INSIDE] * 10, t0=20.0, dt=1.0)
    track_early = walk(1, [INSIDE] * 10, t0=5.0, dt=1.0)
    # Shuffle order (reverse)
    obs = list(reversed(track_late + track_early))

    visits = build_visits(obs, cfg)

    assert [v.track_id for v in visits] == [1, 2]
    assert visits[0].entered_via_door is False
    assert visits[1].entered_via_door is True


def test_split_stays_below_threshold_do_not_sum_to_seated() -> None:
    cfg = make_cfg()
    # Two 40 s stays at t1 separated by 5 s outside the table -> neither reaches 60 s
    points = [IN_T1] * 41 + [INSIDE] * 5 + [IN_T1] * 41
    obs = walk(1, points, t0=0.0, dt=1.0)

    visits = build_visits(obs, cfg, seated_threshold_s=60)

    assert len(visits) == 1
    assert visits[0].seated_s == 0.0
    assert visits[0].table_id is None
    assert visits[0].table_s == {}


def test_on_line_points_reset_hysteresis_run() -> None:
    cfg = make_cfg()
    # 2 inside, then on-line, then 2 inside -> never 3 consecutive inside
    points = [OUTSIDE] * 3 + [INSIDE] * 2 + [ON_LINE] + [INSIDE] * 2 + [OUTSIDE] * 3
    obs = walk(1, points, t0=0.0, dt=1.0)

    visits = build_visits(obs, cfg, hysteresis_frames=3)

    assert len(visits) == 1
    assert visits[0].entered_via_door is False
