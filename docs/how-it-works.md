# How Seatwise Works

Seatwise is split into two layers:

1. **A pure-Python analytics core** (`config.py`, `geometry.py`, `events.py`, `reid.py`, `metrics.py`, `export.py`) that operates on synthetic or tracked observations and is fully unit-tested without GPU hardware or model weights.
2. **A thin vision and CLI wrapper** (`vision.py`, `annotate.py`, `draw_zones.py`, `cli.py`) that runs person detection, tracking, and video rendering, plus a static Vite + React + shadcn/ui dashboard (`dashboard/`) that reads only `day.json`.

## Pipeline Stages

### 1. Config Validation and Video Sampling

Before loading any detector weights, `seatwise run` probes the input video (`probe_video`) for its frame size and frame rate, then loads the camera YAML via `load_config(path, frame_size=...)`.

- If the YAML's `frame_size` does not match the video resolution, Seatwise raises a `ConfigError` naming both sizes.
- If any entrance line endpoint or table polygon vertex falls outside `[0, width] x [0, height]`, it raises a `ConfigError` naming that zone.

Frames are read with OpenCV and sampled at `--fps` (default `5.0`). Sampling at 5 FPS keeps CPU runs practical while preserving doorway crossings and seating transitions.

### 2. Person Detection (`vision.py`)

`RfDetrDetector` wraps [RF-DETR](https://github.com/roboflow/rf-detr) (Apache-2.0) and supports the `nano`, `small`, `base` (default), `medium`, and `large` variants:

- Filters detections to the COCO `person` class only.
- Applies a confidence threshold (`--conf`, default `0.4`) and IoU non-maximum suppression (`--nms-iou`, default `0.5`) to remove duplicate overlapping boxes.
- Downloads weights lazily into `--weights-dir` (default `weights/`, gitignored) on first use.

The detector conforms to a minimal `Detector` protocol (`frame -> sv.Detections`), so unit and CLI smoke tests swap in a deterministic fake detector without touching model weights.

### 3. Multi-Object Tracking (`vision.py`)

Detections (`sv.Detections` via Roboflow `supervision`, MIT) are passed to `seatwise.vision.ByteTrack` — a self-contained NumPy + SciPy two-stage ByteTrack tracker — to assign persistent `track_id` values across sampled frames. For each track, Seatwise records:

- `Observation(t, track_id, bbox)` timestamps in seconds from video start.
- Up to 10 evenly spaced person crops (used later for torso-appearance matching and discarded in memory — never written to disk).

### 4. Geometry and Events (`geometry.py`, `events.py`)

Each detection is mapped to a single ground-plane proxy: `anchor(bbox)`, the bottom-centre point ("feet") of the bounding box.

`build_visits()` converts per-track observations into `Visit` records:

- **Door crossings with hysteresis:** A crossing only counts when the anchor moves from outside `cfg.entrance` to the `inside` side and remains there for `--hysteresis-frames` (default `3`) consecutive sampled observations. This prevents doorway jitter from inflating entry counts.
- **Already-present and still-present people:** Tracks first seen inside the venue (or still present when the clip ends) are kept as visits with `entered_via_door=False`. They contribute to occupancy and seated time without inflating `summary.entries`.
- **Seated detection:** Time spent inside each table polygon accumulates continuously. A stretch counts toward `seated_s` only when one continuous stay reaches `--seated-threshold` (default `60` s). A visit's primary `table_id` is the table with the longest seated time.
- **Flicker filtering:** Tracks shorter than `--min-visit` (default `5` s) are dropped.

### 5. Approximate Customer Merging (`reid.py`)

To estimate `≈ unique customers` from fragmented tracks or same-day return visits without facial recognition:

1. `appearance_embedding()` crops the **torso band** (20–60% of bounding-box height, excluding heads/faces and legs) from up to 10 crops per track.
2. Each torso crop is converted to HSV and binned into a 16 (Hue) × 8 (Saturation) histogram, L2-normalised, averaged across crops, and L2-normalised again into a 128-element vector.
3. `merge_customers()` computes pairwise cosine similarities between all **non-overlapping** visits and merges clusters greedily in descending similarity order using union-find whenever similarity ≥ `--reid-threshold` (default `0.85`). Transitive time-span overlaps within a cluster are forbidden so two people present at the same time can never merge.
4. Customer IDs (`C-001`, `C-002`, ...) are numbered in order of earliest `enter_t`.

This is intentionally lightweight and transparent: clothing colour histograms work well for short-term track rejoining under stable lighting, and are easy to swap for a stronger body-ReID encoder (such as OSNet) later.

### 6. Metrics and Export (`metrics.py`, `export.py`)

`build_day()` maps track timestamps onto wall-clock times using `--date` and `--clock-start` (recording `--video-speed` in `meta.video.speed` for time-lapse playback) and produces the `day.json` structure validated by `tests/fixtures/day.schema.json`:

- `summary`: entries, exits, `≈` unique customers, average and median visit duration, average seated duration, seated share, busiest hour, peak occupancy, and overall table utilization.
- `hourly`: per-hour entries, exits, average occupancy, and max occupancy.
- `occupancy`: `bin_minutes`-wide (default `15`) time series of total people in store and seated people.
- `tables`: per-table utilization and per-bin occupancy fractions (`0..1`).
- `dwell_histogram`: six duration buckets (`<5m`, `5–15m`, `15–30m`, `30–60m`, `60–90m`, `90m+`) split by seated vs. not seated.
- `visits`: one row per visit with anonymous customer ID, enter/exit clock times, duration, seated seconds, and table ID.

`write_outputs()` writes:

- `day.json` (UTF-8, pretty-printed JSON)
- `seatwise.sqlite` (SQLite database with `visits` and `hourly` tables)

When `--no-video` is not set, `Annotator` (`annotate.py`) also writes:

- `annotated.mp4` (H.264 annotated video with bounding boxes, track IDs, entrance line, occupied table fills, and live counters)
- `annotated.gif` (first 15 seconds resized to 640 px wide)
- `poster.jpg` (preview still for the dashboard video player)

### 7. Static Dashboard and Sample-Day Mode (`dashboard/`, `scripts/make_sample_day.py`)

The dashboard in `dashboard/` is a static Vite + React + TypeScript + Tailwind v4 + shadcn/ui + Recharts application. It has no backend; it fetches `public/data/day.json` and pairs the annotated MP4's playback position (`clock_start + currentTime * speed`) with the day's occupancy timeline to drive the live counters.

Because the bundled stock demo clip is a 15-second time-lapse covering ~30 minutes of lunch service, `scripts/make_sample_day.py` builds `dashboard/public/data/day.json` by keeping the real clip's metadata and visits and simulating the remaining open hours (08:00–20:00) with a fixed seed (`--seed 7`). It sets `meta.sample_day: true`, which causes the dashboard header to display a `Sample day · charts simulated from the demo clip` badge.
