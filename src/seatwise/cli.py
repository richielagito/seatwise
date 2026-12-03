"""Command-line interface for Seatwise (``seatwise run``, ``seatwise draw-zones``)."""

from __future__ import annotations

import argparse
import importlib.metadata
import math
import re
import sys
from collections.abc import Sequence
from datetime import date, time
from pathlib import Path

from seatwise.annotate import Annotator
from seatwise.config import ConfigError, load_config
from seatwise.draw_zones import draw_zones_interactive
from seatwise.events import build_visits
from seatwise.export import write_outputs
from seatwise.metrics import DayMeta, build_day
from seatwise.reid import appearance_embedding, merge_customers
from seatwise.vision import RfDetrDetector, probe_video, run_video

_CLOCK_RE = re.compile(r"^\d{2}:\d{2}:\d{2}$")


def _package_version() -> str:
    try:
        return importlib.metadata.version("seatwise")
    except importlib.metadata.PackageNotFoundError:
        return "0.1.0"


def _validate_date(raw: str) -> str:
    try:
        parsed = date.fromisoformat(raw)
    except ValueError as exc:
        raise ValueError(f"Invalid --date {raw!r}; expected YYYY-MM-DD.") from exc
    return parsed.isoformat()


def _validate_clock(raw: str) -> str:
    if not _CLOCK_RE.fullmatch(raw):
        raise ValueError(f"Invalid --clock-start {raw!r}; expected HH:MM:SS.")
    try:
        time.fromisoformat(raw)
    except ValueError as exc:
        raise ValueError(f"Invalid --clock-start {raw!r}; expected valid HH:MM:SS.") from exc
    return raw


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="seatwise",
        description="Turn cafe CCTV video into customer metrics and annotated clips.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    run_parser = subparsers.add_parser(
        "run",
        help="Run the end-to-end detection, tracking, metrics, and export pipeline.",
    )
    run_parser.add_argument("video", type=Path, help="Input video file path.")
    run_parser.add_argument(
        "--zones",
        type=Path,
        required=True,
        help="Camera zones YAML file.",
    )
    run_parser.add_argument(
        "--out",
        type=Path,
        required=True,
        help="Output directory for day.json, seatwise.sqlite, and annotated media.",
    )
    run_parser.add_argument(
        "--date",
        required=True,
        help="Recording date in YYYY-MM-DD format.",
    )
    run_parser.add_argument(
        "--clock-start",
        required=True,
        help="Wall-clock time at video t=0 in HH:MM:SS format.",
    )
    run_parser.add_argument(
        "--fps",
        type=float,
        default=5.0,
        help="Frame sampling rate in FPS (default: 5).",
    )
    run_parser.add_argument(
        "--seated-threshold",
        type=float,
        default=60.0,
        help="Continuous seconds in a table zone required to count as seated (default: 60).",
    )
    run_parser.add_argument(
        "--bin-minutes",
        type=int,
        default=15,
        help="Occupancy and heatmap bin size in minutes (default: 15).",
    )
    run_parser.add_argument(
        "--min-visit",
        type=float,
        default=5.0,
        help="Minimum visit duration in seconds to keep (default: 5).",
    )
    run_parser.add_argument(
        "--hysteresis-frames",
        type=int,
        default=3,
        help="Consecutive frames required to confirm a door crossing (default: 3).",
    )
    run_parser.add_argument(
        "--reid-threshold",
        type=float,
        default=0.85,
        help="Cosine similarity threshold for body-appearance ReID merging (default: 0.85).",
    )
    run_parser.add_argument(
        "--model",
        default="base",
        help="RF-DETR model variant: base, nano, small, medium, or large (default: base).",
    )
    run_parser.add_argument(
        "--conf",
        type=float,
        default=0.4,
        help="Minimum person detection confidence (default: 0.4).",
    )
    run_parser.add_argument(
        "--nms-iou",
        type=float,
        default=0.5,
        help="IoU threshold for non-maximum suppression of duplicate boxes (default: 0.5).",
    )
    run_parser.add_argument(
        "--video-speed",
        type=float,
        default=1.0,
        help="Playback speed multiplier recorded in day.json meta.video.speed (default: 1).",
    )
    run_parser.add_argument(
        "--weights-dir",
        type=Path,
        default=Path("weights"),
        help="Directory where RF-DETR downloads and caches weights (default: weights).",
    )
    run_parser.add_argument(
        "--venue",
        default="",
        help="Venue display name for day.json metadata (defaults to camera config name).",
    )
    run_parser.add_argument(
        "--timezone",
        default="UTC",
        help="IANA timezone name for day.json metadata (default: UTC).",
    )
    run_parser.add_argument(
        "--source-title",
        default="",
        help="Footage source title for day.json meta.source.title.",
    )
    run_parser.add_argument(
        "--source-url",
        default="",
        help="Footage source URL for day.json meta.source.url.",
    )
    run_parser.add_argument(
        "--source-license",
        default="",
        help="Footage license for day.json meta.source.license.",
    )
    run_parser.add_argument(
        "--no-video",
        action="store_true",
        help="Skip writing annotated.mp4, annotated.gif, and poster.jpg.",
    )

    draw_parser = subparsers.add_parser(
        "draw-zones",
        help="Interactively draw entrance line and table polygons on the first video frame.",
    )
    draw_parser.add_argument("video", type=Path, help="Input video file path.")
    draw_parser.add_argument(
        "--out",
        type=Path,
        required=True,
        help="Output camera zones YAML path (e.g. zones.yaml).",
    )
    draw_parser.add_argument(
        "--name",
        default="",
        help="Camera name written to zones YAML (defaults to video filename stem).",
    )

    return parser


