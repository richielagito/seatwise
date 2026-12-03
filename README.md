<div align="center">

# Seatwise

**Open-source Python pipeline and static dashboard that turns cafe CCTV footage into customer visit, seating, and table occupancy metrics.**

[![CI](https://github.com/richielagito/seatwise/actions/workflows/ci.yml/badge.svg)](https://github.com/richielagito/seatwise/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-3776ab.svg)](pyproject.toml)

[Quickstart](#quickstart) · [Use on your own camera](#use-it-on-your-own-camera) · [How it works](#how-it-works) · [Output format](#output-format) · [Limitations](#accuracy-and-limitations) · [Privacy](#privacy)

</div>

<p align="center">
  <img src="docs/media/demo.gif" alt="Seatwise annotated cafe CCTV demo showing person bounding boxes, track IDs, entrance line, occupied table zones, and counters" width="100%" />
</p>

<p align="center">
  <sub>RF-DETR person detection, ByteTrack IDs, entrance line, table polygons, and live counters on a 15-second stock restaurant time-lapse (<a href="demo/SOURCES.md">Mixkit Free License</a>).</sub>
</p>

---

## What it measures

Point Seatwise at a recorded fixed-camera video and a YAML file of your entrance line and table polygons. It outputs `day.json`, a SQLite database, an annotated MP4/GIF, and feeds a local static dashboard with:

- **Entries and exits** — door crossings confirmed with frame-count hysteresis so someone pausing on the threshold is not counted repeatedly. People already inside when a recording starts are tracked as visits without inflating entries.
- **≈ Unique customers** — approximate count built by merging non-overlapping tracks that share a similar torso clothing colour histogram (body appearance only, no faces).
- **Visit length** — average and median dwell time, plus a 6-bucket histogram (`<5m` to `90m+`) split between seated and unseated visits.
- **Time seated** — continuous time spent inside a table polygon above a configurable threshold (default `60` seconds).
- **Table occupancy** — per-table utilization and 15-minute slot heatmaps across open hours.
- **Busiest hour and peak headcount** — hourly entries and exits alongside average and peak people in store.

## Dashboard

The `dashboard/` app is a static Vite + React + TypeScript + shadcn/ui interface that reads only `public/data/day.json` — no backend server required.

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/media/dashboard-desktop-dark.png" />
    <source media="(prefers-color-scheme: light)" srcset="docs/media/dashboard-desktop-light.png" />
    <img src="docs/media/dashboard-desktop-light.png" alt="Seatwise dashboard showing annotated video preview, KPI cards, hourly traffic chart, visit length histogram, table occupancy heatmap, and visits table" width="100%" />
  </picture>
</p>

> **About the bundled demo data:** The annotated video and its live counters come from running Seatwise on the real 15-second stock demo clip. Because that clip covers ~30 minutes of lunch service, the full-day charts (08:00–20:00) in `dashboard/public/data/day.json` are a clearly labelled **sample day** (`meta.sample_day: true`) generated from the real clip run via [`scripts/make_sample_day.py`](scripts/make_sample_day.py).

## Quickstart

Requires **Python 3.11+**, [**uv**](https://docs.astral.sh/uv/), and **Node.js 22+** (for the dashboard). Runs locally on CPU or GPU.

### 1. Clone and install

```bash
git clone https://github.com/richielagito/seatwise.git
cd seatwise
uv sync --frozen
```

### 2. Download the licensed demo clip

```bash
uv run python scripts/download_demo.py
```

This fetches the 720p stock clip into `data/demo.mp4` and verifies its SHA-256 checksum.

### 3. Run the pipeline

```bash
uv run seatwise run data/demo.mp4 \
  --zones demo/zones.yaml \
  --out runs/demo \
  --date 2026-11-28 \
  --clock-start 12:00:00 \
  --fps 10 \
  --seated-threshold 2 \
  --min-visit 1 \
  --conf 0.35 \
  --nms-iou 0.5 \
  --video-speed 120 \
  --venue "Minimalist Bistro (Demo)" \
  --timezone "Europe/Paris" \
  --source-title "Customers in a minimalist style restaurant" \
  --source-url "https://mixkit.co/free-stock-video/customers-in-a-minimalist-style-restaurant-4385/" \
  --source-license "Mixkit Stock Video Free License"
```

On the first run, RF-DETR downloads its weights into `weights/` (gitignored). When finished, `runs/demo/` contains `day.json`, `seatwise.sqlite`, `annotated.mp4`, `annotated.gif`, and `poster.jpg`.

> **Why `--seated-threshold 2` and `--video-speed 120`?** The demo clip is a 15-second time-lapse compressing ~30 minutes of lunch service (`demo/SOURCES.md`). For normal-speed footage, keep the defaults (`--fps 5 --seated-threshold 60 --video-speed 1`).

### 4. Open the dashboard

```bash
cd dashboard
npm ci
npm run dev
```

The repository already ships with the demo's `dashboard/public/data/day.json` and `dashboard/public/video/annotated.mp4`. To inspect your own run instead, copy `runs/<run>/day.json` into `dashboard/public/data/day.json` and `runs/<run>/annotated.mp4` + `poster.jpg` into `dashboard/public/video/`.

## Use it on your own camera

Draw an entrance line and table polygons once on the first frame of your video using the interactive helper (requires the optional `gui` extra for Matplotlib):

```bash
uv sync --frozen --extra gui
uv run seatwise draw-zones path/to/footage.mp4 --out my-cafe.yaml --name "Main Room"
```

**Controls inside the window:**

| Key | Action |
| --- | --- |
| `e` | Start entrance line: click 2 endpoints, then click on the **inside** side |
| `t` | Start a table polygon: click 3+ corners, then press `Enter` to enter label and seat count in the terminal |
| `Backspace` | Undo last point |
| `Esc` | Cancel current draft |
| `s` | Save YAML |
| `q` | Quit |

Then run the pipeline with normal-speed defaults:

```bash
uv run seatwise run path/to/footage.mp4 \
  --zones my-cafe.yaml \
  --out runs/2026-11-28 \
  --date 2026-11-28 \
  --clock-start 08:00:00
```

Seatwise checks that the video resolution matches `frame_size` in your YAML and that every zone point lies inside the frame before loading model weights.

## How it works

```mermaid
flowchart LR
  V["Video frames (OpenCV)"] --> D["Person detection (RF-DETR + NMS)"]
  D --> T["Tracking (ByteTrack)"]
  Z["Camera zones YAML"] --> E["Events engine (hysteresis + seated time)"]
  T --> E
  T --> R["Torso ReID (HSV histogram)"]
  E --> M["Daily metrics"]
  R --> M
  M --> O["day.json + seatwise.sqlite"]
  T --> A["Annotator (MP4 + GIF)"]
  O --> UI["Static dashboard (React + shadcn/ui)"]
  A --> UI
```

The analytics core (`config.py`, `geometry.py`, `events.py`, `reid.py`, `metrics.py`, `export.py`) runs without model weights or a GPU and is unit-tested on synthetic tracks. See [`docs/how-it-works.md`](docs/how-it-works.md) for a stage-by-stage walkthrough.

## Output format

Every `seatwise run` writes to `--out DIR`:

- `day.json` — full daily report consumed by the dashboard (validated against [`tests/fixtures/day.schema.json`](tests/fixtures/day.schema.json))
- `seatwise.sqlite` — SQLite database with `visits` and `hourly` tables
- `annotated.mp4`, `annotated.gif`, `poster.jpg` — skipped when `--no-video` is passed

Top-level fields in `day.json`:

| Field | Description |
| --- | --- |
| `schema_version` | Integer schema version (`1`) |
| `meta` | Venue, camera, date, `open`/`close`, timezone, footage `source`, `pipeline` versions/params, `seated_threshold_s`, `video` metadata, and optional `sample_day` flag |
| `summary` | `entries`, `exits`, `unique_customers` (`≈`), `avg_visit_s`, `median_visit_s`, `avg_seated_s`, `seated_share`, `peak_hour`, `peak_occupancy`, `peak_occupancy_at`, `table_utilization` |
| `hourly` | Per-hour `entries`, `exits`, `avg_occupancy`, and `max_occupancy` |
| `occupancy` | `bin_minutes` (default `15`) and time-bucketed `{t, people, seated}` series |
| `tables` | Per-table `id`, `label`, `seats`, overall `utilization`, and `0..1` occupancy `bins` |
| `dwell_histogram` | Six duration buckets (`<5m` to `90m+`) with `seated` and `not_seated` counts |
| `visits` | Per-visit rows: `id`, anonymous `customer` (`C-001`), `enter`, `exit`, `duration_s`, `seated_s`, `table` |

## Accuracy and limitations

- **Approximate unique customers (`≈`):** Customer merging uses a 128-bin HSV histogram of the torso region on non-overlapping tracks. Two different people wearing similar colours at different times can be merged, and one person who takes off a jacket or moves between bright and shadowed areas can be split.
- **Single fixed camera:** Seatwise expects one stationary camera whose resolution matches `zones.yaml`. It does not track people across multiple cameras.
- **Occlusion and camera angle:** Seating and crossings use the bounding-box bottom-centre ("feet") anchor. Crowds, tables hiding a seated customer's lower body, backlit doorways, or low mounting angles will reduce detection and seating accuracy.
- **Offline batch processing:** Seatwise processes recorded video files locally; it is not a live-stream multi-camera production system.
- **Sample-day demo charts:** In the bundled demo dashboard, only the annotated video and its clip-window visits come directly from the 15-second stock clip; the rest of the 08:00–20:00 day is simulated and marked with `meta.sample_day: true`.

## Privacy

- **No facial recognition and no face crops stored:** Re-identification uses only the torso clothing band (20–60% of bounding-box height) to compute an in-memory colour histogram. Person crops are never written to disk.
- **Anonymous per-day IDs:** Customer labels (`C-001`, `C-002`, ...) are ephemeral IDs scoped to a single run and cannot be linked to a person's identity.
- **Consent:** Do not run Seatwise on private customer footage without appropriate notice and consent under local regulations.

## Roadmap

- Optional lightweight body-appearance ReID encoder (e.g., OSNet) as a drop-in upgrade over HSV histograms
- Counter / queue zone wait-time tracking
- Multi-day rollup queries from `seatwise.sqlite`
- Batch folder runner with progress reporting

See [`CONTRIBUTING.md`](CONTRIBUTING.md) for local development setup and test commands.

## Credits

- [RF-DETR](https://github.com/roboflow/rf-detr) (Apache-2.0) for person detection
- [Roboflow supervision](https://github.com/roboflow/supervision) (MIT) for detection, NMS, and frame annotation utilities, paired with [ByteTrack](https://arxiv.org/abs/2110.06864) multi-object tracking
- [shadcn/ui](https://ui.shadcn.com) and [Recharts](https://recharts.org) for the static dashboard
- Demo footage: *"Customers in a minimalist style restaurant"* via [Mixkit](https://mixkit.co/free-stock-video/customers-in-a-minimalist-style-restaurant-4385/) under the [Mixkit Stock Video Free License](https://mixkit.co/license/#videoFree) (full details and reproduction commands in [`demo/SOURCES.md`](demo/SOURCES.md))

## License

The Seatwise codebase is licensed under the [MIT License](LICENSE).

Per Mixkit User Terms §10, the committed annotated derivative demo media (`docs/media/demo.gif`, `dashboard/public/video/annotated.mp4`, and `dashboard/public/video/poster.jpg`) remain subject to the [Mixkit Stock Video Free License](https://mixkit.co/license/#videoFree).