def _cmd_run(args: argparse.Namespace) -> int:
    day_date = _validate_date(args.date)
    clock_start = _validate_clock(args.clock_start)

    if args.fps <= 0:
        raise ValueError(f"--fps must be > 0, got {args.fps}.")
    if args.seated_threshold < 0:
        raise ValueError(f"--seated-threshold must be >= 0, got {args.seated_threshold}.")
    if args.bin_minutes <= 0:
        raise ValueError(f"--bin-minutes must be > 0, got {args.bin_minutes}.")
    if args.min_visit < 0:
        raise ValueError(f"--min-visit must be >= 0, got {args.min_visit}.")
    if args.hysteresis_frames < 1:
        raise ValueError(f"--hysteresis-frames must be >= 1, got {args.hysteresis_frames}.")
    if not (0.0 <= args.reid_threshold <= 1.0):
        raise ValueError(f"--reid-threshold must be in [0, 1], got {args.reid_threshold}.")
    if not (0.0 < args.nms_iou <= 1.0):
        raise ValueError(f"--nms-iou must be in (0, 1], got {args.nms_iou}.")
    if args.video_speed <= 0:
        raise ValueError(f"--video-speed must be > 0, got {args.video_speed}.")

    frame_size, video_fps, _frame_count = probe_video(args.video)
    cfg = load_config(args.zones, frame_size=frame_size)

    out_dir: Path = args.out
    out_dir.mkdir(parents=True, exist_ok=True)

    detector = RfDetrDetector(
        model=args.model,
        conf=args.conf,
        weights_dir=args.weights_dir,
        nms_iou=args.nms_iou,
    )

    effective_fps = (
        min(video_fps, args.fps) if math.isfinite(video_fps) and video_fps > 0 else args.fps
    )
    annotator: Annotator | None = None
    if not args.no_video:
        annotator = Annotator(
            cfg,
            out_dir / "annotated.mp4",
            fps=effective_fps,
            seated_threshold_s=args.seated_threshold,
            hysteresis_frames=args.hysteresis_frames,
            poster_path=out_dir / "poster.jpg",
        )

    try:
        observations, crops_by_track = run_video(
            args.video,
            detector,
            fps_sampled=args.fps,
            on_frame=annotator,
        )
    finally:
        if annotator is not None:
            annotator.close()

    visits = build_visits(
        observations,
        cfg,
        seated_threshold_s=args.seated_threshold,
        min_visit_s=args.min_visit,
        hysteresis_frames=args.hysteresis_frames,
    )

    embeddings = {
        v.track_id: appearance_embedding(crops_by_track.get(v.track_id, []))
        for v in visits
    }
    customers = merge_customers(visits, embeddings, threshold=args.reid_threshold)

    meta = DayMeta(
        venue=args.venue.strip() or cfg.name,
        camera=cfg.name,
        date=day_date,
        timezone=args.timezone,
        clock_start=clock_start,
        source={
            "title": args.source_title,
            "url": args.source_url,
            "license": args.source_license,
        },
        pipeline={
            "version": _package_version(),
            "detector": getattr(detector, "name", f"RF-DETR {args.model}"),
            "tracker": "ByteTrack",
            "reid": "HSV histogram",
            "fps_sampled": args.fps,
        },
        video={
            "src": "video/annotated.mp4",
            "poster": "video/poster.jpg",
            "clock_start": clock_start,
            "speed": args.video_speed,
        },
    )

    day = build_day(
        visits,
        customers,
        cfg,
        meta,
        seated_threshold_s=args.seated_threshold,
        bin_minutes=args.bin_minutes,
    )
    write_outputs(day, out_dir)
    return 0


def _cmd_draw_zones(args: argparse.Namespace) -> int:
    draw_zones_interactive(
        args.video,
        args.out,
        name=args.name.strip() or None,
    )
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    """Entry point for the ``seatwise`` console script."""
    parser = _build_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)
    try:
        if args.command == "run":
            return _cmd_run(args)
        if args.command == "draw-zones":
            return _cmd_draw_zones(args)
        parser.error(f"Unknown command: {args.command}")
    except (ConfigError, FileNotFoundError, ValueError, RuntimeError) as exc:
        print(f"seatwise: error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
